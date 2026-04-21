"""
Shared Module Generator — Phase A of the two-phase conversion architecture.

Generates all shared artifacts once using ALL programs' IRs:
- Maven parent POM + child module POMs
- Exception hierarchy + CobolMath utility
- ProgramContext DTOs for ALL programs
- Shared copybook DTOs (deduplicated)
- JPA entities (FILE SECTION + SQL)
- Spring Data repositories
- BMS DTOs (cross-validated)

After this runs, shared-module/ is COMPLETE and should not be modified
by per-program conversion runs (Phase B).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from utils.path_utils import safe_mkdir, safe_write_text, safe_exists

logger = logging.getLogger(__name__)

SHARED_MODULE_FROZEN_MARKER = ".shared_module_frozen"


def run_shared_module_generation(
    artifacts_dir: str,
    output_dir: str,
    config_path: Optional[str] = None,
    all_program_names: Optional[List[str]] = None,
    consolidated_architecture: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Generate the complete shared-module using ALL programs' IRs.

    This is Phase A of the two-phase architecture.  It creates a
    ``ConversionEngine`` with ALL programs loaded (not scoped to one)
    and runs only the shared phases (1-4, 6).

    Args:
        artifacts_dir: Analysis artifacts root (contains unified/, analysis/).
        output_dir: Output repo root (where pom.xml, shared-module/ etc. go).
        config_path: Optional generation_config.yaml override.
        all_program_names: List of all convertible program names in scope.
        consolidated_architecture: Pre-built consolidated Maven architecture.

    Returns:
        Manifest dict with generated class names, packages, file paths.
    """
    from core.generator import ConversionEngine

    logger.info("[SharedModuleGen] Starting Phase A — shared module generation")
    logger.info("[SharedModuleGen] Programs in scope: %s", all_program_names)

    # Create engine with ALL programs (no scoping)
    engine = ConversionEngine(
        artifacts_dir=artifacts_dir,
        output_dir=output_dir,
        config_path=config_path,
        consolidated_architecture=consolidated_architecture,
        consolidated_program_name=None,  # NOT scoped — all programs
    )

    manifest = {
        "programs_loaded": list(engine.ir_files.keys()),
        "shared_classes": [],
        "context_classes": [],
        "entity_classes": [],
        "repository_classes": [],
    }

    try:
        # Phase 1: Maven structure
        logger.info("[SharedModuleGen] Phase 1: Maven structure")
        engine.generate_maven_structure()

        # Phase 2: Exceptions + utilities
        logger.info("[SharedModuleGen] Phase 2: Exceptions & utilities")
        engine.generate_exceptions()
        engine.generate_cobol_math_utility()

        # Phase 3: DTOs, ProgramContexts, shared copybooks, BMS DTOs
        logger.info("[SharedModuleGen] Phase 3: DTOs & ProgramContexts for ALL programs")
        engine.generate_program_contexts()
        engine.generate_shared_copybook_dtos()
        engine.generate_bms_dtos()

        # Phase 4: JPA entities
        logger.info("[SharedModuleGen] Phase 4: JPA entities")
        engine.generate_entities()
        engine.generate_sql_entities()
        engine.generate_dtos()

        # Phase 6: Repositories
        logger.info("[SharedModuleGen] Phase 6: Repositories")
        engine.generate_repositories()
        engine.generate_sql_repositories()

        # Collect manifest of what was generated
        summary = engine.writer.get_summary()
        manifest["files_written"] = summary["files_written"]
        manifest["file_list"] = summary.get("files", [])

        # Classify generated files
        for f in manifest["file_list"]:
            if "ProgramContext" in f:
                manifest["context_classes"].append(f)
            elif "Repository" in f:
                manifest["repository_classes"].append(f)
            elif "shared-module" in f and ".java" in f:
                manifest["shared_classes"].append(f)

        # Write freeze marker
        freeze_path = Path(output_dir) / "shared-module" / SHARED_MODULE_FROZEN_MARKER
        safe_write_text(
            freeze_path,
            f"Shared module generated with {len(engine.ir_files)} programs. "
            f"Do not modify — per-program runs should only write to program modules.\n",
        )

        logger.info(
            "[SharedModuleGen] Phase A complete: %d files, %d programs, %d contexts",
            manifest["files_written"],
            len(manifest["programs_loaded"]),
            len(manifest["context_classes"]),
        )

    except Exception as e:
        logger.error("[SharedModuleGen] Phase A failed: %s", e, exc_info=True)
        manifest["error"] = str(e)

    return manifest


def is_shared_module_frozen(output_dir: str) -> bool:
    """Check if the shared module has been generated and frozen."""
    marker = Path(output_dir) / "shared-module" / SHARED_MODULE_FROZEN_MARKER
    return safe_exists(marker)
