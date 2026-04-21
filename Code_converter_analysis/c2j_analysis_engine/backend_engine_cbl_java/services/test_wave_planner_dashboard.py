"""
Unit tests for WavePlannerService executive dashboard metrics (Task 5).

Tests cover:
  - get_dashboard_metrics: missing plan, progress, cost, timeline, snapshots
  - _compute_velocity: < 2 completed waves → None, >= 2 → programs/week
  - _project_completion_date: velocity-based and estimate-based paths
  - _build_weekly_snapshots: cumulative ordering, empty when no completed waves
  - Progress percentages bounded [0, 100]
"""

import json
import pytest
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.wave_planner_service import WavePlannerService


# ── Helpers ───────────────────────────────────────────────────────────────────

def make_service() -> WavePlannerService:
    return WavePlannerService()


def _make_status_entry(status: str) -> dict:
    now = datetime.utcnow().isoformat() + "Z"
    return {
        "status": status,
        "updated_at": now,
        "blocked_reason": None,
        "history": [{"status": status, "timestamp": now, "action": "initial"}],
    }


def _make_wave(
    wave_id: str,
    wave_index: int,
    programs: list,
    status: str = "PENDING",
    start_date: str = None,
    end_date: str = None,
    actual_cost: float = 0.0,
    llm_cost_estimate: float = 10.0,
    total_loc: int = 1000,
    total_effort_weeks: float = 2.0,
) -> dict:
    return {
        "wave_id": wave_id,
        "wave_index": wave_index,
        "label": f"Wave {wave_index + 1}",
        "status": status,
        "start_date": start_date,
        "end_date": end_date,
        "actual_cost": actual_cost,
        "programs": [
            {"name": p, "loc": 200, "dependencies": [], "equivalic_score": 20.0}
            for p in programs
        ],
        "metrics": {
            "program_count": len(programs),
            "total_loc": total_loc,
            "total_effort_weeks": total_effort_weeks,
            "testing_effort_weeks": total_effort_weeks * 0.4,
            "llm_cost_estimate": llm_cost_estimate,
            "aggregate_risk_score": 20.0,
            "requires_architect_review": False,
        },
    }


def _make_plan(waves: list, statuses: dict = None, project_id: str = "test") -> dict:
    if statuses is None:
        statuses = {}
        for wave in waves:
            for prog in wave.get("programs", []):
                statuses[prog["name"]] = _make_status_entry("NOT_STARTED")
    return {
        "metadata": {
            "project_id": project_id,
            "project_name": "Test Project",
            "generated_at": "2024-01-01T00:00:00Z",
        },
        "waves": waves,
        "conversion_statuses": statuses,
        "edit_history": [],
    }


def _write_plan(tmp_path: Path, plan: dict) -> Path:
    analysis_dir = tmp_path / "analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)
    plan_file = analysis_dir / "wave_plan.json"
    with open(plan_file, "w") as f:
        json.dump(plan, f)
    return plan_file


# ── get_dashboard_metrics ─────────────────────────────────────────────────────

def test_dashboard_no_wave_plan(tmp_path):
    """Returns error when wave plan file doesn't exist."""
    svc = make_service()
    result = svc.get_dashboard_metrics(tmp_path)
    assert result["success"] is False
    assert "not generated" in result["error"].lower()


def test_dashboard_basic_structure(tmp_path):
    """Returns all required top-level keys on success."""
    svc = make_service()
    waves = [_make_wave("wave_1", 0, ["PROG_A", "PROG_B"])]
    plan = _make_plan(waves)
    _write_plan(tmp_path, plan)

    result = svc.get_dashboard_metrics(tmp_path)
    assert result["success"] is True
    assert "progress" in result
    assert "cost" in result
    assert "timeline" in result
    assert "weekly_snapshots" in result


