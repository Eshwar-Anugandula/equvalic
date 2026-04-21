"""
Unit tests for StructuralCompletenessChecker.run_correction_loop (Task 9).

Validates: Requirements REQ-9.1, REQ-9.2, REQ-9.3, REQ-9.4, REQ-9.5,
           REQ-9.6, REQ-13.2, REQ-13.4
"""

import os
import tempfile
from unittest.mock import MagicMock, patch, mock_open

import pytest

from core.structural_completeness_checker import (
    DefectType,
    StructuralCheckResult,
    StructuralCompletenessChecker,
    StructuralDefect,
)
from core.java_ast_service import JavaAstService
from core.llm_client import LLMProviderError


# ---------------------------------------------------------------------------
# Fixtures — IR data and Java sources
# ---------------------------------------------------------------------------

def _make_ir(paragraphs):
    """Wrap paragraphs in a minimal IR structure."""
    return {"control_flow": {"paragraphs": paragraphs}}


IR_EVALUATE = _make_ir([
    {
        "name": "MAIN-PARA",
        "statements": [
            {"stmt_type": "EVALUATE", "source": "EVALUATE WS-CODE"},
        ],
    }
])

JAVA_MISSING_BRANCH = """\
import org.springframework.stereotype.Service;

@Service
public class TestService {
    public void mainPara(Context ctx) {
        // Missing EVALUATE branch
        ctx.doSomething();
    }
}
"""

JAVA_WITH_BRANCH = """\
import org.springframework.stereotype.Service;

@Service
public class TestService {
    public void mainPara(Context ctx) {
        switch (ctx.getWsCode()) {
            case "A":
                handleA(ctx);
                break;
            case "B":
                handleB(ctx);
                break;
        }
    }
}
"""


def _write_java_temp(java_source: str) -> str:
    """Write Java source to a temp file and return the path."""
    fd, path = tempfile.mkstemp(suffix=".java")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(java_source)
    return path


def _make_failing_result() -> StructuralCheckResult:
    """Create a StructuralCheckResult with a MISSING_BRANCH defect."""
    return StructuralCheckResult(
        defects=[
            StructuralDefect(
                defect_type=DefectType.MISSING_BRANCH,
                statement_type="EVALUATE",
                cobol_count=2,
                java_count=0,
                expected_ratio=1.0,
                actual_ratio=0.0,
                source_paragraphs=["MAIN-PARA"],
                method_name="mainPara",
                missing_items=["Missing 2 EVALUATE branches"],
            )
        ],
        passed=False,
    )


def _make_passing_result() -> StructuralCheckResult:
    """Create a passing StructuralCheckResult."""
    return StructuralCheckResult(defects=[], passed=True)


def _make_parse_failed_result() -> StructuralCheckResult:
    """Create a parse-failed StructuralCheckResult."""
    return StructuralCheckResult(defects=[], passed=False, parse_failed=True)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestParseFailedSkipsLoop:
    """REQ-9.5: parse_failed=True -> skip correction loop."""

    def test_parse_failed_skips_loop(self):
        checker = StructuralCompletenessChecker(
            ir_data=IR_EVALUATE, java_ast_service=JavaAstService()
        )
        mock_llm = MagicMock()
        result = _make_parse_failed_result()

        final = checker.run_correction_loop("TEST-PROG", "/fake/path.java", result, mock_llm)

        assert final.parse_failed is True
        assert final.passed is False
        mock_llm.generate.assert_not_called()


class TestPassedSkipsLoop:
    """Already passing -> skip correction loop."""

    def test_passed_skips_loop(self):
        checker = StructuralCompletenessChecker(
            ir_data=IR_EVALUATE, java_ast_service=JavaAstService()
        )
        mock_llm = MagicMock()
        result = _make_passing_result()

        final = checker.run_correction_loop("TEST-PROG", "/fake/path.java", result, mock_llm)

        assert final.passed is True
        mock_llm.generate.assert_not_called()


class TestLLMFixesDefectRound1:
    """Mock LLM returns corrected Java that passes validation -> loop exits after 1 round."""

    def test_llm_fixes_defect_round_1(self):
        checker = StructuralCompletenessChecker(
            ir_data=IR_EVALUATE, java_ast_service=JavaAstService()
        )
        mock_llm = MagicMock()
        # LLM returns Java with a switch statement matching the EVALUATE
        mock_llm.generate.return_value = JAVA_WITH_BRANCH

        path = _write_java_temp(JAVA_MISSING_BRANCH)
        try:
            result = _make_failing_result()
            final = checker.run_correction_loop("TEST-PROG", path, result, mock_llm)

            assert final.passed is True
            assert final.parse_failed is False
            assert mock_llm.generate.call_count == 1
        finally:
            os.unlink(path)


