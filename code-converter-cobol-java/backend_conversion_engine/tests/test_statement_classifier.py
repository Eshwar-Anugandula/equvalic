"""
Unit tests for classify_cobol_statements (Task 2 — Statement Classifier).

Validates: Requirements REQ-1.1, REQ-1.2, REQ-1.3, REQ-1.4, REQ-1.5, REQ-1.6, REQ-1.7
"""

import pytest

from core.structural_completeness_checker import (
    StatementBucket,
    classify_cobol_statements,
)


# ---------------------------------------------------------------------------
# Helpers — build minimal IR program dicts
# ---------------------------------------------------------------------------

def _ir_program(*statements):
    """Build a minimal IR program dict with the given statements."""
    return {
        "control_flow": {
            "paragraphs": [
                {"name": "TEST-PARA", "statements": list(statements)},
            ],
        },
    }


def _stmt(stmt_type, **extra):
    """Build a minimal statement dict."""
    return {"stmt_type": stmt_type, **extra}


# ---------------------------------------------------------------------------
# EXACT_MATCH bucket (REQ-1.2)
# ---------------------------------------------------------------------------

class TestExactMatchClassification:
    def test_evaluate_maps_to_exact_match(self):
        result = classify_cobol_statements(_ir_program(_stmt("EVALUATE")))
        assert result["EVALUATE"] is StatementBucket.EXACT_MATCH

    def test_exec_sql_non_cursor_maps_to_exact_match(self):
        result = classify_cobol_statements(_ir_program(_stmt("EXEC_SQL")))
        assert result["EXEC_SQL"] is StatementBucket.EXACT_MATCH

    def test_exec_sql_cursor_excluded(self):
        """EXEC SQL with cursor_name should NOT appear as EXEC_SQL."""
        stmt = _stmt("EXEC_SQL", sql_context={"cursor_name": "C1"})
        result = classify_cobol_statements(_ir_program(stmt))
        assert "EXEC_SQL" not in result

    def test_perform_until_maps_to_exact_match(self):
        stmt = _stmt("PERFORM", until_condition={"expr": "WS-EOF = 'Y'"})
        result = classify_cobol_statements(_ir_program(stmt))
        assert result["PERFORM_LOOP"] is StatementBucket.EXACT_MATCH

    def test_perform_times_maps_to_exact_match(self):
        stmt = _stmt("PERFORM", times_expression={"value": 10})
        result = classify_cobol_statements(_ir_program(stmt))
        assert result["PERFORM_LOOP"] is StatementBucket.EXACT_MATCH

    def test_perform_varying_maps_to_exact_match(self):
        stmt = _stmt("PERFORM", varying_clauses=[{"variable": "WS-IDX"}])
        result = classify_cobol_statements(_ir_program(stmt))
        assert result["PERFORM_LOOP"] is StatementBucket.EXACT_MATCH

    def test_on_size_error_maps_to_exact_match(self):
        stmt = _stmt(
            "COMPUTE",
            error_handlers=[{"handler_type": "ON_SIZE_ERROR", "body": []}],
        )
        result = classify_cobol_statements(_ir_program(stmt))
        assert result["ON_SIZE_ERROR"] is StatementBucket.EXACT_MATCH

    def test_at_end_maps_to_exact_match(self):
        stmt = _stmt(
            "READ",
            error_handlers=[{"handler_type": "AT_END", "body": []}],
        )
        result = classify_cobol_statements(_ir_program(stmt))
        assert result["AT_END"] is StatementBucket.EXACT_MATCH

    def test_invalid_key_maps_to_exact_match(self):
        stmt = _stmt(
            "READ",
            error_handlers=[{"handler_type": "INVALID_KEY", "body": []}],
        )
        result = classify_cobol_statements(_ir_program(stmt))
        assert result["INVALID_KEY"] is StatementBucket.EXACT_MATCH


# ---------------------------------------------------------------------------
# EXEC CICS two-check mapping (REQ-1.3)
# ---------------------------------------------------------------------------

