"""Tests for IR semantic tag enrichment and EVR merge."""

from __future__ import annotations

from shared.semantic_tags import (
    enrich_ir_fields_inplace,
    format_tags_for_prompt,
    infer_semantic_tags,
    java_hint_for_tags,
)
from core.enhanced_variable_registry import CobolTypeInfo, EnhancedVariableRegistry, FieldTypeMapping


def test_infer_semantic_tags_money_from_pic_and_name():
    field = {
        "name": "WS-TOTAL-AMT",
        "pic": "9(7)V99",
        "java_name": "wsTotalAmt",
    }
    tags = infer_semantic_tags(field)
    assert "money" in tags


def test_enrich_ir_fields_inplace_sets_semantic_tags():
    ir_data = {
        "data_model": {
            "records": [
                {
                    "name": "R",
                    "fields": [
                        {
                            "name": "ORDER-DATE",
                            "pic": "X(10)",
                            "java_name": "orderDate",
                        }
                    ],
                }
            ]
        }
    }
    enrich_ir_fields_inplace(ir_data)
    leaf = ir_data["data_model"]["records"][0]["fields"][0]
    assert "semantic_tags" in leaf
    assert "date" in leaf["semantic_tags"]


def test_apply_semantic_tags_from_ir_merges_into_evr():
    ir_data = {
        "data_model": {
            "records": [
                {
                    "name": "R",
                    "fields": [
                        {
                            "name": "CUST-BAL",
                            "java_name": "custBal",
                            "pic": "9(5)V99",
                            "semantic_tags": ["money"],
                        }
                    ],
                }
            ]
        }
    }
    enrich_ir_fields_inplace(ir_data)
    cobol = CobolTypeInfo(
        pic_clause="9(5)V99",
        usage="DISPLAY",
        purpose="DATA",
        java_type="BigDecimal",
        dao_parsing_type="String",
        conversion_needed=True,
    )
    reg = EnhancedVariableRegistry()
    reg.field_type_mappings["custBal"] = FieldTypeMapping(
        cobol_name="CUST-BAL",
        cobol_type_info=cobol,
        domain_type="java.math.BigDecimal",
        dao_parsing_type="String",
        getter_return_type="java.math.BigDecimal",
        setter_parameter_type="java.math.BigDecimal",
    )
    reg.apply_semantic_tags_from_ir(ir_data)
    assert reg.get_semantic_tags("custBal") == ["money"]
    assert reg.get_field_type("custBal") == "java.math.BigDecimal"


def test_format_hints_for_prompt():
    assert "#money" in format_tags_for_prompt(["money"])
    h = java_hint_for_tags(["money", "date"])
    assert "BigDecimal" in h
    assert "LocalDate" in h
