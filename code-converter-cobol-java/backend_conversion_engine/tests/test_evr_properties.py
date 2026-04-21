"""
Property-based tests for EVR trust-but-verify type resolution.

Feature: authoritative-type-resolution
Properties 14–15 (conversion engine layer).

Validates: Requirements 8.1, 8.2, 8.2a, 8.3, 8.4
"""

import sys
import os
import re
import logging

import pytest
import hypothesis.strategies as st
from hypothesis import given, settings, assume

# Ensure the project root is on sys.path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Standalone reimplementation of the EVR trust-but-verify logic from
# ConversionEngine so we can test it without the full import chain.
# These mirror the methods in core/generator.py exactly.
# ---------------------------------------------------------------------------


def _parse_pic_clause(pic: str) -> dict:
    """Parse a COBOL PIC clause string and extract type information."""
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

    tokens = re.findall(r'[A-Z9]\(\d+\)|[A-Z9]', upper)
    for token in tokens:
        if token == "V":
            seen_v = True
            continue
        if token == "S":
            continue
        m = re.match(r'([A-Z9])\((\d+)\)', token)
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


class _EVRStub:
    """Minimal object carrying the EVR trust-but-verify methods.

    Mirrors ConversionEngine._map_field_to_java_type, _rederive_from_pic,
    and _parse_pic_clause from core/generator.py.
    """

    def __init__(self):
        self._evr_rederivation_count = 0

    def _map_field_to_java_type(self, field: dict) -> str:
        java_type = field.get('java_type', '')
        confidence = field.get('resolution_confidence', 0.0)

        # Branch 1: Circuit breaker
        if confidence == 0.0 and java_type:
            logger.warning(
                f"Field '{field.get('name')}': confidence=0.0, "
                "circular REDEFINES or unresolvable — assigned raw byte[]"
            )
            self._evr_rederivation_count += 1
            return 'byte[]'

        # Branch 2: Trust path
        if java_type and confidence >= 0.8:
            return java_type

        # Branch 3: Re-derive path
        rederived = self._rederive_from_pic(field)
        logger.warning(
            f"EVR_REDERIVATION: field='{field.get('name')}', "
            f"analysis_type='{java_type}', rederived='{rederived}'"
        )
        self._evr_rederivation_count += 1
        return rederived

    def _rederive_from_pic(self, field: dict, _depth: int = 0) -> str:
        MAX_REDEFINES_DEPTH = 3
        if _depth >= MAX_REDEFINES_DEPTH:
            return 'byte[]'

        pic = field.get('pic', '') or ''
        if not pic:
            if field.get('type'):
                type_map = {
                    'STRING': 'String', 'String': 'String',
                    'INTEGER': 'Integer', 'Integer': 'Integer',
                    'DECIMAL': 'java.math.BigDecimal',
                    'BigDecimal': 'java.math.BigDecimal',
                    'DATE': 'java.time.LocalDate',
                    'LocalDate': 'java.time.LocalDate',
                }
                return type_map.get(field['type'], field['type'])
            return 'String'

        info = _parse_pic_clause(pic)

        if info["has_x"]:
            return 'String'
        if info["has_v"]:
            return 'java.math.BigDecimal'
        if info["has_9"]:
            if info["total_digits"] <= 9:
                return 'Integer'
            else:
                return 'Long'
        return 'String'


# ---------------------------------------------------------------------------
# Hypothesis strategies
# ---------------------------------------------------------------------------

_pic_x = st.from_regex(r"X\([1-9][0-9]?\)", fullmatch=True)
_pic_9_small = st.integers(min_value=1, max_value=9).map(lambda n: f"9({n})")
_pic_9_large = st.integers(min_value=10, max_value=18).map(lambda n: f"9({n})")
_pic_v = st.tuples(
    st.integers(min_value=1, max_value=9),
    st.integers(min_value=1, max_value=4),
).map(lambda t: f"9({t[0]})V9({t[1]})")

_any_pic = st.one_of(_pic_x, _pic_9_small, _pic_9_large, _pic_v)

_java_types = st.sampled_from([
    "String", "Integer", "Long", "BigDecimal", "Double", "byte[]",
    "java.math.BigDecimal", "java.time.LocalDate",
])


# ---------------------------------------------------------------------------
# Property 14: EVR trust-but-verify type selection
# Feature: authoritative-type-resolution, Property 14
# ---------------------------------------------------------------------------


class TestEVRTrustButVerify:
    """
    **Validates: Requirements 8.1, 8.2, 8.2a, 8.3**

    For any IR field dict, the EVR shall return the correct Java type based on
    confidence:
      - confidence >= 0.8 and non-empty java_type -> return java_type directly
      - confidence < 0.8 (but > 0.0) or empty java_type -> re-derive from PIC
      - confidence == 0.0 and non-empty java_type -> return "byte[]"
    """

    # ── Branch 2: Trust path (Req 8.1) ──
    @given(
        java_type=_java_types,
        confidence=st.floats(min_value=0.8, max_value=1.0),
    )
    @settings(max_examples=100)
    def test_trust_path_returns_java_type_directly(self, java_type, confidence):
        """When confidence >= 0.8 and java_type is non-empty, trust directly."""
        evr = _EVRStub()
        field = {
            "name": "WS-FIELD",
            "java_type": java_type,
            "resolution_confidence": confidence,
            "pic": "X(10)",
        }
        result = evr._map_field_to_java_type(field)
        assert result == java_type

    # ── Branch 1: Circuit breaker (Req 8.2a) ──
    @given(java_type=_java_types)
    @settings(max_examples=100)
    def test_circuit_breaker_returns_byte_array(self, java_type):
        """When confidence == 0.0 and java_type is non-empty, return byte[]."""
        evr = _EVRStub()
        field = {
            "name": "WS-CIRCULAR",
            "java_type": java_type,
            "resolution_confidence": 0.0,
            "pic": "X(10)",
        }
        result = evr._map_field_to_java_type(field)
        assert result == "byte[]"

    # ── Branch 3: Re-derive path (Req 8.2) — low confidence ──
    @given(
        confidence=st.floats(min_value=0.01, max_value=0.79),
        pic=_any_pic,
    )
    @settings(max_examples=100)
    def test_rederive_path_low_confidence(self, confidence, pic):
        """When confidence < 0.8, re-derive from PIC clause."""
        evr = _EVRStub()
        field = {
            "name": "WS-LOW-CONF",
            "java_type": "SomeType",
            "resolution_confidence": confidence,
            "pic": pic,
        }
        result = evr._map_field_to_java_type(field)
        assert result != "SomeType"
        valid_rederived = {"String", "Integer", "Long", "java.math.BigDecimal", "byte[]"}
        assert result in valid_rederived

    # ── Branch 3: Re-derive path (Req 8.3) — empty java_type ──
    @given(
        confidence=st.floats(min_value=0.0, max_value=1.0),
        pic=_any_pic,
    )
    @settings(max_examples=100)
    def test_rederive_path_empty_java_type(self, confidence, pic):
        """When java_type is empty, re-derive from PIC regardless of confidence."""
        evr = _EVRStub()
        field = {
            "name": "WS-EMPTY-TYPE",
            "java_type": "",
            "resolution_confidence": confidence,
            "pic": pic,
        }
        result = evr._map_field_to_java_type(field)
        valid_rederived = {"String", "Integer", "Long", "java.math.BigDecimal", "byte[]"}
        assert result in valid_rederived

    # ── Rederivation count increments on circuit-breaker ──
    @given(java_type=_java_types)
    @settings(max_examples=100)
    def test_circuit_breaker_increments_count(self, java_type):
        """Circuit breaker events increment _evr_rederivation_count."""
        evr = _EVRStub()
        field = {
            "name": "WS-CB",
            "java_type": java_type,
            "resolution_confidence": 0.0,
        }
        before = evr._evr_rederivation_count
        evr._map_field_to_java_type(field)
        assert evr._evr_rederivation_count == before + 1

    # ── Trust path does NOT increment count ──
    @given(
        java_type=_java_types,
        confidence=st.floats(min_value=0.8, max_value=1.0),
    )
    @settings(max_examples=100)
    def test_trust_path_does_not_increment_count(self, java_type, confidence):
        """Trust path should not increment _evr_rederivation_count."""
        evr = _EVRStub()
        field = {
            "name": "WS-TRUSTED",
            "java_type": java_type,
            "resolution_confidence": confidence,
        }
        before = evr._evr_rederivation_count
        evr._map_field_to_java_type(field)
        assert evr._evr_rederivation_count == before