def test_dashboard_progress_all_not_started(tmp_path):
    """All NOT_STARTED → 0% converted."""
    svc = make_service()
    waves = [_make_wave("wave_1", 0, ["A", "B", "C"])]
    plan = _make_plan(waves)
    _write_plan(tmp_path, plan)

    result = svc.get_dashboard_metrics(tmp_path)
    progress = result["progress"]
    assert progress["total_programs"] == 3
    assert progress["programs_converted_pct"] == 0.0
    assert progress["loc_converted_pct"] == 0.0
    assert progress["current_wave"] is None


def test_dashboard_progress_some_converted(tmp_path):
    """Converted programs reflected in percentage."""
    svc = make_service()
    waves = [_make_wave("wave_1", 0, ["A", "B", "C", "D"])]
    statuses = {
        "A": _make_status_entry("CONVERTED"),
        "B": _make_status_entry("CONVERTED"),
        "C": _make_status_entry("NOT_STARTED"),
        "D": _make_status_entry("IN_FLIGHT"),
    }
    plan = _make_plan(waves, statuses)
    _write_plan(tmp_path, plan)

    result = svc.get_dashboard_metrics(tmp_path)
    progress = result["progress"]
    assert progress["programs_converted_pct"] == 50.0
    assert progress["programs_by_status"]["CONVERTED"] == 2
    assert progress["programs_by_status"]["IN_FLIGHT"] == 1


def test_dashboard_current_wave_in_progress(tmp_path):
    """current_wave is the first IN_PROGRESS wave."""
    svc = make_service()
    waves = [
        _make_wave("wave_1", 0, ["A"], status="COMPLETED"),
        _make_wave("wave_2", 1, ["B"], status="IN_PROGRESS"),
        _make_wave("wave_3", 2, ["C"], status="PENDING"),
    ]
    plan = _make_plan(waves)
    _write_plan(tmp_path, plan)

    result = svc.get_dashboard_metrics(tmp_path)
    assert result["progress"]["current_wave"] == "wave_2"


def test_dashboard_cost_aggregation(tmp_path):
    """Cost fields aggregate correctly across waves."""
    svc = make_service()
    waves = [
        _make_wave("wave_1", 0, ["A"], status="COMPLETED", actual_cost=11.0, llm_cost_estimate=12.0),
        _make_wave("wave_2", 1, ["B"], status="PENDING", actual_cost=0.0, llm_cost_estimate=8.0),
    ]
    plan = _make_plan(waves)
    _write_plan(tmp_path, plan)

    result = svc.get_dashboard_metrics(tmp_path)
    cost = result["cost"]
    assert cost["total_estimated_cost"] == pytest.approx(20.0, abs=0.01)
    assert cost["cost_to_date"] == pytest.approx(11.0, abs=0.01)
    assert cost["cost_remaining"] == pytest.approx(9.0, abs=0.01)
    assert len(cost["per_wave_cost"]) == 2


def test_dashboard_timeline_waves(tmp_path):
    """Timeline contains per-wave breakdown."""
    svc = make_service()
    waves = [
        _make_wave("wave_1", 0, ["A", "B"],
                   status="COMPLETED", start_date="2026-03-01", end_date="2026-03-14"),
        _make_wave("wave_2", 1, ["C"], status="PENDING"),
    ]
    plan = _make_plan(waves)
    _write_plan(tmp_path, plan)

    result = svc.get_dashboard_metrics(tmp_path)
    tl_waves = result["timeline"]["waves"]
    assert len(tl_waves) == 2
    assert tl_waves[0]["wave_id"] == "wave_1"
    assert tl_waves[0]["start_date"] == "2026-03-01"
    assert tl_waves[0]["end_date"] == "2026-03-14"


def test_dashboard_percentages_bounded(tmp_path):
    """programs_converted_pct and loc_converted_pct are in [0, 100]."""
    svc = make_service()
    waves = [_make_wave("wave_1", 0, ["A"])]
    statuses = {"A": _make_status_entry("CONVERTED")}
    plan = _make_plan(waves, statuses)
    _write_plan(tmp_path, plan)

    result = svc.get_dashboard_metrics(tmp_path)
    pct = result["progress"]["programs_converted_pct"]
    loc_pct = result["progress"]["loc_converted_pct"]
    assert 0.0 <= pct <= 100.0
    assert 0.0 <= loc_pct <= 100.0


