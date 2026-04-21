"""Unit tests for validate_type_resolution_fields() in validators.py.

Verifies all 9 validation rules are enforced correctly.
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest

from ir_schema.validators import (
    validate_type_resolution_fields,
    validate_ir,
    VALID_RESOLUTION_SOURCES,
    VALID_ROUNDING_MODES,
    REQUIRED_INTERP_KEYS,
)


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


class TestValidFieldsPass:
    """Valid fields should not raise."""

    def test_default_field_passes(self):
        ir = _make_ir([_make_field()])
        validate_type_resolution_fields(ir)  # no error

    def test_fully_populated_bigdecimal_passes(self):
        ir = _make_ir([_make_field(
            java_type="BigDecimal",
            java_precision=10,
            java_scale=2,
            rounding_mode="HALF_UP",
            resolution_source="usage_clause",
            resolution_confidence=1.0,
        )])
        validate_type_resolution_fields(ir)

    def test_valid_occurs_passes(self):
        ir = _make_ir([_make_field(
            occurs_max=5,
            occurs_depending_on="WS-COUNT",
        )])
        validate_type_resolution_fields(ir)

    def test_valid_redefines_interpretations_passes(self):
        ir = _make_ir([_make_field(
            redefines_interpretations=[
                {"interpretation_name": "AsDate", "java_type": "LocalDate", "field_layout": "PIC X(8)"},
            ],
        )])
        validate_type_resolution_fields(ir)

    def test_empty_records_passes(self):
        ir = {"program_name": "T", "ir_schema_version": "2.1", "data_model": {"records": []}}
        validate_type_resolution_fields(ir)


class TestRule1ConfidenceRange:
    """Rule 1: resolution_confidence must be in [0.0, 1.0]."""

    def test_negative_confidence_rejected(self):
        ir = _make_ir([_make_field(resolution_confidence=-0.1)])
        with pytest.raises(ValueError, match="resolution_confidence"):
            validate_type_resolution_fields(ir)

    def test_above_one_confidence_rejected(self):
        ir = _make_ir([_make_field(resolution_confidence=1.01)])
        with pytest.raises(ValueError, match="resolution_confidence"):
            validate_type_resolution_fields(ir)

    def test_boundary_zero_passes(self):
        ir = _make_ir([_make_field(resolution_confidence=0.0)])
        validate_type_resolution_fields(ir)

    def test_boundary_one_passes(self):
        ir = _make_ir([_make_field(resolution_confidence=1.0)])
        validate_type_resolution_fields(ir)


class TestRule2ResolutionSourceEnum:
    """Rule 2: resolution_source must be in VALID_RESOLUTION_SOURCES."""

    def test_invalid_source_rejected(self):
        ir = _make_ir([_make_field(resolution_source="magic")])
        with pytest.raises(ValueError, match="resolution_source"):
            validate_type_resolution_fields(ir)

    def test_all_valid_sources_pass(self):
        for src in VALID_RESOLUTION_SOURCES:
            ir = _make_ir([_make_field(resolution_source=src)])
            validate_type_resolution_fields(ir)


class TestRule3PrecisionRequiresBigDecimal:
    """Rule 3: java_precision set but java_type != BigDecimal → ValueError."""

    def test_precision_on_string_rejected(self):
        ir = _make_ir([_make_field(java_type="String", java_precision=5)])
        with pytest.raises(ValueError, match="java_precision"):
            validate_type_resolution_fields(ir)

    def test_precision_on_bigdecimal_passes(self):
        ir = _make_ir([_make_field(java_type="BigDecimal", java_precision=5)])
        validate_type_resolution_fields(ir)


class TestRule4ScaleRequiresPrecision:
    """Rule 4: java_scale set but java_precision is None → ValueError."""

    def test_scale_without_precision_rejected(self):
        ir = _make_ir([_make_field(java_type="BigDecimal", java_scale=2)])
        with pytest.raises(ValueError, match="java_scale.*java_precision"):
            validate_type_resolution_fields(ir)


class TestRule5ScaleLePrecision:
    """Rule 5: java_scale > java_precision → ValueError."""

    def test_scale_exceeds_precision_rejected(self):
        ir = _make_ir([_make_field(
            java_type="BigDecimal", java_precision=3, java_scale=5,
        )])
        with pytest.raises(ValueError, match="java_scale.*java_precision"):
            validate_type_resolution_fields(ir)

    def test_scale_equals_precision_passes(self):
        ir = _make_ir([_make_field(
            java_type="BigDecimal", java_precision=5, java_scale=5,
        )])
        validate_type_resolution_fields(ir)


class TestRule6RoundingModeEnum:
    """Rule 6: rounding_mode not in VALID_ROUNDING_MODES → ValueError."""

    def test_invalid_rounding_mode_rejected(self):
        ir = _make_ir([_make_field(rounding_mode="ROUND_UP")])
        with pytest.raises(ValueError, match="rounding_mode"):
            validate_type_resolution_fields(ir)

    def test_none_rounding_mode_passes(self):
        ir = _make_ir([_make_field(rounding_mode=None)])
        validate_type_resolution_fields(ir)

    def test_all_valid_rounding_modes_pass(self):
        for mode in VALID_ROUNDING_MODES:
            ir = _make_ir([_make_field(rounding_mode=mode)])
            validate_type_resolution_fields(ir)


class TestRule7ODORequiresMax:
    """Rule 7: occurs_depending_on set but occurs_max is None → ValueError."""

    def test_odo_without_max_rejected(self):
        ir = _make_ir([_make_field(occurs_depending_on="WS-COUNT")])
        with pytest.raises(ValueError, match="occurs_depending_on.*occurs_max"):
            validate_type_resolution_fields(ir)


class TestRule8OccursMaxGe1:
    """Rule 8: occurs_max < 1 → ValueError."""

    def test_zero_occurs_max_rejected(self):
        ir = _make_ir([_make_field(occurs_max=0)])
        with pytest.raises(ValueError, match="occurs_max"):
            validate_type_resolution_fields(ir)

    def test_negative_occurs_max_rejected(self):
        ir = _make_ir([_make_field(occurs_max=-1)])
        with pytest.raises(ValueError, match="occurs_max"):
            validate_type_resolution_fields(ir)

    def test_one_occurs_max_passes(self):
        ir = _make_ir([_make_field(occurs_max=1)])
        validate_type_resolution_fields(ir)


class TestRule9RedefinesInterpKeys:
    """Rule 9: redefines_interpretations entries must have REQUIRED_INTERP_KEYS."""

    def test_missing_interpretation_name_rejected(self):
        ir = _make_ir([_make_field(
            redefines_interpretations=[{"java_type": "String", "field_layout": "PIC X(5)"}],
        )])
        with pytest.raises(ValueError, match="redefines_interpretations"):
            validate_type_resolution_fields(ir)

    def test_missing_java_type_rejected(self):
        ir = _make_ir([_make_field(
            redefines_interpretations=[{"interpretation_name": "AsStr", "field_layout": "PIC X(5)"}],
        )])
        with pytest.raises(ValueError, match="redefines_interpretations"):
            validate_type_resolution_fields(ir)

    def test_missing_field_layout_rejected(self):
        ir = _make_ir([_make_field(
            redefines_interpretations=[{"interpretation_name": "AsStr", "java_type": "String"}],
        )])
        with pytest.raises(ValueError, match="redefines_interpretations"):
            validate_type_resolution_fields(ir)

    def test_empty_dict_rejected(self):
        ir = _make_ir([_make_field(redefines_interpretations=[{}])])
        with pytest.raises(ValueError, match="redefines_interpretations"):
            validate_type_resolution_fields(ir)


class TestWiringIntoValidateIr:
    """validate_type_resolution_fields is called from validate_ir."""

    def test_validate_ir_catches_invalid_confidence(self):
        ir = _make_ir([_make_field(resolution_confidence=2.0)])
        with pytest.raises(ValueError, match="resolution_confidence"):
            validate_ir(ir)

    def test_validate_ir_passes_valid_fields(self):
        ir = _make_ir([_make_field()])
        validate_ir(ir)  # no error


class TestNestedGroupValidation:
    """Validation recurses into nested groups."""

    def test_invalid_field_in_nested_group_rejected(self):
        ir = _make_ir([{
            "type": "group",
            "name": "OUTER",
            "level": 1,
            "children": [
                _make_field(name="INNER-FIELD", resolution_confidence=5.0),
            ],
        }])
        with pytest.raises(ValueError, match="resolution_confidence"):
            validate_type_resolution_fields(ir)
