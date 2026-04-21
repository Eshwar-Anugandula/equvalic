"""
Integration tests for StructuralCompletenessChecker orchestration (Task 7).

Validates: Requirements REQ-3.2, REQ-3.3, REQ-8.1, REQ-13.1, REQ-13.3
"""

import os
import tempfile

import pytest

from core.structural_completeness_checker import (
    DefectType,
    StatementBucket,
    StructuralCheckResult,
    StructuralCompletenessChecker,
    Verdict,
    generate_verdict,
)
from core.java_ast_service import JavaAstService


# ---------------------------------------------------------------------------
# Fixtures — known COBOL IR dicts
# ---------------------------------------------------------------------------

def _make_ir(paragraphs):
    """Wrap paragraphs in a minimal IR structure."""
    return {"control_flow": {"paragraphs": paragraphs}}


IR_EVALUATE_AND_SQL = _make_ir([
    {
        "name": "MAIN-PARA",
        "statements": [
            {"stmt_type": "EVALUATE", "source": "EVALUATE WS-CODE"},
            {"stmt_type": "EVALUATE", "source": "EVALUATE WS-STATUS"},
            {"stmt_type": "EXEC_SQL", "sql_context": {"operation": "SELECT"}},
        ],
    }
])

IR_WITH_IF_AND_COMPUTE = _make_ir([
    {
        "name": "CALC-PARA",
        "statements": [
            {"stmt_type": "IF", "condition": "WS-A > 0"},
            {"stmt_type": "IF", "condition": "WS-B > 0"},
            {"stmt_type": "IF", "condition": "WS-C > 0"},
            {"stmt_type": "IF", "condition": "WS-D > 0"},
            {"stmt_type": "IF", "condition": "WS-E > 0"},
            {"stmt_type": "COMPUTE", "expression": "WS-X = WS-A + WS-B"},
            {"stmt_type": "COMPUTE", "expression": "WS-Y = WS-C + WS-D"},
            {"stmt_type": "COMPUTE", "expression": "WS-Z = WS-E + WS-F"},
            {"stmt_type": "COMPUTE", "expression": "WS-W = WS-G + WS-H"},
            {"stmt_type": "COMPUTE", "expression": "WS-V = WS-I + WS-J"},
        ],
    }
])

IR_CURSOR_COLLAPSE = _make_ir([
    {
        "name": "CURSOR-PARA",
        "statements": [
            {"stmt_type": "EXEC_SQL", "sql_context": {"cursor_name": "C1", "operation": "DECLARE"}},
            {"stmt_type": "EXEC_SQL", "sql_context": {"cursor_name": "C1", "operation": "OPEN"}},
            {"stmt_type": "EXEC_SQL", "sql_context": {"cursor_name": "C1", "operation": "FETCH"}},
            {"stmt_type": "EXEC_SQL", "sql_context": {"cursor_name": "C1", "operation": "CLOSE"}},
        ],
    }
])

IR_EMPTY = _make_ir([])

IR_PERFORM_LOOP = _make_ir([
    {
        "name": "LOOP-PARA",
        "statements": [
            {"stmt_type": "PERFORM", "until_condition": "WS-EOF = 'Y'"},
        ],
    }
])

IR_CICS = _make_ir([
    {
        "name": "CICS-PARA",
        "statements": [
            {"stmt_type": "EXEC_CICS", "command": "READ"},
        ],
    }
])

IR_ERROR_HANDLERS = _make_ir([
    {
        "name": "ERR-PARA",
        "statements": [
            {
                "stmt_type": "EXEC_SQL",
                "sql_context": {"operation": "SELECT"},
                "error_handlers": [{"handler_type": "ON_SIZE_ERROR"}],
            },
        ],
    }
])


# ---------------------------------------------------------------------------
# Fixtures — known Java source strings
# ---------------------------------------------------------------------------

JAVA_MATCHING_EVALUATE_AND_SQL = """\
import org.springframework.stereotype.Service;

@Service
public class TestService {
    private final AccountRepository accountRepository;

    public TestService(AccountRepository accountRepository) {
        this.accountRepository = accountRepository;
    }

    public void mainPara(Context ctx) {
        switch (ctx.getWsCode()) {
            case "A":
                handleA(ctx);
                break;
            case "B":
                handleB(ctx);
                break;
        }
        if (ctx.getWsStatus().equals("ACTIVE")) {
            processActive(ctx);
        } else if (ctx.getWsStatus().equals("INACTIVE")) {
            processInactive(ctx);
        }
        accountRepository.findByAccountId(ctx.getAccountId());
    }
}
"""

