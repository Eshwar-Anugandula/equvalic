"""Tests for IR-driven service method fidelity helpers (Phase B) and report keys (Phase C)."""

from core.generator import ConversionEngine
from core.ir_paragraph_fidelity import (
    build_ir_fidelity_retry_supplement,
    count_if_statements_in_paragraph,
    count_move_set_in_paragraph,
    should_retry_for_ir_fidelity,
)


def test_count_nested_if():
    statements = [
        {
            "stype": "IF",
            "data": {
                "condition": "X = 1",
                "then_statements": [{"stype": "MOVE", "data": {"source": "A"}}],
                "else_statements": [
                    {
                        "stype": "IF",
                        "data": {
                            "condition": "X = 2",
                            "then_statements": [],
                            "else_statements": [],
                        },
                    }
                ],
            },
        }
    ]
    assert count_if_statements_in_paragraph(statements) == 2


def test_should_retry_detects_noop_and_empty_if():
    stmts = [
        {
            "stype": "IF",
            "data": {
                "condition": "LS-ACCOUNT-NUMBER = 1",
                "then_statements": [{"stype": "MOVE", "data": {"source": "1"}}],
                "else_statements": [],
            },
        }
    ]
    assert should_retry_for_ir_fidelity("// Intentionally no-op", stmts)
    assert should_retry_for_ir_fidelity("if (x == 1L) { }", stmts)
    assert should_retry_for_ir_fidelity("if (x == 1L) { // fixme }", stmts)
    assert not should_retry_for_ir_fidelity("if (x == 1L) { ctx.setY(1); }", stmts)


def test_should_not_retry_without_if_in_ir():
    stmts = [{"stype": "MOVE", "data": {"source": "1"}}]
    assert not should_retry_for_ir_fidelity("Intentionally no-op", stmts)


def test_should_retry_cobol_ir_placeholder_comment():
    stmts = [
        {
            "stype": "IF",
            "data": {
                "condition": "LS = 1",
                "then_statements": [{"stype": "MOVE", "data": {"source": "1"}}],
                "else_statements": [],
            },
        }
    ]
    java = """if (x == 1L) {
        // COBOL IR provided only the IF condition; no subsequent statements were specified.
    }"""
    assert should_retry_for_ir_fidelity(java, stmts)


def test_should_retry_insufficient_ctx_setters_vs_ir_moves():
    stmts = [
        {
            "stype": "IF",
            "data": {
                "condition": "A",
                "then_statements": [
                    {"stype": "MOVE", "data": {"source": "1"}},
                    {"stype": "MOVE", "data": {"source": "2"}},
                    {"stype": "SET", "data": {"raw": "X TO TRUE"}},
                ],
                "else_statements": [],
            },
        }
    ]
    assert count_move_set_in_paragraph(stmts) >= 2
    assert should_retry_for_ir_fidelity("if (true) { int x = 1; }", stmts)


def test_conversion_report_ir_program_keys_merges_manifest():
    stub = type("StubGen", (), {})()
    stub.ir_files = {"ZZ": {}, "MAINPROG": {}}
    stub.manifest = {
        "programs": [
            {"name": "BALQUERY", "type": "SUBPROGRAM"},
            {"name": "IGNORE", "type": "COPYBOOK"},
        ]
    }
    keys = ConversionEngine._conversion_report_ir_program_keys(stub)
    assert keys == ["BALQUERY", "MAINPROG", "ZZ"]


def test_supplement_contains_paragraph_and_structure():
    stmts = [
        {
            "stype": "IF",
            "data": {
                "condition": "LS-ACCOUNT-NUMBER = 123",
                "then_statements": [{"stype": "MOVE", "data": {"source": "JOHN"}}],
                "else_statements": [],
            },
        }
    ]
    s = build_ir_fidelity_retry_supplement("RETRIEVE-ACCOUNT-DATA", stmts)
    assert "RETRIEVE-ACCOUNT-DATA" in s
    assert "LS-ACCOUNT-NUMBER = 123" in s
    assert "MOVE JOHN" in s
