"""Tests for Gate D.5 SQL Cursor Collapse Detection.

Validates REQ-7.1 through REQ-7.5:
- _detect_cursor_collapse returns True only when full DECLARE/OPEN/FETCH/CLOSE
  sequence is present for the same cursor name
- adjust_sql_count_for_cursor_collapse adjusts count only for complete cursors
  with simple FETCH bodies
- Non-cursor EXEC SQL statements remain 1:1
- Cursor collapse is NOT flagged as a defect
- Complex FETCH bodies prevent collapse
"""

from __future__ import annotations

import pytest

from backend_conversion_engine.core.structural_completeness_checker import (
    DefectType,
    StructuralCheckResult,
    _detect_cursor_collapse,
    _is_fetch_body_simple,
    adjust_sql_count_for_cursor_collapse,
)


# ---------------------------------------------------------------------------
# Helpers — IR statement builders
# ---------------------------------------------------------------------------

def _cursor_stmt(cursor_name: str, operation: str) -> dict:
    """Build an EXEC SQL cursor statement."""
    return {
        "stmt_type": "EXEC_SQL",
        "sql_context": {
            "cursor_name": cursor_name,
            "operation": operation,
        },
    }


def _plain_sql_stmt() -> dict:
    """Build a non-cursor EXEC SQL statement (e.g. SELECT, INSERT)."""
    return {
        "stmt_type": "EXEC_SQL",
        "sql_context": {
            "operation": "SELECT",
        },
    }


def _non_sql_stmt(stmt_type: str = "MOVE") -> dict:
    """Build a non-SQL statement."""
    return {"stmt_type": stmt_type}


# ---------------------------------------------------------------------------
# _detect_cursor_collapse tests (REQ-7.1, REQ-7.4)
# ---------------------------------------------------------------------------

class TestDetectCursorCollapse:
    """Verify _detect_cursor_collapse requires full 4-op sequence."""

    def test_full_sequence_detected(self):
        """DECLARE/OPEN/FETCH/CLOSE for a cursor -> True (REQ-7.1)."""
        stmts = [
            _cursor_stmt("EMP_CURSOR", "DECLARE"),
            _cursor_stmt("EMP_CURSOR", "OPEN"),
            _cursor_stmt("EMP_CURSOR", "FETCH"),
            _cursor_stmt("EMP_CURSOR", "CLOSE"),
        ]
        assert _detect_cursor_collapse(stmts) is True

    def test_open_fetch_close_no_declare_returns_false(self):
        """OPEN/FETCH/CLOSE without DECLARE -> False (incomplete sequence)."""
        stmts = [
            _cursor_stmt("EMP_CURSOR", "OPEN"),
            _cursor_stmt("EMP_CURSOR", "FETCH"),
            _cursor_stmt("EMP_CURSOR", "CLOSE"),
        ]
        assert _detect_cursor_collapse(stmts) is False

    def test_single_cursor_op_returns_false(self):
        """A single cursor op is not a complete sequence -> False."""
        stmts = [_cursor_stmt("MY_CUR", "OPEN")]
        assert _detect_cursor_collapse(stmts) is False

    def test_no_cursor_ops_returns_false(self):
        """Plain EXEC SQL without cursor_name -> False."""
        stmts = [_plain_sql_stmt(), _plain_sql_stmt()]
        assert _detect_cursor_collapse(stmts) is False

    def test_empty_statements_returns_false(self):
        """Empty list -> False."""
        assert _detect_cursor_collapse([]) is False

    def test_non_sql_statements_ignored(self):
        """Non-SQL statements are skipped entirely."""
        stmts = [_non_sql_stmt("MOVE"), _non_sql_stmt("IF")]
        assert _detect_cursor_collapse(stmts) is False

    def test_mixed_cursor_and_plain_sql_incomplete(self):
        """Incomplete cursor ops mixed with plain SQL -> False."""
        stmts = [
            _plain_sql_stmt(),
            _cursor_stmt("ACCT_CUR", "FETCH"),
            _plain_sql_stmt(),
        ]
        assert _detect_cursor_collapse(stmts) is False

    def test_incomplete_sequence_no_collapse(self):
        """Missing DECLARE -> no collapse (only OPEN/FETCH/CLOSE present)."""
        stmts = [
            _cursor_stmt("MY_CUR", "OPEN"),
            _cursor_stmt("MY_CUR", "FETCH"),
            _cursor_stmt("MY_CUR", "CLOSE"),
        ]
        assert _detect_cursor_collapse(stmts) is False

    def test_missing_fetch_no_collapse(self):
        """Missing FETCH -> no collapse."""
        stmts = [
            _cursor_stmt("MY_CUR", "DECLARE"),
            _cursor_stmt("MY_CUR", "OPEN"),
            _cursor_stmt("MY_CUR", "CLOSE"),
        ]
        assert _detect_cursor_collapse(stmts) is False

    def test_declare_only_not_detected(self):
        """DECLARE alone is not a complete sequence."""
        stmts = [_cursor_stmt("MY_CUR", "DECLARE")]
        assert _detect_cursor_collapse(stmts) is False

    def test_cursor_name_without_valid_operation_not_detected(self):
        """cursor_name present but operation is not a cursor op -> False."""
        stmts = [{
            "stmt_type": "EXEC_SQL",
            "sql_context": {
                "cursor_name": "MY_CUR",
                "operation": "SELECT",
            },
        }]
        assert _detect_cursor_collapse(stmts) is False

    def test_full_sequence_with_plain_sql(self):
        """Full cursor sequence mixed with plain SQL -> True."""
        stmts = [
            _plain_sql_stmt(),
            _cursor_stmt("C1", "DECLARE"),
            _cursor_stmt("C1", "OPEN"),
            _cursor_stmt("C1", "FETCH"),
            _cursor_stmt("C1", "CLOSE"),
            _plain_sql_stmt(),
        ]
        assert _detect_cursor_collapse(stmts) is True


