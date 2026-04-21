"""
Gate B Phase 5 — prompt enrichment helpers.

Builds structured data for LLM prompts: entity field types (ground truth for
repository calls) and callee service method signatures from blueprints.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional


def build_entity_field_catalog(
    file_section_entities: List[Dict[str, Any]],
    sql_entities: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Flatten FILE SECTION + SQL entity field metadata for Gate B.1 prompts.

    v1.3: Each entry now includes ``primary_key_fields``,
    ``primary_key_columns``, ``table_name``, and per-field ``nullable``
    so that PromptBuilder's ``_build_jpa_mapping_section`` can render
    null-guarded assignments and PK basis lines (R4.3, R4.11, R5).
    """
    out: List[Dict[str, Any]] = []

    for ent in file_section_entities or []:
        name = (ent.get("name") or "").strip()
        if not name:
            continue
        fields: List[Dict[str, Any]] = []
        for f in ent.get("fields") or []:
            if not isinstance(f, dict):
                continue
            fn = (f.get("name") or f.get("cobol_name") or "").strip()
            jt = (f.get("java_type") or f.get("type") or "String").strip()
            jn = (f.get("java_name") or f.get("field_name") or fn).strip()
            if fn or jn:
                fields.append({
                    "name": fn or jn,
                    "java_name": jn or fn,
                    "java_type": jt,
                    "nullable": f.get("nullable", True),
                    "column_name": f.get("column_name", (fn or jn).upper()),
                })
        out.append({
            "entity_class": name,
            "source": "file_section",
            "table_name": ent.get("table_name", ent.get("mapped_from", "")),
            "primary_key_fields": ent.get("primary_key_fields", []),
            "primary_key_columns": ent.get("primary_key_columns", []),
            "fields": fields[:80],
        })

    for ent in sql_entities or []:
        cname = (ent.get("class_name") or "").strip()
        if not cname:
            continue
        fields = []
        for c in ent.get("columns") or []:
            if not isinstance(c, dict):
                continue
            jn = (c.get("java_name") or c.get("name") or "").strip()
            jt = (c.get("type") or "String").strip()
            if jn:
                fields.append({
                    "name": c.get("name", jn),
                    "java_name": jn,
                    "java_type": jt,
                    "nullable": c.get("nullable", True),
                    "column_name": (c.get("name") or jn).upper(),
                })
        out.append({
            "entity_class": cname,
            "table_name": ent.get("table_name", ""),
            "source": "sql",
            "primary_key_fields": ent.get("primary_key_fields", []),
            "primary_key_columns": ent.get("primary_key_columns", []),
            "fields": fields[:80],
        })

    return out


def build_callee_service_signatures(
    service_dependencies: List[str],
    blueprints: Dict[str, Dict[str, Any]],
    resolve_program_key: Callable[[str], Optional[str]],
    *,
    max_methods_per_service: int = 40,
) -> List[Dict[str, Any]]:
    """Map injected service class names to blueprint method signatures."""
    out: List[Dict[str, Any]] = []
    seen: Dict[str, None] = {}

    for dep in service_dependencies or []:
        raw = (dep or "").strip()
        if not raw or raw in seen:
            continue
        seen[raw] = None
        prog_key = resolve_program_key(raw)
        if not prog_key:
            out.append({
                "service_class": raw,
                "program": None,
                "resolved": False,
                "methods": [],
            })
            continue
        bp = blueprints.get(prog_key) or {}
        methods: List[Dict[str, Any]] = []
        for svc in bp.get("services") or []:
            for m in svc.get("methods") or []:
                if not isinstance(m, dict):
                    continue
                methods.append({
                    "name": m.get("name"),
                    "return_type": m.get("return_type", "void"),
                    "parameters": m.get("parameters") or [],
                    "mapped_from_paragraph": m.get("mapped_from_paragraph"),
                })
                if len(methods) >= max_methods_per_service:
                    break
            if len(methods) >= max_methods_per_service:
                break
        out.append({
            "service_class": raw,
            "program": prog_key,
            "resolved": True,
            "methods": methods,
        })

    return out
