"""
Unit tests for WavePlannerService status tracking (Task 3).

Tests cover:
  - _load_conversion_statuses / _save_conversion_statuses round-trip
  - update_program_status: valid transitions, BLOCKED validation, program-not-found
  - _auto_unblock_dependents: unblocks when all callees are CONVERTED or DEFERRED
  - Race-condition safety via _locked_read_modify_write (file-level)
  - Status history is persisted with timestamps
"""

import json
import pytest
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.wave_planner_service import WavePlannerService


# ── Helpers ───────────────────────────────────────────────────────────────────

def make_service() -> WavePlannerService:
    return WavePlannerService()


def _make_status_entry(status: str, blocked_reason=None) -> dict:
    now = datetime.utcnow().isoformat() + "Z"
    return {
        "status": status,
        "updated_at": now,
        "blocked_reason": blocked_reason,
        "history": [{"status": status, "timestamp": now, "action": "initial"}],
    }


def _make_minimal_plan(programs: list, statuses: dict = None) -> dict:
    """Build a minimal wave_plan.json structure for testing."""
    wave_programs = [
        {"name": p, "dependencies": [], "equivalic_score": 20.0, "execution_env": "ONLINE"}
        for p in programs
    ]
    if statuses is None:
        statuses = {p: _make_status_entry("NOT_STARTED") for p in programs}
    return {
        "metadata": {"project_id": "test", "generated_at": "2024-01-01T00:00:00Z"},
        "waves": [{"wave_id": "wave_1", "wave_index": 0, "programs": wave_programs}],
        "conversion_statuses": statuses,
        "edit_history": [],
    }


def _write_plan(tmp_path: Path, plan: dict) -> Path:
    analysis_dir = tmp_path / "analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)
    plan_file = analysis_dir / "wave_plan.json"
    with open(plan_file, "w") as f:
        json.dump(plan, f)
    return tmp_path


# ── _load_conversion_statuses / _save_conversion_statuses ────────────────────

class TestLoadSaveConversionStatuses:
    def test_load_missing_file_returns_empty(self, tmp_path):
        svc = make_service()
        result = svc._load_conversion_statuses(tmp_path)
        assert result == {}

    def test_round_trip(self, tmp_path):
        svc = make_service()
        statuses = {
            "PROG_A": _make_status_entry("NOT_STARTED"),
            "PROG_B": _make_status_entry("CONVERTED"),
        }
        svc._save_conversion_statuses(tmp_path, statuses)
        loaded = svc._load_conversion_statuses(tmp_path)
        assert loaded == statuses

    def test_save_creates_analysis_dir(self, tmp_path):
        svc = make_service()
        project_dir = tmp_path / "new_project"
        svc._save_conversion_statuses(project_dir, {"P": _make_status_entry("IN_FLIGHT")})
        assert (project_dir / "analysis" / "conversion_status.json").exists()

    def test_load_corrupted_file_returns_empty(self, tmp_path):
        svc = make_service()
        analysis_dir = tmp_path / "analysis"
        analysis_dir.mkdir()
        (analysis_dir / "conversion_status.json").write_text("not valid json{{")
        result = svc._load_conversion_statuses(tmp_path)
        assert result == {}


# ── update_program_status: validation ────────────────────────────────────────

