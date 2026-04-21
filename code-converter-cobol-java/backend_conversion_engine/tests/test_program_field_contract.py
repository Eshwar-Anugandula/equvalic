"""Program field contract: ProgramContext and variable mapping share one IR walk."""

from utils.program_field_contract import (
    build_program_context_fields,
    fields_to_variable_mapping,
    ir_has_sql_statements,
    ir_has_ws_or_linkage_records,
)


def _minimal_ir_with_ws_record():
    return {
        "data_model": {
            "records": [
                {
                    "name": "WS-ROOT",
                    "metadata": {"section": "WORKING-STORAGE"},
                    "fields": [
                        {
                            "name": "WS-CUSTOMER-ID",
                            "pic": "9(5)",
                            "level": 5,
                        },
                        {
                            "name": "WS-FLAG",
                            "pic": "X(1)",
                            "level": 5,
                        },
                    ],
                }
            ]
        }
    }


def test_build_fields_matches_flat_ws_fields():
    ir = _minimal_ir_with_ws_record()
    fields = build_program_context_fields(ir)
    by_cobol = {f["cobol_name"]: f for f in fields}
    assert "WS-CUSTOMER-ID" in by_cobol
    assert by_cobol["WS-CUSTOMER-ID"]["name"] == "wsCustomerId"
    assert "WS-FLAG" in by_cobol
    assert by_cobol["WS-FLAG"]["name"] == "wsFlag"


def test_variable_mapping_matches_context_field_names():
    ir = _minimal_ir_with_ws_record()
    fields = build_program_context_fields(ir)
    by_cobol = {f["cobol_name"]: f for f in fields}
    mapping = fields_to_variable_mapping(fields)
    assert mapping["WS-CUSTOMER-ID"]["java_name"] == "wsCustomerId"
    assert mapping["WS-CUSTOMER-ID"]["type"] == by_cobol["WS-CUSTOMER-ID"]["type"]
    assert mapping["WS-FLAG"]["java_name"] == "wsFlag"


def test_sql_fields_and_cursor_aliases_when_sql_in_ir():
    ir = _minimal_ir_with_ws_record()
    ir["control_flow"] = {
        "paragraphs": [
            {
                "name": "P1",
                "statements": [
                    {
                        "stype": "SQL",
                        "data": {
                            "sql_type": "DECLARE",
                            "original_sql": "DECLARE C1 CURSOR FOR SELECT * FROM ORDERS_MASTER",
                            "parsed_sql": {"tables": ["ORDERS_MASTER"]},
                        },
                    }
                ],
            }
        ]
    }
    assert ir_has_sql_statements(ir) is True
    fields = build_program_context_fields(ir)
    names = {f["name"] for f in fields}
    assert "sqlCode" in names
    assert "sqlerrmc" in names
    mapping = fields_to_variable_mapping(fields)
    assert mapping["SQLCODE"]["java_name"] == "sqlCode"
    # Cursor list field + RESULTS/ROWS aliases (Java field name ends with Rows)
    list_entries = [m for m in mapping.values() if m["type"].startswith("java.util.List")]
    assert list_entries
    assert all(e["java_name"].endswith("Rows") for e in list_entries)
    results_keys = [k for k in mapping if k.endswith("-RESULTS")]
    assert results_keys
    base = results_keys[0][: -len("-RESULTS")]
    assert f"{base}-ROWS" in mapping
    assert mapping[results_keys[0]]["java_name"] == mapping[f"{base}-ROWS"]["java_name"]


def test_nested_ws_fields_are_included():
    """Nested group items appear as elementary leaves (same walk as EVR recursion)."""
    ir = {
        "data_model": {
            "records": [
                {
                    "name": "WS-ROOT",
                    "metadata": {"section": "WORKING-STORAGE"},
                    "fields": [
                        {
                            "name": "WS-GROUP",
                            "type": "GROUP",
                            "level": 1,
                            "fields": [
                                {
                                    "name": "WS-NESTED-ID",
                                    "pic": "9(3)",
                                    "level": 5,
                                },
                            ],
                        },
                    ],
                }
            ]
        }
    }
    assert ir_has_ws_or_linkage_records(ir) is True
    fields = build_program_context_fields(ir)
    names = {f["cobol_name"] for f in fields}
    assert "WS-NESTED-ID" in names
    assert "WS-GROUP" not in names


def test_file_section_records_excluded():
    ir = {
        "data_model": {
            "records": [
                {
                    "name": "FD-REC",
                    "metadata": {"section": "FILE"},
                    "fields": [{"name": "SHOULD-NOT-APPEAR", "pic": "X(1)", "level": 5}],
                },
                {
                    "name": "WS-ONLY",
                    "metadata": {"section": "WORKING-STORAGE"},
                    "fields": [{"name": "WS-A", "pic": "X(1)", "level": 5}],
                },
            ]
        }
    }
    fields = build_program_context_fields(ir)
    assert len(fields) == 1
    assert fields[0]["cobol_name"] == "WS-A"
