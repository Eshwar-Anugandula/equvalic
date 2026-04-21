"""
Layout contract — shared by Analysis (target preview) and Conversion (resolved output).

* ``project_folder_structure`` — advisory preview from ``unified_architecture.json`` (analysis).
* ``build_resolved_layout_document`` — canonical layout inferred from files written (conversion).

Version bumps when the JSON shape changes.
"""

from __future__ import annotations

from pathlib import Path, PurePosixPath
from typing import Any, Dict, List, Optional

LAYOUT_CONTRACT_VERSION = 1

# Written at conversion repo root; same schema family as ``folderStructure`` in target_preview.json
RESOLVED_LAYOUT_FILENAME = "resolved_layout.json"

# target_preview.json meta: preview is not authoritative
TARGET_PREVIEW_BINDING = "advisory"

# resolved_layout.json: authoritative for a completed conversion run
RESOLVED_BINDING = "canonical"


def ref(
    artifact: str,
    json_path: str,
    *,
    selector: Optional[Dict[str, Any]] = None,
    note: str = "",
) -> Dict[str, Any]:
    """Structured evidence reference (same shape as analysis ``target_preview.evidence``)."""
    out: Dict[str, Any] = {
        "artifact": artifact,
        "json_path": json_path,
    }
    if selector:
        out["selector"] = selector
    if note:
        out["note"] = note
    return out


def project_folder_structure(unified_architecture: Dict[str, Any], project_name: str) -> Dict[str, Any]:
    """
    Deterministic Maven multi-module folder preview (analysis-side).

    Conservative: module-level roots + conventional src paths from
    ``unified_architecture.modules`` and ``base_package``.
    """
    modules = (unified_architecture or {}).get("modules") or []
    base_package = (unified_architecture or {}).get("base_package") or "com.example"

    type_to_segment = {
        "SHARED": "shared",
        "UTILITY": "util",
        "MAIN": "app",
    }

    projected_modules: List[Dict[str, Any]] = []
    for m in modules:
        if not isinstance(m, dict):
            continue
        name = m.get("name") or ""
        mtype = str(m.get("type") or "").upper()
        segment = type_to_segment.get(mtype, "misc")

        package_root = f"{base_package}.{segment}" if base_package else segment

        projected_modules.append(
            {
                "name": name,
                "type": m.get("type"),
                "paths": {
                    "pom": f"{name}/pom.xml",
                    "srcMainJava": f"{name}/src/main/java/{package_root.replace('.', '/')}",
                },
                "confidence": "high",
                "evidence": [
                    ref(
                        "unified_architecture.json",
                        "modules",
                        selector={"name": name, "type": m.get("type")},
                        note="Module list originates from BlueprintGenerator unified architecture",
                    ),
                    ref(
                        "unified_architecture.json",
                        "base_package",
                        selector={"base_package": base_package},
                        note="Java package segment derived from base_package + module role (shared/util/app)",
                    ),
                ],
            }
        )

    # Shape matches historical target_preview ``folderStructure`` (root + modules only).
    # Contract version and binding go in ``meta.layout_contract`` via
    # ``target_preview_meta_layout_contract()``.
    return {
        "root": f"{project_name}_converted",
        "modules": projected_modules,
    }


def _normalize_rel(p: str) -> str:
    return str(PurePosixPath(p.replace("\\", "/")))


def _infer_module_names(files_written: List[str]) -> List[str]:
    seen: set[str] = set()
    order: List[str] = []
    for raw in files_written:
        rel = _normalize_rel(raw)
        parts = rel.split("/")
        if not parts:
            continue
        top = parts[0]
        if top.endswith("-module") or top in ("main-module", "shared-module", "util-module"):
            if top not in seen:
                seen.add(top)
                order.append(top)
    return sorted(order, key=lambda x: (x != "shared-module", x))


def _primary_src_main_java_for_module(module: str, files_written: List[str]) -> str:
    prefix = f"{module}/src/main/java/"
    candidates: List[str] = []
    for raw in files_written:
        rel = _normalize_rel(raw)
        if not rel.startswith(prefix) or not rel.endswith(".java"):
            continue
        tail = rel[len(prefix) :]
        parent = str(Path(tail).parent)
        if parent == ".":
            candidates.append(prefix.rstrip("/"))
        else:
            candidates.append(f"{prefix}{parent}")
    if not candidates:
        return f"{module}/src/main/java"
    # Prefer longest path (most specific package root used)
    return max(candidates, key=len)


def _guess_module_type(name: str) -> str:
    n = name.lower()
    if n == "shared-module":
        return "SHARED"
    if n == "util-module":
        return "UTILITY"
    if n == "main-module":
        return "MAIN"
    if n.endswith("-module"):
        return "PROGRAM"
    return "UNKNOWN"


def build_resolved_layout_document(
    *,
    output_dir: Path,
    project_name: str,
    base_package: str,
    files_written: List[str],
) -> Dict[str, Any]:
    """
    Canonical layout for a completed conversion run, inferred from paths actually written.

    Written as ``resolved_layout.json`` at the Maven repo root (same directory as ``pom.xml``).
    """
    mods = _infer_module_names(files_written)
    modules_out: List[Dict[str, Any]] = []
    for name in mods:
        src_main = _primary_src_main_java_for_module(name, files_written)
        modules_out.append(
            {
                "name": name,
                "type": _guess_module_type(name),
                "paths": {
                    "pom": f"{name}/pom.xml",
                    "srcMainJava": src_main,
                },
                "confidence": "high",
                "evidence": [
                    ref(
                        "conversion_engine",
                        "FileWriter.files_written",
                        selector={"module": name},
                        note="Inferred from generated relative paths under output_dir",
                    ),
                ],
            }
        )

    return {
        "layout_contract_version": LAYOUT_CONTRACT_VERSION,
        "layout_binding": RESOLVED_BINDING,
        "produced_by": "conversion_engine",
        "project_name": project_name,
        "base_package": base_package,
        "root": output_dir.name,
        "modules": modules_out,
    }


def target_preview_meta_layout_contract() -> Dict[str, Any]:
    """Merge into ``target_preview.json`` ``meta`` — marks preview as non-authoritative."""
    return {
        "layout_contract_version": LAYOUT_CONTRACT_VERSION,
        "layout_binding": TARGET_PREVIEW_BINDING,
        "canonical_artifact": RESOLVED_LAYOUT_FILENAME,
        "canonical_producer": "conversion_engine",
        "note": (
            "folderStructure is an advisory preview from unified_architecture; "
            f"authoritative layout for a finished run is {RESOLVED_LAYOUT_FILENAME} "
            "emitted at the Maven repo root."
        ),
    }
