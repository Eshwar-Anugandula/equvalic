"""
Gate D — Enhanced Variable Registry merge helpers (Phase 9).

Detects type conflicts when merging EVRs from multiple programs; the merged
registry keeps the first-seen mapping while conflicts are logged for review.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


def _java_type_from_mapping(mapping: Any) -> str:
    if mapping is None:
        return ""
    if hasattr(mapping, "getter_return_type") and getattr(mapping, "getter_return_type"):
        return str(mapping.getter_return_type).strip()
    if hasattr(mapping, "domain_type") and getattr(mapping, "domain_type"):
        return str(mapping.domain_type).strip()
    return ""


def _normalize_java_type(t: str) -> str:
    t = (t or "").strip()
    if not t:
        return ""
    t = t.replace("java.lang.", "").replace("java.math.", "")
    return t


def merge_field_type_mappings_with_conflict_log(
    into: Any,
    from_evr: Any,
    incoming_program: str,
    *,
    first_program: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Merge ``from_evr.field_type_mappings`` into ``into``. Returns conflict dicts."""
    conflicts: List[Dict[str, Any]] = []
    src = getattr(from_evr, "field_type_mappings", None) or {}
    dest = getattr(into, "field_type_mappings", None)
    if dest is None:
        return conflicts

    for fname, mapping in src.items():
        if fname not in dest:
            dest[fname] = mapping
            continue
        a = _java_type_from_mapping(dest[fname])
        b = _java_type_from_mapping(mapping)
        if _normalize_java_type(a) != _normalize_java_type(b):
            conflicts.append({
                "field": fname,
                "kept_from_program": first_program or "first",
                "incoming_program": incoming_program,
                "kept_java_type": a or "(unknown)",
                "incoming_java_type": b or "(unknown)",
            })
            logger.warning(
                "[Gate D EVR merge] conflict: field=%s programs=%s vs %s types=%s vs %s "
                "(keeping first program's mapping)",
                fname,
                first_program or "first",
                incoming_program,
                a,
                b,
            )
    return conflicts


def build_per_program_evr_map(
    ir_files: Dict[str, Dict[str, Any]],
    evr_key: str,
) -> Dict[str, Any]:
    """``program_name`` -> ``EnhancedVariableRegistry`` for each IR that has EVR."""
    from core.enhanced_variable_registry import EnhancedVariableRegistry

    out: Dict[str, Any] = {}
    for prog_name, ir_data in ir_files.items():
        evr_dict = ir_data.get(evr_key)
        if evr_dict is None:
            continue
        try:
            out[prog_name] = EnhancedVariableRegistry.from_dict(evr_dict)
        except Exception as exc:
            logger.warning(
                "[Gate D EVR] skip program %s: %s",
                prog_name, exc,
            )
    return out
