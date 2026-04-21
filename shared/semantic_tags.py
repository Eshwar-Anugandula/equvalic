"""
Semantic tags for IR fields (e.g. money, date) to guide Java type choice in Gate B.

Tags are stored on each field dict as ``semantic_tags``: [ "money", "date", ... ]
(without # prefix). Prompts may display them as #money for readability.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterator, List, Optional, Set

# Tags must be lowercase identifiers; vocabulary is intentionally small.
_TAG_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")

# Preferred Java types for prompts (short hints, not full type resolution)
TAG_JAVA_HINTS: Dict[str, str] = {
    "money": "java.math.BigDecimal (monetary / amount semantics)",
    "amount": "java.math.BigDecimal",
    "rate": "java.math.BigDecimal",
    "percent": "java.math.BigDecimal",
    "date": "java.time.LocalDate",
    "time": "java.time.LocalTime",
    "timestamp": "java.time.LocalDateTime",
    "datetime": "java.time.LocalDateTime",
    "flag": "boolean or String (88-level / flag semantics)",
    "counter": "int or long",
    "identifier": "String",
    "code": "String",
    "text": "String",
    "quantity": "int or long or BigDecimal",
}


def normalize_tag(tag: str) -> Optional[str]:
    t = str(tag).strip().lstrip("#").lower()
    if not t or not _TAG_PATTERN.match(t):
        return None
    return t


def infer_semantic_tags(field: Dict[str, Any]) -> List[str]:
    """
    Infer semantic tags from PIC, name, usage, and existing metadata.
    Does not remove analyst-provided tags on the field.
    """
    tags: Set[str] = set()
    existing = field.get("semantic_tags")
    if isinstance(existing, list):
        for x in existing:
            nt = normalize_tag(str(x))
            if nt:
                tags.add(nt)

    name = (field.get("name") or field.get("java_name") or "").upper()
    pic = (field.get("pic") or "").upper()
    usage = (field.get("usage") or "").upper()
    meta = field.get("metadata") or {}
    if isinstance(meta, dict):
        dt = (meta.get("domain_type") or "").strip()
        if dt in ("BigDecimal", "java.math.BigDecimal"):
            tags.add("money")
        if dt in ("LocalDate", "java.time.LocalDate"):
            tags.add("date")
        if dt in ("LocalDateTime", "java.time.LocalDateTime"):
            tags.add("timestamp")
        if dt in ("LocalTime", "java.time.LocalTime"):
            tags.add("time")
        if dt in ("Boolean", "boolean"):
            tags.add("flag")

    if "V" in pic or "." in pic.replace(" ", "") or "COMP-3" in usage or "PACKED" in usage:
        if any(k in name for k in ("AMT", "AMOUNT", "PRICE", "BAL", "BALANCE", "COST", "RATE", "PCT", "FEE", "TOTAL")):
            tags.add("money")
        elif "RATE" in name or "PCT" in name or "PERCENT" in name:
            tags.add("rate")
    if re.search(r"9\s*\(\s*\d+\s*\)\s*V\s*9", pic) or "V" in pic:
        if any(k in name for k in ("AMT", "PRICE", "BAL", "COST", "QTY", "QUANTITY")):
            tags.add("money")

    if any(k in name for k in ("DATE", "-DT", "DT-", "BIRTHDT")):
        tags.add("date")
    if "TIME" in name and "STAMP" in name or "TIMESTAMP" in name:
        tags.add("timestamp")
    if name.endswith("TIME") and "DATE" not in name and "STAMP" not in name:
        if "TIMESTAMP" not in name:
            tags.add("time")

    if field.get("type") == "BOOLEAN" or meta.get("is_88_level") or field.get("condition_values"):
        tags.add("flag")

    return sorted(tags)


def enrich_field_inplace(field: Dict[str, Any]) -> None:
    """Set semantic_tags on a single field dict (merge inferred with existing)."""
    inferred = infer_semantic_tags(field)
    if not inferred:
        return
    prev = field.get("semantic_tags")
    if isinstance(prev, list) and prev:
        merged = []
        seen = set()
        for t in list(prev) + inferred:
            nt = normalize_tag(str(t))
            if nt and nt not in seen:
                seen.add(nt)
                merged.append(nt)
        field["semantic_tags"] = merged
    else:
        field["semantic_tags"] = inferred


def iter_field_dicts_under_data_model(ir_data: Dict[str, Any]) -> Iterator[Dict[str, Any]]:
    """Yield elementary/group field dicts under data_model.records (recursive)."""

    def walk(node: Any) -> Iterator[Dict[str, Any]]:
        if isinstance(node, dict):
            if node.get("name") and ("pic" in node or "type" in node or node.get("fields") is not None):
                yield node
            for ch in node.get("fields") or []:
                yield from walk(ch)
        elif isinstance(node, list):
            for item in node:
                yield from walk(item)

    dm = ir_data.get("data_model") or {}
    for rec in dm.get("records") or []:
        yield from walk(rec)


def enrich_ir_fields_inplace(ir_data: Dict[str, Any]) -> None:
    """Mutate IR: add ``semantic_tags`` to each field under data_model."""
    for field in iter_field_dicts_under_data_model(ir_data):
        enrich_field_inplace(field)


def format_tags_for_prompt(tags: List[str]) -> str:
    """Human-readable line for LLM prompts."""
    if not tags:
        return ""
    parts = [f"#{normalize_tag(t) or t}" for t in tags if normalize_tag(str(t))]
    return " ".join(parts)


def java_hint_for_tags(tags: List[str]) -> str:
    """Short hint string for type mismatch prompts."""
    if not tags:
        return ""
    hints = []
    for t in tags:
        nt = normalize_tag(str(t))
        if nt and nt in TAG_JAVA_HINTS:
            hints.append(f"{nt} → {TAG_JAVA_HINTS[nt]}")
    return "; ".join(hints)
