"""
Apply Stage 6.8 consolidation rules (emergent PIC / usage patterns) to IR fields.

Rules are produced by the analysis engine (``consolidation_rules.json``) and
merged into ``semantic_tags`` on each field dict (additive, idempotent).
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set

try:
    from shared.semantic_tags import iter_field_dicts_under_data_model, normalize_tag
except ImportError:
    iter_field_dicts_under_data_model = None  # type: ignore
    normalize_tag = None  # type: ignore


def normalize_pic(pic: Optional[str]) -> str:
    """Normalize PIC for comparison (uppercase, no spaces)."""
    if not pic:
        return ""
    return re.sub(r"\s+", "", str(pic).strip().upper())


def _norm_usage(usage: Optional[str]) -> str:
    if not usage:
        return ""
    return str(usage).strip().upper()


def field_matches_when(field: Dict[str, Any], when: Dict[str, Any]) -> bool:
    """Return True if field dict satisfies rule ``when`` clause."""
    if "pic_normalized" in when and when["pic_normalized"]:
        if normalize_pic(field.get("pic")) != str(when["pic_normalized"]).upper().replace(" ", ""):
            return False
    if "usage_normalized" in when and when["usage_normalized"]:
        if _norm_usage(field.get("usage")) != str(when["usage_normalized"]).strip().upper():
            return False
    if when.get("has_condition_values"):
        cv = field.get("condition_values")
        if not (isinstance(cv, list) and len(cv) > 0):
            meta = field.get("metadata") or {}
            if not meta.get("is_88_level") and field.get("type") != "BOOLEAN":
                return False
    if when.get("min_name_tokens"):
        # reserved for future (e.g. name contains AMT)
        pass
    return True


def apply_consolidation_rules_to_ir(
    ir_data: Dict[str, Any],
    rules_doc: Optional[Dict[str, Any]],
) -> int:
    """
    Merge ``semantic_tag_overrides`` into IR ``data_model`` fields.

    Returns the number of fields that received at least one new tag.
    """
    if not rules_doc or not ir_data:
        return 0
    if iter_field_dicts_under_data_model is None or normalize_tag is None:
        return 0

    overrides: List[Dict[str, Any]] = list(
        rules_doc.get("semantic_tag_overrides") or []
    )
    if not overrides:
        return 0

    updated = 0
    for field in iter_field_dicts_under_data_model(ir_data):
        prev = field.get("semantic_tags")
        merged: List[str] = []
        seen: Set[str] = set()
        if isinstance(prev, list):
            for t in prev:
                nt = normalize_tag(str(t))
                if nt and nt not in seen:
                    seen.add(nt)
                    merged.append(nt)
        changed = False
        reasons: List[str] = []
        for ov in overrides:
            when = ov.get("when") or {}
            if not field_matches_when(field, when):
                continue
            tags_in = ov.get("merge_semantic_tags") or ov.get("force_semantic_tags") or []
            for t in tags_in:
                nt = normalize_tag(str(t))
                if nt and nt not in seen:
                    seen.add(nt)
                    merged.append(nt)
                    changed = True
            if ov.get("reason"):
                reasons.append(str(ov.get("reason", "")))
        if changed:
            field["semantic_tags"] = merged
            meta = field.setdefault("metadata", {})
            if isinstance(meta, dict):
                src = list(meta.get("consolidation_sources") or [])
                src.append({"stage": "6.8", "reason": "; ".join(reasons)[:500]})
                meta["consolidation_sources"] = src[-5:]
            updated += 1
    return updated
