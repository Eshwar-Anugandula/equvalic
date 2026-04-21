"""
Phase 4 post-generation entity validation.

1. Cross-check entity field Java types against SQL usage context from IR.
2. Deduplicate SQL entities against FILE SECTION entities mapping the same table.
3. Validate repository query parameter types against entity field types.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Set, Tuple

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# 1. Entity field type vs SQL usage cross-check
# ---------------------------------------------------------------------------

_NUMERIC_JAVA_TYPES = frozenset({
    "int", "Integer", "long", "Long", "short", "Short",
    "float", "Float", "double", "Double",
    "BigDecimal", "java.math.BigDecimal", "BigInteger", "java.math.BigInteger",
})

_NUMERIC_SQL_CONTEXTS = re.compile(
    r"(?:SUM|AVG|COUNT|MAX|MIN)\s*\(",
    re.IGNORECASE,
)

_COMPARISON_OPS = re.compile(
    r"(?:>|<|>=|<=)\s*:[\w-]+",
    re.IGNORECASE,
)


def cross_check_entity_types_against_sql(
    entities: List[Dict[str, Any]],
    ir_data: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Return a list of mismatch warnings (and auto-fix where safe).

    For each entity field, check if the IR's SQL statements use that field
    in a numeric context (arithmetic comparison, SUM/AVG, etc.).  If the
    entity declares the field as ``String`` but SQL usage implies numeric,
    log a warning and upgrade the type to ``BigDecimal``.
    """
    warnings: List[Dict[str, Any]] = []
    sql_stmts = _collect_sql_statements(ir_data)
    if not sql_stmts:
        return warnings

    # Build a set of host-var names used in numeric SQL contexts
    numeric_host_vars: Set[str] = set()
    for stmt in sql_stmts:
        raw_sql = (stmt.get("sql") or stmt.get("query") or stmt.get("text") or "").upper()
        if not raw_sql:
            continue
        # Host vars in numeric aggregate functions
        for match in re.finditer(r"(?:SUM|AVG|MAX|MIN)\s*\(\s*:?([\w-]+)", raw_sql, re.I):
            numeric_host_vars.add(match.group(1).replace("-", "_").upper())
        # Host vars on RHS of >, <, >=, <=
        for match in re.finditer(r"(?:>|<|>=|<=)\s*:?([\w-]+)", raw_sql):
            numeric_host_vars.add(match.group(1).replace("-", "_").upper())

    if not numeric_host_vars:
        return warnings

    for entity in entities:
        for field_def in entity.get("fields") or []:
            cobol_name = (field_def.get("cobol_name") or field_def.get("mapped_from_field") or "")
            norm = cobol_name.replace("-", "_").upper()
            java_type = field_def.get("type") or field_def.get("java_type") or "String"
            if norm in numeric_host_vars and java_type not in _NUMERIC_JAVA_TYPES:
                old_type = java_type
                field_def["type"] = "java.math.BigDecimal"
                if "java_type" in field_def:
                    field_def["java_type"] = "java.math.BigDecimal"
                warnings.append({
                    "entity": entity.get("name"),
                    "field": cobol_name,
                    "old_type": old_type,
                    "new_type": "java.math.BigDecimal",
                    "reason": "SQL usage implies numeric (aggregate/comparison)",
                })
                logger.warning(
                    "[Phase 4] Entity %s field %s: type %s -> BigDecimal "
                    "(SQL numeric context detected)",
                    entity.get("name"), cobol_name, old_type,
                )
    return warnings


# ---------------------------------------------------------------------------
# 2. SQL entity vs FILE SECTION entity deduplication
# ---------------------------------------------------------------------------

