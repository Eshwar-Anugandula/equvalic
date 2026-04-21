"""
Property tests for IR error-handling field round-trip and backward compatibility.

Feature: exception-handling
Property 3: IR error-handling field round-trip
Property 12: IR 2.1 backward compatibility

Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5, 7.5
"""

from __future__ import annotations

import sys
import os
import copy

import pytest
from hypothesis import given, settings, assume
from hypothesis import strategies as st

# Ensure ir-schema is importable
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ir_schema.models import (
    IRErrorHandler,
    IRSqlContext,
    IRCicsContext,
    IRExecSqlStatement,
    IRExecCicsStatement,
    IRStatementType,
)
from ir_schema.validators import (
    validate_ir,
    validate_error_handling_fields,
    VALID_HANDLER_TYPES,
)


# ---------------------------------------------------------------------------
# Hypothesis strategies
# ---------------------------------------------------------------------------

@st.composite
def st_error_handler(draw):
    """Generate a random IRErrorHandler dict."""
    handler_type = draw(st.sampled_from(sorted(VALID_HANDLER_TYPES)))
    body = []  # Simplified — body reconstruction is caller's responsibility
    return {"handler_type": handler_type, "body": body}


@st.composite
def st_sql_context(draw):
    """Generate a random IRSqlContext dict."""
    return {
        "whenever_not_found": draw(st.one_of(st.none(), st.sampled_from(["CONTINUE", "GOTO error-para"]))),
        "whenever_sqlerror": draw(st.one_of(st.none(), st.sampled_from(["CONTINUE", "GOTO sql-err"]))),
        "whenever_sqlwarning": draw(st.one_of(st.none(), st.sampled_from(["CONTINUE"]))),
        "host_variables": draw(st.lists(st.text(min_size=1, max_size=20, alphabet="abcdefghijklmnopqrstuvwxyz-"), max_size=5)),
        "cursor_name": draw(st.one_of(st.none(), st.text(min_size=1, max_size=20, alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ_"))),
    }


@st.composite
def st_cics_context(draw):
    """Generate a random IRCicsContext dict."""
    return {
        "resp_field": draw(st.one_of(st.none(), st.text(min_size=1, max_size=20, alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ-"))),
        "resp2_field": draw(st.one_of(st.none(), st.text(min_size=1, max_size=20, alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ-"))),
        "command": draw(st.one_of(st.none(), st.sampled_from(["READ", "WRITE", "SEND", "RECEIVE", "LINK"]))),
        "resp_checks": draw(st.lists(st.fixed_dictionaries({"resp_value": st.integers(0, 99)}), max_size=3)),
    }


def _make_minimal_ir(version: str = "2.2", statements=None):
    """Build a minimal valid IR dict."""
    return {
        "program_name": "TEST-PROG",
        "ir_schema_version": version,
        "data_model": {"records": []},
        "paragraphs": [
            {
                "name": "MAIN-PARA",
                "statements": statements or [],
            }
        ],
    }


# ---------------------------------------------------------------------------
# Property 3: IR error-handling field round-trip
# ---------------------------------------------------------------------------

class TestProperty3IRErrorHandlingRoundTrip:
    """
    Feature: exception-handling, Property 3: IR error-handling field round-trip

    For any IR statement node carrying error-handling fields, serializing
    to dict and deserializing back must produce an equivalent node with all
    fields preserved. Statements without error-handling fields must have
    those fields default to None.
    """

    @given(data=st_sql_context())
    @settings(max_examples=100)
    def test_sql_context_round_trip(self, data):
        """IRSqlContext survives to_dict → from_dict."""
        ctx = IRSqlContext(
            whenever_not_found=data["whenever_not_found"],
            whenever_sqlerror=data["whenever_sqlerror"],
            whenever_sqlwarning=data["whenever_sqlwarning"],
            host_variables=data["host_variables"],
            cursor_name=data["cursor_name"],
        )
        d = ctx.to_dict()
        restored = IRSqlContext.from_dict(d)
        assert restored.whenever_not_found == ctx.whenever_not_found
        assert restored.whenever_sqlerror == ctx.whenever_sqlerror
        assert restored.whenever_sqlwarning == ctx.whenever_sqlwarning
        assert restored.host_variables == ctx.host_variables
        assert restored.cursor_name == ctx.cursor_name

    @given(data=st_cics_context())
    @settings(max_examples=100)
    def test_cics_context_round_trip(self, data):
        """IRCicsContext survives to_dict → from_dict."""
        ctx = IRCicsContext(
            resp_field=data["resp_field"],
            resp2_field=data["resp2_field"],
            command=data["command"],
            resp_checks=data["resp_checks"],
        )
        d = ctx.to_dict()
        restored = IRCicsContext.from_dict(d)
        assert restored.resp_field == ctx.resp_field
        assert restored.resp2_field == ctx.resp2_field
        assert restored.command == ctx.command
        assert restored.resp_checks == ctx.resp_checks

    @given(handler_type=st.sampled_from(sorted(VALID_HANDLER_TYPES)))
    @settings(max_examples=50)
    def test_error_handler_round_trip(self, handler_type):
        """IRErrorHandler survives to_dict → from_dict."""
        handler = IRErrorHandler(handler_type=handler_type, body=[])
        d = handler.to_dict()
        restored = IRErrorHandler.from_dict(d)
        assert restored.handler_type == handler.handler_type

    def test_exec_sql_statement_defaults(self):
        """IRExecSqlStatement defaults sql_context to None."""
        stmt = IRExecSqlStatement(sql_text="SELECT 1 FROM DUAL")
        assert stmt.stmt_type == IRStatementType.EXEC_SQL
        assert stmt.sql_text == "SELECT 1 FROM DUAL"
        assert stmt.sql_context is None

    def test_exec_cics_statement_defaults(self):
        """IRExecCicsStatement defaults cics_context to None."""
        stmt = IRExecCicsStatement(command="READ")
        assert stmt.stmt_type == IRStatementType.EXEC_CICS
        assert stmt.command == "READ"
        assert stmt.cics_context is None

    def test_exec_sql_with_context_attached(self):
        """IRExecSqlStatement can carry an IRSqlContext."""
        stmt = IRExecSqlStatement(sql_text="SELECT * FROM EMP")
        ctx = IRSqlContext(whenever_sqlerror="GOTO SQL-ERR")
        stmt.sql_context = ctx
        assert stmt.sql_context.whenever_sqlerror == "GOTO SQL-ERR"
        # Round-trip the context
        d = stmt.sql_context.to_dict()
        restored = IRSqlContext.from_dict(d)
        assert restored.whenever_sqlerror == "GOTO SQL-ERR"

    def test_exec_cics_with_context_attached(self):
        """IRExecCicsStatement can carry an IRCicsContext."""
        stmt = IRExecCicsStatement(command="SEND")
        ctx = IRCicsContext(resp_field="WS-RESP", command="SEND")
        stmt.cics_context = ctx
        assert stmt.cics_context.resp_field == "WS-RESP"
        d = stmt.cics_context.to_dict()
        restored = IRCicsContext.from_dict(d)
        assert restored.resp_field == "WS-RESP"
        assert restored.command == "SEND"


# ---------------------------------------------------------------------------
# Property 12: IR 2.1 backward compatibility
# ---------------------------------------------------------------------------

class TestProperty12IR21BackwardCompatibility:
    """
    Feature: exception-handling, Property 12: IR 2.1 backward compatibility

    Valid IR 2.1 documents must be accepted without error. Missing
    error-handling fields are treated as None.
    """

    def test_ir_21_accepted_without_error(self):
        """A valid IR 2.1 document passes validate_ir without error."""
        ir = _make_minimal_ir(version="2.1")
        validate_ir(ir)  # Should not raise

    def test_ir_21_missing_error_fields_treated_as_none(self):
        """IR 2.1 statements without error-handling fields pass validation."""
        ir = _make_minimal_ir(version="2.1", statements=[
            {"stmt_type": "READ", "file_name": "INPUT-FILE"},
        ])
        validate_ir(ir)  # Should not raise

    def test_ir_21_skips_error_handling_validation(self):
        """validate_error_handling_fields is a no-op for IR 2.1."""
        ir = _make_minimal_ir(version="2.1", statements=[
            # Even with invalid error_handlers, 2.1 should pass
            {"stmt_type": "READ", "error_handlers": "not-a-list"},
        ])
        validate_error_handling_fields(ir)  # Should not raise (version-gated)

    def test_ir_22_validates_error_handlers(self):
        """IR 2.2 documents with malformed error_handlers raise ValueError."""
        ir = _make_minimal_ir(version="2.2", statements=[
            {"stmt_type": "READ", "error_handlers": "not-a-list"},
        ])
        with pytest.raises(ValueError, match="error_handlers must be a list"):
            validate_error_handling_fields(ir)

    def test_ir_22_validates_sql_context_structure(self):
        """IR 2.2 documents with non-dict sql_context raise ValueError."""
        ir = _make_minimal_ir(version="2.2", statements=[
            {"stmt_type": "EXEC_SQL", "sql_context": "bad"},
        ])
        with pytest.raises(ValueError, match="sql_context must be a dict"):
            validate_error_handling_fields(ir)

    def test_ir_22_validates_cics_context_structure(self):
        """IR 2.2 documents with non-dict cics_context raise ValueError."""
        ir = _make_minimal_ir(version="2.2", statements=[
            {"stmt_type": "EXEC_CICS", "cics_context": 42},
        ])
        with pytest.raises(ValueError, match="cics_context must be a dict"):
            validate_error_handling_fields(ir)

    def test_ir_22_valid_error_handling_fields_pass(self):
        """IR 2.2 documents with valid error-handling fields pass."""
        ir = _make_minimal_ir(version="2.2", statements=[
            {
                "stmt_type": "READ",
                "error_handlers": [
                    {"handler_type": "AT_END", "body": []},
                    {"handler_type": "NOT_AT_END", "body": []},
                ],
            },
            {
                "stmt_type": "EXEC_SQL",
                "sql_context": {
                    "whenever_sqlerror": "GOTO SQL-ERR",
                    "host_variables": ["WS-EMP-ID"],
                },
            },
            {
                "stmt_type": "EXEC_CICS",
                "cics_context": {
                    "resp_field": "WS-RESP",
                    "command": "READ",
                    "resp_checks": [{"resp_value": 13}],
                },
            },
        ])
        validate_error_handling_fields(ir)  # Should not raise

    def test_ir_22_invalid_handler_type_raises(self):
        """IR 2.2 documents with invalid handler_type raise ValueError."""
        ir = _make_minimal_ir(version="2.2", statements=[
            {
                "stmt_type": "READ",
                "error_handlers": [
                    {"handler_type": "BOGUS_TYPE", "body": []},
                ],
            },
        ])
        with pytest.raises(ValueError, match="handler_type 'BOGUS_TYPE'"):
            validate_error_handling_fields(ir)

    def test_ir_22_unknown_sql_context_key_raises(self):
        """IR 2.2 documents with unknown sql_context keys raise ValueError."""
        ir = _make_minimal_ir(version="2.2", statements=[
            {
                "stmt_type": "EXEC_SQL",
                "sql_context": {"unknown_key": "value"},
            },
        ])
        with pytest.raises(ValueError, match="unknown key 'unknown_key'"):
            validate_error_handling_fields(ir)

    @given(version=st.sampled_from(["2.0", "1.0", "2.1", "1.9"]))
    @settings(max_examples=20)
    def test_pre_22_versions_skip_validation(self, version):
        """Any version < 2.2 skips error-handling validation entirely."""
        ir = _make_minimal_ir(version=version, statements=[
            {"stmt_type": "READ", "error_handlers": "garbage"},
        ])
        validate_error_handling_fields(ir)  # Should not raise