# ── _compute_velocity ─────────────────────────────────────────────────────────

def test_velocity_no_completed_waves():
    """No completed waves → None."""
    svc = make_service()
    waves = [_make_wave("wave_1", 0, ["A"], status="PENDING")]
    assert svc._compute_velocity(waves) is None


def test_velocity_one_completed_wave():
    """Only 1 completed wave → None (need >= 2)."""
    svc = make_service()
    waves = [
        _make_wave("wave_1", 0, ["A", "B"],
                   status="COMPLETED", start_date="2026-03-01", end_date="2026-03-15"),
    ]
    assert svc._compute_velocity(waves) is None


def test_velocity_two_completed_waves():
    """2 completed waves → programs/week computed correctly."""
    svc = make_service()
    # Wave 1: 4 programs over 2 weeks
    # Wave 2: 6 programs over 3 weeks
    # Total: 10 programs / 5 weeks = 2.0 programs/week
    waves = [
        _make_wave("wave_1", 0, ["A", "B", "C", "D"],
                   status="COMPLETED", start_date="2026-03-01", end_date="2026-03-15"),
        _make_wave("wave_2", 1, ["E", "F", "G", "H", "I", "J"],
                   status="COMPLETED", start_date="2026-03-15", end_date="2026-04-05"),
    ]
    velocity = svc._compute_velocity(waves)
    assert velocity is not None
    assert velocity == pytest.approx(2.0, abs=0.1)


def test_velocity_ignores_pending_waves():
    """PENDING waves don't contribute to velocity."""
    svc = make_service()
    waves = [
        _make_wave("wave_1", 0, ["A", "B"],
                   status="COMPLETED", start_date="2026-03-01", end_date="2026-03-15"),
        _make_wave("wave_2", 1, ["C", "D"],
                   status="COMPLETED", start_date="2026-03-15", end_date="2026-03-29"),
        _make_wave("wave_3", 2, ["E", "F", "G", "H"],
                   status="PENDING"),
    ]
    velocity = svc._compute_velocity(waves)
    # 4 programs / 4 weeks = 1.0
    assert velocity == pytest.approx(1.0, abs=0.1)


def test_velocity_missing_dates_skipped():
    """Completed waves without dates are skipped gracefully."""
    svc = make_service()
    waves = [
        _make_wave("wave_1", 0, ["A", "B"],
                   status="COMPLETED", start_date=None, end_date=None),
        _make_wave("wave_2", 1, ["C", "D"],
                   status="COMPLETED", start_date=None, end_date=None),
    ]
    # All completed but no dates → None
    assert svc._compute_velocity(waves) is None


# ── _project_completion_date ──────────────────────────────────────────────────

def test_project_completion_velocity_based():
    """With velocity, projects based on remaining programs."""
    svc = make_service()
    # 4 remaining programs at 2 programs/week = 2 weeks from today
    waves = [
        _make_wave("wave_1", 0, ["A", "B"], status="COMPLETED"),
        _make_wave("wave_2", 1, ["C", "D", "E", "F"], status="PENDING"),
    ]
    velocity = 2.0
    result = svc._project_completion_date(waves, velocity)
    assert result is not None
    projected = datetime.fromisoformat(result).date()
    today = datetime.utcnow().date()
    # Should be approximately 2 weeks from today
    expected = today + timedelta(weeks=2)
    assert abs((projected - expected).days) <= 1


