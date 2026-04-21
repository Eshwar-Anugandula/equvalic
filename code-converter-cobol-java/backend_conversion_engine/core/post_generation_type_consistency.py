"""
Phase 8 — light post-generation type consistency (not the full Gate C engine).

Runs after Java files are written. Applies deterministic, regex-style fixes with
max iterations and oscillation detection. The full compile-driven pipeline is
``AutomaticTypeConsistencyEngine.ensure_compilation_success`` (``core/gate_c/``),
optional in Phase 8 via ``generation.gate_c.full_engine_in_phase8``; it also
runs inside ``GateDIntegration`` when that path is active.
"""

import re
from pathlib import Path
from typing import Dict, Any, List, Set, Tuple

from utils.path_utils import safe_write_text

try:
    from utils.logging_config import get_logger
    logger = get_logger(__name__)
except Exception:
    import logging
    logger = logging.getLogger(__name__)


def run_post_generation_type_consistency(
    output_dir: Path,
    max_iterations: int = 5,
    oscillation_check: bool = True,
) -> Dict[str, Any]:
    """
    Scan all .java files in output_dir, apply type fixes, re-save.
    Stops on oscillation (same file hashes two runs in a row) or no changes.

    Returns:
        { "success": bool, "iterations": int, "oscillation_detected": bool, "fixes_applied": int }
    """
    result = {
        "success": False,
        "iterations": 0,
        "oscillation_detected": False,
        "fixes_applied": 0,
    }
    if not output_dir.exists():
        return result

    java_files = list(output_dir.rglob("*.java"))
    if not java_files:
        return result

    prev_hashes: Dict[Path, str] = {}
    prev_prev_hashes: Dict[Path, str] = {}

    for iteration in range(max_iterations):
        result["iterations"] = iteration + 1
        total_fixes = 0
        current_hashes = {}

        for path in java_files:
            try:
                content = path.read_text(encoding="utf-8")
            except Exception as e:
                logger.warning(f"[Phase 7] Could not read {path}: {e}")
                continue

            fixed = _apply_type_fixes(content)
            if fixed != content:
                total_fixes += 1
                safe_write_text(path, fixed)
                content = fixed

            current_hashes[path] = str(hash(content))

        result["fixes_applied"] += total_fixes
        if total_fixes == 0:
            result["success"] = True
            break

        if oscillation_check and iteration >= 2:
            if prev_prev_hashes == current_hashes:
                result["oscillation_detected"] = True
                logger.warning("[Phase 7] Oscillation detected; stopping type consistency loop")
                break
        prev_prev_hashes = prev_hashes
        prev_hashes = current_hashes

    result["success"] = True
    logger.info(f"[Phase 7] Type consistency: {result['iterations']} iterations, {result['fixes_applied']} fixes")
    return result


def _apply_type_fixes(java_code: str) -> str:
    """Apply a small set of deterministic type fixes to Java source."""
    code = java_code
    # BigDecimal.zero -> BigDecimal.ZERO
    code = re.sub(r"\bBigDecimal\.zero\b", "BigDecimal.ZERO", code, flags=re.IGNORECASE)
    # Optional.empty() followed by duplicate Optional.empty() on same line (rare) - leave single
    # Common: Integer used where Long expected in context - hard without AST; skip
    return code