class TestExecCicsClassification:
    def test_exec_cics_non_return_produces_two_entries(self):
        stmt = _stmt("EXEC_CICS", command="READ")
        result = classify_cobol_statements(_ir_program(stmt))
        assert "EXEC_CICS_DATA_ACCESS" in result
        assert "EXEC_CICS_ERROR_HANDLER" in result
        assert result["EXEC_CICS_DATA_ACCESS"] is StatementBucket.EXACT_MATCH
        assert result["EXEC_CICS_ERROR_HANDLER"] is StatementBucket.EXACT_MATCH

    def test_exec_cics_return_excluded(self):
        stmt = _stmt("EXEC_CICS", command="RETURN")
        result = classify_cobol_statements(_ir_program(stmt))
        assert "EXEC_CICS_DATA_ACCESS" not in result
        assert "EXEC_CICS_ERROR_HANDLER" not in result

    def test_exec_cics_return_case_insensitive(self):
        stmt = _stmt("EXEC_CICS", command="return")
        result = classify_cobol_statements(_ir_program(stmt))
        assert "EXEC_CICS_DATA_ACCESS" not in result

    def test_exec_cics_write_produces_two_entries(self):
        stmt = _stmt("EXEC_CICS", command="WRITE")
        result = classify_cobol_statements(_ir_program(stmt))
        assert len([k for k in result if k.startswith("EXEC_CICS")]) == 2


# ---------------------------------------------------------------------------
# RATIO_BOUNDED bucket (REQ-1.4, REQ-1.5)
# ---------------------------------------------------------------------------

class TestRatioBoundedClassification:
    def test_compute_maps_to_ratio_bounded(self):
        result = classify_cobol_statements(_ir_program(_stmt("COMPUTE")))
        assert result["COMPUTE"] is StatementBucket.RATIO_BOUNDED

    def test_if_maps_to_ratio_bounded(self):
        result = classify_cobol_statements(_ir_program(_stmt("IF")))
        assert result["IF"] is StatementBucket.RATIO_BOUNDED


# ---------------------------------------------------------------------------
# IGNORE bucket (REQ-1.6)
# ---------------------------------------------------------------------------

class TestIgnoreClassification:
    @pytest.mark.parametrize("stmt_type", [
        "MOVE", "DISPLAY", "STOP", "GOBACK", "EXIT", "ACCEPT",
    ])
    def test_ignore_types(self, stmt_type):
        result = classify_cobol_statements(_ir_program(_stmt(stmt_type)))
        assert result[stmt_type] is StatementBucket.IGNORE

    def test_perform_thru_maps_to_ignore(self):
        """PERFORM THRU is IGNORE, not EXACT_MATCH (REQ-1.6)."""
        stmt = _stmt("PERFORM", thru_paragraph="PARA-B")
        result = classify_cobol_statements(_ir_program(stmt))
        assert result["PERFORM_THRU"] is StatementBucket.IGNORE
        assert "PERFORM_LOOP" not in result

    def test_perform_thru_not_exact_match(self):
        """Explicit check: PERFORM THRU must NOT be EXACT_MATCH."""
        stmt = _stmt("PERFORM", thru_paragraph="PARA-B")
        result = classify_cobol_statements(_ir_program(stmt))
        assert result.get("PERFORM_THRU") is not StatementBucket.EXACT_MATCH

    def test_move_corresponding_maps_to_ignore(self):
        result = classify_cobol_statements(_ir_program(_stmt("MOVE_CORRESPONDING")))
        assert result["MOVE"] is StatementBucket.IGNORE


# ---------------------------------------------------------------------------
# PERFORM UNTIL vs THRU distinction
# ---------------------------------------------------------------------------