def test_project_completion_estimate_based():
    """Without velocity, uses effort estimates from PENDING waves."""
    svc = make_service()
    waves = [
        _make_wave("wave_1", 0, ["A"], status="PENDING", total_effort_weeks=3.0),
        _make_wave("wave_2", 1, ["B"], status="PENDING", total_effort_weeks=2.0),
    ]
    result = svc._project_completion_date(waves, None)
    assert result is not None
    projected = datetime.fromisoformat(result).date()
    today = datetime.utcnow().date()
    expected = today + timedelta(weeks=5)
    assert abs((projected - expected).days) <= 1


def test_project_completion_no_remaining_work():
    """All waves completed → None."""
    svc = make_service()
    waves = [
        _make_wave("wave_1", 0, ["A"], status="COMPLETED"),
    ]
    # velocity-based with no remaining programs
    result = svc._project_completion_date(waves, 2.0)
    assert result is None


def test_project_completion_no_effort_estimates():
    """No PENDING waves with effort → None."""
    svc = make_service()
    waves = [
        _make_wave("wave_1", 0, ["A"], status="COMPLETED", total_effort_weeks=0.0),
    ]
    result = svc._project_completion_date(waves, None)
    assert result is None


# ── _build_weekly_snapshots ───────────────────────────────────────────────────

def test_weekly_snapshots_empty_when_no_completed():
    """No completed waves → empty snapshots."""
    svc = make_service()
    waves = [_make_wave("wave_1", 0, ["A"], status="PENDING")]
    assert svc._build_weekly_snapshots(waves) == []


def test_weekly_snapshots_cumulative(tmp_path):
    """Snapshots are cumulative across completed waves."""
    svc = make_service()
    waves = [
        _make_wave("wave_1", 0, ["A", "B"],
                   status="COMPLETED", end_date="2026-03-14",
                   actual_cost=5.0, total_loc=400),
        _make_wave("wave_2", 1, ["C", "D", "E"],
                   status="COMPLETED", end_date="2026-03-28",
                   actual_cost=8.0, total_loc=600),
    ]
    snapshots = svc._build_weekly_snapshots(waves)
    assert len(snapshots) == 2
    # First snapshot
    assert snapshots[0]["week"] == 1
    assert snapshots[0]["cumulative_programs_converted"] == 2
    assert snapshots[0]["cumulative_loc_converted"] == 400
    assert snapshots[0]["cumulative_cost"] == pytest.approx(5.0, abs=0.01)
    # Second snapshot is cumulative
    assert snapshots[1]["week"] == 2
    assert snapshots[1]["cumulative_programs_converted"] == 5
    assert snapshots[1]["cumulative_loc_converted"] == 1000
    assert snapshots[1]["cumulative_cost"] == pytest.approx(13.0, abs=0.01)


def test_weekly_snapshots_sorted_by_date():
    """Snapshots are ordered by end_date ascending."""
    svc = make_service()
    # Provide waves out of order
    waves = [
        _make_wave("wave_2", 1, ["C"],
                   status="COMPLETED", end_date="2026-04-01", actual_cost=3.0),
        _make_wave("wave_1", 0, ["A", "B"],
                   status="COMPLETED", end_date="2026-03-01", actual_cost=5.0),
    ]
    snapshots = svc._build_weekly_snapshots(waves)
    assert snapshots[0]["date"] == "2026-03-01"
    assert snapshots[1]["date"] == "2026-04-01"
    # Cumulative: first has 2 programs, second has 3
    assert snapshots[0]["cumulative_programs_converted"] == 2
    assert snapshots[1]["cumulative_programs_converted"] == 3


def test_weekly_snapshots_skips_missing_dates():
    """Completed waves without end_date are skipped."""
    svc = make_service()
    waves = [
        _make_wave("wave_1", 0, ["A"], status="COMPLETED", end_date=None),
        _make_wave("wave_2", 1, ["B", "C"], status="COMPLETED", end_date="2026-03-14"),
    ]
    snapshots = svc._build_weekly_snapshots(waves)
    assert len(snapshots) == 1
    assert snapshots[0]["cumulative_programs_converted"] == 2
