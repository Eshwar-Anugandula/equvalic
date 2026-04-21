"""
Property-based tests for authoritative type resolution IR schema extensions.

Feature: authoritative-type-resolution
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
import hypothesis.strategies as st
from hypothesis import given, settings

from ir_schema.models import (
    IRField,
    IRFieldType,
    IRFieldGroup,
    IRRecord,
    IRProgram,
)

# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

VALID_RESOLUTION_SOURCES = ["pic_clause", "usage_clause", "naming_heuristic", "manual", ""]
VALID_ROUNDING_MODES = ["HALF_UP", "HALF_DOWN", "HALF_EVEN", "UP", "DOWN", "CEILING", "FLOOR", "UNNECESSARY"]

interpretation_entry_st = st.fixed_dictionaries({
    "interpretation_name": st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_", min_size=1, max_size=20),
    "java_type": st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz[]", min_size=1, max_size=20),
    "field_layout": st.text(alphabet="PICXSV9() ", min_size=1, max_size=30),
})

ir_field_st = st.builds(
    IRField,
    name=st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ-_0123456789", min_size=1, max_size=30),
    type=st.sampled_from(list(IRFieldType)),
    level=st.integers(min_value=1, max_value=88),
    java_type=st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz[]", min_size=0, max_size=20),
    java_precision=st.one_of(st.none(), st.integers(min_value=1, max_value=31)),
    java_scale=st.one_of(st.none(), st.integers(min_value=0, max_value=31)),
    rounding_mode=st.one_of(st.none(), st.sampled_from(VALID_ROUNDING_MODES)),
    resolution_source=st.sampled_from(VALID_RESOLUTION_SOURCES),
    resolution_confidence=st.floats(min_value=0.0, max_value=1.0, allow_nan=False),
    redefines_target=st.one_of(st.none(), st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ-_", min_size=1, max_size=20)),
    redefines_interpretations=st.lists(interpretation_entry_st, min_size=0, max_size=3),
    occurs_max=st.one_of(st.none(), st.integers(min_value=1, max_value=100)),
    occurs_depending_on=st.one_of(st.none(), st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ-_", min_size=1, max_size=20)),
)


# ---------------------------------------------------------------------------
# Property 1: IRField round-trip serialization
# ---------------------------------------------------------------------------

# Feature: authoritative-type-resolution, Property 1: IRField round-trip serialization
class TestProperty1IRFieldRoundTrip:
    """
    For any valid IRField instance with arbitrary values in the 10 new fields,
    serializing via to_dict then deserializing via from_dict shall produce an
    IRField with identical values for all ten new fields.

    **Validates: Requirements 1.7, 1.8, 14.1**
    """

    @given(ir_field=ir_field_st)
    @settings(max_examples=100)
    def test_irfield_round_trip_preserves_new_fields(self, ir_field: IRField):
        # Wrap the field in an IRRecord so we can use _structure_to_dict
        record = IRRecord(
            name="TEST-RECORD",
            structure=ir_field,
            section="WORKING_STORAGE",
            level=1,
        )

        # Serialize: IRRecord.to_dict() -> _structure_to_dict()
        record_dict = record.to_dict()
        field_dict = record_dict["structure"]

        # Deserialize: IRProgram._create_elementary_field()
        restored = IRProgram._create_elementary_field(field_dict)

        # Assert all 10 new fields are identical
        assert restored.java_type == ir_field.java_type, (
            f"java_type mismatch: {restored.java_type!r} != {ir_field.java_type!r}"
        )
        assert restored.java_precision == ir_field.java_precision, (
            f"java_precision mismatch: {restored.java_precision!r} != {ir_field.java_precision!r}"
        )
        assert restored.java_scale == ir_field.java_scale, (
            f"java_scale mismatch: {restored.java_scale!r} != {ir_field.java_scale!r}"
        )
        assert restored.rounding_mode == ir_field.rounding_mode, (
            f"rounding_mode mismatch: {restored.rounding_mode!r} != {ir_field.rounding_mode!r}"
        )
        assert restored.resolution_source == ir_field.resolution_source, (
            f"resolution_source mismatch: {restored.resolution_source!r} != {ir_field.resolution_source!r}"
        )
        assert restored.resolution_confidence == pytest.approx(ir_field.resolution_confidence), (
            f"resolution_confidence mismatch: {restored.resolution_confidence!r} != {ir_field.resolution_confidence!r}"
        )
        assert restored.redefines_target == ir_field.redefines_target, (
            f"redefines_target mismatch: {restored.redefines_target!r} != {ir_field.redefines_target!r}"
        )
        assert restored.redefines_interpretations == ir_field.redefines_interpretations, (
            f"redefines_interpretations mismatch: {restored.redefines_interpretations!r} != {ir_field.redefines_interpretations!r}"
        )
        assert restored.occurs_max == ir_field.occurs_max, (
            f"occurs_max mismatch: {restored.occurs_max!r} != {ir_field.occurs_max!r}"
        )
        assert restored.occurs_depending_on == ir_field.occurs_depending_on, (
            f"occurs_depending_on mismatch: {restored.occurs_depending_on!r} != {ir_field.occurs_depending_on!r}"
        )


# ---------------------------------------------------------------------------
# Strategy: IRFieldGroup with random values for the 4 new fields
# ---------------------------------------------------------------------------

ir_field_group_st = st.builds(
    IRFieldGroup,
    name=st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ-_0123456789", min_size=1, max_size=30),
    level=st.integers(min_value=1, max_value=49),
    children=st.lists(
        st.builds(
            IRField,
            name=st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ-_0123456789", min_size=1, max_size=20),
            type=st.sampled_from(list(IRFieldType)),
            level=st.integers(min_value=2, max_value=88),
        ),
        min_size=1,
        max_size=3,
    ),
    redefines_target=st.one_of(st.none(), st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ-_", min_size=1, max_size=20)),
    redefines_interpretations=st.lists(interpretation_entry_st, min_size=0, max_size=3),
    occurs_max=st.one_of(st.none(), st.integers(min_value=1, max_value=100)),
    occurs_depending_on=st.one_of(st.none(), st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ-_", min_size=1, max_size=20)),
)


# ---------------------------------------------------------------------------
# Property 2: IRFieldGroup round-trip serialization
# ---------------------------------------------------------------------------

# Feature: authoritative-type-resolution, Property 2: IRFieldGroup round-trip serialization
class TestProperty2IRFieldGroupRoundTrip:
    """
    For any valid IRFieldGroup instance with arbitrary values in the 4 new fields
    (redefines_target, redefines_interpretations, occurs_max, occurs_depending_on),
    serializing via to_dict then deserializing via from_dict shall produce an
    IRFieldGroup with identical values for all four new fields.

    **Validates: Requirements 2.3, 2.4, 14.2**
    """

    @given(ir_field_group=ir_field_group_st)
    @settings(max_examples=100)
    def test_irfieldgroup_round_trip_preserves_new_fields(self, ir_field_group: IRFieldGroup):
        # Wrap the group in an IRRecord so we can use _structure_to_dict
        record = IRRecord(
            name="TEST-RECORD",
            structure=ir_field_group,
            section="WORKING_STORAGE",
            level=1,
        )

        # Serialize: IRRecord.to_dict() -> _structure_to_dict() (group branch)
        record_dict = record.to_dict()
        group_dict = record_dict["structure"]

        # Verify the serialized dict is a group
        assert group_dict["type"] == "group", f"Expected group type, got {group_dict['type']}"

        # Deserialize: IRProgram._create_structure_from_fields()
        # Pass the group dict as a single-element list; since it has children,
        # _create_structure_from_fields will create an IRFieldGroup
        restored = IRProgram._create_structure_from_fields([group_dict])

        # If only one group was passed, _create_structure_from_fields may return
        # the group directly or wrap it — handle both cases
        if isinstance(restored, list):
            restored = restored[0]

        assert isinstance(restored, IRFieldGroup), (
            f"Expected IRFieldGroup, got {type(restored).__name__}"
        )

        # Assert all 4 new fields are identical
        assert restored.redefines_target == ir_field_group.redefines_target, (
            f"redefines_target mismatch: {restored.redefines_target!r} != {ir_field_group.redefines_target!r}"
        )
        assert restored.redefines_interpretations == ir_field_group.redefines_interpretations, (
            f"redefines_interpretations mismatch: {restored.redefines_interpretations!r} != {ir_field_group.redefines_interpretations!r}"
        )
        assert restored.occurs_max == ir_field_group.occurs_max, (
            f"occurs_max mismatch: {restored.occurs_max!r} != {ir_field_group.occurs_max!r}"
        )
        assert restored.occurs_depending_on == ir_field_group.occurs_depending_on, (
            f"occurs_depending_on mismatch: {restored.occurs_depending_on!r} != {ir_field_group.occurs_depending_on!r}"
        )


# ---------------------------------------------------------------------------
# Shared helpers for validation property tests (Properties 3–5)
# ---------------------------------------------------------------------------

from ir_schema.validators import validate_type_resolution_fields


def _make_ir(fields):
    """Build a minimal IR dict with the given field dicts in a single record."""
    return {
        "program_name": "TEST",
        "ir_schema_version": "2.1",
        "data_model": {
            "records": [
                {
                    "name": "TEST-REC",
                    "structure": {
                        "type": "group",
                        "name": "ROOT",
                        "level": 1,
                        "children": fields,
                    },
                }
            ]
        },
    }


def _make_field(**overrides):
    """Build a minimal valid field dict with optional overrides."""
    base = {
        "type": "field",
        "name": "TEST-FIELD",
        "level": 5,
        "java_type": "",
        "resolution_confidence": 0.0,
        "resolution_source": "",
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# Property 3: Validation rejects invalid confidence values
# ---------------------------------------------------------------------------

# Feature: authoritative-type-resolution, Property 3: Validation rejects invalid confidence values
class TestProperty3InvalidConfidenceRejection:
    """
    For any IR field dict where resolution_confidence is a float outside the
    range [0.0, 1.0], calling validate_type_resolution_fields shall raise a
    ValueError.

    **Validates: Requirements 4.2**
    """

    @given(
        bad_confidence=st.one_of(
            st.floats(max_value=-0.001, allow_nan=False, allow_infinity=False),
            st.floats(min_value=1.001, allow_nan=False, allow_infinity=False),
        )
    )
    @settings(max_examples=100)
    def test_out_of_range_confidence_raises_valueerror(self, bad_confidence: float):
        ir = _make_ir([_make_field(resolution_confidence=bad_confidence)])
        with pytest.raises(ValueError, match="resolution_confidence"):
            validate_type_resolution_fields(ir)


# ---------------------------------------------------------------------------
# Property 4: Validation rejects invalid field constraint combinations
# ---------------------------------------------------------------------------

# Strategies for each violation type
_invalid_resolution_source_st = st.text(
    alphabet="abcdefghijklmnopqrstuvwxyz_",
    min_size=1,
    max_size=20,
).filter(lambda s: s not in {"pic_clause", "usage_clause", "naming_heuristic", "manual", ""})

_precision_on_non_bigdecimal_st = st.tuples(
    st.sampled_from(["String", "Integer", "Long", "Double", "byte[]"]),
    st.integers(min_value=1, max_value=31),
)

_scale_without_precision_st = st.integers(min_value=0, max_value=31)

_scale_exceeds_precision_st = st.tuples(
    st.integers(min_value=1, max_value=30),  # precision
    st.integers(min_value=1, max_value=30),  # delta (scale = precision + delta)
)

_invalid_rounding_mode_st = st.text(
    alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ_",
    min_size=1,
    max_size=20,
).filter(lambda s: s not in {
    "HALF_UP", "HALF_DOWN", "HALF_EVEN", "UP", "DOWN", "CEILING", "FLOOR", "UNNECESSARY",
})

_odo_without_max_st = st.text(
    alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ-_",
    min_size=1,
    max_size=20,
)

_occurs_max_below_one_st = st.integers(max_value=0)


# Feature: authoritative-type-resolution, Property 4: Validation rejects invalid field constraint combinations
class TestProperty4InvalidFieldConstraintCombinations:
    """
    For any IR field dict that violates one of the field constraint rules
    (invalid resolution_source, precision on non-BigDecimal, scale without
    precision, scale > precision, invalid rounding_mode, ODO without
    occurs_max, occurs_max < 1), calling validate_type_resolution_fields
    shall raise a ValueError.

    **Validates: Requirements 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9**
    """

    @given(bad_source=_invalid_resolution_source_st)
    @settings(max_examples=100)
    def test_invalid_resolution_source_raises(self, bad_source: str):
        ir = _make_ir([_make_field(resolution_source=bad_source)])
        with pytest.raises(ValueError, match="resolution_source"):
            validate_type_resolution_fields(ir)

    @given(data=_precision_on_non_bigdecimal_st)
    @settings(max_examples=100)
    def test_precision_on_non_bigdecimal_raises(self, data):
        java_type, precision = data
        ir = _make_ir([_make_field(java_type=java_type, java_precision=precision)])
        with pytest.raises(ValueError, match="java_precision"):
            validate_type_resolution_fields(ir)

    @given(scale=_scale_without_precision_st)
    @settings(max_examples=100)
    def test_scale_without_precision_raises(self, scale: int):
        ir = _make_ir([_make_field(java_type="BigDecimal", java_scale=scale)])
        with pytest.raises(ValueError, match="java_scale"):
            validate_type_resolution_fields(ir)

    @given(data=_scale_exceeds_precision_st)
    @settings(max_examples=100)
    def test_scale_exceeds_precision_raises(self, data):
        precision, delta = data
        scale = precision + delta
        ir = _make_ir([_make_field(
            java_type="BigDecimal",
            java_precision=precision,
            java_scale=scale,
        )])
        with pytest.raises(ValueError, match="java_scale"):
            validate_type_resolution_fields(ir)

    @given(bad_mode=_invalid_rounding_mode_st)
    @settings(max_examples=100)
    def test_invalid_rounding_mode_raises(self, bad_mode: str):
        ir = _make_ir([_make_field(rounding_mode=bad_mode)])
        with pytest.raises(ValueError, match="rounding_mode"):
            validate_type_resolution_fields(ir)

    @given(odo_field=_odo_without_max_st)
    @settings(max_examples=100)
    def test_odo_without_occurs_max_raises(self, odo_field: str):
        ir = _make_ir([_make_field(occurs_depending_on=odo_field)])
        with pytest.raises(ValueError, match="occurs_depending_on"):
            validate_type_resolution_fields(ir)

    @given(bad_max=_occurs_max_below_one_st)
    @settings(max_examples=100)
    def test_occurs_max_below_one_raises(self, bad_max: int):
        ir = _make_ir([_make_field(occurs_max=bad_max)])
        with pytest.raises(ValueError, match="occurs_max"):
            validate_type_resolution_fields(ir)


# ---------------------------------------------------------------------------
# Property 5: Validation rejects invalid REDEFINES interpretation entries
# ---------------------------------------------------------------------------

# Strategy: generate interpretation dicts missing 1 or 2 of the 3 required keys
_all_interp_keys = ["interpretation_name", "java_type", "field_layout"]

_incomplete_interp_st = st.one_of(
    # Missing exactly one key (3 variants)
    st.fixed_dictionaries({
        "java_type": st.text(min_size=1, max_size=10),
        "field_layout": st.text(min_size=1, max_size=10),
    }),
    st.fixed_dictionaries({
        "interpretation_name": st.text(min_size=1, max_size=10),
        "field_layout": st.text(min_size=1, max_size=10),
    }),
    st.fixed_dictionaries({
        "interpretation_name": st.text(min_size=1, max_size=10),
        "java_type": st.text(min_size=1, max_size=10),
    }),
    # Missing exactly two keys (3 variants)
    st.fixed_dictionaries({
        "interpretation_name": st.text(min_size=1, max_size=10),
    }),
    st.fixed_dictionaries({
        "java_type": st.text(min_size=1, max_size=10),
    }),
    st.fixed_dictionaries({
        "field_layout": st.text(min_size=1, max_size=10),
    }),
    # Missing all three keys
    st.just({}),
)


# Feature: authoritative-type-resolution, Property 5: Validation rejects invalid REDEFINES interpretation entries
class TestProperty5InvalidRedefinesInterpretationEntries:
    """
    For any IR field dict where redefines_interpretations contains a dict
    missing any of the three required keys (interpretation_name, java_type,
    field_layout), calling validate_type_resolution_fields shall raise a
    ValueError.

    **Validates: Requirements 2.6**
    """

    @given(bad_interp=_incomplete_interp_st)
    @settings(max_examples=100)
    def test_incomplete_interpretation_entry_raises_valueerror(self, bad_interp: dict):
        ir = _make_ir([_make_field(redefines_interpretations=[bad_interp])])
        with pytest.raises(ValueError, match="redefines_interpretations"):
            validate_type_resolution_fields(ir)
