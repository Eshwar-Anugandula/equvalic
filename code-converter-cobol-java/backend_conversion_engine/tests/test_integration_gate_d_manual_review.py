"""
Integration tests: Gate D MANUAL_REVIEW abort on repeated fix.

End-to-end flow: same fix applied twice -> MANUAL_REVIEW -> file flagged -> healing aborted.

Validates: Requirements 4.11, 21.7

NOTE: Does NOT import ConversionEngine directly (too many dependencies).
Uses GateDLLMGovernor directly and SimpleNamespace stubs for integration context.
"""

import json
import logging
import os
from types import SimpleNamespace

import pytest

from core.gate_d_llm_governor import (
    GateDLLMGovernor,
    LLMTriggerPhase,
    ManualReviewFlag,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_governor(tmp_path: str) -> GateDLLMGovernor:
    """Create a governor with a temp persistence file."""
    persistence_file = os.path.join(tmp_path, "governor_test.json")
    return GateDLLMGovernor(
        max_iterations=5,
        max_llm_attempts_per_error=2,
        persistence_file=persistence_file,
    )


def _record_fix(governor: GateDLLMGovernor, iteration: int, error_msg: str,
                file_path: str, fix: str, success: bool = False,
                line_number: int = 10) -> None:
    """Record an LLM usage with the given fix."""
    governor.record_llm_usage(
        iteration=iteration,
        error_message=error_msg,
        file_path=file_path,
        line_number=line_number,
        llm_response=f"LLM suggested: {fix}",
        fix_applied=fix,
        success=success,
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestSameFixTwiceTriggersManualReview:
    """Same fix applied twice -> governor detects repeated fix -> refuses LLM.

    The governor's _check_persistent_attempts detects that the same fix was
    applied multiple times and returns a skip reason, effectively aborting
    further LLM healing for that error.

    Validates: Requirement 4.11
    """

    def test_repeated_fix_detected_and_llm_refused(self, tmp_path):
        governor = _make_governor(str(tmp_path))
        error_msg = "cannot find symbol: variable wsBalance"
        file_path = "AccountService.java"
        fix = "private BigDecimal wsBalance = BigDecimal.ZERO;"

        # Apply the same fix twice
        _record_fix(governor, 3, error_msg, file_path, fix, success=False)
        _record_fix(governor, 4, error_msg, file_path, fix, success=False)

        # Governor should refuse LLM for this error
        should_trigger, reason = governor.should_trigger_llm(
            iteration=5,
            error_message=error_msg,
            error_type="CANNOT_FIND_SYMBOL_VARIABLE",
            file_path=file_path,
            line_number=10,
        )
        assert should_trigger is False
        assert "same fix" in reason.lower() or "skip" in reason.lower()

    def test_repeated_fix_added_to_failed_patterns(self, tmp_path):
        governor = _make_governor(str(tmp_path))
        error_msg = "cannot find symbol: variable wsBalance"
        file_path = "AccountService.java"
        fix = "private BigDecimal wsBalance = BigDecimal.ZERO;"

        _record_fix(governor, 3, error_msg, file_path, fix, success=False)
        _record_fix(governor, 4, error_msg, file_path, fix, success=False)

        # The fix hash should be in failed_fix_patterns
        fix_hash = governor._generate_fix_hash(fix)
        assert fix_hash in governor.failed_fix_patterns


class TestManualReviewFlagsFile:
    """MANUAL_REVIEW flags the file for human review.

    Manual review flags are created when:
    - Max LLM attempts exceeded with all different fixes (via _check_persistent_attempts)
    - Same fix detected via _check_abort_conditions
    - Iteration exceeds max_iterations (MANUAL_REVIEW phase)

    Validates: Requirement 4.11
    """

    def test_max_iterations_exceeded_flags_manual_review(self, tmp_path):
        """Iteration beyond max_iterations triggers MANUAL_REVIEW phase and flags file."""
        governor = _make_governor(str(tmp_path))
        error_msg = "complex type error"
        file_path = "PayrollService.java"

        # Iteration 6 is beyond max_iterations=5 -> MANUAL_REVIEW phase
        governor.should_trigger_llm(
            iteration=6,
            error_message=error_msg,
            error_type="COMPLEX_ERROR",
            file_path=file_path,
            line_number=10,
        )

        flags = [f for f in governor.manual_review_flags if f.file_path == file_path]
        assert len(flags) >= 1

    def test_flag_contains_file_path_and_reason(self, tmp_path):
        governor = _make_governor(str(tmp_path))
        file_path = "InvoiceService.java"

        governor.should_trigger_llm(
            iteration=6,
            error_message="method not found: calculateTotal",
            error_type="METHOD_NOT_FOUND",
            file_path=file_path,
            line_number=10,
        )

        flags = [f for f in governor.manual_review_flags if f.file_path == file_path]
        assert len(flags) >= 1
        assert flags[-1].reason  # reason is non-empty
        assert flags[-1].file_path == file_path

    def test_different_fixes_max_attempts_flags_manual_review(self, tmp_path):
        """Two different fixes for same error, max attempts exceeded -> flags for review."""
        governor = _make_governor(str(tmp_path))
        error_msg = "cannot find symbol: variable wsAmount"
        file_path = "TransferService.java"

        # Two DIFFERENT fixes for the same error
        _record_fix(governor, 3, error_msg, file_path, "int wsAmount = 0;", success=False)
        _record_fix(governor, 4, error_msg, file_path, "long wsAmount = 0L;", success=False)

        # Trigger the check — _check_persistent_attempts sees 2 attempts with
        # 2 unique fixes, so it flags for manual review
        governor.should_trigger_llm(
            iteration=5,
            error_message=error_msg,
            error_type="CANNOT_FIND_SYMBOL_VARIABLE",
            file_path=file_path,
            line_number=10,
        )

        flags = [f for f in governor.manual_review_flags if f.file_path == file_path]
        assert len(flags) >= 1
        assert flags[-1].severity == "medium"


class TestHealingAbortedOnManualReview:
    """Healing is aborted when MANUAL_REVIEW is reached.

    Validates: Requirements 4.11, 21.7
    """

    def test_governor_refuses_llm_after_repeated_fix(self, tmp_path):
        governor = _make_governor(str(tmp_path))
        error_msg = "cannot find symbol: variable wsRate"
        file_path = "LoanService.java"
        fix = "double wsRate = 0.0;"

        # Record same fix twice
        _record_fix(governor, 3, error_msg, file_path, fix, success=False)
        _record_fix(governor, 4, error_msg, file_path, fix, success=False)

        # All subsequent LLM trigger requests for this error should be refused
        for iteration in [5, 6, 7]:
            should_trigger, reason = governor.should_trigger_llm(
                iteration=iteration,
                error_message=error_msg,
                error_type="CANNOT_FIND_SYMBOL_VARIABLE",
                file_path=file_path,
                line_number=10,
            )
            assert should_trigger is False

    def test_iteration_beyond_max_triggers_manual_review_phase(self, tmp_path):
        governor = _make_governor(str(tmp_path))

        # Iteration 6 is beyond max_iterations=5 -> MANUAL_REVIEW phase
        should_trigger, reason = governor.should_trigger_llm(
            iteration=6,
            error_message="some error",
            error_type="UNKNOWN",
            file_path="SomeService.java",
            line_number=1,
        )
        assert should_trigger is False
        assert "manual review" in reason.lower() or "max iterations" in reason.lower()

    def test_healing_loop_simulation_aborts_on_repeated_fix(self, tmp_path):
        """Simulate a healing loop: governor refuses LLM after repeated fix,
        effectively aborting healing for that file."""
        governor = _make_governor(str(tmp_path))
        error_msg = "incompatible types: cannot convert"
        file_path = "DataService.java"
        fix = "return String.valueOf(result);"

        healing_aborted = False

        for iteration in range(1, 8):
            should_trigger, reason = governor.should_trigger_llm(
                iteration, error_msg, "INCOMPATIBLE_TYPES", file_path, 10,
            )

            if not should_trigger and iteration >= 3:
                # Simulate: if LLM not triggered and we're past deterministic phase,
                # check if it's due to repeated fix detection
                if "same fix" in reason.lower() or "skip" in reason.lower():
                    healing_aborted = True
                    break

            # Simulate applying the same fix in iterations 3 and 4
            if iteration in [3, 4]:
                _record_fix(governor, iteration, error_msg, file_path, fix, success=False)

        assert healing_aborted is True


class TestFourPhaseGovernorProgression:
    """Governor progresses through 4 phases: DETERMINISTIC_ONLY -> SELECTIVE_LLM ->
    FINAL_REFACTORING -> MANUAL_REVIEW based on iteration count.

    Validates: Requirements 4.8, 4.11
    """

    def test_iterations_1_2_are_deterministic_only(self, tmp_path):
        governor = _make_governor(str(tmp_path))

        for iteration in [1, 2]:
            phase = governor._get_llm_trigger_phase(iteration)
            assert phase == LLMTriggerPhase.DETERMINISTIC_ONLY

    def test_iterations_3_4_are_selective_llm(self, tmp_path):
        governor = _make_governor(str(tmp_path))

        for iteration in [3, 4]:
            phase = governor._get_llm_trigger_phase(iteration)
            assert phase == LLMTriggerPhase.SELECTIVE_LLM

    def test_iteration_5_is_final_refactoring(self, tmp_path):
        governor = _make_governor(str(tmp_path))

        phase = governor._get_llm_trigger_phase(5)
        assert phase == LLMTriggerPhase.FINAL_REFACTORING

    def test_iteration_6_plus_is_manual_review(self, tmp_path):
        governor = _make_governor(str(tmp_path))

        for iteration in [6, 7, 10]:
            phase = governor._get_llm_trigger_phase(iteration)
            assert phase == LLMTriggerPhase.MANUAL_REVIEW

    def test_phases_are_strictly_forward(self, tmp_path):
        """Phase transitions must be monotonically forward — never regress."""
        governor = _make_governor(str(tmp_path))

        phase_order = [
            LLMTriggerPhase.DETERMINISTIC_ONLY,
            LLMTriggerPhase.SELECTIVE_LLM,
            LLMTriggerPhase.FINAL_REFACTORING,
            LLMTriggerPhase.MANUAL_REVIEW,
        ]

        last_idx = -1
        for iteration in range(1, 8):
            phase = governor._get_llm_trigger_phase(iteration)
            idx = phase_order.index(phase)
            assert idx >= last_idx, (
                f"Phase regressed at iteration {iteration}: "
                f"{phase_order[last_idx].value} -> {phase.value}"
            )
            last_idx = idx

    def test_deterministic_phase_refuses_llm(self, tmp_path):
        """Iterations 1-2 should never trigger LLM regardless of error complexity."""
        governor = _make_governor(str(tmp_path))

        for iteration in [1, 2]:
            should_trigger, reason = governor.should_trigger_llm(
                iteration=iteration,
                error_message="incompatible types in complex nested expression",
                error_type="INCOMPATIBLE_TYPES",
                file_path="Service.java",
                line_number=10,
            )
            assert should_trigger is False
            assert "deterministic" in reason.lower()

    def test_final_refactoring_triggers_llm(self, tmp_path):
        """Iteration 5 should trigger LLM for comprehensive analysis."""
        governor = _make_governor(str(tmp_path))

        should_trigger, reason = governor.should_trigger_llm(
            iteration=5,
            error_message="some remaining error",
            error_type="UNKNOWN",
            file_path="Service.java",
            line_number=10,
        )
        assert should_trigger is True
        assert "final refactoring" in reason.lower()


class TestLLMUsageHistoryPersistsToJSON:
    """LLM usage history persists to JSON between sessions for crash recovery.

    Validates: Requirements 4.10, 20.3
    """

    def test_persistence_file_created_after_record(self, tmp_path):
        governor = _make_governor(str(tmp_path))
        persistence_file = governor.persistence_file

        _record_fix(governor, 3, "some error", "File.java", "some fix")

        assert os.path.exists(persistence_file)

    def test_persisted_data_contains_usage_history(self, tmp_path):
        governor = _make_governor(str(tmp_path))

        _record_fix(governor, 3, "type error", "Calc.java", "cast to int")

        with open(governor.persistence_file, "r") as f:
            data = json.load(f)

        assert "llm_usage_history" in data
        assert len(data["llm_usage_history"]) == 1
        assert data["llm_usage_history"][0]["fix_applied"] == "cast to int"

    def test_persisted_data_contains_manual_review_flags(self, tmp_path):
        governor = _make_governor(str(tmp_path))

        # Trigger manual review by exceeding max iterations
        governor.should_trigger_llm(
            iteration=6,
            error_message="persistent error",
            error_type="UNKNOWN",
            file_path="Flagged.java",
            line_number=1,
        )

        with open(governor.persistence_file, "r") as f:
            data = json.load(f)

        assert "manual_review_flags" in data
        assert len(data["manual_review_flags"]) >= 1
        assert data["manual_review_flags"][-1]["file_path"] == "Flagged.java"

    def test_new_governor_loads_previous_session_data(self, tmp_path):
        """Simulate crash recovery: create governor, record data, create new governor
        from same persistence file, verify data is loaded."""
        governor1 = _make_governor(str(tmp_path))
        _record_fix(governor1, 3, "error A", "FileA.java", "fix A")
        _record_fix(governor1, 4, "error B", "FileB.java", "fix B")

        # Simulate restart — new governor with same persistence file
        governor2 = GateDLLMGovernor(
            max_iterations=5,
            max_llm_attempts_per_error=2,
            persistence_file=governor1.persistence_file,
        )

        assert len(governor2.llm_usage_history) == 2
        assert governor2.llm_usage_history[0].fix_applied == "fix A"
        assert governor2.llm_usage_history[1].fix_applied == "fix B"

    def test_crash_recovery_preserves_repeated_fix_detection(self, tmp_path):
        """After crash recovery, repeated fix detection still works across sessions."""
        governor1 = _make_governor(str(tmp_path))
        error_msg = "cannot find symbol: variable wsTotal"
        file_path = "TotalService.java"
        fix = "BigDecimal wsTotal = BigDecimal.ZERO;"

        # Record same fix twice in first session
        _record_fix(governor1, 3, error_msg, file_path, fix, success=False)
        _record_fix(governor1, 4, error_msg, file_path, fix, success=False)

        # Simulate restart
        governor2 = GateDLLMGovernor(
            max_iterations=5,
            max_llm_attempts_per_error=2,
            persistence_file=governor1.persistence_file,
        )

        # New session should still detect the repeated fix
        should_trigger, reason = governor2.should_trigger_llm(
            iteration=5,
            error_message=error_msg,
            error_type="CANNOT_FIND_SYMBOL_VARIABLE",
            file_path=file_path,
            line_number=10,
        )
        assert should_trigger is False

    def test_persisted_data_includes_convergence_history(self, tmp_path):
        governor = _make_governor(str(tmp_path))

        governor.update_convergence_metrics(
            iteration=1, error_count=10, error_types=["TYPE_ERROR"],
            llm_triggers=0, deterministic_fixes=3, failed_fixes=0,
        )

        with open(governor.persistence_file, "r") as f:
            data = json.load(f)

        assert "convergence_history" in data
        assert len(data["convergence_history"]) == 1
        assert data["convergence_history"][0]["error_count"] == 10


class TestEndToEndRepeatedFixManualReviewAbort:
    """End-to-end: repeated fix -> detection -> MANUAL_REVIEW -> abort.

    Simulates the full Gate D healing loop where the same fix is applied
    twice, the governor detects it, flags the file for manual review,
    and the healing loop aborts for that file.

    Validates: Requirements 4.11, 21.7
    """

    def test_full_flow_repeated_fix_to_abort(self, tmp_path):
        """Complete end-to-end scenario:
        1. Deterministic phase (iter 1-2): no LLM
        2. Selective phase (iter 3): LLM triggered, fix applied
        3. Selective phase (iter 4): same fix applied again
        4. Final refactoring (iter 5): governor detects repeated fix, refuses LLM
        5. File flagged for manual review, healing aborted
        """
        governor = _make_governor(str(tmp_path))
        error_msg = "incompatible types: BigDecimal cannot be converted to String"
        file_path = "ReportService.java"
        fix = "return wsAmount.toString();"

        healing_iterations = []
        aborted = False
        abort_reason = ""

        for iteration in range(1, 8):
            should_trigger, reason = governor.should_trigger_llm(
                iteration, error_msg, "INCOMPATIBLE_TYPES", file_path, 25,
            )

            healing_iterations.append({
                "iteration": iteration,
                "should_trigger": should_trigger,
                "reason": reason,
            })

            # Simulate applying the same fix in iterations 3 and 4
            if should_trigger and iteration in [3, 4]:
                _record_fix(governor, iteration, error_msg, file_path, fix, success=False)

            # Check for abort: LLM refused in selective/final phase due to repeated fix
            if not should_trigger and iteration >= 3:
                if ("same fix" in reason.lower() or "skip" in reason.lower()
                        or "manual review" in reason.lower()
                        or "max" in reason.lower()):
                    aborted = True
                    abort_reason = reason
                    break

        # Verify the flow
        assert aborted is True, f"Healing should have been aborted. Iterations: {healing_iterations}"
        assert len(governor.manual_review_flags) >= 1 or "manual review" in abort_reason.lower()

    def test_abort_persists_across_sessions(self, tmp_path):
        """After abort, a new session still knows the file was flagged.

        The governor persists LLM usage history and failed_fix_patterns to JSON.
        A new governor instance loading the same persistence file will detect
        the repeated fix and refuse LLM for that error.
        """
        governor1 = _make_governor(str(tmp_path))
        error_msg = "cannot find symbol: method processData"
        file_path = "ProcessorService.java"
        fix = "public void processData() { /* TODO */ }"

        # Record same fix twice — this adds the fix hash to failed_fix_patterns
        _record_fix(governor1, 3, error_msg, file_path, fix, success=False)
        _record_fix(governor1, 4, error_msg, file_path, fix, success=False)

        # Trigger the abort check so persistent data is saved
        governor1.should_trigger_llm(5, error_msg, "METHOD_NOT_FOUND", file_path, 10)

        # Simulate restart — new governor with same persistence file
        governor2 = GateDLLMGovernor(
            max_iterations=5,
            max_llm_attempts_per_error=2,
            persistence_file=governor1.persistence_file,
        )

        # New session should still refuse LLM for this error
        should_trigger, _ = governor2.should_trigger_llm(
            5, error_msg, "METHOD_NOT_FOUND", file_path, 10,
        )
        assert should_trigger is False

        # The failed fix pattern should be loaded from persistent storage
        fix_hash = governor2._generate_fix_hash(fix)
        assert fix_hash in governor2.failed_fix_patterns

    def test_unrelated_errors_not_affected_by_abort(self, tmp_path):
        """Aborting healing for one file should not affect other files."""
        governor = _make_governor(str(tmp_path))

        # Abort healing for FileA
        error_a = "cannot find symbol: variable x"
        fix_a = "int x = 0;"
        _record_fix(governor, 3, error_a, "FileA.java", fix_a, success=False)
        _record_fix(governor, 4, error_a, "FileA.java", fix_a, success=False)

        # FileB should still be eligible for LLM healing
        should_trigger, reason = governor.should_trigger_llm(
            iteration=5,
            error_message="different error in different file",
            error_type="UNKNOWN",
            file_path="FileB.java",
            line_number=10,
        )
        assert should_trigger is True