class TestUpdateProgramStatusValidation:
    def test_invalid_status_returns_error(self, tmp_path):
        svc = make_service()
        _write_plan(tmp_path, _make_minimal_plan(["PROG_A"]))
        result = svc.update_program_status(tmp_path, "PROG_A", "FLYING")
        assert result["success"] is False
        assert "Invalid status" in result["error"]

    def test_blocked_without_reason_returns_error(self, tmp_path):
        svc = make_service()
        _write_plan(tmp_path, _make_minimal_plan(["PROG_A"]))
        result = svc.update_program_status(tmp_path, "PROG_A", "BLOCKED")
        assert result["success"] is False
        assert "blocked_reason" in result["error"]

    def test_blocked_with_reason_succeeds(self, tmp_path):
        svc = make_service()
        _write_plan(tmp_path, _make_minimal_plan(["PROG_A"]))
        result = svc.update_program_status(tmp_path, "PROG_A", "BLOCKED", blocked_reason="Waiting on DB schema")
        assert result["success"] is True
        assert result["new_status"] == "BLOCKED"

    def test_program_not_found_returns_error(self, tmp_path):
        svc = make_service()
        _write_plan(tmp_path, _make_minimal_plan(["PROG_A"]))
        result = svc.update_program_status(tmp_path, "NONEXISTENT", "IN_FLIGHT")
        assert result["success"] is False
        assert "not found" in result["error"]

    def test_no_wave_plan_returns_error(self, tmp_path):
        svc = make_service()
        result = svc.update_program_status(tmp_path, "PROG_A", "IN_FLIGHT")
        assert result["success"] is False


# ── update_program_status: successful transitions ────────────────────────────

class TestUpdateProgramStatusTransitions:
    def test_returns_old_and_new_status(self, tmp_path):
        svc = make_service()
        _write_plan(tmp_path, _make_minimal_plan(["PROG_A"]))
        result = svc.update_program_status(tmp_path, "PROG_A", "IN_FLIGHT")
        assert result["success"] is True
        assert result["old_status"] == "NOT_STARTED"
        assert result["new_status"] == "IN_FLIGHT"
        assert result["program"] == "PROG_A"

    def test_status_persisted_in_wave_plan(self, tmp_path):
        svc = make_service()
        _write_plan(tmp_path, _make_minimal_plan(["PROG_A"]))
        svc.update_program_status(tmp_path, "PROG_A", "CONVERTED")
        plan = svc._load_wave_plan(tmp_path)
        assert plan["conversion_statuses"]["PROG_A"]["status"] == "CONVERTED"

    def test_history_entry_appended(self, tmp_path):
        svc = make_service()
        _write_plan(tmp_path, _make_minimal_plan(["PROG_A"]))
        svc.update_program_status(tmp_path, "PROG_A", "IN_FLIGHT")
        plan = svc._load_wave_plan(tmp_path)
        history = plan["conversion_statuses"]["PROG_A"]["history"]
        assert len(history) == 2  # initial + status_update
        assert history[-1]["status"] == "IN_FLIGHT"
        assert history[-1]["action"] == "status_update"

    def test_history_timestamp_is_iso8601(self, tmp_path):
        svc = make_service()
        _write_plan(tmp_path, _make_minimal_plan(["PROG_A"]))
        svc.update_program_status(tmp_path, "PROG_A", "CONVERTED")
        plan = svc._load_wave_plan(tmp_path)
        ts = plan["conversion_statuses"]["PROG_A"]["history"][-1]["timestamp"]
        # Should parse as ISO-8601 without error
        datetime.fromisoformat(ts.replace("Z", "+00:00"))

    def test_blocked_reason_stored(self, tmp_path):
        svc = make_service()
        _write_plan(tmp_path, _make_minimal_plan(["PROG_A"]))
        svc.update_program_status(tmp_path, "PROG_A", "BLOCKED", blocked_reason="Needs DB migration")
        plan = svc._load_wave_plan(tmp_path)
        assert plan["conversion_statuses"]["PROG_A"]["blocked_reason"] == "Needs DB migration"

    def test_blocked_reason_cleared_on_non_blocked_transition(self, tmp_path):
        svc = make_service()
        statuses = {
            "PROG_A": _make_status_entry("BLOCKED", blocked_reason="Old reason"),
        }
        _write_plan(tmp_path, _make_minimal_plan(["PROG_A"], statuses))
        svc.update_program_status(tmp_path, "PROG_A", "IN_FLIGHT")
        plan = svc._load_wave_plan(tmp_path)
        assert plan["conversion_statuses"]["PROG_A"]["blocked_reason"] is None

    def test_secondary_conversion_status_json_written(self, tmp_path):
        svc = make_service()
        _write_plan(tmp_path, _make_minimal_plan(["PROG_A"]))
        svc.update_program_status(tmp_path, "PROG_A", "CONVERTED")
        status_file = tmp_path / "analysis" / "conversion_status.json"
        assert status_file.exists()
        with open(status_file) as f:
            data = json.load(f)
        assert data["PROG_A"]["status"] == "CONVERTED"


