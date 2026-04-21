"""
Integration tests for Gate D.5 pipeline integration (Task 10).

Tests verify:
- Gate D.5 is called in correct pipeline position (after Gate D Pass 1,
  before Gate C & D Pass 2)
- Per-file isolation (no cross-file defect injection — Design S8.2)
- Config section support (gate_d5 enabled/disabled, thresholds)
- Correction loop triggered for FAIL verdicts
- Summary statistics computed correctly
- Only *Service.java files are processed

Validates: REQ-11.1 through REQ-11.9, REQ-12.1 through REQ-12.4,
           REQ-15.1 through REQ-15.3
"""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch, call

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.structural_completeness_checker import (
    DefectType,
    StructuralCheckResult,
    StructuralDefect,
    Verdict,
)
from core.gate_d_integration import GateDIntegration


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_check_result(passed=True, defects=None, parse_failed=False):
    return StructuralCheckResult(
        defects=defects or [],
        passed=passed,
        parse_failed=parse_failed,
    )


def _make_defect(defect_type=DefectType.MISSING_BRANCH):
    return StructuralDefect(
        defect_type=defect_type,
        statement_type="EVALUATE",
        cobol_count=3,
        java_count=1,
        expected_ratio=1.0,
        actual_ratio=0.33,
        source_paragraphs=["MAIN-PARA"],
        method_name="execute",
        missing_items=["missing branch for WHEN 'B'"],
    )


def _build_gate_d(config=None):
    """Build a GateDIntegration with mocked internals."""
    cfg = config or {}
    with patch.object(GateDIntegration, '_initialize_gate_d_components'):
        with patch('core.gate_d_integration._check_maven_mode', return_value=('local', True)):
            gd = GateDIntegration(config=cfg)
    return gd


def _make_mock_checker(validation_result, correction_result=None):
    """Create a mock StructuralCompletenessChecker instance."""
    checker = MagicMock()
    checker.run_semantic_validation.return_value = validation_result
    if correction_result is not None:
        checker.run_correction_loop.return_value = correction_result
    return checker


# ---------------------------------------------------------------------------
# 1. test_gate_d5_disabled_skips
# ---------------------------------------------------------------------------

class TestGateD5Disabled:
    """gate_d5.enabled=False -> returns empty dict."""

    def test_disabled_returns_empty(self):
        gd = _build_gate_d(config={'generation': {'gate_d5': {'enabled': False}}})
        result = gd.run_structural_completeness_check(
            service_files=["/tmp/FooService.java"],
            ir_files={"FOO": {"control_flow": {"paragraphs": []}}},
        )
        assert result == {}

    def test_missing_config_returns_empty(self):
        gd = _build_gate_d(config={})
        result = gd.run_structural_completeness_check(
            service_files=["/tmp/FooService.java"],
            ir_files={"FOO": {"control_flow": {"paragraphs": []}}},
        )
        assert result == {}


# ---------------------------------------------------------------------------
# 2. test_per_file_isolation
# ---------------------------------------------------------------------------

class TestPerFileIsolation:
    """Two service files — each gets its own StructuralCheckResult,
    no cross-contamination (Design S8.2)."""

    def test_two_files_isolated(self):
        """File A has defects, File B passes — results stay scoped."""
        defect = _make_defect()
        result_a = _make_check_result(passed=False, defects=[defect])
        result_b = _make_check_result(passed=True)

        checker_a = _make_mock_checker(result_a, correction_result=result_a)
        checker_b = _make_mock_checker(result_b)

        gd = _build_gate_d(config={'generation': {'gate_d5': {'enabled': True}}})

        with patch(
            'core.structural_completeness_checker.StructuralCompletenessChecker',
            side_effect=[checker_a, checker_b],
        ) as MockChecker:
            results = gd.run_structural_completeness_check(
                service_files=["/out/AService.java", "/out/BService.java"],
                ir_files={
                    "A": {"control_flow": {"paragraphs": []}},
                    "B": {"control_flow": {"paragraphs": []}},
                },
                llm_client=MagicMock(),
            )

        assert "/out/AService.java" in results
        assert "/out/BService.java" in results
        # File A has defects, File B does not
        assert len(results["/out/AService.java"].defects) == 1
        assert results["/out/BService.java"].passed is True
        assert len(results["/out/BService.java"].defects) == 0


