"""
Select which generated ``.java`` files belong to a COBOL program for file-level compilation.

Uses explicit ``{PascalName}{Suffix}`` stems (Service, Runner, …) instead of loose
``str.startswith`` to avoid pulling unrelated classes (e.g. another program's
``CustomerService`` when the prefix is ``Cust``).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Set

# Typical generated class name endings under main-module / program-module.
# Only names that follow ``{Pascal(program)}{Suffix}`` (see ``generator.py``).
# Not listed: repo-wide classes like ``JclBatchRunner``, ``CicsTransactionController``
# (no program prefix) — those are included via ``main-module`` fallback when needed.
_STEM_SUFFIXES: tuple[str, ...] = (
    "Service",
    "CicsService",
    "Runner",
    "ProgramContext",
    "Controller",
    "BatchRunner",
    "MapDto",
)


def _expected_stems(pascal: str) -> Set[str]:
    return {pascal + s for s in _STEM_SUFFIXES}


def stem_matches_program(stem: str, pascal: str) -> bool:
    """True if ``stem`` is exactly ``{pascal}{Suffix}`` for a known generated suffix.

    We intentionally avoid ``stem.startswith(pascal)`` — that mis-attributes
    ``CustmastService`` to the shorter prefix ``Cust``.
    """
    return stem in _expected_stems(pascal)


def _find_program_module_dir(output_root: Path, program_name: str) -> Optional[Path]:
    """Return ``<program>-module`` if it exists (case-insensitive on the last segment)."""
    root = Path(output_root)
    if not root.is_dir():
        return None
    # Normalized: strip for folder names like PROGA -> PROGA-module
    candidates = [
        f"{program_name}-module",
        re.sub(r"[-_\s]+", "-", program_name.strip()) + "-module",
    ]
    for c in candidates:
        p = root / c
        if p.is_dir():
            return p
    needle = f"{program_name.strip().lower()}-module"
    for child in root.iterdir():
        if child.is_dir() and child.name.lower() == needle:
            return child
    return None


def java_paths_for_program(
    output_root: Path,
    program_name: str,
    files_written_rel: Sequence[str],
    *,
    to_pascal_case: Callable[[str], str],
) -> List[Path]:
    """
    Map ``program_name`` to absolute paths of Java sources to compile as one unit.

    Priority:
    1. All ``*.java`` under ``<output_root>/<program>-module/`` when that directory exists.
    2. Files from ``files_written_rel`` that lie under ``main-module`` and whose stem
       matches :func:`stem_matches_program` for ``to_pascal_case(program_name)``.
    3. Fallback: any path in ``files_written_rel`` matching the same stem rule.
    4. Last resort: previous loose prefix behavior (first char of pascal), then all
       ``main-module`` Java files for this run.
    """
    root = Path(output_root)
    pascal = to_pascal_case(program_name)

    all_java: List[Path] = []
    for rel in files_written_rel:
        if not str(rel).endswith(".java"):
            continue
        abs_p = root / rel
        if abs_p.is_file():
            all_java.append(abs_p)

    if not all_java:
        return []

    mod = _find_program_module_dir(root, program_name)
    if mod is not None:
        return sorted(mod.rglob("*.java"))

    def from_list(paths: List[Path]) -> List[Path]:
        matched = [p for p in paths if stem_matches_program(p.stem, pascal)]
        return sorted(matched)

    main_only = [p for p in all_java if "main-module" in p.as_posix().replace("\\", "/")]
    out = from_list(main_only)
    if out:
        return out

    out = from_list(all_java)
    if out:
        return out

    # Legacy: prefix (short names can false-positive; prefer longer pascal)
    if len(pascal) >= 3:
        loose = [p for p in all_java if p.stem.startswith(pascal)]
        if loose:
            return sorted(loose)

    if main_only:
        return sorted(main_only)

    return sorted(all_java)


def program_file_map_for_ir_keys(
    output_root: Path,
    ir_program_keys: Sequence[str],
    files_written_rel: Sequence[str],
    *,
    to_pascal_case: Callable[[str], str],
) -> Dict[str, List[Path]]:
    """Build a program -> java files map for the current conversion scope."""
    return {
        name: java_paths_for_program(
            output_root, name, files_written_rel, to_pascal_case=to_pascal_case
        )
        for name in ir_program_keys
    }
