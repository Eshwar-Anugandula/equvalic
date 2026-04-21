"""Tests for Gate D.5 PERFORM inlining detection.

Validates REQ-5.1 through REQ-5.6 and REQ-6.1, REQ-6.2:
- 1-statement paragraph inlined when setter found in Java AST
- 4-statement paragraph flagged as MISSING_PERFORM_LOOP (size gate)
- Partial inlining detected as MISSING_PERFORM_CONTENT
- EXEC CICS paragraph never accepted as inlined
- COBOL field to camelCase setter conversion
"""

from __future__ import annotations

import pytest

try:
    import tree_sitter_java
    from tree_sitter import Language, Parser
    _TS_AVAILABLE = True
except ImportError:
    _TS_AVAILABLE = False

from backend_conversion_engine.core.structural_completeness_checker import (
    DefectType,
    _check_perform_inlining,
    _cobol_field_to_setter,
)

pytestmark = pytest.mark.skipif(not _TS_AVAILABLE, reason="tree-sitter-java not installed")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_method_body(java_code: str):
    """Parse Java source and return the method body node of the first method."""
    import tree_sitter_java as _tsjava
    from tree_sitter import Language as _Lang, Parser as _P

    lang = _Lang(_tsjava.language(), "java")
    parser = _P()
    parser.set_language(lang)
    source_bytes = java_code.encode("utf-8")
    tree = parser.parse(source_bytes)

    def _find(node, type_name):
        if node.type == type_name:
            return node
        for child in node.children:
            result = _find(child, type_name)
            if result:
                return result
        return None

    md = _find(tree.root_node, "method_declaration")
    assert md is not None, "No method_declaration found in test code"
    body = md.child_by_field_name("body")
    assert body is not None, "No body found on method_declaration"
    return body


# ---------------------------------------------------------------------------
# _cobol_field_to_setter tests
# ---------------------------------------------------------------------------

class TestCobolFieldToSetter:
    """Validates the COBOL field name to Java setter conversion rule (REQ-5.3)."""

    def test_ws_field_a(self):
        assert _cobol_field_to_setter("WS-FIELD-A") == "setWsFieldA"

    def test_ws_account_number(self):
        assert _cobol_field_to_setter("WS-ACCOUNT-NUMBER") == "setWsAccountNumber"

    def test_ws_field_b(self):
        assert _cobol_field_to_setter("WS-FIELD-B") == "setWsFieldB"

    def test_no_prefix(self):
        assert _cobol_field_to_setter("FIELD-NAME") == "setFieldName"

    def test_single_part(self):
        assert _cobol_field_to_setter("AMOUNT") == "setAmount"


# ---------------------------------------------------------------------------
# _check_perform_inlining tests
# ---------------------------------------------------------------------------

class TestPerformInlining1StatementInlined:
    """REQ-5.2, REQ-5.4: 1-statement paragraph inlined when setter found."""

    def test_single_move_inlined(self):
        """A paragraph with 1 MOVE statement whose setter is found in Java -> inlined."""
        ir_paragraph = {
            "name": "SET-FIELD-B",
            "statements": [
                {"stmt_type": "MOVE", "target": "WS-FIELD-B"},
            ],
        }
        java_code = """\
public class Service {
    public void processAccount(Context ctx) {
        ctx.setWsFieldB("value");
    }
}
"""
        body = _parse_method_body(java_code)
        is_inlined, defect = _check_perform_inlining(ir_paragraph, body, "processAccount")
        assert is_inlined is True
        assert defect is None


class TestPerformInlining4StatementFlagged:
    """REQ-5.1: 4-statement paragraph flagged as MISSING_PERFORM_LOOP."""

    def test_four_statements_flagged(self):
        """A paragraph with 4 statements exceeds the 3-statement limit -> MISSING_PERFORM_LOOP."""
        ir_paragraph = {
            "name": "LARGE-PARA",
            "statements": [
                {"stmt_type": "MOVE", "target": "WS-FIELD-A"},
                {"stmt_type": "MOVE", "target": "WS-FIELD-B"},
                {"stmt_type": "MOVE", "target": "WS-FIELD-C"},
                {"stmt_type": "MOVE", "target": "WS-FIELD-D"},
            ],
        }
        java_code = """\
public class Service {
    public void processAccount(Context ctx) {
        ctx.setWsFieldA("a");
        ctx.setWsFieldB("b");
        ctx.setWsFieldC("c");
        ctx.setWsFieldD("d");
    }
}
"""
        body = _parse_method_body(java_code)
        is_inlined, defect = _check_perform_inlining(ir_paragraph, body, "processAccount")
        assert is_inlined is False
        assert defect == DefectType.MISSING_PERFORM_LOOP.value


class TestPerformInliningPartial:
    """REQ-5.5, REQ-6.2: Partial inlining detected as MISSING_PERFORM_CONTENT."""

    def test_partial_inlining_detected(self):
        """2 MOVE statements, only 1 setter found -> MISSING_PERFORM_CONTENT."""
        ir_paragraph = {
            "name": "SET-FIELDS",
            "statements": [
                {"stmt_type": "MOVE", "target": "WS-FIELD-A"},
                {"stmt_type": "MOVE", "target": "WS-FIELD-B"},
            ],
        }
        # Only setWsFieldA present, setWsFieldB missing
        java_code = """\
public class Service {
    public void processAccount(Context ctx) {
        ctx.setWsFieldA("value");
    }
}
"""
        body = _parse_method_body(java_code)
        is_inlined, defect = _check_perform_inlining(ir_paragraph, body, "processAccount")
        assert is_inlined is False
        assert defect == DefectType.MISSING_PERFORM_CONTENT.value