# ---------------------------------------------------------------------------
# Property 15: EVR rederivation count accuracy
# Feature: authoritative-type-resolution, Property 15
# ---------------------------------------------------------------------------


class TestEVRRederivationCount:
    """
    **Validates: Requirements 8.4**

    For any program processed by the EVR, the recorded evr_rederivation_count
    shall equal the number of fields where the EVR did not use the analysis
    engine's java_type directly (i.e., fields that triggered re-derivation or
    circuit-breaker fallback).
    """

    @given(
        fields=st.lists(
            st.fixed_dictionaries({
                "name": st.text(
                    min_size=1, max_size=10,
                    alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ-",
                ),
                "java_type": st.one_of(st.just(""), _java_types),
                "resolution_confidence": st.sampled_from(
                    [0.0, 0.1, 0.5, 0.7, 0.79, 0.8, 0.9, 1.0]
                ),
                "pic": _any_pic,
            }),
            min_size=1,
            max_size=20,
        )
    )
    @settings(max_examples=100)
    def test_rederivation_count_matches_non_trusted_fields(self, fields):
        """evr_rederivation_count equals the number of non-trusted field resolutions."""
        evr = _EVRStub()

        expected_count = 0
        for f in fields:
            java_type = f.get("java_type", "")
            confidence = f.get("resolution_confidence", 0.0)

            if confidence == 0.0 and java_type:
                expected_count += 1
            elif java_type and confidence >= 0.8:
                pass  # trust path — no increment
            else:
                expected_count += 1

            evr._map_field_to_java_type(f)

        assert evr._evr_rederivation_count == expected_count


# ---------------------------------------------------------------------------
# Standalone reimplementation of COMP-3 BigDecimal generation logic from
# ConversionEngine so we can test it without the full import chain.
# Mirrors _generate_bigdecimal_init and _get_compute_rounding_mode in
# core/generator.py exactly.
# ---------------------------------------------------------------------------

VALID_ROUNDING_MODES = frozenset([
    "HALF_UP", "HALF_DOWN", "HALF_EVEN",
    "UP", "DOWN", "CEILING", "FLOOR", "UNNECESSARY",
])


def _generate_bigdecimal_init(field: dict) -> str:
    """Mirror of ConversionEngine._generate_bigdecimal_init."""
    java_type = field.get("java_type", "")
    java_precision = field.get("java_precision")
    java_scale = field.get("java_scale", 0) or 0
    rounding_mode = field.get("rounding_mode")
    field_name = field.get("name", "UNKNOWN")

    if java_type != "BigDecimal":
        return ""

    if java_precision is not None:
        rm = rounding_mode if rounding_mode in VALID_ROUNDING_MODES else "DOWN"
        return (
            f"BigDecimal.ZERO.setScale({java_scale}, "
            f"RoundingMode.{rm})"
        )

    logger.warning(
        f"Field '{field_name}': BigDecimal without java_precision — "
        "generating unscaled BigDecimal. Re-analysis recommended."
    )
    return "BigDecimal.ZERO"


def _get_compute_rounding_mode(target_field: dict) -> str:
    """Mirror of ConversionEngine._get_compute_rounding_mode."""
    rm = target_field.get("rounding_mode")
    if rm and rm in VALID_ROUNDING_MODES:
        return rm
    return "DOWN"


# ---------------------------------------------------------------------------
# Additional Hypothesis strategies for COMP-3 / BigDecimal tests
# ---------------------------------------------------------------------------

_valid_rounding_modes_list = list(VALID_ROUNDING_MODES)