JAVA_MISSING_EVALUATE = """\
import org.springframework.stereotype.Service;

@Service
public class TestService {
    private final AccountRepository accountRepository;

    public TestService(AccountRepository accountRepository) {
        this.accountRepository = accountRepository;
    }

    public void mainPara(Context ctx) {
        accountRepository.findByAccountId(ctx.getAccountId());
    }
}
"""

JAVA_WITH_LOOPS = """\
import org.springframework.stereotype.Service;

@Service
public class TestService {
    public void loopPara(Context ctx) {
        while (!ctx.isEof()) {
            ctx.readNext();
        }
    }
}
"""

JAVA_WITH_CICS_HANDLER = """\
import org.springframework.stereotype.Service;

@Service
public class TestService {
    private final AccountRepository accountRepository;

    public TestService(AccountRepository accountRepository) {
        this.accountRepository = accountRepository;
    }

    public void cicsPara(Context ctx) {
        accountRepository.read(ctx.getKey());
        switch (resp) {
            case 0:
                break;
            case 13:
                handleNotFound(ctx);
                break;
        }
    }
}
"""

JAVA_WITH_ERROR_HANDLER = """\
import org.springframework.stereotype.Service;

@Service
public class TestService {
    private final AccountRepository accountRepository;

    public TestService(AccountRepository accountRepository) {
        this.accountRepository = accountRepository;
    }

    public void errPara(Context ctx) {
        try {
            accountRepository.findByAccountId(ctx.getAccountId());
        } catch (ArithmeticException e) {
            throw new SizeErrorException("Division by zero", e);
        }
    }
}
"""

JAVA_UNPARSEABLE = "this is not valid java {{{{{"

JAVA_IF_AND_COMPUTE_PARTIAL = """\
import org.springframework.stereotype.Service;

@Service
public class TestService {
    public void calcPara(Context ctx) {
        if (ctx.getWsA().compareTo(BigDecimal.ZERO) > 0) {
            processA(ctx);
        }
        if (ctx.getWsB().compareTo(BigDecimal.ZERO) > 0) {
            processB(ctx);
        }
        if (ctx.getWsC().compareTo(BigDecimal.ZERO) > 0) {
            processC(ctx);
        }
        if (ctx.getWsD().compareTo(BigDecimal.ZERO) > 0) {
            processD(ctx);
        }
        ctx.setWsX(ctx.getWsA().add(ctx.getWsB()));
        ctx.setWsY(ctx.getWsC().add(ctx.getWsD()));
        ctx.setWsZ(ctx.getWsE().add(ctx.getWsF()));
        ctx.setWsW(ctx.getWsG().add(ctx.getWsH()));
    }
}
"""

JAVA_CURSOR_REPO_CALL = """\
import org.springframework.stereotype.Service;

@Service
public class TestService {
    private final CursorRepository cursorRepository;

    public TestService(CursorRepository cursorRepository) {
        this.cursorRepository = cursorRepository;
    }

    public void cursorPara(Context ctx) {
        cursorRepository.findAll();
    }
}
"""


# ---------------------------------------------------------------------------
# Helper to write Java source to a temp file
# ---------------------------------------------------------------------------

def _write_java_temp(java_source: str) -> str:
    """Write Java source to a temp file and return the path."""
    fd, path = tempfile.mkstemp(suffix=".java")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(java_source)
    return path


# ---------------------------------------------------------------------------
# Tests: StructuralCompletenessChecker.__init__
# ---------------------------------------------------------------------------

class TestCheckerInit:
    def test_default_config(self):
        """Default thresholds when no config provided."""
        checker = StructuralCompletenessChecker(
            ir_data={}, java_ast_service=JavaAstService()
        )
        assert checker.compute_ratio_threshold == 0.8
        assert checker.if_ratio_threshold == 0.9
        assert checker.max_correction_rounds == 3

    def test_custom_config(self):
        """Custom thresholds from config dict."""
        config = {
            "compute_ratio": 0.7,
            "if_ratio": 0.85,
            "max_correction_rounds": 5,
        }
        checker = StructuralCompletenessChecker(
            ir_data={}, java_ast_service=JavaAstService(), config=config
        )
        assert checker.compute_ratio_threshold == 0.7
        assert checker.if_ratio_threshold == 0.85
        assert checker.max_correction_rounds == 5

    def test_stores_ir_data_and_service(self):
        """Checker stores ir_data and ast_service references."""
        ir = {"control_flow": {"paragraphs": []}}
        svc = JavaAstService()
        checker = StructuralCompletenessChecker(
            ir_data=ir, java_ast_service=svc
        )
        assert checker.ir_data is ir
        assert checker.ast_service is svc


