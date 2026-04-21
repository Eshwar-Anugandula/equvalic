"""
Shared PIC-to-Java type mapping (RCA Gap 5).

Single source of truth for variable_registry and field_enrichment_service
to ensure consistent java_type across artifacts.
"""
import re
from typing import Optional


def _parse_pic_total_digits(pic: str) -> int:
    """Extract total digit count from PIC (e.g. S9(4) -> 4, 9(5)V99 -> 7)."""
    if not pic:
        return 0
    up = str(pic).upper().replace(" ", "")
    # Expand 9(n) to n nines, then count
    expanded = re.sub(r"9\s*\(\s*(\d+)\s*\)", lambda m: "9" * int(m.group(1)), up)
    return expanded.count("9")


def pic_to_java_type(
    pic: Optional[str],
    usage: Optional[str] = None,
    prefer_bigdecimal_for_numeric: bool = True,
) -> str:
    """
    Map COBOL PIC clause to Java type.
    
    Args:
        pic: PIC clause (e.g. "9(8)", "9(9)V99", "X(10)")
        usage: COBOL USAGE (e.g. "COMP", "COMP-3", "BINARY")
        prefer_bigdecimal_for_numeric: When True, PIC 9(n) without V maps to BigDecimal
            (aligns with enriched manifest). When False, maps to Integer (legacy).
    
    Returns:
        Java type string (Integer, BigDecimal, String, Long, etc.)
    """
    if not pic:
        return "Object"
    
    up = str(pic).upper().replace(" ", "")
    usage_upper = (usage or "").upper()
    
    # Alphanumeric
    if "X" in up or "A" in up:
        return "String"
    
    # Edited/display numerics (PIC Z(5)9, $, etc.)
    edited_chars = {"Z", "+", "-", "$", ",", "*", "/", "B"}
    if "9" in up and any(c in up for c in edited_chars):
        return "String"
    
    # Numeric with decimal
    if "V" in up or "." in up:
        return "java.math.BigDecimal"
    
    # COMP/BINARY (RCA 1.3: S9(4)/S9(5) halfword -> Integer; S9(10)+ -> Long)
    if "COMP" in usage_upper or "BINARY" in usage_upper:
        digits = _parse_pic_total_digits(pic)
        if digits > 0 and digits <= 9:
            return "Integer"
        return "Long"
    
    # Packed decimal
    if "COMP-3" in usage_upper or "PACKED" in usage_upper:
        return "java.math.BigDecimal"
    
    # Integer-like numeric (PIC 9(n), S9(n))
    if "9" in up:
        if prefer_bigdecimal_for_numeric:
            return "java.math.BigDecimal"
        return "Integer"
    
    return "Object"