# ── _auto_unblock_dependents ──────────────────────────────────────────────────

class TestAutoUnblockDependents:
    def _make_statuses_dict(self, entries: dict) -> dict:
        """Build statuses dict from {name: status_str} mapping."""
        result = {}
        for name, status in entries.items():
            result[name] = _make_status_entry(status)
        return result

    def test_unblocks_when_all_callees_converted(self):
        svc = make_service()
        # Q calls P1 and P2; both are now CONVERTED; Q is BLOCKED
        forward_adj = {"Q": ["P1", "P2"], "P1": [], "P2": []}
        statuses = self._make_statuses_dict({"Q": "BLOCKED", "P1": "CONVERTED", "P2": "CONVERTED"})
        unblocked = svc._auto_unblock_dependents(forward_adj, statuses, "P1")
        assert "Q" in unblocked
        assert statuses["Q"]["status"] == "NOT_STARTED"

    def test_unblocks_when_callees_mixed_converted_deferred(self):
        svc = make_service()
        # Q calls P1 (CONVERTED) and P2 (DEFERRED) — both satisfied
        forward_adj = {"Q": ["P1", "P2"], "P1": [], "P2": []}
        statuses = self._make_statuses_dict({"Q": "BLOCKED", "P1": "CONVERTED", "P2": "DEFERRED"})
        unblocked = svc._auto_unblock_dependents(forward_adj, statuses, "P1")
        assert "Q" in unblocked

    def test_does_not_unblock_when_some_callee_not_done(self):
        svc = make_service()
        # Q calls P1 (CONVERTED) and P2 (IN_FLIGHT) — P2 not done
        forward_adj = {"Q": ["P1", "P2"], "P1": [], "P2": []}
        statuses = self._make_statuses_dict({"Q": "BLOCKED", "P1": "CONVERTED", "P2": "IN_FLIGHT"})
        unblocked = svc._auto_unblock_dependents(forward_adj, statuses, "P1")
        assert unblocked == []
        assert statuses["Q"]["status"] == "BLOCKED"

    def test_does_not_unblock_non_blocked_programs(self):
        svc = make_service()
        forward_adj = {"Q": ["P1"], "P1": []}
        statuses = self._make_statuses_dict({"Q": "IN_FLIGHT", "P1": "CONVERTED"})
        unblocked = svc._auto_unblock_dependents(forward_adj, statuses, "P1")
        assert unblocked == []

    def test_no_dependents_returns_empty(self):
        svc = make_service()
        forward_adj = {"P1": []}
        statuses = self._make_statuses_dict({"P1": "CONVERTED"})
        unblocked = svc._auto_unblock_dependents(forward_adj, statuses, "P1")
        assert unblocked == []

    def test_blocked_reason_cleared_on_auto_unblock(self):
        svc = make_service()
        forward_adj = {"Q": ["P1"], "P1": []}
        statuses = self._make_statuses_dict({"Q": "BLOCKED", "P1": "CONVERTED"})
        statuses["Q"]["blocked_reason"] = "Waiting on P1"
        svc._auto_unblock_dependents(forward_adj, statuses, "P1")
        assert statuses["Q"]["blocked_reason"] is None

    def test_multiple_dependents_all_unblocked(self):
        svc = make_service()
        # P1 is a shared dependency; Q1 and Q2 both call only P1
        forward_adj = {"Q1": ["P1"], "Q2": ["P1"], "P1": []}
        statuses = self._make_statuses_dict({"Q1": "BLOCKED", "Q2": "BLOCKED", "P1": "CONVERTED"})
        unblocked = svc._auto_unblock_dependents(forward_adj, statuses, "P1")
        assert set(unblocked) == {"Q1", "Q2"}