# ---------------------------------------------------------------------------
# _is_fetch_body_simple tests (REQ-7.5)
# ---------------------------------------------------------------------------

class TestIsFetchBodySimple:
    """Verify FETCH body complexity detection."""

    def test_simple_fetch_body_collapse_allowed(self):
        """FETCH body with only MOVE -> collapse allowed."""
        stmts = [
            _cursor_stmt("C1", "DECLARE"),
            _cursor_stmt("C1", "OPEN"),
            _cursor_stmt("C1", "FETCH"),
            _non_sql_stmt("MOVE"),
            _non_sql_stmt("MOVE"),
            _cursor_stmt("C1", "CLOSE"),
        ]
        assert _is_fetch_body_simple(stmts) is True

    def test_empty_fetch_body_collapse_allowed(self):
        """No non-cursor statements -> collapse allowed."""
        stmts = [
            _cursor_stmt("C1", "DECLARE"),
            _cursor_stmt("C1", "OPEN"),
            _cursor_stmt("C1", "FETCH"),
            _cursor_stmt("C1", "CLOSE"),
        ]
        assert _is_fetch_body_simple(stmts) is True

    def test_complex_fetch_body_evaluate_no_collapse(self):
        """FETCH body contains EVALUATE -> no collapse."""
        stmts = [
            _cursor_stmt("C1", "DECLARE"),
            _cursor_stmt("C1", "OPEN"),
            _cursor_stmt("C1", "FETCH"),
            _non_sql_stmt("EVALUATE"),
            _cursor_stmt("C1", "CLOSE"),
        ]
        assert _is_fetch_body_simple(stmts) is False

    def test_complex_fetch_body_perform_no_collapse(self):
        """FETCH body contains PERFORM -> no collapse."""
        stmts = [
            _cursor_stmt("C1", "DECLARE"),
            _cursor_stmt("C1", "OPEN"),
            _cursor_stmt("C1", "FETCH"),
            _non_sql_stmt("PERFORM"),
            _cursor_stmt("C1", "CLOSE"),
        ]
        assert _is_fetch_body_simple(stmts) is False

    def test_complex_fetch_body_if_no_collapse(self):
        """FETCH body contains IF -> no collapse."""
        stmts = [
            _cursor_stmt("C1", "DECLARE"),
            _cursor_stmt("C1", "OPEN"),
            _cursor_stmt("C1", "FETCH"),
            _non_sql_stmt("IF"),
            _cursor_stmt("C1", "CLOSE"),
        ]
        assert _is_fetch_body_simple(stmts) is False

    def test_complex_fetch_body_exec_cics_no_collapse(self):
        """FETCH body contains EXEC CICS -> no collapse."""
        stmts = [
            _cursor_stmt("C1", "DECLARE"),
            _cursor_stmt("C1", "OPEN"),
            _cursor_stmt("C1", "FETCH"),
            _non_sql_stmt("EXEC_CICS"),
            _cursor_stmt("C1", "CLOSE"),
        ]
        assert _is_fetch_body_simple(stmts) is False

    def test_non_cursor_exec_sql_is_complex(self):
        """Non-cursor EXEC SQL in fetch body is complex."""
        stmts = [
            _cursor_stmt("C1", "FETCH"),
            _plain_sql_stmt(),
        ]
        assert _is_fetch_body_simple(stmts) is False

    def test_empty_list_is_simple(self):
        """Empty statement list -> trivially simple."""
        assert _is_fetch_body_simple([]) is True


