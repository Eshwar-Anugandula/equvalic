"""Unit tests for IREnricher.resolve_types() — Task 5.1

Tests PIC clause resolution, USAGE clause resolution, and fallback logic.
"""
import pytest
import sys
import os

# Add parent paths so imports resolve
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.ir_enricher import IREnricher


def _make_ir(fields):
    """Build a minimal IR program dict with one record containing the given field dicts."""
    children = []
    for f in fields:
        child = {
            "type": "field",
            "name": f.get("name", "TEST-FIELD"),
            "level": f.get("level", 5),
            "pic": f.get("pic"),
            "usage": f.get("usage"),
        }
        children.append(child)
    return {
        "program_name": "TEST",
        "data_model": {
            "records": [
                {
                    "name": "WS-RECORD",
                    "structure": {
                        "type": "group",
                        "name": "WS-RECORD",
                        "level": 1,
                        "children": children,
                    },
                }
            ]
        },
    }


class TestPICClauseResolution:
    """Req 5.1–5.5: PIC clause → Java type mapping."""

    def test_pic_x_maps_to_string(self):
        ir = _make_ir([{"name": "WS-NAME", "pic": "X(20)"}])
        enricher = IREnricher()
        enricher.resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "String"
        assert fd["resolution_source"] == "pic_clause"
        assert fd["resolution_confidence"] == 1.0

    def test_pic_9_le9_maps_to_integer(self):
        ir = _make_ir([{"name": "WS-COUNT", "pic": "9(5)"}])
        enricher = IREnricher()
        enricher.resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "Integer"
        assert fd["resolution_source"] == "pic_clause"
        assert fd["resolution_confidence"] == 1.0

    def test_pic_9_gt9_maps_to_long(self):
        ir = _make_ir([{"name": "WS-BIG", "pic": "9(12)"}])
        enricher = IREnricher()
        enricher.resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "Long"

    def test_pic_9_exactly_9_maps_to_integer(self):
        ir = _make_ir([{"name": "WS-NINE", "pic": "9(9)"}])
        enricher = IREnricher()
        enricher.resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "Integer"

    def test_pic_with_v_maps_to_bigdecimal(self):
        ir = _make_ir([{"name": "WS-AMT", "pic": "9(5)V99"}])
        enricher = IREnricher()
        enricher.resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "BigDecimal"
        assert fd["java_precision"] == 7  # 5 + 2
        assert fd["java_scale"] == 2
        assert fd["resolution_source"] == "pic_clause"
        assert fd["resolution_confidence"] == 1.0

    def test_pic_s9_le9_maps_to_integer(self):
        ir = _make_ir([{"name": "WS-SIGNED", "pic": "S9(4)"}])
        enricher = IREnricher()
        enricher.resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "Integer"
        assert fd["resolution_source"] == "pic_clause"

    def test_pic_s9_gt9_maps_to_long(self):
        ir = _make_ir([{"name": "WS-SIGNED-BIG", "pic": "S9(15)"}])
        enricher = IREnricher()
        enricher.resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "Long"

    def test_pic_s9v_maps_to_bigdecimal(self):
        ir = _make_ir([{"name": "WS-SIGNED-DEC", "pic": "S9(5)V9(2)"}])
        enricher = IREnricher()
        enricher.resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "BigDecimal"
        assert fd["java_precision"] == 7
        assert fd["java_scale"] == 2


class TestUSAGEClauseResolution:
    """Req 5.6, 5.9–5.13: USAGE clause → Java type mapping."""

    def test_comp3_maps_to_bigdecimal(self):
        ir = _make_ir([{"name": "WS-PACKED", "pic": "S9(7)V99", "usage": "COMP-3"}])
        enricher = IREnricher()
        enricher.resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "BigDecimal"
        assert fd["java_precision"] == 9
        assert fd["java_scale"] == 2
        assert fd["rounding_mode"] == "HALF_UP"
        assert fd["resolution_source"] == "usage_clause"
        assert fd["resolution_confidence"] == 1.0

    def test_comp_le9_maps_to_integer(self):
        ir = _make_ir([{"name": "WS-BIN", "pic": "S9(4)", "usage": "COMP"}])
        enricher = IREnricher()
        enricher.resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "Integer"
        assert fd["resolution_source"] == "usage_clause"

    def test_comp4_gt9_maps_to_long(self):
        ir = _make_ir([{"name": "WS-BIN-BIG", "pic": "S9(18)", "usage": "COMP-4"}])
        enricher = IREnricher()
        enricher.resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "Long"

    def test_comp5_le9_maps_to_integer(self):
        ir = _make_ir([{"name": "WS-NAT", "pic": "9(5)", "usage": "COMP-5"}])
        enricher = IREnricher()
        enricher.resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "Integer"

    def test_comp2_maps_to_double(self):
        ir = _make_ir([{"name": "WS-FLOAT", "usage": "COMP-2"}])
        enricher = IREnricher()
        enricher.resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "Double"
        assert fd["resolution_source"] == "usage_clause"
        assert fd["resolution_confidence"] == 0.8

    def test_computational3_synonym(self):
        ir = _make_ir([{"name": "WS-P", "pic": "9(5)V99", "usage": "COMPUTATIONAL-3"}])
        enricher = IREnricher()
        enricher.resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "BigDecimal"


class TestFallbackResolution:
    """Req 5.7: No PIC + no USAGE → String, naming_heuristic, 0.7."""

    def test_no_pic_no_usage_fallback(self):
        ir = _make_ir([{"name": "WS-FILLER"}])
        enricher = IREnricher()
        enricher.resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "String"
        assert fd["resolution_source"] == "naming_heuristic"
        assert fd["resolution_confidence"] == 0.7


class TestAllFieldsResolved:
    """Req 5.8: Every IRField gets resolved."""

    def test_all_fields_resolved(self):
        ir = _make_ir([
            {"name": "F1", "pic": "X(10)"},
            {"name": "F2", "pic": "9(5)"},
            {"name": "F3", "usage": "COMP-2"},
            {"name": "F4"},  # fallback
        ])
        enricher = IREnricher()
        enricher.resolve_types(ir)
        for child in ir["data_model"]["records"][0]["structure"]["children"]:
            assert child["java_type"] != "", f"Field {child['name']} has empty java_type"
            assert child["resolution_source"] != "", f"Field {child['name']} has empty resolution_source"


class TestParsePicClause:
    """Unit tests for the _parse_pic_clause helper."""

    def test_simple_x(self):
        info = IREnricher._parse_pic_clause("X(10)")
        assert info["has_x"] is True
        assert info["has_9"] is False

    def test_simple_9(self):
        info = IREnricher._parse_pic_clause("9(5)")
        assert info["total_digits"] == 5
        assert info["has_v"] is False

    def test_signed_decimal(self):
        info = IREnricher._parse_pic_clause("S9(5)V9(2)")
        assert info["has_s"] is True
        assert info["has_v"] is True
        assert info["total_digits"] == 7
        assert info["digits_after_v"] == 2

    def test_no_parentheses(self):
        info = IREnricher._parse_pic_clause("999V99")
        assert info["total_digits"] == 5
        assert info["digits_after_v"] == 2

    def test_empty_pic(self):
        info = IREnricher._parse_pic_clause("")
        assert info["has_x"] is False
        assert info["total_digits"] == 0

    def test_none_pic(self):
        info = IREnricher._parse_pic_clause(None)
        assert info["has_x"] is False
        assert info["total_digits"] == 0