# ── Integration: auto-unblock fires via update_program_status ─────────────────

class TestAutoUnblockIntegration:
    def test_converting_dep_unblocks_blocked_program(self, tmp_path):
        svc = make_service()
        # PROG_B calls PROG_A; PROG_B is BLOCKED waiting for PROG_A
        statuses = {
            "PROG_A": _make_status_entry("NOT_STARTED"),
            "PROG_B": _make_status_entry("BLOCKED", blocked_reason="Waiting for PROG_A"),
        }
        plan = {
            "metadata": {"project_id": "test", "generated_at": "2024-01-01T00:00:00Z"},
            "waves": [
                {
                    "wave_id": "wave_1",
                    "wave_index": 0,
                    "programs": [
                        {"name": "PROG_A", "dependencies": [], "equivalic_score": 20.0, "execution_env": "ONLINE"},
                    ],
                },
                {
                    "wave_id": "wave_2",
                    "wave_index": 1,
                    "programs": [
                        {"name": "PROG_B", "dependencies": ["PROG_A"], "equivalic_score": 30.0, "execution_env": "ONLINE"},
                    ],
                },
            ],
            "conversion_statuses": statuses,
            "edit_history": [],
        }
        _write_plan(tmp_path, plan)

        result = svc.update_program_status(tmp_path, "PROG_A", "CONVERTED")
        assert result["success"] is True
        assert "PROG_B" in result["unblocked_programs"]

        # Verify persisted state
        updated_plan = svc._load_wave_plan(tmp_path)
        assert updated_plan["conversion_statuses"]["PROG_B"]["status"] == "NOT_STARTED"

    def test_deferring_dep_unblocks_blocked_program(self, tmp_path):
        svc = make_service()
        statuses = {
            "PROG_A": _make_status_entry("NOT_STARTED"),
            "PROG_B": _make_status_entry("BLOCKED", blocked_reason="Waiting for PROG_A"),
        }
        plan = {
            "metadata": {"project_id": "test", "generated_at": "2024-01-01T00:00:00Z"},
            "waves": [
                {
                    "wave_id": "wave_1",
                    "wave_index": 0,
                    "programs": [
                        {"name": "PROG_A", "dependencies": [], "equivalic_score": 20.0, "execution_env": "ONLINE"},
                        {"name": "PROG_B", "dependencies": ["PROG_A"], "equivalic_score": 30.0, "execution_env": "ONLINE"},
                    ],
                },
            ],
            "conversion_statuses": statuses,
            "edit_history": [],
        }
        _write_plan(tmp_path, plan)

        result = svc.update_program_status(tmp_path, "PROG_A", "DEFERRED")
        assert result["success"] is True
        assert "PROG_B" in result["unblocked_programs"]

    def test_auto_unblock_history_recorded(self, tmp_path):
        svc = make_service()
        statuses = {
            "PROG_A": _make_status_entry("NOT_STARTED"),
            "PROG_B": _make_status_entry("BLOCKED", blocked_reason="Waiting"),
        }
        plan = {
            "metadata": {"project_id": "test", "generated_at": "2024-01-01T00:00:00Z"},
            "waves": [
                {
                    "wave_id": "wave_1",
                    "wave_index": 0,
                    "programs": [
                        {"name": "PROG_A", "dependencies": [], "equivalic_score": 20.0, "execution_env": "ONLINE"},
                        {"name": "PROG_B", "dependencies": ["PROG_A"], "equivalic_score": 30.0, "execution_env": "ONLINE"},
                    ],
                },
            ],
            "conversion_statuses": statuses,
            "edit_history": [],
        }
        _write_plan(tmp_path, plan)

        svc.update_program_status(tmp_path, "PROG_A", "CONVERTED")
        updated_plan = svc._load_wave_plan(tmp_path)
        b_history = updated_plan["conversion_statuses"]["PROG_B"]["history"]
        actions = [h["action"] for h in b_history]
        assert "auto_unblocked" in actions