# ---------------------------------------------------------------------------
# Tests: Parse failure path (REQ-3.2, REQ-13.1)
# ---------------------------------------------------------------------------

class TestParseFailurePath:
    def test_unparseable_java_returns_parse_failed(self):
        """Unparseable Java -> parse_failed=True, passed=False (REQ-3.2)."""
        checker = StructuralCompletenessChecker(
            ir_data=IR_EVALUATE_AND_SQL, java_ast_service=JavaAstService()
        )
        path = _write_java_temp(JAVA_UNPARSEABLE)
        try:
            result = checker.run_semantic_validation("TEST-PROG", path)
            assert result.parse_failed is True
            assert result.passed is False
            assert result.defects == []
        finally:
            os.unlink(path)

    def test_missing_ir_data_returns_skip(self):
        """Missing IR data -> parse_failed=True, passed=False (REQ-13.3)."""
        checker = StructuralCompletenessChecker(
            ir_data={}, java_ast_service=JavaAstService()
        )
        path = _write_java_temp(JAVA_MATCHING_EVALUATE_AND_SQL)
        try:
            result = checker.run_semantic_validation("TEST-PROG", path)
            assert result.parse_failed is True
            assert result.passed is False
        finally:
            os.unlink(path)

    def test_none_ir_data_returns_skip(self):
        """None IR data -> parse_failed=True, passed=False (REQ-13.3)."""
        checker = StructuralCompletenessChecker(
            ir_data=None, java_ast_service=JavaAstService()
        )
        path = _write_java_temp(JAVA_MATCHING_EVALUATE_AND_SQL)
        try:
            result = checker.run_semantic_validation("TEST-PROG", path)
            assert result.parse_failed is True
            assert result.passed is False
        finally:
            os.unlink(path)

    def test_nonexistent_file_returns_parse_failed(self):
        """Non-existent Java file -> parse_failed=True, passed=False."""
        checker = StructuralCompletenessChecker(
            ir_data=IR_EVALUATE_AND_SQL, java_ast_service=JavaAstService()
        )
        result = checker.run_semantic_validation(
            "TEST-PROG", "/nonexistent/path/Service.java"
        )
        assert result.parse_failed is True
        assert result.passed is False


# ---------------------------------------------------------------------------
# Tests: Integration — known COBOL IR + Java source -> expected verdict
# ---------------------------------------------------------------------------