def deduplicate_sql_vs_file_entities(
    file_section_entities: List[Dict[str, Any]],
    sql_entities: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Merge SQL entities into FILE SECTION entities when they map to the same table.

    Returns ``(merged_file_entities, remaining_sql_entities)`` where
    ``remaining_sql_entities`` excludes any that were merged.
    """
    if not file_section_entities or not sql_entities:
        return file_section_entities or [], sql_entities or []

    # Build lookup: normalised table name -> FILE SECTION entity index
    fs_by_table: Dict[str, int] = {}
    for idx, ent in enumerate(file_section_entities):
        table = _normalise_table_name(ent)
        if table:
            fs_by_table[table] = idx

    remaining: List[Dict[str, Any]] = []
    for sql_ent in sql_entities:
        sql_table = _normalise_table_name(sql_ent)
        if sql_table and sql_table in fs_by_table:
            fs_idx = fs_by_table[sql_table]
            _merge_columns_into(file_section_entities[fs_idx], sql_ent)
            logger.info(
                "[Phase 4] Merged SQL entity '%s' (table %s) into FILE SECTION entity '%s'",
                sql_ent.get("class_name") or sql_ent.get("name"),
                sql_table,
                file_section_entities[fs_idx].get("name"),
            )
        else:
            remaining.append(sql_ent)

    return file_section_entities, remaining


# ---------------------------------------------------------------------------
# 3. Repository parameter type validation
# ---------------------------------------------------------------------------

def validate_repository_param_types(
    repositories: List[Dict[str, Any]],
    entity_field_index: Dict[str, Dict[str, str]],
) -> List[Dict[str, Any]]:
    """Check repository query method param types against entity field types.

    ``entity_field_index`` maps ``EntityName`` -> ``{fieldName: javaType}``.
    Returns list of mismatch warnings (and auto-fixes the param type).
    """
    warnings: List[Dict[str, Any]] = []
    for repo in repositories or []:
        entity_name = repo.get("entity_name") or repo.get("target_entity") or ""
        field_types = entity_field_index.get(entity_name, {})
        if not field_types:
            continue
        for method in repo.get("custom_queries") or repo.get("methods") or []:
            param_name = method.get("param_name") or ""
            param_type = method.get("param_type") or "String"
            entity_type = field_types.get(param_name)
            if entity_type and _normalise_type(entity_type) != _normalise_type(param_type):
                old = param_type
                method["param_type"] = entity_type
                warnings.append({
                    "repository": repo.get("repository_name") or f"{entity_name}Repository",
                    "method": method.get("method_name"),
                    "param": param_name,
                    "old_type": old,
                    "new_type": entity_type,
                })
                logger.warning(
                    "[Phase 6] Repository %sRepository.%s: param '%s' type %s -> %s "
                    "(aligned with entity field)",
                    entity_name, method.get("method_name"), param_name, old, entity_type,
                )
    return warnings


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def build_entity_field_index(
    entities: List[Dict[str, Any]],
) -> Dict[str, Dict[str, str]]:
    """Build ``EntityName -> {fieldName: javaType}`` from entity defs."""
    index: Dict[str, Dict[str, str]] = {}
    for ent in entities or []:
        name = ent.get("name") or ent.get("class_name") or ""
        if not name:
            continue
        fields: Dict[str, str] = {}
        for f in ent.get("fields") or []:
            fn = f.get("name") or f.get("java_name") or ""
            ft = f.get("type") or f.get("java_type") or "String"
            if fn:
                fields[fn] = ft
        index[name] = fields
    return index


def _normalise_table_name(entity: Dict[str, Any]) -> Optional[str]:
    raw = (
        entity.get("table_name")
        or entity.get("mapped_from")
        or entity.get("mapped_from_record")
        or ""
    )
    return raw.strip().upper().replace("-", "_") if raw else None


def _merge_columns_into(target: Dict[str, Any], source: Dict[str, Any]) -> None:
    """Add columns from *source* SQL entity into *target* FILE SECTION entity."""
    existing = {
        (f.get("name") or f.get("java_name") or "").lower()
        for f in target.get("fields") or []
    }
    for col in source.get("columns") or source.get("fields") or []:
        col_name = (col.get("java_name") or col.get("name") or "").lower()
        if col_name and col_name not in existing:
            target.setdefault("fields", []).append(col)
            existing.add(col_name)


def _normalise_type(t: str) -> str:
    return (t or "String").replace("java.math.", "").replace("java.lang.", "").strip()


def _collect_sql_statements(ir_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Gather SQL statements from various IR locations."""
    stmts: List[Dict[str, Any]] = []
    # procedure_division.paragraphs[].statements[] where type contains SQL
    pd = ir_data.get("procedure_division") or {}
    for para in pd.get("paragraphs") or []:
        for stmt in para.get("statements") or []:
            stype = (stmt.get("type") or "").upper()
            if "SQL" in stype or "EXEC" in stype:
                stmts.append(stmt)
    # Top-level sql_statements
    for s in ir_data.get("sql_statements") or []:
        stmts.append(s)
    return stmts