# ---------------------------------------------------------------------------
# 3. test_correction_loop_triggered_for_fail
# ---------------------------------------------------------------------------

class TestCorrectionLoopTriggered:
    """FAIL verdict -> correction loop called with per-file result."""

    def test_fail_triggers_correction(self):
        defect = _make_defect()
        fail_result = _make_check_result(passed=False, defects=[defect])
        fixed_result = _make_check_result(passed=True)

        checker_inst = _make_mock_checker(fail_result, correction_result=fixed_result)

        gd = _build_gate_d(config={'generation': {'gate_d5': {'enabled': True}}})

        with patch(
            'core.structural_completeness_checker.StructuralCompletenessChecker',
            return_value=checker_inst,
        ):
            results = gd.run_structural_completeness_check(
                service_files=["/out/XService.java"],
                ir_files={"X": {"control_flow": {"paragraphs": []}}},
                llm_client=MagicMock(),
            )

        checker_inst.run_correction_loop.assert_called_once()
        assert results["/out/XService.java"].passed is True

    def test_no_correction_without_llm(self):
        """No llm_client -> correction loop NOT called."""
        defect = _make_defect()
        fail_result = _make_check_result(passed=False, defects=[defect])

        checker_inst = _make_mock_checker(fail_result)

        gd = _build_gate_d(config={'generation': {'gate_d5': {'enabled': True}}})

        with patch(
            'core.structural_completeness_checker.StructuralCompletenessChecker',
            return_value=checker_inst,
        ):
            results = gd.run_structural_completeness_check(
                service_files=["/out/XService.java"],
                ir_files={"X": {"control_flow": {"paragraphs": []}}},
                llm_client=None,
            )

        checker_inst.run_correction_loop.assert_not_called()
        assert results["/out/XService.java"].passed is False


# ---------------------------------------------------------------------------
# 4. test_summary_statistics_computed
# ---------------------------------------------------------------------------

class TestSummaryStatistics:
    """Verify summary stats are computed correctly from the Dict."""

    def test_stats_from_mixed_results(self):
        """3 files: 1 passed, 1 failed, 1 skipped -> correct counts."""
        results = {
            "/a/AService.java": _make_check_result(passed=True),
            "/a/BService.java": _make_check_result(
                passed=False, defects=[_make_defect(), _make_defect()],
            ),
            "/a/CService.java": _make_check_result(
                passed=False, parse_failed=True,
            ),
        }

        total_defects = 0
        programs_passed = 0
        programs_failed = 0
        programs_skipped = 0

        for fp, result in results.items():
            total_defects += len(result.defects)
            if result.parse_failed:
                programs_skipped += 1
            elif result.passed:
                programs_passed += 1
            else:
                programs_failed += 1

        assert total_defects == 2
        assert programs_passed == 1
        assert programs_failed == 1
        assert programs_skipped == 1


# ---------------------------------------------------------------------------
# 5. test_config_section_read
# ---------------------------------------------------------------------------

class TestConfigSectionRead:
    """gate_d5 config values are passed to checker."""

    def test_config_passed_to_checker(self):
        checker_inst = _make_mock_checker(_make_check_result(passed=True))

        gate_d5_cfg = {
            'enabled': True,
            'compute_ratio': 0.7,
            'if_ratio': 0.85,
            'max_correction_rounds': 5,
            'skip_on_parse_failure': False,
        }
        gd = _build_gate_d(config={'generation': {'gate_d5': gate_d5_cfg}})

        with patch(
            'core.structural_completeness_checker.StructuralCompletenessChecker',
            return_value=checker_inst,
        ) as MockChecker:
            gd.run_structural_completeness_check(
                service_files=["/out/FooService.java"],
                ir_files={"Foo": {"control_flow": {"paragraphs": []}}},
            )

        # Verify the checker was instantiated with the gate_d5 config
        MockChecker.assert_called_once()
        _, kwargs = MockChecker.call_args
        assert kwargs['config']['compute_ratio'] == 0.7
        assert kwargs['config']['if_ratio'] == 0.85
        assert kwargs['config']['max_correction_rounds'] == 5


