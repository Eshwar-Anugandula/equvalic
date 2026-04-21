"""
Utility helper to run the conversion engine programmatically.
"""

import logging
from pathlib import Path
from typing import Any, Dict, Optional

from core.generator import ConversionEngine

logger = logging.getLogger(__name__)


class IrProgramNotFoundError(ValueError):
    """Wave-scoped conversion requested a program name not present in loaded IR."""

    pass


def run_conversion(
    artifacts_dir: str,
    output_dir: str,
    config_path: Optional[str] = None,
    program_name: Optional[str] = None,
    consolidated_architecture: Optional[Dict[str, Any]] = None,
    dry_run_scaffold: bool = False,
) -> dict:
    """
    Run the conversion pipeline once.

    Args:
        artifacts_dir: Directory containing the analysis artifacts.
        output_dir: Where the generated project will live (repo root when consolidated).
        config_path: Optional configuration override.
        program_name: If provided, scope conversion to this single program
                      instead of converting every program in the manifest.
                      If the name is missing from IR, raises IrProgramNotFoundError
                      (never falls back to full-repo generation).
        consolidated_architecture: When provided, use this for Maven structure
                                  (single-repo mode with per-program modules).
        dry_run_scaffold: If True, only compute planned Java FQNs and collision
                          report (``java_scaffold_preview.json``); no codegen.

    Returns:
        Summary dict from FileWriter.
    """
    engine = ConversionEngine(
        artifacts_dir=artifacts_dir,
        output_dir=output_dir,
        config_path=config_path,
        consolidated_architecture=consolidated_architecture,
        consolidated_program_name=program_name if consolidated_architecture else None,
    )

    # §1.2/§1.3 — Expose output_dir so PromptBuilder and gate_d_budget can
    # locate retry_error_context.json and retry_config_overrides.json.
    import os
    os.environ["CONVERSION_OUTPUT_DIR"] = str(output_dir)

    # Scope to a single program when called from wave consumer
    if program_name:
        matched_key = None
        for key in engine.ir_files:
            if key.upper() == program_name.upper():
                matched_key = key
                break
        if matched_key:
            engine.ir_files = {matched_key: engine.ir_files[matched_key]}
            logger.info(
                "Scoped ConversionEngine to program '%s' (1 of %d in manifest)",
                matched_key,
                len(engine.loader.load_ir_files()),
            )
        else:
            available = sorted(engine.ir_files.keys())
            raise IrProgramNotFoundError(
                f"program_name={program_name!r} not found in IR manifest; "
                f"refusing full-repo generation for scoped conversion. "
                f"Available IR programs: {available}"
            )

    if dry_run_scaffold:
        return engine.run_java_scaffold_dry_run()

    engine.generate_all()
    summary = engine.get_generation_summary()
    logger.info(
        "Conversion complete (artifacts=%s output=%s files=%d program=%s)",
        artifacts_dir,
        output_dir,
        summary['files_written'],
        program_name or 'ALL',
    )
    return summary



def run_wave_conversion(
    artifacts_dir: str,
    output_dir: str,
    program_names: list,
    config_path: Optional[str] = None,
    consolidated_architecture: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Two-phase wave conversion: shared module first, then per-program modules.

    Phase A: Generate shared-module with ALL programs' IRs loaded.
    Phase B: For each program, generate only the program-specific module.

    Args:
        artifacts_dir: Analysis artifacts root.
        output_dir: Output repo root.
        program_names: All convertible program names in this wave scope.
        config_path: Optional config override.
        consolidated_architecture: Pre-built consolidated Maven architecture.

    Returns:
        Dict with per-program summaries and shared module manifest.
    """
    from core.shared_module_generator import (
        run_shared_module_generation,
        is_shared_module_frozen,
    )

    result = {
        "shared_module": None,
        "program_results": {},
        "success": True,
    }

    # Phase A: Shared module (only if not already frozen from a prior wave)
    if not is_shared_module_frozen(output_dir):
        logger.info(
            "[WaveConversion] Phase A: generating shared module for %d programs",
            len(program_names),
        )
        shared_manifest = run_shared_module_generation(
            artifacts_dir=artifacts_dir,
            output_dir=output_dir,
            config_path=config_path,
            all_program_names=program_names,
            consolidated_architecture=consolidated_architecture,
        )
        result["shared_module"] = shared_manifest
        if shared_manifest.get("error"):
            logger.error(
                "[WaveConversion] Phase A failed: %s", shared_manifest["error"]
            )
            result["success"] = False
            return result
    else:
        logger.info("[WaveConversion] Phase A: shared module already frozen, skipping")
        result["shared_module"] = {"status": "already_frozen"}

    # Phase B: Per-program modules
    for program_name in program_names:
        logger.info(
            "[WaveConversion] Phase B: converting %s (program-module only)",
            program_name,
        )
        try:
            summary = run_conversion(
                artifacts_dir=artifacts_dir,
                output_dir=output_dir,
                config_path=config_path,
                program_name=program_name,
                consolidated_architecture=consolidated_architecture,
            )
            result["program_results"][program_name] = {
                "status": "converted",
                "summary": summary,
            }
        except Exception as e:
            logger.error(
                "[WaveConversion] Phase B failed for %s: %s", program_name, e
            )
            result["program_results"][program_name] = {
                "status": "failed",
                "error": str(e),
            }
            result["success"] = False

    return result
