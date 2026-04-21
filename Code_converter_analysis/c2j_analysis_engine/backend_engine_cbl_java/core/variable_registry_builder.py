"""
Variable Registry Builder from JSON IR (Phase 2).

Builds a project-level variable registry from IR.json files (data_model.records)
so conversion and LLM have a single source of truth: field -> java_type, parent_record, pic, level.

Output: variable_registry.json and/or enriched_manifest.variable_registry.

Environment:
  VARIABLE_REGISTRY_INCLUDE_CONDITIONS=true|1|yes|on — add level-88 names from each record's
  ``conditions`` as registry rows (cobol_type CONDITION). Default: off.
"""

from __future__ import annotations
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from utils.system_logging import SystemLogger

logger = SystemLogger("core.variable_registry_builder")

# RCA Gap 5: Use shared pic_java_type_mapping for consistency with enriched manifest
from utils.pic_java_type_mapping import pic_to_java_type as _pic_to_java_type


# Reuse type inference from IR (avoid circular import by copying minimal logic)
def _infer_field_type_from_pic(pic: Optional[str], usage: Optional[str]) -> str:
    """Return IRFieldType-like string from PIC/USAGE."""
    if not pic:
        return "GROUP"
    from core.ir_conversion import infer_field_type_from_pic, IRFieldType
    try:
        ft = infer_field_type_from_pic(pic, usage)
        return ft.value if hasattr(ft, "value") else str(ft)
    except Exception:
        return "UNKNOWN"


def _map_cobol_type_to_java(cobol_type: str) -> str:
    """Map COBOL/IR type to Java type. Used as fallback when PIC not available."""
    type_mapping = {
        "STRING": "String",
        "DECIMAL": "java.math.BigDecimal",
        "INTEGER": "Integer",
        "PACKED_DECIMAL": "java.math.BigDecimal",
        "BINARY": "Long",
        "BINARY_SIGNED": "Long",
        "BOOLEAN": "boolean",
        "CONDITION": "String",
        "RENAME": "Object",
        "GROUP": "Object",
        "DATE": "LocalDate",
        "TIME": "LocalTime",
        "DATETIME": "LocalDateTime",
        "FLOAT": "float",
        "DOUBLE": "double",
        "UNKNOWN": "Object",
    }
    return type_mapping.get(cobol_type.upper() if cobol_type else "", "Object")


def _walk_fields(record: Dict[str, Any], record_name: str, program_name: str,
                 entries: List[Dict[str, Any]], prefix: str = "") -> None:
    """Recursively collect all fields from a record (flat list with parent_field).
    RCA Artifact Gaps: When a field has nested 'fields' (GROUP structure), recurse to
    collect leaf fields with qualified names.
    """
    for field in record.get("fields", []):
        name = field.get("name")
        if not name:
            continue
        level = field.get("level", 1)
        pic = field.get("pic")
        usage = field.get("usage")
        cobol_type = _infer_field_type_from_pic(pic, usage)
        # RCA Gap 5: Use shared PIC mapping (prefer BigDecimal for numerics)
        java_type = _pic_to_java_type(pic, usage, prefer_bigdecimal_for_numeric=True)
        if java_type == "Object":
            java_type = _map_cobol_type_to_java(cobol_type)
        qualified = f"{prefix}.{name}" if prefix else name
        entries.append({
            "program_name": program_name,
            "field_name": qualified,
            "java_type": java_type,
            "parent_record": record_name,
            "pic": pic,
            "level": level,
            "cobol_type": cobol_type,
            "usage": usage,
        })
        # Recurse into nested GROUP fields (RCA Artifact Gaps - variable registry richness)
        nested = field.get("fields", [])
        if nested:
            _walk_fields({"fields": nested}, record_name, program_name, entries, prefix=qualified)


def _registry_include_conditions() -> bool:
    v = os.environ.get("VARIABLE_REGISTRY_INCLUDE_CONDITIONS", "").strip().lower()
    return v in ("1", "true", "yes", "on")


