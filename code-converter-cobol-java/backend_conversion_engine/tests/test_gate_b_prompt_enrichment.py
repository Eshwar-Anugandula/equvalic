"""Tests for Gate B Phase 5 prompt enrichment helpers."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.gate_b_prompt_enrichment import (
    build_entity_field_catalog,
    build_callee_service_signatures,
)


def test_build_entity_field_catalog_merges_sql_and_file_section():
    fs = [{"name": "Cust", "fields": [{"name": "X", "java_name": "x", "java_type": "String"}]}]
    sql = [{
        "class_name": "Orders",
        "table_name": "ORDERS",
        "columns": [{"java_name": "orderId", "name": "ORDER_ID", "type": "Long"}],
    }]
    cat = build_entity_field_catalog(fs, sql)
    assert len(cat) == 2
    assert any(c["entity_class"] == "Cust" for c in cat)
    ord_block = next(c for c in cat if c["entity_class"] == "Orders")
    assert ord_block["fields"][0]["java_type"] == "Long"


def test_build_callee_service_signatures_uses_blueprint():
    bp = {
        "PROG_B": {
            "services": [{
                "methods": [
                    {
                        "name": "runMain",
                        "return_type": "void",
                        "parameters": [],
                        "mapped_from_paragraph": "MAIN",
                    }
                ]
            }]
        }
    }

    def resolve(sc: str):
        if sc == "ProgBService":
            return "PROG_B"
        return None

    out = build_callee_service_signatures(["ProgBService"], bp, resolve)
    assert len(out) == 1
    assert out[0]["resolved"] is True
    assert out[0]["methods"][0]["name"] == "runMain"


def test_build_callee_unresolved_when_no_program_match():
    out = build_callee_service_signatures(["UnknownService"], {}, lambda s: None)
    assert out[0]["resolved"] is False
