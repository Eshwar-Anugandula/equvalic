from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from .route_projection import to_pascal_case


def _normalize_pic_to_java_type(pic: str) -> str:
    """
    Best-effort type guess, kept intentionally simple.
    For preview Phase 1 we mostly need the DTO class name, but
    we keep this helper for potential future Phase 2 schema usage.
    """
    if not pic:
        return "String"
    p = pic.upper()
    # This mirrors the conversion engine's broad logic (PIC X -> String, 9/-> Integer/Long/BigDecimal).
    if "X" in p or "A" in p:
        return "String"
    if "9" in p:
        # If the picture is very large, use BigDecimal to reduce overflow risk.
        digits = re.findall(r"\b9+\b", p)
        joined = "".join(digits)
        if joined:
            # Count approximate digit count.
            approx = len(joined)
            if approx >= 10:
                return "BigDecimal"
        return "Long"
    return "String"


def flatten_bms_maps(bms_maps: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """
    Produces a dict keyed by map_key_upper (typically the map name upper-cased)
    so route projection can resolve the BMS mapping heuristically.
    """
    if not bms_maps:
        return {}

    mapsets = bms_maps.get("mapsets") or bms_maps.get("maps") or []
    if not isinstance(mapsets, list):
        return {}

    bms_flat: Dict[str, Dict[str, Any]] = {}

    for ms in mapsets:
        if not isinstance(ms, dict):
            continue
        mapset_name = ms.get("mapset") or ms.get("name") or ""
        maps_in_set = ms.get("maps") or ms.get("map_list") or []
        if not isinstance(maps_in_set, list):
            continue

        for m in maps_in_set:
            if not isinstance(m, dict):
                continue
            map_name = m.get("name") or m.get("map") or ""
            raw_fields = m.get("fields") or []

            # Generator uses a DTO class name: Pascal(map_name) + "MapDto"
            dto_class = f"{to_pascal_case(str(map_name))}MapDto" if map_name else ""

            fields = []
            if isinstance(raw_fields, list):
                # Keep field objects as-is (for now); preview Phase 1 only needs "fields length".
                fields = raw_fields

            # For BMS resolution, generator may use "programs" if present.
            programs_upper = set()
            if isinstance(m.get("programs"), list):
                programs_upper = {str(p).upper() for p in m.get("programs") if p}
            elif isinstance(ms.get("programs"), list):
                programs_upper = {str(p).upper() for p in ms.get("programs") if p}

            # Mirror generator key: map_name.upper()
            map_key = str(map_name).upper()
            if not map_key:
                continue

            bms_flat[map_key] = {
                "dto_class": dto_class,
                "map_name": str(map_name),
                "mapset_name": str(mapset_name),
                "fields": fields,
                "programs": programs_upper,  # optional
            }

    return bms_flat

