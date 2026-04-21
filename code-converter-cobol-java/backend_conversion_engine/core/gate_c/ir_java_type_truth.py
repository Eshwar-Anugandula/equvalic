"""
IR-derived Java field types for Gate C (Phase 8).

PIC clauses are the source of truth when resolving entity vs service type drift.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

try:
    from utils.naming_utils import NamingUtils
except ImportError:
    NamingUtils = None  # type: ignore


def _parse_pic_clause(pic: str) -> dict:
    """Minimal PIC parse (aligned with ConversionEngine._parse_pic_clause)."""
    if not pic:
        return {
            "has_x": False, "has_9": False, "has_s": False,
            "has_v": False, "total_digits": 0, "digits_after_v": 0,
        }
    upper = pic.upper().strip()
    has_s = upper.startswith("S")
    has_v = "V" in upper
    has_x = "X" in upper
    total_digits = 0
    digits_after_v = 0
    seen_v = False
    tokens = re.findall(r"[A-Z9]\(\d+\)|[A-Z9]", upper)
    for token in tokens:
        if token == "V":
            seen_v = True
            continue
        if token == "S":
            continue
        m = re.match(r"([A-Z9])\((\d+)\)", token)
        if m:
            ch, count = m.group(1), int(m.group(2))
        else:
            ch, count = token, 1
        if ch == "9":
            total_digits += count
            if seen_v:
                digits_after_v += count
    has_9 = total_digits > 0
    return {
        "has_x": has_x, "has_9": has_9, "has_s": has_s,
        "has_v": has_v, "total_digits": total_digits,
        "digits_after_v": digits_after_v,
    }


def java_type_from_pic_field(field: dict) -> str:
    """Map IR field dict (with pic/name) to Java type."""
    pic = (field.get("pic") or "").strip()
    if not pic:
        t = (field.get("java_type") or field.get("type") or "").strip()
        if t:
            return _normalize_java_type(t)
        return "String"

    info = _parse_pic_clause(pic)
    if info["has_x"]:
        return "String"
    if info["has_v"]:
        return "java.math.BigDecimal"
    if info["has_9"]:
        return "Integer" if info["total_digits"] <= 9 else "Long"
    return "String"


def _normalize_java_type(t: str) -> str:
    t = t.strip()
    if t in ("int", "Integer", "integer"):
        return "Integer"
    if t in ("long", "Long"):
        return "Long"
    if t in ("BigDecimal", "java.math.BigDecimal"):
        return "java.math.BigDecimal"
    if t in ("String", "string"):
        return "String"
    return t


def _walk_collect_fields(node: Any, out: List[dict]) -> None:
    if isinstance(node, dict):
        if node.get("name") and (node.get("pic") or node.get("java_type") or node.get("type")):
            out.append(node)
        for key in ("fields", "children"):
            for child in node.get(key) or []:
                _walk_collect_fields(child, out)
    elif isinstance(node, list):
        for item in node:
            _walk_collect_fields(item, out)


def build_java_field_truth_from_ir(ir_data: dict, *, max_fields: int = 5000) -> Dict[str, str]:
    """Map Java camelCase field name -> Java type from IR working-storage PIC data."""
    truth: Dict[str, str] = {}
    fields: List[dict] = []
    ws = ir_data.get("data_division", {}).get("working_storage") or []
    if not ws:
        dm = ir_data.get("data_model") or {}
        if isinstance(dm, dict):
            ws = dm.get("records") or []
    _walk_collect_fields(ws, fields)
    for field in fields[:max_fields]:
        if not isinstance(field, dict):
            continue
        name = (field.get("name") or "").strip()
        if not name:
            continue
        if NamingUtils:
            jn = NamingUtils.to_camel_case(name)
        else:
            jn = _fallback_camel(name)
        jt = java_type_from_pic_field(field)
        if jn and jn not in truth:
            truth[jn] = jt
    return truth


def _fallback_camel(name: str) -> str:
    parts = re.split(r"[-_]", name.lstrip("0123456789-"))
    if not parts:
        return name.lower()
    return parts[0].lower() + "".join(p[:1].upper() + p[1:].lower() for p in parts[1:] if p)


def merge_java_field_truth_for_all_programs(ir_files: Dict[str, dict]) -> Dict[str, str]:
    """Merge per-program truth maps; on conflict use ``resolve_type_conflict``."""
    merged: Dict[str, str] = {}
    for _prog, ir in ir_files.items():
        if not isinstance(ir, dict):
            continue
        part = build_java_field_truth_from_ir(ir)
        for k, v in part.items():
            if k not in merged:
                merged[k] = v
            elif merged[k] != v:
                merged[k] = resolve_type_conflict(merged[k], v)
    return merged


def resolve_type_conflict(a: str, b: str) -> str:
    """Prefer wider numeric / more specific types over String."""
    if a == b:
        return a
    order = (
        "String",
        "Integer",
        "Long",
        "java.math.BigDecimal",
    )
    ia = order.index(a) if a in order else -1
    ib = order.index(b) if b in order else -1
    if ia >= 0 and ib >= 0:
        return order[max(ia, ib)]
    return a if ia >= ib else b
