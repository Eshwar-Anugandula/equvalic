"""Unit tests for fix-rate computation and stop-condition logic.

Covers:
- Req 4.1: fix_rate = (errors_before - errors_after) / errors_before
           when errors_before > 0.
- Req 4.5: Regression (negative fix rate) is recorded as 0%.
- Req 4.6: Fewer than 2 retry attempts → skip fix-rate stop check.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.retry_orchestrator import (
    DiminishingReturnsWarning,
    RetryOrchestrator,
)


# ── Helpers ──────────────────────────────────────────────────────────


def _build_orchestrator(tmp_path: Path) -> RetryOrchestrator:
    """Create a minimal RetryOrchestrator with an empty wave plan."""
    wave_plan = tmp_path / "wave_plan.json"
    wave_plan.write_text(json.dumps({
        "conversion_statuses": {},
        "waves": [],
    }))
    return RetryOrchestrator(
        wave_plan_path=str(wave_plan),
        artifacts_base_dir=str(tmp_path / "artifacts"),
        output_dir=str(tmp_path / "output"),
    )


def _read_fix_rate(tmp_path: Path, program: str) -> float:
    """Read the last fix_rate recorded in the wave plan for *program*."""
    wp = json.loads((tmp_path / "wave_plan.json").read_text())
    history = wp["conversion_statuses"][program]["history"]
    retry_entries = [h for h in history if h.get("action") == "retry"]
    return retry_entries[-1]["fix_rate"]


# ── Req 4.1 — fix rate computation with known values ────────────────


def test_fix_rate_50_percent(tmp_path):
    """10 errors before, 5 after → fix_rate = 0.5 (50%)."""
    orch = _build_orchestrator(tmp_path)
    orch._append_retry_history("PROG1", "full_pipeline", False,
                               error_count_before=10, error_count_after=5)
    assert _read_fix_rate(tmp_path, "PROG1") == 0.5


def test_fix_rate_100_percent(tmp_path):
    """All errors fixed → fix_rate = 1.0 (100%)."""
    orch = _build_orchestrator(tmp_path)
    orch._append_retry_history("PROG1", "full_pipeline", True,
                               error_count_before=8, error_count_after=0)
    assert _read_fix_rate(tmp_path, "PROG1") == 1.0


def test_fix_rate_zero_when_no_improvement(tmp_path):
    """Same error count before and after → fix_rate = 0.0."""
    orch = _build_orchestrator(tmp_path)
    orch._append_retry_history("PROG1", "full_pipeline", False,
                               error_count_before=7, error_count_after=7)
    assert _read_fix_rate(tmp_path, "PROG1") == 0.0


def test_fix_rate_zero_when_errors_before_is_zero(tmp_path):
    """errors_before == 0 → fix_rate = 0.0 (avoid division by zero)."""
    orch = _build_orchestrator(tmp_path)
    orch._append_retry_history("PROG1", "full_pipeline", True,
                               error_count_before=0, error_count_after=0)
    assert _read_fix_rate(tmp_path, "PROG1") == 0.0


# ── Req 4.5 — regression recorded as 0% ─────────────────────────────


def test_fix_rate_clamped_to_zero_on_regression(tmp_path):
    """More errors after than before → fix_rate clamped to 0.0 (Req 4.5)."""
    orch = _build_orchestrator(tmp_path)
    orch._append_retry_history("PROG1", "full_pipeline", False,
                               error_count_before=4, error_count_after=34)
    assert _read_fix_rate(tmp_path, "PROG1") == 0.0


# ── Req 4.6 — fewer than 2 retries skips stop check ─────────────────


def test_no_warning_with_zero_retries(tmp_path):
    """No retry history at all → _check_diminishing_returns does nothing."""
    orch = _build_orchestrator(tmp_path)
    # Should not raise
    orch._check_diminishing_returns("PROG1", 0)


def test_no_warning_with_one_retry(tmp_path):
    """Only one retry entry → skip the fix-rate stop check."""
    orch = _build_orchestrator(tmp_path)
    orch._append_retry_history("PROG1", "full_pipeline", False,
                               error_count_before=10, error_count_after=10)
    # Should not raise even though the single fix_rate is 0%
    orch._check_diminishing_returns("PROG1", 1)


def test_warning_raised_with_two_low_fix_rates(tmp_path):
    """Two consecutive fix rates < 10% → DiminishingReturnsWarning."""
    orch = _build_orchestrator(tmp_path)
    # First retry: 5% fix rate (20 → 19)
    orch._append_retry_history("PROG1", "full_pipeline", False,
                               error_count_before=20, error_count_after=19)
    # Second retry: 0% fix rate (19 → 19)
    orch._append_retry_history("PROG1", "full_pipeline", False,
                               error_count_before=19, error_count_after=19)
    with pytest.raises(DiminishingReturnsWarning, match="PROG1"):
        orch._check_diminishing_returns("PROG1", 2)


def test_no_warning_when_recent_fix_rate_above_threshold(tmp_path):
    """Last fix rate >= 10% → no warning even if the one before was low."""
    orch = _build_orchestrator(tmp_path)
    # First retry: 0% fix rate
    orch._append_retry_history("PROG1", "full_pipeline", False,
                               error_count_before=10, error_count_after=10)
    # Second retry: 50% fix rate
    orch._append_retry_history("PROG1", "full_pipeline", False,
                               error_count_before=10, error_count_after=5)
    # Should not raise
    orch._check_diminishing_returns("PROG1", 2)