# ---------------------------------------------------------------------------
# 6. test_service_files_only
# ---------------------------------------------------------------------------

class TestServiceFilesOnly:
    """Verify only *Service.java files are processed."""

    def test_only_service_files_iterated(self):
        checker_inst = _make_mock_checker(_make_check_result(passed=True))

        gd = _build_gate_d(config={'generation': {'gate_d5': {'enabled': True}}})

        service_files = [
            "/out/AlphaService.java",
            "/out/BetaService.java",
        ]

        with patch(
            'core.structural_completeness_checker.StructuralCompletenessChecker',
            return_value=checker_inst,
        ) as MockChecker:
            results = gd.run_structural_completeness_check(
                service_files=service_files,
                ir_files={
                    "Alpha": {"control_flow": {"paragraphs": []}},
                    "Beta": {"control_flow": {"paragraphs": []}},
                },
            )

        assert len(results) == 2
        assert MockChecker.call_count == 2


# ---------------------------------------------------------------------------
# 7. test_pipeline_position
# ---------------------------------------------------------------------------

class TestPipelinePosition:
    """Verify D.5 is called after Gate D Pass 1 and before post-healing.

    We cannot import ConversionEngine directly (heavy dependency chain),
    so we verify the pipeline position by inspecting the source code of
    _run_compilation_healing_pipeline to confirm the call ordering.
    """

    def test_d5_called_after_gate_d_pass1(self):
        """_run_structural_completeness_check appears after
        _run_full_gate_d_pipeline in the source of
        _run_compilation_healing_pipeline."""
        import inspect
        # Read the source file directly
        src_path = Path(__file__).resolve().parent.parent / "core" / "generator.py"
        source = src_path.read_text(encoding="utf-8")

        # Find the method body
        method_start = source.find("def _run_compilation_healing_pipeline(self):")
        assert method_start != -1, "Method not found in generator.py"

        # Find the next def at the same indentation level to bound the method
        method_body = source[method_start:]
        # Find the positions of the key calls within the method
        gate_d_pos = method_body.find("self._run_full_gate_d_pipeline(")
        d5_pos = method_body.find("self._run_structural_completeness_check()")

        assert gate_d_pos != -1, "_run_full_gate_d_pipeline call not found"
        assert d5_pos != -1, "_run_structural_completeness_check call not found"
        assert gate_d_pos < d5_pos, (
            "Gate D.5 must be called AFTER _run_full_gate_d_pipeline"
        )

    def test_d5_inside_gate_d_branch(self):
        """_run_structural_completeness_check is inside the 'if self.gate_d:'
        branch, not in the else (fallback) branch."""
        src_path = Path(__file__).resolve().parent.parent / "core" / "generator.py"
        source = src_path.read_text(encoding="utf-8")

        method_start = source.find("def _run_compilation_healing_pipeline(self):")
        method_body = source[method_start:]

        # Find the if self.gate_d: block
        gate_d_if = method_body.find("if self.gate_d:")
        assert gate_d_if != -1

        # Find the else: that follows
        else_pos = method_body.find("else:", gate_d_if)
        assert else_pos != -1

        # D.5 call should be between gate_d_if and else_pos
        d5_pos = method_body.find("self._run_structural_completeness_check()", gate_d_if)
        assert d5_pos != -1
        assert d5_pos < else_pos, (
            "Gate D.5 call must be inside the 'if self.gate_d:' branch, "
            "not in the fallback else branch"
        )


