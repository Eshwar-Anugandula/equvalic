"""
Property-based tests for RetryOrchestrator using Hypothesis.

# Feature: repair-engine-v3, Property 4: Auto-Rollback Correctness
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from hypothesis import given, settings
from hypothesis import strategies as st

from core.retry_orchestrator import RetryOrchestrator, RetryResult


# ── Helpers ───────────────────────────────────────────────────────────


def _build_orchestrator_in(tmp_dir: Path):
    """Create a minimal RetryOrchestrator pointing at *tmp_dir* fixtures."""
    wave_plan = tmp_dir / "wave_plan.json"
    wave_plan.write_text('{"conversion_statuses": {}, "waves": []}')
    return RetryOrchestrator(
        wave_plan_path=str(wave_plan),
        artifacts_base_dir=str(tmp_dir / "artifacts"),
        output_dir=str(tmp_dir / "output"),
    )


# ── Strategies ────────────────────────────────────────────────────────

# Error counts: before in [0, 500], after in [0, 500]
_error_count = st.integers(min_value=0, max_value=500)


@st.composite
def _error_count_pair(draw: st.DrawFn):
    """Draw a (before, after) error-count pair."""
    before = draw(_error_count)
    after = draw(_error_count)
    return before, after


# ── Property 4: Auto-Rollback Correctness ─────────────────────────────
# **Validates: Requirements 2.1, 2.2, 2.6**
#
# For any pair of error counts (before, after) where before > 0 and
# after > before, and a valid snapshot exists, the RetryOrchestrator
# SHALL invoke restore_snapshot(), set RetryResult.auto_rolled_back to
# True, and populate RetryResult.rollback_reason with a string
# containing both error counts.  When before == 0 or after <= before,
# no rollback SHALL occur and auto_rolled_back SHALL remain False.


@given(pair=_error_count_pair())
@settings(max_examples=100)
def test_auto_rollback_correctness(pair):
    """
    # Feature: repair-engine-v3, Property 4: Auto-Rollback Correctness

    For any (before, after) error-count pair the rollback decision must
    match the specification: rollback iff after > before AND before > 0.

    **Validates: Requirements 2.1, 2.2, 2.6**
    """
    err_before, err_after = pair
    program = "TESTPROG"

    with tempfile.TemporaryDirectory() as td:
        tmp_path = Path(td)
        orch = _build_orchestrator_in(tmp_path)

        before_snapshot = {
            "compilation_error_count": err_before,
            "error_scope": "none",
        }
        after_snapshot = {
            "compilation_error_count": err_after,
            "error_scope": "none",
        }

        fake_snapshot_mgr = MagicMock()
        fake_snapshot_mgr.create_snapshot.return_value = "snap-001"
        fake_snapshot_mgr.restore_snapshot.return_value = {}

        mock_strategy = MagicMock()
        mock_strategy.strategy.value = "full_pipeline"
        mock_strategy.reason = "test"

        with (
            patch(
                "core.retry_orchestrator.RetryOrchestrator._run_pipeline",
                return_value=({}, True),
            ),
            patch(
                "core.retry_strategy.load_before_snapshot",
                side_effect=[before_snapshot, after_snapshot],
            ),
            patch(
                "core.retry_strategy.select_retry_strategy",
                return_value=mock_strategy,
            ),
            patch(
                "core.shared_module_generator.is_shared_module_frozen",
                return_value=True,
            ),
            patch(
                "core.snapshot_manager.SnapshotManager",
                return_value=fake_snapshot_mgr,
            ),
            patch.object(orch, "_check_program_status", return_value="FAILED"),
            patch.object(orch, "_set_program_status"),
            patch.object(orch, "_append_retry_history"),
            patch.object(orch, "_emit_event"),
            patch.object(orch, "_check_diminishing_returns"),
            patch.object(orch, "_get_retry_count", return_value=1),
        ):
            result: RetryResult = orch.execute_retry(program)

        # Determine expected rollback decision
        should_rollback = err_after > err_before and err_before > 0

        if should_rollback:
            # Rollback MUST have occurred
            assert result.auto_rolled_back is True, (
                f"Expected rollback for before={err_before}, after={err_after}"
            )
            assert result.rollback_reason is not None, (
                "rollback_reason must be populated when auto_rolled_back is True"
            )
            # Reason must contain both error counts
            assert str(err_before) in result.rollback_reason, (
                f"rollback_reason must contain before count {err_before}, "
                f"got: {result.rollback_reason!r}"
            )
            assert str(err_after) in result.rollback_reason, (
                f"rollback_reason must contain after count {err_after}, "
                f"got: {result.rollback_reason!r}"
            )
            # restore_snapshot must have been called
            fake_snapshot_mgr.restore_snapshot.assert_called_once()
        else:
            # No rollback
            assert result.auto_rolled_back is False, (
                f"No rollback expected for before={err_before}, after={err_after}"
            )
            assert result.rollback_reason is None, (
                f"rollback_reason should be None when no rollback, "
                f"got: {result.rollback_reason!r}"
            )
            # restore_snapshot must NOT have been called
            fake_snapshot_mgr.restore_snapshot.assert_not_called()


# ── Strategies for Property 6 ────────────────────────────────────────

# Method names: valid Java-ish identifiers
_method_name = st.from_regex(r"[a-zA-Z_][a-zA-Z0-9_]{0,30}", fullmatch=True)

_failed_methods_list = st.lists(_method_name, min_size=0, max_size=20)

_error_scope = st.sampled_from(["class_level", "method_local"])


# ── Property 6: Method Scope File Content Matches Error Scope ─────────
# **Validates: Requirements 3.5, 3.6**
#
# For any error scope value and list of failed methods, when
# _write_method_scope_file() is called:
# - If scope is "class_level", the written JSON SHALL have failed_methods
#   as an empty list and scope as "class_level"
# - If scope is "method_local", the written JSON SHALL have failed_methods
#   populated with the actual failed methods and scope as "method_local"


@given(scope=_error_scope, methods=_failed_methods_list)
@settings(max_examples=100)
def test_method_scope_file_content(scope, methods):
    """
    # Feature: repair-engine-v3, Property 6: Method Scope File Content

    For any error scope value and list of failed methods, the written
    retry_method_scope.json must match the scope rules.

    **Validates: Requirements 3.5, 3.6**
    """
    import json

    with tempfile.TemporaryDirectory() as td:
        tmp_path = Path(td)
        orch = _build_orchestrator_in(tmp_path)

        output_dir = tmp_path / "output"
        output_dir.mkdir(exist_ok=True)
        orch.output_dir = output_dir

        program = "TESTPROG"

        # Write a conversion_report.json that contains the methods
        # in the healing telemetry so _write_method_scope_file can
        # extract them for method_local scope.
        report = {
            "gate_d": {
                "manual_review_methods": list(methods),
            },
        }
        report_path = output_dir / "conversion_report.json"
        report_path.write_text(json.dumps(report), encoding="utf-8")

        # Call the method under test
        orch._write_method_scope_file(program, error_scope=scope)

        # Read back the written file
        scope_path = output_dir / "retry_method_scope.json"
        assert scope_path.is_file(), "retry_method_scope.json must be written"
        written = json.loads(scope_path.read_text(encoding="utf-8"))

        if scope == "class_level":
            # Req 3.5: class_level → empty failed_methods, scope="class_level"
            assert written["scope"] == "class_level", (
                f"Expected scope 'class_level', got {written['scope']!r}"
            )
            assert written["failed_methods"] == [], (
                f"Expected empty failed_methods for class_level, "
                f"got {written['failed_methods']!r}"
            )
        else:
            # scope == "method_local"
            # Req 3.6: method_local → failed_methods populated, scope="method_local"
            assert written["scope"] == "method_local", (
                f"Expected scope 'method_local', got {written['scope']!r}"
            )
            assert written["failed_methods"] == list(methods), (
                f"Expected failed_methods={methods!r}, "
                f"got {written['failed_methods']!r}"
            )


# ── Strategies for Property 7 ────────────────────────────────────────

# An (err_before, err_after) pair representing one retry attempt.
# err_before in [0, 500], err_after in [0, 500].
@st.composite
def _retry_attempt(draw: st.DrawFn):
    """Draw a single retry attempt as (err_before, err_after)."""
    before = draw(st.integers(min_value=0, max_value=500))
    after = draw(st.integers(min_value=0, max_value=500))
    return before, after


# A sequence of 0..10 retry attempts.
_retry_sequence = st.lists(_retry_attempt(), min_size=0, max_size=10)


def _expected_fix_rate(err_before: int, err_after: int) -> float:
    """Compute the fix rate the same way _append_retry_history does."""
    if err_before > 0:
        return round(max(0.0, (err_before - err_after) / err_before), 4)
    return 0.0


# ── Property 7: Fix-Rate Stop Condition ───────────────────────────────
# **Validates: Requirements 4.2, 4.3, 4.5, 4.6**
#
# For any sequence of fix rate values, _check_diminishing_returns() SHALL
# raise DiminishingReturnsWarning if and only if the last two entries are
# both below 0.10.  If fewer than two entries exist, no warning SHALL be
# raised.  Regression attempts (negative delta) SHALL be recorded as
# fix rate 0%.


@given(attempts=_retry_sequence)
@settings(max_examples=100)
def test_fix_rate_stop_condition(attempts):
    """
    # Feature: repair-engine-v3, Property 7: Fix-Rate Stop Condition

    For any sequence of (err_before, err_after) pairs appended as retry
    history, _check_diminishing_returns raises DiminishingReturnsWarning
    iff the last two recorded fix rates are both < 0.10.

    **Validates: Requirements 4.2, 4.3, 4.5, 4.6**
    """
    from core.retry_orchestrator import DiminishingReturnsWarning

    program = "FIXRATEPROG"

    with tempfile.TemporaryDirectory() as td:
        tmp_path = Path(td)
        orch = _build_orchestrator_in(tmp_path)

        # Append each attempt as retry history (uses real _append_retry_history)
        for err_before, err_after in attempts:
            orch._append_retry_history(
                program, "full_pipeline", success=(err_after < err_before),
                error_count_before=err_before,
                error_count_after=err_after,
            )

        # Compute expected fix rates the same way the implementation does
        expected_rates = [_expected_fix_rate(b, a) for b, a in attempts]

        # Determine whether warning should be raised
        should_warn = (
            len(expected_rates) >= 2
            and expected_rates[-1] < 0.10
            and expected_rates[-2] < 0.10
        )

        raised = False
        try:
            orch._check_diminishing_returns(program, retry_count=len(attempts))
        except DiminishingReturnsWarning:
            raised = True

        if should_warn:
            assert raised, (
                f"Expected DiminishingReturnsWarning for rates {expected_rates}, "
                f"last two: {expected_rates[-2:]}"
            )
        else:
            assert not raised, (
                f"Did NOT expect DiminishingReturnsWarning for rates "
                f"{expected_rates}, last two: "
                f"{expected_rates[-2:] if len(expected_rates) >= 2 else expected_rates}"
            )
