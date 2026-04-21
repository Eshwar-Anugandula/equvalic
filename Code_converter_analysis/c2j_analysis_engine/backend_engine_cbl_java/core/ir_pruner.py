"""
IR Pruner — strip non-essential keys from IR before LLM calls.

Reduces token count by ~40-60 % while preserving all information the
summarizer and design agent actually use.

Usage:
    from core.ir_pruner import prune_ir_for_llm
    pruned = prune_ir_for_llm(ir_data)          # default budget
    pruned = prune_ir_for_llm(ir_data, 6000)    # custom char budget
"""
from __future__ import annotations

import json
from copy import deepcopy
from typing import Any, Dict, List, Optional


# ── Keys to DROP entirely (noise for summarization) ──────────────────────────
_DROP_TOP_LEVEL = {
    "raw_ast",              # full AST tree — huge, never used by summarizer
    "ast_path",             # file path metadata
    "source_path",          # file path metadata
    "parser_info",          # parser version/timing
    "conversion_metadata",  # internal pipeline state
    "ir_version",           # version tag
    "ir_quality_report",    # quality issues (passed separately)
    "enhanced_conditions",  # enhancement artifacts
    "enhanced_statements",  # enhancement artifacts
}

_DROP_METADATA = {
    "conversion_id",
    "parser_version",
    "parser_type",
    "parse_time_ms",
    "ir_build_time_ms",
    "ast_node_count",
    "source_file",
    "output_dir",
    "project_name",
    "timestamp",
    "file_hash",
}

_DROP_FIELD_KEYS = {
    "java_name",            # generated later, not in source IR
    "java_type",            # generated later
    "parent_field",         # redundant with hierarchy
    "original_text",        # raw COBOL text
    "source_line",          # line numbers
    "source_column",        # column numbers
}

_DROP_STATEMENT_DATA = {
    "source_line",
    "source_column",
    "raw_text",
    "original_text",
    "node_type",
}


def prune_ir_for_llm(
    ir_data: Dict[str, Any],
    max_chars: int = 8000,
) -> str:
    """
    Return a pruned JSON string of *ir_data* suitable for an LLM prompt.

    Strategy:
      1. Deep-copy so the original is untouched.
      2. Drop top-level noise keys.
      3. Strip metadata noise.
      4. Compact field representations (keep name, level, pic, type, occurs,
         redefines, conditions — drop the rest).
      5. Compact statement representations (keep stype + essential data keys).
      6. Truncate if still over budget.
    """
    ir = deepcopy(ir_data)

    # 1. Drop top-level noise
    for key in _DROP_TOP_LEVEL:
        ir.pop(key, None)

    # 2. Strip metadata noise
    meta = ir.get("metadata")
    if isinstance(meta, dict):
        for key in _DROP_METADATA:
            meta.pop(key, None)
        # Keep only non-empty sub-dicts
        ir["metadata"] = {k: v for k, v in meta.items() if v} or None
        if not ir["metadata"]:
            del ir["metadata"]

    # 3. Compact data_model.records
    records = (ir.get("data_model") or {}).get("records", [])
    for record in records:
        _compact_fields(record.get("fields", []))
        # Compact conditions — keep name + values only
        conditions = record.get("conditions", [])
        for cond in conditions:
            _keep_only(cond, {"name", "parent_field", "condition_values"})
        # Compact renames
        renames = record.get("renames", [])
        for ren in renames:
            _keep_only(ren, {"name", "start_field", "end_field"})

    # 4. Compact control_flow.paragraphs
    paragraphs = (ir.get("control_flow") or {}).get("paragraphs", [])
    for para in paragraphs:
        stmts = para.get("statements", [])
        para["statements"] = [_compact_statement(s) for s in stmts]

    # 5. Serialize and truncate
    result = json.dumps(ir, indent=1, default=str)
    if len(result) > max_chars:
        result = result[: max_chars - 80] + '\n  "...": "TRUNCATED — IR exceeds context budget"\n}'
    return result


# ── Helpers ──────────────────────────────────────────────────────────────────

def _compact_fields(fields: List[Dict[str, Any]]) -> None:
    """In-place: strip noise keys from each field."""
    for field in fields:
        for key in _DROP_FIELD_KEYS:
            field.pop(key, None)
        # Strip empty metadata sub-dict
        meta = field.get("metadata")
        if isinstance(meta, dict):
            # Keep only meaningful flags
            compact_meta = {}
            for k in ("redefines", "is_comp3", "is_signed", "is_binary",
                       "section", "occurs_depending_on"):
                if meta.get(k):
                    compact_meta[k] = meta[k]
            if compact_meta:
                field["metadata"] = compact_meta
            else:
                del field["metadata"]


def _compact_statement(stmt: Dict[str, Any]) -> Dict[str, Any]:
    """Return a compact version of a statement dict."""
    result = {"stype": stmt.get("stype", "UNKNOWN")}
    data = stmt.get("data", {})
    if isinstance(data, dict):
        compact_data = {k: v for k, v in data.items() if k not in _DROP_STATEMENT_DATA and v}
        if compact_data:
            result["data"] = compact_data
    # Preserve nested statements (if/evaluate branches)
    for nested_key in ("then_statements", "else_statements", "when_clauses",
                       "body", "at_end", "not_at_end"):
        nested = stmt.get(nested_key)
        if nested and isinstance(nested, list):
            result[nested_key] = [_compact_statement(s) if isinstance(s, dict) else s for s in nested]
    return result


def _keep_only(d: Dict[str, Any], keys: set) -> None:
    """In-place: remove all keys not in *keys*."""
    for k in list(d.keys()):
        if k not in keys:
            del d[k]


def ir_confidence_score(ir_data: Dict[str, Any]) -> float:
    """
    Quick heuristic: how 'complete' is this IR?

    Returns 0.0–1.0.  Used to decide whether raw COBOL code should be
    included in the LLM prompt (only when confidence < threshold).
    """
    score = 0.0
    max_score = 5.0

    # Has program name?
    if ir_data.get("program_name") and ir_data["program_name"] != "UNKNOWN":
        score += 1.0

    # Has data records with fields?
    records = (ir_data.get("data_model") or {}).get("records", [])
    if records:
        total_fields = sum(len(r.get("fields", [])) for r in records)
        score += 1.0 if total_fields > 0 else 0.5

    # Has control flow paragraphs with statements?
    paragraphs = (ir_data.get("control_flow") or {}).get("paragraphs", [])
    if paragraphs:
        total_stmts = sum(len(p.get("statements", [])) for p in paragraphs)
        score += 1.0 if total_stmts > 0 else 0.5

    # Has IO files?
    files = (ir_data.get("io") or {}).get("files", [])
    if files:
        score += 1.0

    # Has metadata (dialects, classification, etc.)?
    meta = ir_data.get("metadata") or {}
    if meta.get("dialects") or meta.get("sql_statements") or ir_data.get("classification"):
        score += 1.0

    return min(score / max_score, 1.0)