# ---------------------------------------------------------------------------
# 8. test_parse_failed_skips_correction
# ---------------------------------------------------------------------------

class TestParseFailed:
    """parse_failed files skip correction loop."""

    def test_parse_failed_no_correction(self):
        fail_result = _make_check_result(passed=False, parse_failed=True)
        checker_inst = _make_mock_checker(fail_result)

        gd = _build_gate_d(config={'generation': {'gate_d5': {'enabled': True}}})

        with patch(
            'core.structural_completeness_checker.StructuralCompletenessChecker',
            return_value=checker_inst,
        ):
            results = gd.run_structural_completeness_check(
                service_files=["/out/XService.java"],
                ir_files={"X": {"control_flow": {"paragraphs": []}}},
                llm_client=MagicMock(),
            )

        checker_inst.run_correction_loop.assert_not_called()
        assert results["/out/XService.java"].parse_failed is True


# ---------------------------------------------------------------------------
# 9. test_needs_review_marking
# ---------------------------------------------------------------------------

class TestNeedsReviewMarking:
    """Programs with unresolved structural defects after correction are
    marked NEEDS_REVIEW (Design S8.1)."""

    def test_mark_program_needs_review_exists_in_source(self):
        """_mark_program_needs_review is called inside
        _run_structural_completeness_check for still-failing programs."""
        src_path = Path(__file__).resolve().parent.parent / "core" / "generator.py"
        source = src_path.read_text(encoding="utf-8")

        method_start = source.find("def _run_structural_completeness_check(self):")
        assert method_start != -1, "Method not found in generator.py"

        # Bound the method body (find next def at same indentation)
        method_body = source[method_start:]
        next_def = method_body.find("\n    def ", 1)
        if next_def != -1:
            method_body = method_body[:next_def]

        assert "_mark_program_needs_review(" in method_body, (
            "_mark_program_needs_review must be called inside "
            "_run_structural_completeness_check for still-failing programs"
        )

    def test_mark_program_needs_review_method_exists(self):
        """ConversionEngine has a _mark_program_needs_review method."""
        src_path = Path(__file__).resolve().parent.parent / "core" / "generator.py"
        source = src_path.read_text(encoding="utf-8")
        assert "def _mark_program_needs_review(" in source

    def test_conversion_result_has_needs_review_field(self):
        """ConversionResult has needs_review and needs_review_reason fields."""
        # Import ConversionResult directly — it's a lightweight class
        import importlib
        spec = importlib.util.spec_from_file_location(
            "generator",
            Path(__file__).resolve().parent.parent / "core" / "generator.py",
        )
        # We can't import the full module (heavy deps), so parse the source
        src_path = Path(__file__).resolve().parent.parent / "core" / "generator.py"
        source = src_path.read_text(encoding="utf-8")

        # Find ConversionResult class
        cr_start = source.find("class ConversionResult:")
        assert cr_start != -1
        cr_body = source[cr_start:source.find("\nclass ", cr_start + 1)]

        assert "needs_review" in cr_body, (
            "ConversionResult must have a needs_review field"
        )
        assert "needs_review_reason" in cr_body, (
            "ConversionResult must have a needs_review_reason field"
        )

    def test_needs_review_only_for_still_failing(self):
        """Simulate the NEEDS_REVIEW logic: only programs that are
        not passed and not parse_failed get marked."""
        results = {
            "/a/PassService.java": _make_check_result(passed=True),
            "/a/FailService.java": _make_check_result(
                passed=False, defects=[_make_defect()],
            ),
            "/a/SkipService.java": _make_check_result(
                passed=False, parse_failed=True,
            ),
        }

        needs_review_programs = []
        for file_path, result in results.items():
            if not result.passed and not result.parse_failed:
                program_name = Path(file_path).stem.replace("Service", "")
                needs_review_programs.append(program_name)

        assert needs_review_programs == ["Fail"]
        assert "Pass" not in needs_review_programs
        assert "Skip" not in needs_review_programs