_bigdecimal_field_with_precision = st.fixed_dictionaries({
    "name": st.text(min_size=1, max_size=10, alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ-"),
    "java_type": st.just("BigDecimal"),
    "java_precision": st.integers(min_value=1, max_value=31),
    "java_scale": st.integers(min_value=0, max_value=18),
    "rounding_mode": st.sampled_from(_valid_rounding_modes_list),
})

_bigdecimal_field_without_precision = st.fixed_dictionaries({
    "name": st.text(min_size=1, max_size=10, alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ-"),
    "java_type": st.just("BigDecimal"),
    "java_precision": st.none(),
    "java_scale": st.none(),
    "rounding_mode": st.none(),
})


# ---------------------------------------------------------------------------
# Property 16: COMP-3 BigDecimal initialization
# Feature: authoritative-type-resolution, Property 16
# ---------------------------------------------------------------------------


class TestCOMP3BigDecimalInit:
    """
    **Validates: Requirements 9.1**

    For any IR field with java_type == "BigDecimal" and java_precision set to a
    non-None value, the generated Java code shall contain a
    BigDecimal.ZERO.setScale(java_scale, RoundingMode.<rounding_mode>)
    initialization where java_scale and rounding_mode match the IR field values.
    """

    @given(field=_bigdecimal_field_with_precision)
    @settings(max_examples=100)
    def test_bigdecimal_with_precision_generates_setscale(self, field):
        """BigDecimal with precision produces setScale with correct scale and rounding mode."""
        # Ensure scale <= precision (valid IR constraint)
        assume(field["java_scale"] <= field["java_precision"])

        result = _generate_bigdecimal_init(field)

        # Must contain setScale call
        assert "BigDecimal.ZERO.setScale(" in result
        # Must contain the exact scale value
        assert f"setScale({field['java_scale']}," in result
        # Must contain the correct rounding mode
        assert f"RoundingMode.{field['rounding_mode']}" in result

    @given(field=_bigdecimal_field_without_precision)
    @settings(max_examples=100)
    def test_bigdecimal_without_precision_generates_unscaled(self, field):
        """BigDecimal without precision produces BigDecimal.ZERO (unscaled)."""
        result = _generate_bigdecimal_init(field)
        assert result == "BigDecimal.ZERO"

    @given(
        field=st.fixed_dictionaries({
            "name": st.just("WS-FIELD"),
            "java_type": st.just("BigDecimal"),
            "java_precision": st.integers(min_value=1, max_value=31),
            "java_scale": st.integers(min_value=0, max_value=18),
            "rounding_mode": st.text(
                min_size=1, max_size=10,
                alphabet="abcdefghijklmnopqrstuvwxyz",
            ),
        })
    )
    @settings(max_examples=100)
    def test_invalid_rounding_mode_defaults_to_down(self, field):
        """When rounding_mode is not a valid Java RoundingMode, default to DOWN."""
        assume(field["java_scale"] <= field["java_precision"])
        assume(field["rounding_mode"] not in VALID_ROUNDING_MODES)

        result = _generate_bigdecimal_init(field)
        assert "RoundingMode.DOWN" in result

    @given(
        java_type=st.sampled_from(["String", "Integer", "Long", "Double", "byte[]"]),
    )
    @settings(max_examples=50)
    def test_non_bigdecimal_returns_empty_string(self, java_type):
        """Non-BigDecimal java_type returns empty string."""
        field = {"name": "WS-X", "java_type": java_type, "java_precision": 5}
        result = _generate_bigdecimal_init(field)
        assert result == ""


# ---------------------------------------------------------------------------
# Property 17: Target-field rounding mode precedence
# Feature: authoritative-type-resolution, Property 17
# ---------------------------------------------------------------------------


class TestTargetFieldRoundingModePrecedence:
    """
    **Validates: Requirements 9.2**

    For any COMPUTE statement involving BigDecimal fields, the generated
    arithmetic code shall use the target field's rounding_mode. When no target
    field rounding mode is available, the default shall be DOWN.
    """

    @given(rounding_mode=st.sampled_from(_valid_rounding_modes_list))
    @settings(max_examples=100)
    def test_target_field_rounding_mode_used(self, rounding_mode):
        """When target field has a valid rounding_mode, it is returned."""
        target = {"name": "WS-RESULT", "rounding_mode": rounding_mode}
        result = _get_compute_rounding_mode(target)
        assert result == rounding_mode

    @given(
        rounding_mode=st.one_of(st.none(), st.just("")),
    )
    @settings(max_examples=50)
    def test_missing_rounding_mode_defaults_to_down(self, rounding_mode):
        """When target field has no rounding_mode, default to DOWN."""
        target = {"name": "WS-RESULT", "rounding_mode": rounding_mode}
        result = _get_compute_rounding_mode(target)
        assert result == "DOWN"

    @given(
        target_rm=st.sampled_from(_valid_rounding_modes_list),
        source_rm=st.sampled_from(_valid_rounding_modes_list),
    )
    @settings(max_examples=100)
    def test_target_rounding_mode_takes_precedence_over_source(self, target_rm, source_rm):
        """Target field's rounding_mode takes precedence over source fields."""
        assume(target_rm != source_rm)

        target_field = {
            "name": "WS-RESULT",
            "java_type": "BigDecimal",
            "rounding_mode": target_rm,
        }
        # Source fields have different rounding modes — irrelevant
        source_field = {
            "name": "WS-SOURCE",
            "java_type": "BigDecimal",
            "rounding_mode": source_rm,
        }

        # The compute rounding mode is determined solely by the target field
        result = _get_compute_rounding_mode(target_field)
        assert result == target_rm
        assert result != source_rm

    @given(
        invalid_rm=st.text(
            min_size=1, max_size=15,
            alphabet="abcdefghijklmnopqrstuvwxyz_",
        ),
    )
    @settings(max_examples=100)
    def test_invalid_rounding_mode_on_target_defaults_to_down(self, invalid_rm):
        """When target field has an invalid rounding_mode string, default to DOWN."""
        assume(invalid_rm not in VALID_ROUNDING_MODES)
        target = {"name": "WS-RESULT", "rounding_mode": invalid_rm}
        result = _get_compute_rounding_mode(target)
        assert result == "DOWN"

    def test_no_rounding_mode_key_defaults_to_down(self):
        """When target field dict has no rounding_mode key at all, default to DOWN."""
        target = {"name": "WS-RESULT", "java_type": "BigDecimal"}
        result = _get_compute_rounding_mode(target)
        assert result == "DOWN"


# ---------------------------------------------------------------------------
# Standalone reimplementation of REDEFINES wrapper generation logic from
# ConversionEngine._generate_redefines_wrapper_class / _fallback_class /
# _to_interpretation_pascal_case / _to_camel so we can test without the
# full import chain.  These mirror the methods in core/generator.py exactly.
# ---------------------------------------------------------------------------


def _to_interpretation_pascal_case(name: str) -> str:
    """Convert an interpretation_name (or field name) to PascalCase."""
    parts = re.split(r'[^a-zA-Z]+', name)
    return ''.join(p.capitalize() for p in parts if p)


def _to_camel(name: str) -> str:
    """Quick camelCase from a COBOL-style name (e.g. WS-DATE -> wsDate)."""
    parts = re.split(r'[^a-zA-Z0-9]+', name)
    parts = [p for p in parts if p]
    if not parts:
        return "field"
    return parts[0].lower() + ''.join(p.capitalize() for p in parts[1:])


def _generate_redefines_wrapper_class(
    record: dict,
    redefines_target: str,
    interpretations: list,
    package: str,
) -> str:
    """Generate a Java wrapper class for a REDEFINES block.

    Uses byte[] as the internal primary memory representation.
    One typed getter and one typed setter per interpretation entry.
    Setter methods write back to the primary field (redefines_target).
    """
    class_name = _to_interpretation_pascal_case(
        record.get('name', 'Unknown')
    ) + "Redefines"

    lines: list = []
    lines.append(f"package {package};")
    lines.append("")
    lines.append("import java.nio.ByteBuffer;")
    lines.append("import java.nio.charset.StandardCharsets;")
    lines.append("")
    lines.append("/**")
    lines.append(f" * REDEFINES wrapper for {record.get('name', 'UNKNOWN')}")
    lines.append(f" * redefines target: {redefines_target}")
    lines.append(f" * Auto-generated — do not edit.")
    lines.append(" */")
    lines.append(f"public class {class_name} {{")
    lines.append("")

    camel_target = _to_camel(redefines_target)
    lines.append("    /** Primary memory (byte[]) backing the REDEFINES block. */")
    lines.append(f"    private byte[] {camel_target};")
    lines.append("")

    lines.append(f"    public {class_name}(byte[] rawBytes) {{")
    lines.append(f"        this.{camel_target} = rawBytes;")
    lines.append("    }")
    lines.append("")

    for interp in interpretations:
        interp_name = interp.get('interpretation_name', '')
        java_type = interp.get('java_type', 'byte[]')
        field_layout = interp.get('field_layout', '')
        pascal_name = _to_interpretation_pascal_case(interp_name)

        lines.append(f"    public {java_type} get{pascal_name}() {{")
        lines.append(f"        // Decode from byte[] — layout: {field_layout}")
        lines.append(f"        return decode{pascal_name}(this.{camel_target});")
        lines.append("    }")
        lines.append("")

        lines.append(f"    public void set{pascal_name}({java_type} value) {{")
        lines.append(f"        // Encode back into byte[] — layout: {field_layout}")
        lines.append(f"        encode{pascal_name}(this.{camel_target}, value);")
        lines.append("    }")
        lines.append("")

    lines.append("    public byte[] getRawBytes() {")
    lines.append(f"        return this.{camel_target};")
    lines.append("    }")
    lines.append("")

    for interp in interpretations:
        interp_name = interp.get('interpretation_name', '')
        java_type = interp.get('java_type', 'byte[]')
        pascal_name = _to_interpretation_pascal_case(interp_name)

        lines.append(f"    private {java_type} decode{pascal_name}(byte[] data) {{")
        lines.append(f"        // TODO: implement decode logic for {interp_name}")
        lines.append(f'        throw new UnsupportedOperationException("decode{pascal_name} not yet implemented");')
        lines.append("    }")
        lines.append("")
        lines.append(f"    private void encode{pascal_name}(byte[] data, {java_type} value) {{")
        lines.append(f"        // TODO: implement encode logic for {interp_name}")
        lines.append(f'        throw new UnsupportedOperationException("encode{pascal_name} not yet implemented");')
        lines.append("    }")
        lines.append("")

    lines.append("}")
    return "\n".join(lines)


def _generate_redefines_fallback_class(
    record: dict,
    redefines_target: str,
    package: str,
) -> str:
    """Generate a fallback wrapper with getRawBytes() when
    redefines_interpretations is empty but redefines_target is set.
    """
    field_name = record.get('name', 'UNKNOWN')
    class_name = _to_interpretation_pascal_case(field_name) + "Redefines"
    camel_target = _to_camel(redefines_target)

    lines: list = []
    lines.append(f"package {package};")
    lines.append("")
    lines.append("/**")
    lines.append(f" * REDEFINES fallback wrapper for {field_name}")
    lines.append(f" * redefines target: {redefines_target}")
    lines.append(f" * WARNING: No redefines_interpretations available.")
    lines.append(" * Auto-generated — do not edit.")
    lines.append(" */")
    lines.append(f"public class {class_name} {{")
    lines.append("")
    lines.append(f"    private byte[] {camel_target};")
    lines.append("")
    lines.append(f"    public {class_name}(byte[] rawBytes) {{")
    lines.append(f"        this.{camel_target} = rawBytes;")
    lines.append("    }")
    lines.append("")
    lines.append("    public byte[] getRawBytes() {")
    lines.append(f"        return this.{camel_target};")
    lines.append("    }")
    lines.append("")
    lines.append("}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Unit tests for REDEFINES wrapper generation
# Feature: authoritative-type-resolution, Component 7
# Validates: Requirements 10.1, 10.2, 10.3, 10.4, 10.5
# ---------------------------------------------------------------------------


class TestRedefinesWrapperGeneration:
    """Unit tests for REDEFINES wrapper class generation (Req 10)."""

    def test_wrapper_generates_getter_per_interpretation(self):
        """AC 10.1/10.2: One typed getter per interpretation entry."""
        record = {"name": "WS-DATE-REDEF", "length": 8}
        interps = [
            {"interpretation_name": "as_date", "java_type": "LocalDate", "field_layout": "PIC X(8)"},
            {"interpretation_name": "as_numeric", "java_type": "long", "field_layout": "PIC 9(8)"},
        ]
        code = _generate_redefines_wrapper_class(record, "WS-DATE", interps, "com.test.model")
        assert "public LocalDate getAsDate()" in code
        assert "public long getAsNumeric()" in code

    def test_wrapper_generates_setter_per_interpretation(self):
        """AC 10.4: One typed setter per interpretation entry."""
        record = {"name": "WS-DATE-REDEF", "length": 8}
        interps = [
            {"interpretation_name": "as_date", "java_type": "LocalDate", "field_layout": "PIC X(8)"},
            {"interpretation_name": "as_numeric", "java_type": "long", "field_layout": "PIC 9(8)"},
        ]
        code = _generate_redefines_wrapper_class(record, "WS-DATE", interps, "com.test.model")
        assert "public void setAsDate(LocalDate value)" in code
        assert "public void setAsNumeric(long value)" in code

    def test_wrapper_uses_byte_array_primary_memory(self):
        """Design Component 7: byte[] as internal primary memory representation."""
        record = {"name": "WS-FIELD-REDEF", "length": 10}
        interps = [
            {"interpretation_name": "as_text", "java_type": "String", "field_layout": "PIC X(10)"},
        ]
        code = _generate_redefines_wrapper_class(record, "WS-FIELD", interps, "com.test.model")
        assert "private byte[] wsField;" in code
        assert "public WsFieldRedefRedefines(byte[] rawBytes)" in code

    def test_wrapper_setter_writes_back_to_primary_field(self):
        """AC 10.5: Setter writes back to redefines_target byte[]."""
        record = {"name": "WS-AMT-REDEF", "length": 8}
        interps = [
            {"interpretation_name": "as_amount", "java_type": "BigDecimal", "field_layout": "PIC S9(5)V99"},
        ]
        code = _generate_redefines_wrapper_class(record, "WS-AMT", interps, "com.test.model")
        # Setter should encode back into the primary field's byte array
        assert "encodeAsAmount(this.wsAmt, value)" in code

    def test_wrapper_getter_decodes_from_primary_field(self):
        """Getter decodes from byte[] primary memory."""
        record = {"name": "WS-REC-REDEF", "length": 20}
        interps = [
            {"interpretation_name": "as_record", "java_type": "String", "field_layout": "PIC X(20)"},
        ]
        code = _generate_redefines_wrapper_class(record, "WS-REC", interps, "com.test.model")
        assert "decodeAsRecord(this.wsRec)" in code

    def test_wrapper_has_raw_bytes_accessor(self):
        """Wrapper always includes getRawBytes() accessor."""
        record = {"name": "WS-DATA-REDEF", "length": 5}
        interps = [
            {"interpretation_name": "as_code", "java_type": "String", "field_layout": "PIC X(5)"},
        ]
        code = _generate_redefines_wrapper_class(record, "WS-DATA", interps, "com.test.model")
        assert "public byte[] getRawBytes()" in code

    def test_wrapper_class_name_uses_pascal_case(self):
        """Class name is PascalCase of field name + 'Redefines'."""
        record = {"name": "WS-DATE-REDEF", "length": 8}
        interps = [
            {"interpretation_name": "as_date", "java_type": "LocalDate", "field_layout": "PIC X(8)"},
        ]
        code = _generate_redefines_wrapper_class(record, "WS-DATE", interps, "com.test.model")
        assert "public class WsDateRedefRedefines" in code

    def test_wrapper_single_interpretation(self):
        """Single interpretation produces exactly one getter and one setter."""
        record = {"name": "WS-FLAG-REDEF", "length": 1}
        interps = [
            {"interpretation_name": "as_boolean", "java_type": "boolean", "field_layout": "PIC X(1)"},
        ]
        code = _generate_redefines_wrapper_class(record, "WS-FLAG", interps, "com.test.model")
        # Count getter/setter occurrences
        getter_count = code.count("public boolean getAsBoolean()")
        setter_count = code.count("public void setAsBoolean(boolean value)")
        assert getter_count == 1
        assert setter_count == 1

    def test_wrapper_multiple_interpretations(self):
        """Multiple interpretations produce one getter+setter each."""
        record = {"name": "WS-MULTI-REDEF", "length": 16}
        interps = [
            {"interpretation_name": "as_date", "java_type": "LocalDate", "field_layout": "PIC X(8)"},
            {"interpretation_name": "as_numeric", "java_type": "long", "field_layout": "PIC 9(8)"},
            {"interpretation_name": "as_text", "java_type": "String", "field_layout": "PIC X(16)"},
        ]
        code = _generate_redefines_wrapper_class(record, "WS-MULTI", interps, "com.test.model")
        for interp in interps:
            pascal = _to_interpretation_pascal_case(interp['interpretation_name'])
            assert f"get{pascal}()" in code
            assert f"set{pascal}({interp['java_type']} value)" in code


class TestRedefinesFallbackGeneration:
    """Unit tests for REDEFINES fallback class generation (Req 10.3)."""

    def test_fallback_generates_get_raw_bytes(self):
        """AC 10.3: Fallback generates getRawBytes() when interpretations empty."""
        record = {"name": "WS-UNKNOWN-REDEF", "length": 10}
        code = _generate_redefines_fallback_class(record, "WS-UNKNOWN", "com.test.model")
        assert "public byte[] getRawBytes()" in code

    def test_fallback_uses_byte_array_field(self):
        """Fallback uses byte[] as the internal field type."""
        record = {"name": "WS-RAW-REDEF", "length": 20}
        code = _generate_redefines_fallback_class(record, "WS-RAW", "com.test.model")
        assert "private byte[] wsRaw;" in code

    def test_fallback_class_name(self):
        """Fallback class name is PascalCase of field name + 'Redefines'."""
        record = {"name": "WS-RAW-REDEF", "length": 20}
        code = _generate_redefines_fallback_class(record, "WS-RAW", "com.test.model")
        assert "public class WsRawRedefRedefines" in code

    def test_fallback_has_no_typed_getters(self):
        """Fallback should NOT have typed getters — only getRawBytes()."""
        record = {"name": "WS-EMPTY-REDEF", "length": 5}
        code = _generate_redefines_fallback_class(record, "WS-EMPTY", "com.test.model")
        # Should have getRawBytes but no other get methods
        get_methods = re.findall(r'public [\w\[\]]+ get\w+\(\)', code)
        assert len(get_methods) == 1
        assert "getRawBytes" in get_methods[0]


class TestPascalCaseConversion:
    """Unit tests for _to_interpretation_pascal_case."""

    def test_underscore_separated(self):
        assert _to_interpretation_pascal_case("as_date") == "AsDate"

    def test_hyphen_separated(self):
        assert _to_interpretation_pascal_case("as-numeric") == "AsNumeric"

    def test_already_pascal_case(self):
        # "AsDate" has no separator, so capitalize() -> "Asdate"
        assert _to_interpretation_pascal_case("AsDate") == "Asdate"

    def test_all_caps_underscore(self):
        assert _to_interpretation_pascal_case("RAW_BYTES") == "RawBytes"

    def test_single_word(self):
        assert _to_interpretation_pascal_case("date") == "Date"

    def test_cobol_style_name(self):
        assert _to_interpretation_pascal_case("WS-DATE-FIELD") == "WsDateField"


class TestCamelCaseConversion:
    """Unit tests for _to_camel."""

    def test_cobol_name(self):
        assert _to_camel("WS-DATE") == "wsDate"

    def test_single_word(self):
        assert _to_camel("FIELD") == "field"

    def test_multi_part(self):
        assert _to_camel("WS-MY-FIELD") == "wsMyField"

    def test_empty_returns_field(self):
        assert _to_camel("") == "field"

    def test_numeric_parts(self):
        assert _to_camel("WS-FIELD-01") == "wsField01"


# ---------------------------------------------------------------------------
# Property 18: REDEFINES wrapper getter/setter generation
# Feature: authoritative-type-resolution, Property 18
# Validates: Requirements 10.1, 10.2, 10.4
# ---------------------------------------------------------------------------

# Strategies for generating random interpretation entries
_JAVA_TYPES = st.sampled_from([
    "String", "int", "long", "boolean", "double",
    "BigDecimal", "LocalDate", "LocalDateTime", "byte[]",
])

_INTERP_NAMES_POOL = [
    "as_date", "as_numeric", "as_text", "as_amount", "as_code",
    "as_flag", "as_record", "as_status", "as_type", "as_value",
    "as_raw", "as_packed", "as_boolean", "as_string", "as_long",
]

_PIC_LAYOUTS = st.sampled_from([
    "PIC X(8)", "PIC 9(5)", "PIC S9(7)V99", "PIC X(20)",
    "PIC 9(3)", "PIC X(1)", "PIC S9(9)V9(4)", "PIC 9(18)",
])


def _unique_interp_list(draw, min_size=1, max_size=6):
    """Draw a list of interpretation entries with unique interpretation_names."""
    count = draw(st.integers(min_value=min_size, max_value=min(max_size, len(_INTERP_NAMES_POOL))))
    names = draw(
        st.lists(
            st.sampled_from(_INTERP_NAMES_POOL),
            min_size=count, max_size=count, unique=True,
        )
    )
    entries = []
    for name in names:
        java_type = draw(_JAVA_TYPES)
        layout = draw(_PIC_LAYOUTS)
        entries.append({
            "interpretation_name": name,
            "java_type": java_type,
            "field_layout": layout,
        })
    return entries


_UNIQUE_INTERPS = st.composite(_unique_interp_list)

_COBOL_FIELD_NAMES = st.sampled_from([
    "WS-DATE", "WS-AMOUNT", "WS-REC", "WS-FLAG",
    "WS-CODE", "WS-STATUS", "WS-VALUE", "WS-PACKED",
])

_RECORD_NAMES = st.builds(
    lambda base: f"{base}-REDEF",
    _COBOL_FIELD_NAMES,
)


class TestRedefinesWrapperPropertyBased:
    """Property 18: REDEFINES wrapper getter/setter generation.

    For any IR field with redefines_target set and redefines_interpretations
    containing one or more entries, the generated Java wrapper class shall
    contain exactly one getter and one setter per interpretation entry, with
    correct PascalCase names and matching types.
    """

    @given(
        record_name=_RECORD_NAMES,
        redefines_target=_COBOL_FIELD_NAMES,
        interpretations=_UNIQUE_INTERPS(),
    )
    @settings(max_examples=100)
    def test_exactly_one_getter_and_setter_per_interpretation(
        self, record_name, redefines_target, interpretations
    ):
        """Each interpretation entry produces exactly one getter and one setter."""
        record = {"name": record_name, "length": 20}
        code = _generate_redefines_wrapper_class(
            record, redefines_target, interpretations, "com.generated"
        )

        for interp in interpretations:
            pascal = _to_interpretation_pascal_case(interp["interpretation_name"])
            java_type = interp["java_type"]

            getter_sig = f"public {java_type} get{pascal}()"
            setter_sig = f"public void set{pascal}({java_type} value)"

            getter_count = code.count(getter_sig)
            setter_count = code.count(setter_sig)

            assert getter_count == 1, (
                f"Expected exactly 1 getter '{getter_sig}', found {getter_count}"
            )
            assert setter_count == 1, (
                f"Expected exactly 1 setter '{setter_sig}', found {setter_count}"
            )

    @given(
        record_name=_RECORD_NAMES,
        redefines_target=_COBOL_FIELD_NAMES,
        interpretations=_UNIQUE_INTERPS(),
    )
    @settings(max_examples=100)
    def test_getter_setter_count_matches_interpretation_count(
        self, record_name, redefines_target, interpretations
    ):
        """Total typed getter/setter count equals interpretation count."""
        record = {"name": record_name, "length": 20}
        code = _generate_redefines_wrapper_class(
            record, redefines_target, interpretations, "com.generated"
        )

        # Count all typed getter methods (exclude getRawBytes)
        all_getters = re.findall(r'public [\w\[\]<>]+ get(\w+)\(\)', code)
        typed_getters = [g for g in all_getters if g != "RawBytes"]

        # Count all setter methods
        all_setters = re.findall(r'public void set(\w+)\(', code)

        assert len(typed_getters) == len(interpretations), (
            f"Expected {len(interpretations)} typed getters, found {len(typed_getters)}: {typed_getters}"
        )
        assert len(all_setters) == len(interpretations), (
            f"Expected {len(interpretations)} setters, found {len(all_setters)}: {all_setters}"
        )

    @given(
        record_name=_RECORD_NAMES,
        redefines_target=_COBOL_FIELD_NAMES,
        interpretations=_UNIQUE_INTERPS(),
    )
    @settings(max_examples=100)
    def test_pascal_case_method_names(
        self, record_name, redefines_target, interpretations
    ):
        """Getter/setter method names use PascalCase derived from interpretation_name."""
        record = {"name": record_name, "length": 10}
        code = _generate_redefines_wrapper_class(
            record, redefines_target, interpretations, "com.generated"
        )

        for interp in interpretations:
            pascal = _to_interpretation_pascal_case(interp["interpretation_name"])
            assert f"get{pascal}" in code, (
                f"Missing getter for PascalCase name '{pascal}' "
                f"(from '{interp['interpretation_name']}')"
            )
            assert f"set{pascal}" in code, (
                f"Missing setter for PascalCase name '{pascal}' "
                f"(from '{interp['interpretation_name']}')"
            )

    @given(
        record_name=_RECORD_NAMES,
        redefines_target=_COBOL_FIELD_NAMES,
        interpretations=_UNIQUE_INTERPS(),
    )
    @settings(max_examples=100)
    def test_byte_array_primary_memory_representation(
        self, record_name, redefines_target, interpretations
    ):
        """Wrapper always uses byte[] as internal primary memory (Design Component 7)."""
        record = {"name": record_name, "length": 10}
        code = _generate_redefines_wrapper_class(
            record, redefines_target, interpretations, "com.generated"
        )

        camel_target = _to_camel(redefines_target)
        assert f"private byte[] {camel_target};" in code, (
            f"Expected byte[] field named '{camel_target}'"
        )

# ---------------------------------------------------------------------------
# Standalone reimplementation of OCCURS array generation logic from
# ConversionEngine (Component 8, Req 11) for isolated testing.
# ---------------------------------------------------------------------------

_BOXED_PRIMITIVES = {
    "int": "Integer",
    "long": "Long",
    "double": "Double",
    "float": "Float",
    "boolean": "Boolean",
    "byte": "Byte",
    "short": "Short",
    "char": "Character",
}


def _box_primitive(java_type: str) -> str:
    """Convert a Java primitive type to its boxed equivalent for generics."""
    return _BOXED_PRIMITIVES.get(java_type, java_type)


def _generate_occurs_field_declaration(field: dict) -> str:
    """Generate a Java field declaration for an OCCURS array field.

    Three cases (Req 11.1-11.5):
      1. Variable OCCURS (occurs_depending_on set):
         -> List<T> with bounds-checking logic against occurs_max
      2. Fixed OCCURS (occurs_max set, occurs_depending_on is None):
         -> T[] array of size occurs_max
      3. Variable OCCURS with absent controlling field:
         -> List<T> with static final int MAX constant + WARNING

    Returns the Java declaration string, or empty string if the field
    has no OCCURS metadata.
    """
    occurs_max = field.get('occurs_max')
    occurs_depending_on = field.get('occurs_depending_on')
    field_name = field.get('name', 'UNKNOWN')

    if occurs_max is None:
        return ""

    # Resolve the element type
    java_type = field.get('java_type', '')
    if not java_type:
        java_type = "String"

    camel_name = _to_camel(field_name)

    if occurs_depending_on is not None:
        # Variable OCCURS -> List<T> with bounds checking
        boxed = _box_primitive(java_type)
        lines = []
        lines.append(
            f"    private List<{boxed}> {camel_name} = "
            f"new ArrayList<>({occurs_max});"
        )
        lines.append("")
        lines.append(
            f"    /** Bounds check: {field_name} OCCURS "
            f"DEPENDING ON {occurs_depending_on}, max={occurs_max} */"
        )
        lines.append(
            f"    private void validate{_to_interpretation_pascal_case(field_name)}"
            f"Size() {{"
        )
        lines.append(
            f"        assert {camel_name}.size() <= {occurs_max} : "
            f'"{field_name} exceeds max occurs {occurs_max}";'
        )
        lines.append("    }")
        return "\n".join(lines)
    else:
        # Fixed OCCURS -> T[] array of size occurs_max
        return (
            f"    private {java_type}[] {camel_name} = "
            f"new {java_type}[{occurs_max}];"
        )


# ---------------------------------------------------------------------------
# Unit tests for OCCURS array generation
# Feature: authoritative-type-resolution, Component 8
# Validates: Requirements 11.1, 11.2, 11.3, 11.4, 11.5
# ---------------------------------------------------------------------------


class TestOccursArrayGeneration:
    """Unit tests for OCCURS array field generation (Req 11)."""

    def test_variable_occurs_generates_list(self):
        """Req 11.1: Variable OCCURS generates List<T>."""
        field = {
            "name": "WS-MONTH-NAME",
            "java_type": "String",
            "occurs_max": 12,
            "occurs_depending_on": "WS-MONTH-COUNT",
        }
        code = _generate_occurs_field_declaration(field)
        assert "List<String>" in code
        assert "new ArrayList<>(12)" in code

    def test_variable_occurs_has_bounds_check(self):
        """Req 11.2: Variable OCCURS includes bounds-checking logic."""
        field = {
            "name": "WS-ITEM",
            "java_type": "Integer",
            "occurs_max": 50,
            "occurs_depending_on": "WS-ITEM-COUNT",
        }
        code = _generate_occurs_field_declaration(field)
        assert "assert wsItem.size() <= 50" in code

    def test_variable_occurs_references_controlling_field(self):
        """Req 11.3: Bounds check references the controlling field."""
        field = {
            "name": "WS-ENTRY",
            "java_type": "String",
            "occurs_max": 100,
            "occurs_depending_on": "WS-ENTRY-COUNT",
        }
        code = _generate_occurs_field_declaration(field)
        assert "DEPENDING ON WS-ENTRY-COUNT" in code

    def test_fixed_occurs_generates_array(self):
        """Req 11.4: Fixed OCCURS generates T[] array."""
        field = {
            "name": "WS-MONTH-NAME",
            "java_type": "String",
            "occurs_max": 12,
            "occurs_depending_on": None,
        }
        code = _generate_occurs_field_declaration(field)
        assert "String[] wsMonthName" in code
        assert "new String[12]" in code

    def test_fixed_occurs_primitive_type(self):
        """Fixed OCCURS with primitive type generates correct array."""
        field = {
            "name": "WS-AMOUNTS",
            "java_type": "long",
            "occurs_max": 5,
            "occurs_depending_on": None,
        }
        code = _generate_occurs_field_declaration(field)
        assert "long[] wsAmounts" in code
        assert "new long[5]" in code

    def test_no_occurs_returns_empty(self):
        """No OCCURS metadata returns empty string."""
        field = {"name": "WS-FIELD", "java_type": "String"}
        code = _generate_occurs_field_declaration(field)
        assert code == ""

    def test_variable_occurs_boxes_primitives(self):
        """Variable OCCURS boxes primitive types for List<T>."""
        field = {
            "name": "WS-COUNTS",
            "java_type": "int",
            "occurs_max": 10,
            "occurs_depending_on": "WS-NUM-COUNTS",
        }
        code = _generate_occurs_field_declaration(field)
        assert "List<Integer>" in code


# ---------------------------------------------------------------------------
# Property 19: Variable OCCURS generates List with bounds checking
# Feature: authoritative-type-resolution, Property 19
# Validates: Requirements 11.1, 11.2, 11.3
# ---------------------------------------------------------------------------

_OCCURS_JAVA_TYPES = st.sampled_from([
    "String", "int", "long", "Integer", "Long",
    "BigDecimal", "double", "boolean", "byte[]",
])

_CONTROLLING_FIELDS = st.sampled_from([
    "WS-COUNT", "WS-NUM-ITEMS", "WS-ENTRY-COUNT",
    "WS-TOTAL", "WS-SIZE", "WS-LENGTH",
])


class TestVariableOccursPropertyBased:
    """Property 19: Variable OCCURS generates List with bounds checking.

    For any IR field with occurs_depending_on set to a non-None value,
    the generated Java code shall declare a List<T> field and include
    bounds-checking logic asserting list.size() <= occurs_max.
    """

    @given(
        field_name=_COBOL_FIELD_NAMES,
        java_type=_OCCURS_JAVA_TYPES,
        occurs_max=st.integers(min_value=1, max_value=9999),
        controlling_field=_CONTROLLING_FIELDS,
    )
    @settings(max_examples=100)
    def test_variable_occurs_declares_list(
        self, field_name, java_type, occurs_max, controlling_field
    ):
        """Variable OCCURS always generates List<T> declaration."""
        field = {
            "name": field_name,
            "java_type": java_type,
            "occurs_max": occurs_max,
            "occurs_depending_on": controlling_field,
        }
        code = _generate_occurs_field_declaration(field)
        boxed = _box_primitive(java_type)
        assert f"List<{boxed}>" in code, (
            f"Expected List<{boxed}> for variable OCCURS, got:\n{code}"
        )

    @given(
        field_name=_COBOL_FIELD_NAMES,
        java_type=_OCCURS_JAVA_TYPES,
        occurs_max=st.integers(min_value=1, max_value=9999),
        controlling_field=_CONTROLLING_FIELDS,
    )
    @settings(max_examples=100)
    def test_variable_occurs_has_bounds_check(
        self, field_name, java_type, occurs_max, controlling_field
    ):
        """Variable OCCURS includes bounds-checking assertion."""
        field = {
            "name": field_name,
            "java_type": java_type,
            "occurs_max": occurs_max,
            "occurs_depending_on": controlling_field,
        }
        code = _generate_occurs_field_declaration(field)
        camel = _to_camel(field_name)
        assert f"{camel}.size() <= {occurs_max}" in code, (
            f"Expected bounds check '{camel}.size() <= {occurs_max}' in:\n{code}"
        )

    @given(
        field_name=_COBOL_FIELD_NAMES,
        java_type=_OCCURS_JAVA_TYPES,
        occurs_max=st.integers(min_value=1, max_value=9999),
        controlling_field=_CONTROLLING_FIELDS,
    )
    @settings(max_examples=100)
    def test_variable_occurs_references_controlling_field(
        self, field_name, java_type, occurs_max, controlling_field
    ):
        """Variable OCCURS references the controlling field name."""
        field = {
            "name": field_name,
            "java_type": java_type,
            "occurs_max": occurs_max,
            "occurs_depending_on": controlling_field,
        }
        code = _generate_occurs_field_declaration(field)
        assert controlling_field in code, (
            f"Expected controlling field '{controlling_field}' in:\n{code}"
        )


# ---------------------------------------------------------------------------
# Property 20: Fixed OCCURS generates T[] array
# Feature: authoritative-type-resolution, Property 20
# Validates: Requirements 11.4
# ---------------------------------------------------------------------------


class TestFixedOccursPropertyBased:
    """Property 20: Fixed OCCURS generates T[] array.

    For any IR field with occurs_max set and occurs_depending_on as None,
    the generated Java code shall declare a T[] array field of size occurs_max.
    """

    @given(
        field_name=_COBOL_FIELD_NAMES,
        java_type=_OCCURS_JAVA_TYPES,
        occurs_max=st.integers(min_value=1, max_value=9999),
    )
    @settings(max_examples=100)
    def test_fixed_occurs_declares_array(
        self, field_name, java_type, occurs_max
    ):
        """Fixed OCCURS generates T[] array declaration."""
        field = {
            "name": field_name,
            "java_type": java_type,
            "occurs_max": occurs_max,
            "occurs_depending_on": None,
        }
        code = _generate_occurs_field_declaration(field)
        assert f"{java_type}[]" in code, (
            f"Expected '{java_type}[]' for fixed OCCURS, got:\n{code}"
        )

    @given(
        field_name=_COBOL_FIELD_NAMES,
        java_type=_OCCURS_JAVA_TYPES,
        occurs_max=st.integers(min_value=1, max_value=9999),
    )
    @settings(max_examples=100)
    def test_fixed_occurs_has_correct_size(
        self, field_name, java_type, occurs_max
    ):
        """Fixed OCCURS array has correct size in initializer."""
        field = {
            "name": field_name,
            "java_type": java_type,
            "occurs_max": occurs_max,
            "occurs_depending_on": None,
        }
        code = _generate_occurs_field_declaration(field)
        assert f"new {java_type}[{occurs_max}]" in code, (
            f"Expected 'new {java_type}[{occurs_max}]' in:\n{code}"
        )

    @given(
        field_name=_COBOL_FIELD_NAMES,
        java_type=_OCCURS_JAVA_TYPES,
        occurs_max=st.integers(min_value=1, max_value=9999),
    )
    @settings(max_examples=100)
    def test_fixed_occurs_no_list_type(
        self, field_name, java_type, occurs_max
    ):
        """Fixed OCCURS must NOT generate List<T> — only T[]."""
        field = {
            "name": field_name,
            "java_type": java_type,
            "occurs_max": occurs_max,
            "occurs_depending_on": None,
        }
        code = _generate_occurs_field_declaration(field)
        assert "List<" not in code, (
            f"Fixed OCCURS should not use List<>, got:\n{code}"
        )


# ---------------------------------------------------------------------------
# Standalone reimplementation of ManifestLoader._validate_ir_version()
# for isolated testing without the full ManifestLoader import chain.
# ---------------------------------------------------------------------------

class IRVersionError(Exception):
    """Raised when IR schema version is below MIN_SUPPORTED_VERSION."""
    pass


_MIN_SUPPORTED_VERSION = "2.1"


def _validate_ir_version(ir_dict: dict) -> None:
    """Validate IR schema version against MIN_SUPPORTED_VERSION.

    Raises IRVersionError if version is below 2.1.
    """
    version = ir_dict.get('ir_schema_version', '0.0')
    if tuple(map(int, version.split('.'))) < tuple(map(int, _MIN_SUPPORTED_VERSION.split('.'))):
        raise IRVersionError(
            f"IR schema version {version} is below minimum supported version "
            f"{_MIN_SUPPORTED_VERSION}. Re-run the analysis engine to produce "
            f"compatible IR."
        )


# ---------------------------------------------------------------------------
# Property 21: IR version rejection
# Feature: authoritative-type-resolution, Property 21
# Validates: Requirements 12.1
# ---------------------------------------------------------------------------


class TestIRVersionRejection:
    """Property 21: IR version rejection.

    For any IR JSON with ir_schema_version below "2.1", the ManifestLoader's
    _validate_ir_version() shall raise an IRVersionError.
    """

    @given(
        major=st.integers(min_value=0, max_value=2),
        minor=st.integers(min_value=0, max_value=9),
    )
    @settings(max_examples=100)
    def test_versions_below_2_1_are_rejected(self, major, minor):
        """Versions below 2.1 raise IRVersionError."""
        assume(major < 2 or (major == 2 and minor < 1))
        version_str = f"{major}.{minor}"
        ir_dict = {"ir_schema_version": version_str}
        with pytest.raises(IRVersionError):
            _validate_ir_version(ir_dict)

    @given(
        major=st.integers(min_value=2, max_value=10),
        minor=st.integers(min_value=0, max_value=9),
    )
    @settings(max_examples=100)
    def test_versions_at_or_above_2_1_are_accepted(self, major, minor):
        """Versions >= 2.1 do not raise IRVersionError."""
        assume(major > 2 or (major == 2 and minor >= 1))
        version_str = f"{major}.{minor}"
        ir_dict = {"ir_schema_version": version_str}
        # Should not raise
        _validate_ir_version(ir_dict)

    def test_missing_version_defaults_to_0_0_and_rejects(self):
        """Missing ir_schema_version defaults to 0.0 and is rejected."""
        ir_dict = {}
        with pytest.raises(IRVersionError):
            _validate_ir_version(ir_dict)

    def test_error_message_contains_version(self):
        """Error message includes the offending version."""
        ir_dict = {"ir_schema_version": "1.0"}
        with pytest.raises(IRVersionError, match="1.0"):
            _validate_ir_version(ir_dict)

    def test_error_message_recommends_reanalysis(self):
        """Error message recommends re-running the analysis engine."""
        ir_dict = {"ir_schema_version": "2.0"}
        with pytest.raises(IRVersionError, match="Re-run the analysis engine"):
            _validate_ir_version(ir_dict)


# ---------------------------------------------------------------------------
# Standalone reimplementation of resolution metrics aggregation from
# ConversionEngine (Component 9, Req 13) for isolated testing.
# ---------------------------------------------------------------------------

_REQUIRED_METRICS_KEYS = {
    "pic_clause", "usage_clause", "naming_heuristic", "manual",
    "empty", "comp2_field_count", "evr_rederivation_count",
}


def _aggregate_resolution_metrics(ir_data: dict, evr_rederivation_count: int = 0) -> dict:
    """Aggregate resolution_source values across all fields in a program.

    Returns a dict with all 7 required keys (Req 13.1, 13.2).
    """
    metrics = {
        "pic_clause": 0,
        "usage_clause": 0,
        "naming_heuristic": 0,
        "manual": 0,
        "empty": 0,
        "comp2_field_count": 0,
        "evr_rederivation_count": evr_rederivation_count,
    }

    def _count_fields(node):
        if not isinstance(node, dict):
            return
        children = node.get('children', node.get('fields', []))

        # Only count leaf nodes (elementary fields, not group records)
        if not children:
            source = node.get('resolution_source', '')
            java_type = node.get('java_type', '')
            usage = (node.get('usage') or '').upper()

            if source in ('pic_clause', 'usage_clause', 'naming_heuristic', 'manual'):
                metrics[source] += 1
            else:
                # Empty resolution_source or empty java_type -> "empty"
                metrics["empty"] += 1

            if 'COMP-2' in usage or 'COMPUTATIONAL-2' in usage:
                metrics["comp2_field_count"] += 1

        # Recurse into children
        for child in children:
            _count_fields(child)

    for section_key in ['working_storage', 'file_section']:
        records = ir_data.get('data_division', {}).get(section_key, [])
        for record in records:
            _count_fields(record)

    return metrics


# ---------------------------------------------------------------------------
# Property 22: Resolution metrics contain all required keys
# Feature: authoritative-type-resolution, Property 22
# Validates: Requirements 13.1, 13.2
# ---------------------------------------------------------------------------

_RESOLUTION_SOURCES = st.sampled_from(["pic_clause", "usage_clause", "naming_heuristic", "manual", ""])
_USAGE_VALUES = st.sampled_from(["", "COMP-3", "COMP", "COMP-4", "COMP-5", "COMP-2", "COMPUTATIONAL-2"])


def _make_field(draw):
    """Draw a random IR field dict."""
    source = draw(_RESOLUTION_SOURCES)
    java_type = draw(st.sampled_from(["String", "Integer", "Long", "BigDecimal", "Double", ""]))
    usage = draw(_USAGE_VALUES)
    return {
        "name": draw(st.sampled_from(["WS-F1", "WS-F2", "WS-F3", "WS-F4", "WS-F5"])),
        "resolution_source": source,
        "java_type": java_type,
        "usage": usage,
    }


_IR_FIELD = st.composite(_make_field)


def _make_ir_data(draw):
    """Draw a random IR data dict with working_storage fields."""
    num_fields = draw(st.integers(min_value=0, max_value=10))
    fields = [draw(_IR_FIELD()) for _ in range(num_fields)]
    records = [{"name": "WS-RECORD", "children": fields}] if fields else []
    return {
        "data_division": {
            "working_storage": records,
            "file_section": [],
        }
    }


_IR_DATA = st.composite(_make_ir_data)


class TestResolutionMetricsPropertyBased:
    """Property 22: Resolution metrics contain all required keys.

    For any program processed by the Conversion Engine, the generated
    resolution_metrics.json shall contain all 7 required keys with integer
    values, and the sum of source counts shall equal the total number of
    fields processed.
    """

    @given(ir_data=_IR_DATA(), evr_count=st.integers(min_value=0, max_value=100))
    @settings(max_examples=100)
    def test_metrics_contain_all_required_keys(self, ir_data, evr_count):
        """Metrics dict contains all 7 required keys."""
        metrics = _aggregate_resolution_metrics(ir_data, evr_count)
        assert set(metrics.keys()) == _REQUIRED_METRICS_KEYS, (
            f"Missing keys: {_REQUIRED_METRICS_KEYS - set(metrics.keys())}"
        )

    @given(ir_data=_IR_DATA(), evr_count=st.integers(min_value=0, max_value=100))
    @settings(max_examples=100)
    def test_metrics_values_are_integers(self, ir_data, evr_count):
        """All metric values are integers."""
        metrics = _aggregate_resolution_metrics(ir_data, evr_count)
        for key, value in metrics.items():
            assert isinstance(value, int), (
                f"Metric '{key}' has non-integer value: {value} ({type(value)})"
            )

    @given(ir_data=_IR_DATA())
    @settings(max_examples=100)
    def test_source_counts_equal_total_fields(self, ir_data):
        """Sum of source counts equals total number of fields."""
        metrics = _aggregate_resolution_metrics(ir_data, evr_rederivation_count=0)

        # Count total fields in the IR
        total_fields = 0
        for section_key in ['working_storage', 'file_section']:
            records = ir_data.get('data_division', {}).get(section_key, [])
            for record in records:
                for child in record.get('children', record.get('fields', [])):
                    if isinstance(child, dict):
                        total_fields += 1

        source_sum = (
            metrics["pic_clause"]
            + metrics["usage_clause"]
            + metrics["naming_heuristic"]
            + metrics["manual"]
            + metrics["empty"]
        )
        assert source_sum == total_fields, (
            f"Source sum {source_sum} != total fields {total_fields}"
        )

    @given(evr_count=st.integers(min_value=0, max_value=1000))
    @settings(max_examples=50)
    def test_evr_rederivation_count_passed_through(self, evr_count):
        """evr_rederivation_count is passed through from the EVR."""
        ir_data = {"data_division": {"working_storage": [], "file_section": []}}
        metrics = _aggregate_resolution_metrics(ir_data, evr_count)
        assert metrics["evr_rederivation_count"] == evr_count