class TestLLMFailsAllRounds:
    """Mock LLM returns same broken Java each round -> loop runs max rounds."""

    def test_llm_fails_all_rounds(self):
        checker = StructuralCompletenessChecker(
            ir_data=IR_EVALUATE, java_ast_service=JavaAstService(),
            config={"max_correction_rounds": 3},
        )
        mock_llm = MagicMock()
        # LLM always returns the same broken Java
        mock_llm.generate.return_value = JAVA_MISSING_BRANCH

        path = _write_java_temp(JAVA_MISSING_BRANCH)
        try:
            result = _make_failing_result()
            final = checker.run_correction_loop("TEST-PROG", path, result, mock_llm)

            assert final.passed is False
            assert mock_llm.generate.call_count == 3
        finally:
            os.unlink(path)


class TestTokenUsageTrackedSeparately:
    """REQ-9.6: gate_d5_tokens_used tracked separately."""

    def test_token_usage_tracked_separately(self):
        checker = StructuralCompletenessChecker(
            ir_data=IR_EVALUATE, java_ast_service=JavaAstService()
        )
        assert checker.gate_d5_tokens_used == 0

        mock_llm = MagicMock()
        mock_llm.generate.return_value = JAVA_WITH_BRANCH

        path = _write_java_temp(JAVA_MISSING_BRANCH)
        try:
            result = _make_failing_result()
            checker.run_correction_loop("TEST-PROG", path, result, mock_llm)

            assert checker.gate_d5_tokens_used > 0
        finally:
            os.unlink(path)


class TestLLMTimeoutStopsLoop:
    """REQ-13.2: LLM timeout -> log warning, stop correction loop."""

    def test_llm_provider_error_stops_loop(self):
        checker = StructuralCompletenessChecker(
            ir_data=IR_EVALUATE, java_ast_service=JavaAstService()
        )
        mock_llm = MagicMock()
        mock_llm.generate.side_effect = LLMProviderError("Timeout after retries")

        path = _write_java_temp(JAVA_MISSING_BRANCH)
        try:
            result = _make_failing_result()
            final = checker.run_correction_loop("TEST-PROG", path, result, mock_llm)

            # Loop stopped, returns last check_result
            assert final.passed is False
            assert mock_llm.generate.call_count == 1
        finally:
            os.unlink(path)

    def test_general_exception_stops_loop(self):
        checker = StructuralCompletenessChecker(
            ir_data=IR_EVALUATE, java_ast_service=JavaAstService()
        )
        mock_llm = MagicMock()
        mock_llm.generate.side_effect = RuntimeError("Connection reset")

        path = _write_java_temp(JAVA_MISSING_BRANCH)
        try:
            result = _make_failing_result()
            final = checker.run_correction_loop("TEST-PROG", path, result, mock_llm)

            assert final.passed is False
            assert mock_llm.generate.call_count == 1
        finally:
            os.unlink(path)


class TestFileIOErrorHaltsLoop:
    """REQ-13.4: File I/O error during correction write -> halt loop."""

    def test_file_write_error_halts_loop(self):
        checker = StructuralCompletenessChecker(
            ir_data=IR_EVALUATE, java_ast_service=JavaAstService()
        )
        mock_llm = MagicMock()
        mock_llm.generate.return_value = JAVA_WITH_BRANCH

        path = _write_java_temp(JAVA_MISSING_BRANCH)
        try:
            result = _make_failing_result()

            # Patch open so that read succeeds but write raises IOError
            original_open = open

            def _patched_open(filepath, mode="r", **kwargs):
                if filepath == path and "w" in mode:
                    raise IOError("Disk full")
                return original_open(filepath, mode, **kwargs)

            with patch("builtins.open", side_effect=_patched_open):
                final = checker.run_correction_loop("TEST-PROG", path, result, mock_llm)

            assert final.passed is False
            # LLM was called once, but write failed so loop halted
            assert mock_llm.generate.call_count == 1
        finally:
            os.unlink(path)

    def test_file_read_error_halts_loop(self):
        checker = StructuralCompletenessChecker(
            ir_data=IR_EVALUATE, java_ast_service=JavaAstService()
        )
        mock_llm = MagicMock()

        # Use a non-existent path so read fails
        result = _make_failing_result()
        final = checker.run_correction_loop(
            "TEST-PROG", "/nonexistent/path/file.java", result, mock_llm
        )

        assert final.passed is False
        # LLM never called because read failed first
        mock_llm.generate.assert_not_called()


class TestNoRecompilationBetweenRounds:
    """REQ-9.4: No Maven/compilation calls between rounds — only structural re-check."""

    def test_no_recompilation_between_rounds(self):
        checker = StructuralCompletenessChecker(
            ir_data=IR_EVALUATE, java_ast_service=JavaAstService(),
            config={"max_correction_rounds": 2},
        )
        mock_llm = MagicMock()
        mock_llm.generate.return_value = JAVA_MISSING_BRANCH

        path = _write_java_temp(JAVA_MISSING_BRANCH)
        try:
            result = _make_failing_result()

            # Patch subprocess.run to detect any compilation calls
            with patch("subprocess.run") as mock_subprocess:
                checker.run_correction_loop("TEST-PROG", path, result, mock_llm)
                # No subprocess calls should have been made (no Maven)
                mock_subprocess.assert_not_called()
        finally:
            os.unlink(path)