class TestExecCicsNeverInlined:
    """REQ-5.6, Design S4.4: EXEC CICS paragraph never accepted as inlined."""

    def test_exec_cics_single_statement_not_inlined(self):
        """Even a 1-statement EXEC CICS paragraph is NEVER inlined."""
        ir_paragraph = {
            "name": "CICS-READ",
            "statements": [
                {"stmt_type": "EXEC_CICS", "command": "READ"},
            ],
        }
        java_code = """\
public class Service {
    public void processAccount(Context ctx) {
        accountRepository.findById(ctx.getAccountId());
    }
}
"""
        body = _parse_method_body(java_code)
        is_inlined, defect = _check_perform_inlining(ir_paragraph, body, "processAccount")
        assert is_inlined is False
        assert defect == DefectType.MISSING_PERFORM_LOOP.value

    def test_exec_cics_mixed_with_move_not_inlined(self):
        """A paragraph with EXEC CICS + MOVE is never inlined, even if MOVE setter found."""
        ir_paragraph = {
            "name": "CICS-AND-MOVE",
            "statements": [
                {"stmt_type": "EXEC_CICS", "command": "READ"},
                {"stmt_type": "MOVE", "target": "WS-FIELD-A"},
            ],
        }
        java_code = """\
public class Service {
    public void processAccount(Context ctx) {
        accountRepository.findById(ctx.getAccountId());
        ctx.setWsFieldA("value");
    }
}
"""
        body = _parse_method_body(java_code)
        is_inlined, defect = _check_perform_inlining(ir_paragraph, body, "processAccount")
        assert is_inlined is False
        assert defect == DefectType.MISSING_PERFORM_LOOP.value


class TestPerformInliningEdgeCases:
    """Additional edge cases for PERFORM inlining detection."""

    def test_no_signatures_treated_as_inlined(self):
        """A paragraph with only IGNORE-type statements (e.g., DISPLAY) -> inlined."""
        ir_paragraph = {
            "name": "DISPLAY-PARA",
            "statements": [
                {"stmt_type": "DISPLAY"},
            ],
        }
        java_code = """\
public class Service {
    public void processAccount(Context ctx) {
        System.out.println("hello");
    }
}
"""
        body = _parse_method_body(java_code)
        is_inlined, defect = _check_perform_inlining(ir_paragraph, body, "processAccount")
        assert is_inlined is True
        assert defect is None

    def test_exec_sql_inlined(self):
        """A paragraph with 1 EXEC SQL statement, repo call found -> inlined."""
        ir_paragraph = {
            "name": "SQL-PARA",
            "statements": [
                {"stmt_type": "EXEC_SQL"},
            ],
        }
        java_code = """\
public class Service {
    public void processAccount(Context ctx) {
        accountRepo.save(entity);
    }
}
"""
        body = _parse_method_body(java_code)
        is_inlined, defect = _check_perform_inlining(ir_paragraph, body, "processAccount")
        assert is_inlined is True
        assert defect is None

    def test_perform_loop_inlined(self):
        """A paragraph with 1 PERFORM UNTIL, while loop found -> inlined."""
        ir_paragraph = {
            "name": "LOOP-PARA",
            "statements": [
                {"stmt_type": "PERFORM", "until_condition": "WS-EOF = 'Y'"},
            ],
        }
        java_code = """\
public class Service {
    public void processAccount(Context ctx) {
        while (!ctx.isEof()) {
            processRecord(ctx);
        }
    }
}
"""
        body = _parse_method_body(java_code)
        is_inlined, defect = _check_perform_inlining(ir_paragraph, body, "processAccount")
        assert is_inlined is True
        assert defect is None

    def test_all_signatures_missing_returns_missing_loop(self):
        """No signatures found at all -> MISSING_PERFORM_LOOP."""
        ir_paragraph = {
            "name": "SET-FIELD",
            "statements": [
                {"stmt_type": "MOVE", "target": "WS-FIELD-X"},
            ],
        }
        java_code = """\
public class Service {
    public void processAccount(Context ctx) {
        int x = 1;
    }
}
"""
        body = _parse_method_body(java_code)
        is_inlined, defect = _check_perform_inlining(ir_paragraph, body, "processAccount")
        assert is_inlined is False
        assert defect == DefectType.MISSING_PERFORM_LOOP.value

    def test_exactly_3_statements_allowed(self):
        """A paragraph with exactly 3 statements is within the limit."""
        ir_paragraph = {
            "name": "THREE-MOVES",
            "statements": [
                {"stmt_type": "MOVE", "target": "WS-FIELD-A"},
                {"stmt_type": "MOVE", "target": "WS-FIELD-B"},
                {"stmt_type": "MOVE", "target": "WS-FIELD-C"},
            ],
        }
        java_code = """\
public class Service {
    public void processAccount(Context ctx) {
        ctx.setWsFieldA("a");
        ctx.setWsFieldB("b");
        ctx.setWsFieldC("c");
    }
}
"""
        body = _parse_method_body(java_code)
        is_inlined, defect = _check_perform_inlining(ir_paragraph, body, "processAccount")
        assert is_inlined is True
        assert defect is None

    def test_empty_paragraph_treated_as_inlined(self):
        """A paragraph with no statements -> inlined (nothing to verify)."""
        ir_paragraph = {
            "name": "EMPTY-PARA",
            "statements": [],
        }
        java_code = """\
public class Service {
    public void processAccount(Context ctx) {
        int x = 1;
    }
}
"""
        body = _parse_method_body(java_code)
        is_inlined, defect = _check_perform_inlining(ir_paragraph, body, "processAccount")
        assert is_inlined is True
        assert defect is None
