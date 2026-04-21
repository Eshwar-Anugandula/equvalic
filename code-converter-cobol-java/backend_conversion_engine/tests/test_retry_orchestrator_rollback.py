"""Unit tests for RetryOrchestrator auto-rollback behaviour.

Covers:
- Req 2.7: RetryResult has auto_rolled_back (bool, default False) and
           rollback_reason (Optional[str], default None).
- Req 2.3: Auto-rollback logs a warning containing program name, before
           error count, and after error count.
- Req 2.5: If restore_snapshot() fails, log the failure, set
           auto_rolled_back=False, and return RetryResult with
           regression_detected=True.
"""

from __future__ import annotations

import logging
from dataclasses import fields
from unittest.mock import MagicMock, patch

import pytest

from core.retry_orchestrator import RetryResult, RetryOrchestrator


# ── Req 2.7 — RetryResult default field values ──────────────────────


def test_retry_result_auto_rolled_back_defaults_to_false():
    result = RetryResult(
        success=True,
        program_name="TESTPROG",
        strategy_used="full_pipeline",
        gate_results={},
        compilation_status=True,
        error_count_before=0,
        error_count_after=0,
        errors=[],
        comparison={},
    )
    assert result.auto_rolled_back is False


def test_retry_result_rollback_reason_defaults_to_none():
    result = RetryResult(
        success=True,
        program_name="TESTPROG",
        strategy_used="full_pipeline",
        gate_results={},
        compilation_status=True,
        error_count_before=0,
        error_count_after=0,
        errors=[],
        comparison={},
    )
    assert result.rollback_reason is None


def test_retry_result_auto_rolled_back_field_is_bool():
    field_map = {f.name: f for f in fields(RetryResult)}
    assert "auto_rolled_back" in field_map
    assert field_map["auto_rolled_back"].type == "bool"


def test_retry_result_rollback_reason_field_is_optional_str():
    field_map = {f.name: f for f in fields(RetryResult)}
    assert "rollback_reason" in field_map
    assert "Optional[str]" in str(field_map["rollback_reason"].type)


def test_retry_result_to_dict_includes_rollback_fields():
    result = RetryResult(
        success=False,
        program_name="PROG1",
        strategy_used="from_gate_b",
        gate_results={"gate_b": "pass"},
        compilation_status=False,
        error_count_before=4,
        error_count_after=10,
        errors=["err"],
        comparison={},
        auto_rolled_back=True,
        rollback_reason="Regression: 4 → 10 errors",
    )
    d = result.to_dict()
    assert d["auto_rolled_back"] is True
    assert "4" in d["rollback_reason"]
    assert "10" in d["rollback_reason"]


# ── Req 2.3 — Auto-rollback logs warning with program name & counts ─


def _build_orchestrator(tmp_path):
    """Create a minimal RetryOrchestrator pointing at tmp_path fixtures."""
    wave_plan = tmp_path / "wave_plan.json"
    wave_plan.write_text('{"conversion_statuses": {}, "waves": []}')
    return RetryOrchestrator(
        wave_plan_path=str(wave_plan),
        artifacts_base_dir=str(tmp_path / "artifacts"),
        output_dir=str(tmp_path / "output"),
    )