def _append_condition_entries(
    record: Dict[str, Any],
    record_name: str,
    program_name: str,
    entries: List[Dict[str, Any]],
) -> None:
    """Optional level-88 rows (feature-flagged)."""
    for cond in record.get("conditions") or []:
        if not isinstance(cond, dict):
            continue
        cname = cond.get("name")
        if not cname:
            continue
        parent_f = cond.get("parent_field") or ""
        qualified = f"{parent_f}.{cname}" if parent_f else cname
        entries.append({
            "program_name": program_name,
            "field_name": qualified,
            "java_type": "String",
            "parent_record": record_name,
            "pic": None,
            "level": 88,
            "cobol_type": "CONDITION",
            "usage": None,
        })


def build_variable_registry_from_ir_data(ir_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Build variable registry entries from a single program's IR (JSON-like dict).

    Args:
        ir_data: Loaded IR.json content (program_name, data_model.records or data_division.records).

    Returns:
        List of { program_name, field_name, java_type, parent_record, pic, level, cobol_type, usage }.
    """
    program_name = ir_data.get("program_name", "UNKNOWN")
    records = ir_data.get("data_model", {}).get("records", [])
    if not records:
        records = ir_data.get("data_division", {}).get("records", [])
    entries: List[Dict[str, Any]] = []
    include_88 = _registry_include_conditions()
    for record in records:
        record_name = record.get("name")
        if not record_name:
            continue
        _walk_fields(record, record_name, program_name, entries)
        if include_88:
            _append_condition_entries(record, record_name, program_name, entries)
    return entries


def build_project_variable_registry(ir_files: List[Path], ir_cache=None) -> Dict[str, Any]:
    """
    Build project-level variable registry from multiple IR.json files.

    Args:
        ir_files: Paths to IR.json files.

    Returns:
        Dict with keys: entries (list of field entries), by_program (program_name -> list of entries),
        summary (total_fields, program_count).
    """
    all_entries: List[Dict[str, Any]] = []
    by_program: Dict[str, List[Dict[str, Any]]] = {}
    for path in ir_files:
        if not path.exists():
            logger.warning(f"IR file not found: {path}")
            continue
        try:
            if ir_cache is not None:
                ir_data = ir_cache.get(path)
            else:
                with open(path, "r", encoding="utf-8") as f:
                    ir_data = json.load(f)
        except Exception as e:
            logger.warning(f"Failed to load IR {path}: {e}")
            continue
        entries = build_variable_registry_from_ir_data(ir_data)
        program_name = ir_data.get("program_name", path.stem)
        all_entries.extend(entries)
        by_program[program_name] = entries
    return {
        "entries": all_entries,
        "by_program": {k: v for k, v in by_program.items() if v},
        "summary": {
            "total_fields": len(all_entries),
            "program_count": len(by_program),
        },
    }


def persist_variable_registry(registry: Dict[str, Any], output_path: Path) -> Path:
    """Write variable_registry.json to output_path."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(registry, f, indent=2)
    logger.info(f"Variable registry persisted: {output_path} ({registry['summary']['total_fields']} fields)")
    return output_path


def link_host_variables_to_registry(
    db2_dialect: Dict[str, Any],
    registry_entries: List[Dict[str, Any]],
    program_name: Optional[str] = None,
) -> None:
    """
    In-place: add registry info to metadata.dialects.db2 all_host_variables when
    a host variable matches a registry field (by cobol_name / field_name).

    If program_name is set, only match entries for that program.
    """
    host_vars = db2_dialect.get("all_host_variables") or []
    by_name: Dict[str, Dict[str, Any]] = {}
    for e in registry_entries:
        if program_name and e.get("program_name") != program_name:
            continue
        fn = e["field_name"]
        by_name[fn] = e
        by_name[fn.replace(".", " ")] = e
        simple = fn.split(".")[-1] if "." in fn else fn
        by_name[simple] = e
    for hv in host_vars:
        cobol = (hv.get("cobol_name") or "").strip()
        if not cobol:
            continue
        # Try exact match then normalized (hyphens)
        entry = by_name.get(cobol) or by_name.get(cobol.replace(" ", "."))
        if not entry:
            for k, v in by_name.items():
                if k.replace("-", "").upper() == cobol.replace("-", "").upper():
                    entry = v
                    break
        if entry:
            hv["registry_java_type"] = entry.get("java_type")
            hv["registry_parent_record"] = entry.get("parent_record")