class TestPerformDistinction:
    def test_perform_until_is_exact_match_not_ignore(self):
        stmt = _stmt("PERFORM", until_condition={"expr": "WS-EOF = 'Y'"})
        result = classify_cobol_statements(_ir_program(stmt))
        assert "PERFORM_LOOP" in result
        assert result["PERFORM_LOOP"] is StatementBucket.EXACT_MATCH
        assert "PERFORM_THRU" not in result

    def test_perform_thru_is_ignore_not_exact_match(self):
        stmt = _stmt("PERFORM", thru_paragraph="PARA-Z")
        result = classify_cobol_statements(_ir_program(stmt))
        assert "PERFORM_THRU" in result
        assert result["PERFORM_THRU"] is StatementBucket.IGNORE
        assert "PERFORM_LOOP" not in result

    def test_plain_perform_not_classified(self):
        """Plain PERFORM (paragraph call) is not classified by the classifier."""
        stmt = _stmt("PERFORM", paragraph_name="SOME-PARA")
        result = classify_cobol_statements(_ir_program(stmt))
        assert "PERFORM_LOOP" not in result
        assert "PERFORM_THRU" not in result


# ---------------------------------------------------------------------------
# Mixed programs
# ---------------------------------------------------------------------------

class TestMixedProgram:
    def test_multiple_statement_types(self):
        stmts = [
            _stmt("EVALUATE"),
            _stmt("COMPUTE"),
            _stmt("IF"),
            _stmt("MOVE"),
            _stmt("PERFORM", until_condition={"expr": "done"}),
            _stmt("EXEC_CICS", command="READ"),
            _stmt("DISPLAY"),
        ]
        result = classify_cobol_statements(_ir_program(*stmts))
        assert result["EVALUATE"] is StatementBucket.EXACT_MATCH
        assert result["COMPUTE"] is StatementBucket.RATIO_BOUNDED
        assert result["IF"] is StatementBucket.RATIO_BOUNDED
        assert result["MOVE"] is StatementBucket.IGNORE
        assert result["PERFORM_LOOP"] is StatementBucket.EXACT_MATCH
        assert result["EXEC_CICS_DATA_ACCESS"] is StatementBucket.EXACT_MATCH
        assert result["EXEC_CICS_ERROR_HANDLER"] is StatementBucket.EXACT_MATCH
        assert result["DISPLAY"] is StatementBucket.IGNORE

    def test_empty_program_returns_empty_dict(self):
        result = classify_cobol_statements({"control_flow": {"paragraphs": []}})
        assert result == {}

    def test_no_control_flow_returns_empty_dict(self):
        result = classify_cobol_statements({})
        assert result == {}

    def test_multiple_paragraphs(self):
        ir = {
            "control_flow": {
                "paragraphs": [
                    {"name": "PARA-A", "statements": [_stmt("EVALUATE")]},
                    {"name": "PARA-B", "statements": [_stmt("COMPUTE")]},
                ],
            },
        }
        result = classify_cobol_statements(ir)
        assert "EVALUATE" in result
        assert "COMPUTE" in result


# ---------------------------------------------------------------------------
# REQ-1.7: Classification driven by IR, not raw text
# ---------------------------------------------------------------------------

class TestIRDriven:
    def test_classification_uses_stmt_type_field(self):
        """Classification reads stmt_type from IR dict, not raw COBOL text."""
        stmt = {"stmt_type": "EVALUATE"}
        result = classify_cobol_statements(_ir_program(stmt))
        assert "EVALUATE" in result

    def test_unknown_stmt_type_not_classified(self):
        """Unknown statement types are silently ignored."""
        result = classify_cobol_statements(_ir_program(_stmt("UNKNOWN")))
        assert "UNKNOWN" not in result

    def test_each_bucket_has_at_least_one_type(self):
        """Verify all three buckets are reachable."""
        stmts = [_stmt("EVALUATE"), _stmt("COMPUTE"), _stmt("MOVE")]
        result = classify_cobol_statements(_ir_program(*stmts))
        buckets = set(result.values())
        assert StatementBucket.EXACT_MATCH in buckets
        assert StatementBucket.RATIO_BOUNDED in buckets
        assert StatementBucket.IGNORE in buckets
