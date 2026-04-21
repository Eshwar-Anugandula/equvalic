"""
Consolidated Architecture Builder

Builds a multi-program Maven architecture for single-repo output:
- shared-module: common exceptions, CobolMath, shared DTOs
- {program}-module: per program (combines util + main)
- Cross-module dependencies from IR called_programs
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

logger = logging.getLogger(__name__)


def build_consolidated_architecture(
    artifacts_dir: Path,
    program_names: List[str],
    group_id: str = "com.company.cobolconversion",
    version: str = "${project.version}",
    output_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Build consolidated architecture with shared-module + per-program modules.

    Args:
        artifacts_dir: Base directory containing analysis artifacts
        program_names: List of program names to include (from wave or all waves)
        group_id: Maven groupId for dependencies
        version: Version for dependencies (typically ${project.version})
        output_dir: Output repo root — when provided, inter-module dependencies
                    are only emitted for callee modules that already have source
                    code on disk.  This prevents Maven "Could not find artifact"
                    errors when a callee program hasn't been converted yet.

    Returns:
        Architecture dict with 'modules' key. Each module has 'name' and 'dependencies'.
    """
    # Get called_programs for each program from IR
    program_deps: Dict[str, List[str]] = {}  # program -> [callees that are in our set]
    program_set = set(p.upper() for p in program_names)
    # Maven artifactId must match module folder names (e.g. BALQUERY-module), not lowercased.
    canon_module_by_upper: Dict[str, str] = {
        p.upper(): f"{p}-module" for p in program_names
    }

    analysis_dir = artifacts_dir / "analysis"
    if not analysis_dir.exists():
        analysis_dir = artifacts_dir

    for prog in program_names:
        prog_upper = prog.upper()
        called: List[str] = []

        # Try analysis/analysis/batch_{PROG}/ir/IR.json first
        for base in [artifacts_dir, analysis_dir]:
            ir_path = base / "analysis" / f"batch_{prog}" / "ir" / "IR.json"
            if not ir_path.exists():
                ir_path = base / "analysis" / f"batch_{prog_upper}" / "ir" / "IR.json"
            if not ir_path.exists():
                ir_path = base / "ir" / f"{prog}.json"
            if not ir_path.exists():
                ir_path = base / "ir" / f"{prog_upper}.json"

            if ir_path.exists():
                try:
                    with open(ir_path, "r", encoding="utf-8") as f:
                        ir_data = json.load(f)
                    meta = ir_data.get("metadata", {})
                    raw = meta.get("called_programs") or ir_data.get("called_programs") or []
                    for callee in raw:
                        callee_upper = (callee if isinstance(callee, str) else str(callee)).upper()
                        if callee_upper in program_set and callee_upper != prog_upper:
                            called.append(canon_module_by_upper[callee_upper])
                except Exception as e:
                    logger.warning(f"Could not read called_programs from {ir_path}: {e}")
                break

        # Normalize callee names to canonical {Program}-module (same casing as program_names)
        callee_modules = []
        for c in called:
            if isinstance(c, str) and c.endswith("-module"):
                stem = c[: -len("-module")].upper()
                callee_modules.append(
                    canon_module_by_upper.get(stem, c)
                )
            else:
                stem = str(c).replace(" ", "").upper()
                callee_modules.append(
                    canon_module_by_upper.get(stem, f"{stem}-module")
                )

        program_deps[prog] = list(dict.fromkeys(callee_modules))  # dedupe, preserve order

    # ── Filter out callee dependencies whose modules don't exist yet ──
    # When output_dir is provided, check if each callee module has been
    # converted (has source code on disk).  If not, omit the inter-module
    # dependency to prevent Maven "Could not find artifact" errors.
    # The callee's ProgramContext is in shared-module (always available),
    # and Gate B.2's _ensure_service_stubs_for_gate_b creates compile stubs
    # for the callee's service class.  Gate D / later waves will add the
    # real dependency once the callee is converted.
    if output_dir is not None:
        output_path = Path(output_dir)
        for prog in list(program_deps.keys()):
            original_deps = program_deps[prog]
            filtered_deps = []
            for dep_mod in original_deps:
                dep_src = output_path / dep_mod / "src" / "main" / "java"
                dep_pom = output_path / dep_mod / "pom.xml"
                # Keep the dependency only if the module has source code
                # (POM alone is not enough — Maven needs compilable sources
                # to produce the JAR artifact that the dependent module needs)
                if dep_src.exists() and any(dep_src.rglob("*.java")):
                    filtered_deps.append(dep_mod)
                elif dep_pom.exists():
                    # Module POM exists but no source — callee not converted yet
                    logger.info(
                        "[ConsolidatedArch] Deferring dependency %s → %s "
                        "(callee module has no source code yet)",
                        f"{prog}-module",
                        dep_mod,
                    )
                else:
                    logger.info(
                        "[ConsolidatedArch] Deferring dependency %s → %s "
                        "(callee module does not exist yet)",
                        f"{prog}-module",
                        dep_mod,
                    )
            program_deps[prog] = filtered_deps

    # Build modules list: shared-module first, then program modules in dependency order
    modules: List[Dict[str, Any]] = [
        {"name": "shared-module", "dependencies": []},
    ]

    # Sort programs so callees come before callers (topological order)
    # Simple approach: add programs in wave order (caller of program in set comes after)
    added: Set[str] = set()
    max_iter = len(program_names) * 2
    for _ in range(max_iter):
        progress = False
        for prog in program_names:
            mod_name = f"{prog}-module"
            if mod_name in added:
                continue
            deps = program_deps.get(prog, [])
            # Can add if all callees are already added
            if all(d in added or d == "shared-module" for d in deps):
                dep_artifacts = [
                    {"groupId": group_id, "artifactId": "shared-module", "version": version}
                ]
                for d in deps:
                    if d != "shared-module":
                        dep_artifacts.append({
                            "groupId": group_id,
                            "artifactId": d,
                            "version": version,
                        })
                modules.append({"name": mod_name, "dependencies": dep_artifacts})
                added.add(mod_name)
                progress = True
        if not progress:
            break

    # Any programs not yet added (e.g. circular deps) - add with shared only
    for prog in program_names:
        mod_name = f"{prog}-module"
        if mod_name not in added:
            dep_artifacts = [
                {"groupId": group_id, "artifactId": "shared-module", "version": version}
            ]
            for d in program_deps.get(prog, []):
                if d != "shared-module":
                    dep_artifacts.append({
                        "groupId": group_id,
                        "artifactId": d,
                        "version": version,
                    })
            modules.append({"name": mod_name, "dependencies": dep_artifacts})
            added.add(mod_name)

    return {
        "project_id": "consolidated",
        "architecture_type": "consolidated",
        "modules": modules,
    }