def test_auto_rollback_logs_warning_with_program_and_counts(tmp_path, caplog):
    """When regression triggers auto-rollback, a WARNING log must contain
    the program name, the before count, and the after count (Req 2.3)."""
    orch = _build_orchestrator(tmp_path)

    program = "ORDINV"
    err_before = 4
    err_after = 34

    before_snapshot = {"compilation_error_count": err_before, "error_scope": "none"}
    after_snapshot = {"compilation_error_count": err_after, "error_scope": "none"}

    fake_snapshot_mgr = MagicMock()
    fake_snapshot_mgr.create_snapshot.return_value = "snap-001"
    fake_snapshot_mgr.restore_snapshot.return_value = {}

    with (
        patch("core.retry_orchestrator.RetryOrchestrator._run_pipeline", return_value=({}, True)),
        patch("core.retry_strategy.load_before_snapshot", side_effect=[before_snapshot, after_snapshot]),
        patch("core.retry_strategy.select_retry_strategy") as mock_select,
        patch("core.shared_module_generator.is_shared_module_frozen", return_value=True),
        patch("core.snapshot_manager.SnapshotManager", return_value=fake_snapshot_mgr),
        patch.object(orch, "_check_program_status", return_value="FAILED"),
        patch.object(orch, "_set_program_status"),
        patch.object(orch, "_append_retry_history"),
        patch.object(orch, "_emit_event"),
        patch.object(orch, "_check_diminishing_returns"),
        patch.object(orch, "_get_retry_count", return_value=1),
    ):
        mock_strategy = MagicMock()
        mock_strategy.strategy.value = "full_pipeline"
        mock_strategy.reason = "test"
        mock_select.return_value = mock_strategy

        with caplog.at_level(logging.WARNING, logger="core.retry_orchestrator"):
            result = orch.execute_retry(program)

    # The warning log must mention the program name and both error counts
    warning_msgs = [r.message for r in caplog.records if r.levelno == logging.WARNING]
    rollback_warnings = [m for m in warning_msgs if "Auto-rolled back" in m or "auto-roll" in m.lower()]
    assert len(rollback_warnings) >= 1, f"Expected auto-rollback warning log, got: {warning_msgs}"
    msg = rollback_warnings[0]
    assert program in msg
    assert str(err_before) in msg
    assert str(err_after) in msg

    # Also verify the result fields
    assert result.auto_rolled_back is True
    assert result.regression_detected is True


# ── Req 2.5 — restore_snapshot failure handled gracefully ────────────


def test_restore_snapshot_failure_sets_auto_rolled_back_false(tmp_path, caplog):
    """If restore_snapshot() raises, auto_rolled_back must be False and
    regression_detected must be True (Req 2.5)."""
    orch = _build_orchestrator(tmp_path)

    program = "FAILPROG"
    err_before = 5
    err_after = 20

    before_snapshot = {"compilation_error_count": err_before, "error_scope": "none"}
    after_snapshot = {"compilation_error_count": err_after, "error_scope": "none"}

    fake_snapshot_mgr = MagicMock()
    fake_snapshot_mgr.create_snapshot.return_value = "snap-002"
    fake_snapshot_mgr.restore_snapshot.side_effect = RuntimeError("disk full")

    with (
        patch("core.retry_orchestrator.RetryOrchestrator._run_pipeline", return_value=({}, True)),
        patch("core.retry_strategy.load_before_snapshot", side_effect=[before_snapshot, after_snapshot]),
        patch("core.retry_strategy.select_retry_strategy") as mock_select,
        patch("core.shared_module_generator.is_shared_module_frozen", return_value=True),
        patch("core.snapshot_manager.SnapshotManager", return_value=fake_snapshot_mgr),
        patch.object(orch, "_check_program_status", return_value="FAILED"),
        patch.object(orch, "_set_program_status"),
        patch.object(orch, "_append_retry_history"),
        patch.object(orch, "_emit_event"),
        patch.object(orch, "_check_diminishing_returns"),
        patch.object(orch, "_get_retry_count", return_value=1),
    ):
        mock_strategy = MagicMock()
        mock_strategy.strategy.value = "full_pipeline"
        mock_strategy.reason = "test"
        mock_select.return_value = mock_strategy

        with caplog.at_level(logging.ERROR, logger="core.retry_orchestrator"):
            result = orch.execute_retry(program)

    # Must NOT crash — returns a result
    assert result.auto_rolled_back is False
    assert result.regression_detected is True

    # Must log the failure
    error_msgs = [r.message for r in caplog.records if r.levelno == logging.ERROR]
    rollback_errors = [m for m in error_msgs if "Auto-rollback failed" in m or "rollback" in m.lower()]
    assert len(rollback_errors) >= 1, f"Expected rollback failure log, got: {error_msgs}"
    assert program in rollback_errors[0]
