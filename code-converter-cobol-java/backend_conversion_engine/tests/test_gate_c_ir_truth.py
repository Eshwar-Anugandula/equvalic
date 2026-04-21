"""Unit tests for Gate C IR java field truth (Phase 8)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.gate_c.ir_java_type_truth import (
    build_java_field_truth_from_ir,
    merge_java_field_truth_for_all_programs,
    resolve_type_conflict,
)


def test_pic_numeric_maps_to_integer_or_long():
    ir = {
        "data_division": {
            "working_storage": [
                {"name": "WS-COUNT", "pic": "9(5)"},
                {"name": "WS-BIG", "pic": "S9(13)V99"},
            ]
        }
    }
    truth = build_java_field_truth_from_ir(ir)
    assert "wsCount" in truth or "wscount" in {k.lower(): k for k in truth}
    # NamingUtils produces wsCount from WS-COUNT
    assert truth.get("wsCount") == "Integer"
    assert truth.get("wsBig") == "java.math.BigDecimal"


def test_merge_conflict_prefers_wider_numeric():
    a = merge_java_field_truth_for_all_programs({
        "P1": {"data_division": {"working_storage": [{"name": "X", "pic": "X(5)"}]}},
        "P2": {"data_division": {"working_storage": [{"name": "X", "pic": "9(7)"}]}},
    })
    assert resolve_type_conflict("String", "Integer") == "Integer"


def test_merge_java_field_truth_for_all_programs():
    ir_files = {
        "A": {"data_division": {"working_storage": [{"name": "SHARED-F", "pic": "9(3)"}]}},
    }
    m = merge_java_field_truth_for_all_programs(ir_files)
    assert m.get("sharedF") == "Integer"