class TestIntegrationKnownPairs:
    def test_matching_evaluate_and_sql_passes(self):
        """Correct Java with matching EVALUATE branches + SQL call -> PASS."""
        checker = StructuralCompletenessChecker(
            ir_data=IR_EVALUATE_AND_SQL, java_ast_service=JavaAstService()
        )
        path = _write_java_temp(JAVA_MATCHING_EVALUATE_AND_SQL)
        try:
            result = checker.run_semantic_validation("TEST-PROG", path)
            assert result.passed is True
            assert result.parse_failed is False
            assert result.defects == []
        finally:
            os.unlink(path)

    def test_missing_evaluate_produces_defect(self):
        """Java missing EVALUATE branches -> FAIL with MISSING_BRANCH defect."""
        checker = StructuralCompletenessChecker(
            ir_data=IR_EVALUATE_AND_SQL, java_ast_service=JavaAstService()
        )
        path = _write_java_temp(JAVA_MISSING_EVALUATE)
        try:
            result = checker.run_semantic_validation("TEST-PROG", path)
            assert result.passed is False
            assert result.parse_failed is False
            defect_types = {d.defect_type for d in result.defects}
            assert DefectType.MISSING_BRANCH in defect_types
        finally:
            os.unlink(path)

    def test_perform_loop_matching(self):
        """Java with while loop matching PERFORM UNTIL -> PASS."""
        checker = StructuralCompletenessChecker(
            ir_data=IR_PERFORM_LOOP, java_ast_service=JavaAstService()
        )
        path = _write_java_temp(JAVA_WITH_LOOPS)
        try:
            result = checker.run_semantic_validation("TEST-PROG", path)
            assert result.passed is True
            assert result.parse_failed is False
        finally:
            os.unlink(path)

    def test_cics_with_handler_passes(self):
        """Java with repo call + switch(resp) for EXEC CICS -> PASS."""
        checker = StructuralCompletenessChecker(
            ir_data=IR_CICS, java_ast_service=JavaAstService()
        )
        path = _write_java_temp(JAVA_WITH_CICS_HANDLER)
        try:
            result = checker.run_semantic_validation("TEST-PROG", path)
            assert result.passed is True
            assert result.parse_failed is False
        finally:
            os.unlink(path)

    def test_error_handler_matching(self):
        """Java with try/catch for ON SIZE ERROR -> PASS."""
        checker = StructuralCompletenessChecker(
            ir_data=IR_ERROR_HANDLERS, java_ast_service=JavaAstService()
        )
        path = _write_java_temp(JAVA_WITH_ERROR_HANDLER)
        try:
            result = checker.run_semantic_validation("TEST-PROG", path)
            assert result.passed is True
            assert result.parse_failed is False
        finally:
            os.unlink(path)

    def test_cursor_collapse_passes(self):
        """4 cursor ops (DECLARE/OPEN/FETCH/CLOSE) collapse to 1 repo call -> PASS.

        Validates: REQ-7.1 (detect cursor collapse), REQ-7.2 (adjust count),
        REQ-7.3 (not a defect), REQ-7.4 (global idiom).
        """
        checker = StructuralCompletenessChecker(
            ir_data=IR_CURSOR_COLLAPSE, java_ast_service=JavaAstService()
        )
        path = _write_java_temp(JAVA_CURSOR_REPO_CALL)
        try:
            result = checker.run_semantic_validation("TEST-PROG", path)
            assert result.passed is True, f"Expected PASS but got defects: {result.defects}"
            assert result.cursor_collapsed is True
            assert result.parse_failed is False
            assert result.defects == []
        finally:
            os.unlink(path)

    def test_empty_ir_passes(self):
        """Empty IR (no checkable statements) -> PASS (no defects)."""
        checker = StructuralCompletenessChecker(
            ir_data=IR_EMPTY, java_ast_service=JavaAstService()
        )
        path = _write_java_temp(JAVA_MATCHING_EVALUATE_AND_SQL)
        try:
            result = checker.run_semantic_validation("TEST-PROG", path)
            assert result.passed is True
            assert result.defects == []
        finally:
            os.unlink(path)

    def test_ratio_bounded_partial_fail(self):
        """IF 4/5 (ratio 0.8, threshold 0.9) -> FAIL with LOW_IF_RATIO.

        COMPUTE also fails because Java assignment counting is not mapped
        in the AST extractor (java_count=0 for COMPUTE).
        Validates: REQ-1.4, REQ-1.5, REQ-4.2.
        """
        checker = StructuralCompletenessChecker(
            ir_data=IR_WITH_IF_AND_COMPUTE, java_ast_service=JavaAstService()
        )
        path = _write_java_temp(JAVA_IF_AND_COMPUTE_PARTIAL)
        try:
            result = checker.run_semantic_validation("TEST-PROG", path)
            assert result.passed is False
            assert result.parse_failed is False
            defect_types = {d.defect_type for d in result.defects}
            assert DefectType.LOW_IF_RATIO in defect_types
            # Verify the IF defect has correct ratio details
            if_defects = [d for d in result.defects if d.defect_type == DefectType.LOW_IF_RATIO]
            assert len(if_defects) == 1
            assert if_defects[0].cobol_count == 5
            assert if_defects[0].java_count == 4
        finally:
            os.unlink(path)

    def test_cics_missing_handler_produces_defect(self):
        """EXEC CICS with repo call but NO switch(resp) -> FAIL with MISSING_CICS_HANDLER.

        Validates: REQ-1.3, REQ-2.6.
        """
        ir_cics = _make_ir([
            {
                "name": "CICS-PARA",
                "statements": [
                    {"stmt_type": "EXEC_CICS", "command": "READ"},
                ],
            }
        ])
        java_no_handler = """\
import org.springframework.stereotype.Service;

@Service
public class TestService {
    private final AccountRepository accountRepository;

    public TestService(AccountRepository accountRepository) {
        this.accountRepository = accountRepository;
    }

    public void cicsPara(Context ctx) {
        accountRepository.read(ctx.getKey());
    }
}
"""
        checker = StructuralCompletenessChecker(
            ir_data=ir_cics, java_ast_service=JavaAstService()
        )
        path = _write_java_temp(java_no_handler)
        try:
            result = checker.run_semantic_validation("TEST-PROG", path)
            assert result.passed is False
            assert result.parse_failed is False
            defect_types = {d.defect_type for d in result.defects}
            assert DefectType.MISSING_CICS_HANDLER in defect_types
        finally:
            os.unlink(path)

    def test_ignore_statements_dont_affect_verdict(self):
        """IR with only IGNORE-bucket statements (MOVE, DISPLAY, EXIT) -> PASS.

        IGNORE statements are not checked, so no defects are produced.
        Validates: REQ-1.6, REQ-4.3.
        """
        ir_ignore_only = _make_ir([
            {
                "name": "UTIL-PARA",
                "statements": [
                    {"stmt_type": "MOVE", "source": "WS-A", "target": "WS-B"},
                    {"stmt_type": "DISPLAY", "source": "WS-MSG"},
                    {"stmt_type": "EXIT"},
                ],
            }
        ])
        java_minimal = """\
import org.springframework.stereotype.Service;

@Service
public class TestService {
    public void utilPara(Context ctx) {
        ctx.setWsB(ctx.getWsA());
    }
}
"""
        checker = StructuralCompletenessChecker(
            ir_data=ir_ignore_only, java_ast_service=JavaAstService()
        )
        path = _write_java_temp(java_minimal)
        try:
            result = checker.run_semantic_validation("TEST-PROG", path)
            assert result.passed is True
            assert result.parse_failed is False
            assert result.defects == []
        finally:
            os.unlink(path)

    def test_multiple_defect_types_single_result(self):
        """IR with EVALUATE + EXEC SQL + PERFORM UNTIL, Java missing all -> FAIL.

        Multiple defect types (MISSING_BRANCH, MISSING_SQL_CALL, MISSING_PERFORM_LOOP)
        should all appear in a single result.
        Validates: REQ-4.5, REQ-8.2.
        """
        ir_multi = _make_ir([
            {
                "name": "MULTI-PARA",
                "statements": [
                    {"stmt_type": "EVALUATE", "source": "EVALUATE WS-CODE"},
                    {"stmt_type": "EXEC_SQL", "sql_context": {"operation": "SELECT"}},
                    {"stmt_type": "PERFORM", "until_condition": "WS-EOF = 'Y'"},
                ],
            }
        ])
        java_empty_method = """\
import org.springframework.stereotype.Service;

@Service
public class TestService {
    public void multiPara(Context ctx) {
        // nothing here
    }
}
"""
        checker = StructuralCompletenessChecker(
            ir_data=ir_multi, java_ast_service=JavaAstService()
        )
        path = _write_java_temp(java_empty_method)
        try:
            result = checker.run_semantic_validation("TEST-PROG", path)
            assert result.passed is False
            assert result.parse_failed is False
            defect_types = {d.defect_type for d in result.defects}
            assert DefectType.MISSING_BRANCH in defect_types
            assert DefectType.MISSING_SQL_CALL in defect_types
            assert DefectType.MISSING_PERFORM_LOOP in defect_types
        finally:
            os.unlink(path)

    def test_perform_inlining_detected(self):
        """PERFORM targeting a 1-MOVE paragraph, Java has setter inline -> PASS.

        The target paragraph SET-FIELD has 1 MOVE statement (MOVE WS-A TO WS-FIELD-B).
        The calling paragraph PERFORMs SET-FIELD. Java has ctx.setWsFieldB(...)
        inlined in the calling method -> detected as perform_inlined.
        Validates: REQ-5.2, REQ-5.3, REQ-5.4.
        """
        # SET-FIELD must appear before MAIN-PARA so it's in paragraph_map
        # when the PERFORM target lookup happens.
        ir_perform_inline = _make_ir([
            {
                "name": "SET-FIELD",
                "statements": [
                    {"stmt_type": "MOVE", "source": "WS-A", "target": "WS-FIELD-B"},
                ],
            },
            {
                "name": "MAIN-PARA",
                "statements": [
                    {"stmt_type": "PERFORM", "target_paragraph": "SET-FIELD"},
                ],
            },
        ])
        java_with_setter = """\
import org.springframework.stereotype.Service;

@Service
public class TestService {
    public void mainPara(Context ctx) {
        ctx.setWsFieldB(ctx.getWsA());
    }
}
"""
        checker = StructuralCompletenessChecker(
            ir_data=ir_perform_inline, java_ast_service=JavaAstService()
        )
        path = _write_java_temp(java_with_setter)
        try:
            result = checker.run_semantic_validation("TEST-PROG", path)
            assert result.passed is True, f"Expected PASS but got defects: {result.defects}"
            assert result.parse_failed is False
            assert "SET-FIELD" in result.perform_inlined
        finally:
            os.unlink(path)