# ---------------------------------------------------------------------------
# adjust_sql_count_for_cursor_collapse tests (REQ-7.2, REQ-7.3, REQ-7.5)
# ---------------------------------------------------------------------------

class TestAdjustSqlCountForCursorCollapse:
    """Verify SQL count adjustment for cursor collapse."""

    def test_four_cursor_ops_become_one(self):
        """4 cursor ops (DECLARE/OPEN/FETCH/CLOSE) for 1 cursor -> count = 1.

        Original: 4 EXEC SQL (all cursor) -> adjusted to 1 (REQ-7.2).
        """
        stmts = [
            _cursor_stmt("EMP_CURSOR", "DECLARE"),
            _cursor_stmt("EMP_CURSOR", "OPEN"),
            _cursor_stmt("EMP_CURSOR", "FETCH"),
            _cursor_stmt("EMP_CURSOR", "CLOSE"),
        ]
        result = adjust_sql_count_for_cursor_collapse(stmts, cobol_sql_count=4)
        assert result == 1

    def test_non_cursor_sql_unchanged(self):
        """Plain SQL statements remain 1:1 (no cursor collapse)."""
        stmts = [_plain_sql_stmt(), _plain_sql_stmt()]
        result = adjust_sql_count_for_cursor_collapse(stmts, cobol_sql_count=2)
        assert result == 2

    def test_mixed_cursor_and_plain_sql(self):
        """4 cursor ops + 2 plain SQL in separate paragraphs -> 1 + 2 = 3.

        When ir_data is provided, paragraph-level FETCH body checking is used.
        The plain SQL in a different paragraph does not affect cursor collapse.
        """
        ir_data = {"control_flow": {"paragraphs": [
            {
                "name": "CURSOR-PARA",
                "statements": [
                    _cursor_stmt("EMP_CURSOR", "DECLARE"),
                    _cursor_stmt("EMP_CURSOR", "OPEN"),
                    _cursor_stmt("EMP_CURSOR", "FETCH"),
                    _cursor_stmt("EMP_CURSOR", "CLOSE"),
                ],
            },
            {
                "name": "PLAIN-PARA",
                "statements": [
                    _plain_sql_stmt(),
                    _plain_sql_stmt(),
                ],
            },
        ]}}
        stmts = [
            _cursor_stmt("EMP_CURSOR", "DECLARE"),
            _cursor_stmt("EMP_CURSOR", "OPEN"),
            _cursor_stmt("EMP_CURSOR", "FETCH"),
            _cursor_stmt("EMP_CURSOR", "CLOSE"),
            _plain_sql_stmt(),
            _plain_sql_stmt(),
        ]
        result = adjust_sql_count_for_cursor_collapse(
            stmts, cobol_sql_count=6, ir_data=ir_data,
        )
        assert result == 3

    def test_two_distinct_cursors(self):
        """Two cursors with 4 ops each -> 8 ops become 2 repo calls."""
        stmts = [
            _cursor_stmt("CUR_A", "DECLARE"),
            _cursor_stmt("CUR_A", "OPEN"),
            _cursor_stmt("CUR_A", "FETCH"),
            _cursor_stmt("CUR_A", "CLOSE"),
            _cursor_stmt("CUR_B", "DECLARE"),
            _cursor_stmt("CUR_B", "OPEN"),
            _cursor_stmt("CUR_B", "FETCH"),
            _cursor_stmt("CUR_B", "CLOSE"),
        ]
        result = adjust_sql_count_for_cursor_collapse(stmts, cobol_sql_count=8)
        assert result == 2

    def test_empty_statements_returns_original(self):
        """No statements -> original count returned."""
        result = adjust_sql_count_for_cursor_collapse([], cobol_sql_count=5)
        assert result == 5

    def test_zero_cobol_count_returns_zero(self):
        """Edge case: cobol_sql_count=0 with no cursor ops."""
        result = adjust_sql_count_for_cursor_collapse([], cobol_sql_count=0)
        assert result == 0

    def test_cursor_with_declare(self):
        """DECLARE + OPEN + FETCH + CLOSE = 4 ops -> 1 repo call."""
        stmts = [
            _cursor_stmt("MY_CUR", "DECLARE"),
            _cursor_stmt("MY_CUR", "OPEN"),
            _cursor_stmt("MY_CUR", "FETCH"),
            _cursor_stmt("MY_CUR", "CLOSE"),
        ]
        result = adjust_sql_count_for_cursor_collapse(stmts, cobol_sql_count=4)
        assert result == 1

    def test_incomplete_sequence_no_adjustment(self):
        """Incomplete cursor sequence (missing DECLARE) -> no adjustment."""
        stmts = [
            _cursor_stmt("MY_CUR", "OPEN"),
            _cursor_stmt("MY_CUR", "FETCH"),
            _cursor_stmt("MY_CUR", "CLOSE"),
        ]
        result = adjust_sql_count_for_cursor_collapse(stmts, cobol_sql_count=3)
        assert result == 3

    def test_complex_body_no_adjustment(self):
        """Complete cursor sequence but complex FETCH body -> no adjustment."""
        stmts = [
            _cursor_stmt("MY_CUR", "DECLARE"),
            _cursor_stmt("MY_CUR", "OPEN"),
            _cursor_stmt("MY_CUR", "FETCH"),
            _non_sql_stmt("EVALUATE"),  # complex body
            _cursor_stmt("MY_CUR", "CLOSE"),
        ]
        result = adjust_sql_count_for_cursor_collapse(stmts, cobol_sql_count=4)
        assert result == 4

    def test_simple_body_with_moves_collapses(self):
        """Complete cursor + MOVE-only body -> collapse applies."""
        stmts = [
            _cursor_stmt("MY_CUR", "DECLARE"),
            _cursor_stmt("MY_CUR", "OPEN"),
            _cursor_stmt("MY_CUR", "FETCH"),
            _non_sql_stmt("MOVE"),
            _non_sql_stmt("MOVE"),
            _cursor_stmt("MY_CUR", "CLOSE"),
        ]
        # 4 cursor ops + 2 MOVE = 6 stmts, but cobol_sql_count only counts
        # EXEC_SQL, so it's 4.  Collapse: 4 -> 1.
        result = adjust_sql_count_for_cursor_collapse(stmts, cobol_sql_count=4)
        assert result == 1


# ---------------------------------------------------------------------------
# Cursor collapse is NOT a defect (REQ-7.3)
# ---------------------------------------------------------------------------

class TestCursorCollapseNotADefect:
    """Verify cursor collapse sets cursor_collapsed=True without defects."""

    def test_cursor_collapsed_flag_set(self):
        """StructuralCheckResult can represent cursor_collapsed=True with no defects."""
        result = StructuralCheckResult(
            defects=[],
            passed=True,
            cursor_collapsed=True,
        )
        assert result.cursor_collapsed is True
        assert result.passed is True
        assert len(result.defects) == 0

    def test_cursor_collapsed_default_false(self):
        """Default cursor_collapsed is False."""
        result = StructuralCheckResult(defects=[], passed=True)
        assert result.cursor_collapsed is False

    def test_no_cursor_defect_type_exists(self):
        """There is no DefectType for cursor collapse — it's not a defect."""
        defect_values = {d.value for d in DefectType}
        assert "cursor_collapse" not in defect_values
        assert "missing_cursor" not in defect_values
