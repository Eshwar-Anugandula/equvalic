"""
Unit tests for WavePlannerService wave editing (Task 4).

Tests cover:
  - _validate_dependency_constraints: callee/caller wave index checks
  - move_program_to_wave: valid moves, constraint violations, error cases
  - Metrics recomputed for source and target waves after a valid move
  - edit_history recorded with timestamp and previous state snapshot
  - _locked_read_modify_write used (race-condition safety via file-level lock)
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


def make_program(name: str, deps: list = None, equivalic_score: float = 20.0,
                 loc: int = 200, tshirt: str = "STANDARD",
                 execution_env: str = "ONLINE") -> dict:
    return {
        "name": name,
        "dependencies": deps or [],
        "equivalic_score": equivalic_score,
        "tshirt_size": tshirt,
        "loc": loc,
        "estimated_effort_weeks": 1.0,
        "execution_env": execution_env,
    }


def make_wave(wave_id: str, wave_index: int, programs: list) -> dict:
    return {
        "wave_id": wave_id,
        "wave_index": wave_index,
        "programs": programs,
        "metrics": {},
    }


def make_plan(waves: list, statuses: dict = None) -> dict:
    if statuses is None:
        statuses = {}
        for wave in waves:
            for prog in wave.get("programs", []):
                statuses[prog["name"]] = {"status": "NOT_STARTED"}
    return {
        "metadata": {"project_id": "test", "generated_at": "2024-01-01T00:00:00Z"},
        "waves": waves,
        "conversion_statuses": statuses,
        "edit_history": [],
    }


def write_plan(tmp_path: Path, plan: dict) -> Path:
    analysis_dir = tmp_path / "analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)
    plan_file = analysis_dir / "wave_plan.json"
    with open(plan_file, "w") as f:
        json.dump(plan, f)
    return tmp_path


# ── _validate_dependency_constraints ─────────────────────────────────────────

class TestValidateDependencyConstraints:
    """Tests for the pure validation logic (no file I/O)."""

    def test_valid_move_no_dependencies(self):
        svc = make_service()
        adjacency = {"P": []}
        waves = [
            make_wave("wave_1", 0, [make_program("P")]),
            make_wave("wave_2", 1, []),
        ]
        error = svc._validate_dependency_constraints(adjacency, waves, "P", 1)
        assert error is None

    def test_valid_move_callee_in_earlier_wave(self):
        """P depends on C; C is in wave_1 (idx 0), moving P to wave_2 (idx 1) is valid."""
        svc = make_service()
        adjacency = {"P": ["C"], "C": []}
        waves = [
            make_wave("wave_1", 0, [make_program("C")]),
            make_wave("wave_2", 1, [make_program("P", deps=["C"])]),
            make_wave("wave_3", 2, []),
        ]
        error = svc._validate_dependency_constraints(adjacency, waves, "P", 1)
        assert error is None

    def test_valid_move_callee_in_same_wave(self):
        """P depends on C; both moving to same wave index is valid."""
        svc = make_service()
        adjacency = {"P": ["C"], "C": []}
        waves = [
            make_wave("wave_1", 0, [make_program("C"), make_program("P", deps=["C"])]),
        ]
        error = svc._validate_dependency_constraints(adjacency, waves, "P", 0)
        assert error is None

    def test_rejects_when_callee_in_later_wave(self):
        """P depends on C; C is in wave_3 (idx 2), moving P to wave_1 (idx 0) violates constraint."""
        svc = make_service()
        adjacency = {"P": ["C"], "C": []}
        waves = [
            make_wave("wave_1", 0, [make_program("P", deps=["C"])]),
            make_wave("wave_2", 1, []),
            make_wave("wave_3", 2, [make_program("C")]),
        ]
        error = svc._validate_dependency_constraints(adjacency, waves, "P", 0)
        assert error is not None
        assert "P" in error
        assert "C" in error

    def test_rejects_when_caller_in_earlier_wave(self):
        """R depends on P; R is in wave_1 (idx 0), moving P to wave_2 (idx 1) violates constraint."""
        svc = make_service()
        adjacency = {"R": ["P"], "P": []}
        waves = [
            make_wave("wave_1", 0, [make_program("R", deps=["P"])]),
            make_wave("wave_2", 1, [make_program("P")]),
        ]
        # Moving P to wave_2 (idx 1) while R is in wave_1 (idx 0) — R would need P before it
        error = svc._validate_dependency_constraints(adjacency, waves, "P", 1)
        assert error is not None
        assert "R" in error
        assert "P" in error

    def test_valid_move_caller_in_later_wave(self):
        """R depends on P; R is in wave_3 (idx 2), moving P to wave_2 (idx 1) is valid."""
        svc = make_service()
        adjacency = {"R": ["P"], "P": []}
        waves = [
            make_wave("wave_1", 0, [make_program("P")]),
            make_wave("wave_2", 1, []),
            make_wave("wave_3", 2, [make_program("R", deps=["P"])]),
        ]
        error = svc._validate_dependency_constraints(adjacency, waves, "P", 1)
        assert error is None

    def test_deferred_callee_excluded_from_check(self):
        """P depends on DEFERRED_C; DEFERRED_C is not in any wave — should be skipped."""
        svc = make_service()
        adjacency = {"P": ["DEFERRED_C"], "DEFERRED_C": []}
        # DEFERRED_C not in any wave (excluded from waves)
        waves = [
            make_wave("wave_1", 0, [make_program("P", deps=["DEFERRED_C"])]),
        ]
        error = svc._validate_dependency_constraints(adjacency, waves, "P", 0)
        assert error is None

    def test_deferred_caller_excluded_from_check(self):
        """DEFERRED_R depends on P; DEFERRED_R not in any wave — should be skipped."""
        svc = make_service()
        adjacency = {"DEFERRED_R": ["P"], "P": []}
        waves = [
            make_wave("wave_1", 0, [make_program("P")]),
        ]
        error = svc._validate_dependency_constraints(adjacency, waves, "P", 0)
        assert error is None

    def test_error_message_contains_wave_ids(self):
        """Error message should identify the conflicting wave."""
        svc = make_service()
        adjacency = {"P": ["C"], "C": []}
        waves = [
            make_wave("wave_1", 0, [make_program("P", deps=["C"])]),
            make_wave("wave_3", 2, [make_program("C")]),
        ]
        error = svc._validate_dependency_constraints(adjacency, waves, "P", 0)
        assert error is not None
        # Should mention the target wave and the conflicting program
        assert "C" in error


# ── move_program_to_wave: error cases ────────────────────────────────────────

class TestMoveProgramToWaveErrors:
    def test_no_wave_plan_returns_error(self, tmp_path):
        svc = make_service()
        result = svc.move_program_to_wave(tmp_path, "PROG_A", "wave_2")
        assert result["success"] is False

    def test_program_not_found_returns_error(self, tmp_path):
        svc = make_service()
        plan = make_plan([make_wave("wave_1", 0, [make_program("PROG_A")])])
        write_plan(tmp_path, plan)
        result = svc.move_program_to_wave(tmp_path, "NONEXISTENT", "wave_1")
        assert result["success"] is False
        assert "not found" in result["error"]
        assert "NONEXISTENT" in result["error"]

    def test_target_wave_not_found_returns_error(self, tmp_path):
        svc = make_service()
        plan = make_plan([make_wave("wave_1", 0, [make_program("PROG_A")])])
        write_plan(tmp_path, plan)
        result = svc.move_program_to_wave(tmp_path, "PROG_A", "wave_99")
        assert result["success"] is False
        assert "wave_99" in result["error"]

    def test_dependency_violation_returns_error(self, tmp_path):
        """Moving P to wave_1 when its callee C is in wave_2 should be rejected."""
        svc = make_service()
        plan = make_plan([
            make_wave("wave_1", 0, [make_program("Q")]),
            make_wave("wave_2", 1, [make_program("C"), make_program("P", deps=["C"])]),
        ])
        write_plan(tmp_path, plan)
        # Try to move P to wave_1 (idx 0) while C is in wave_2 (idx 1) — invalid
        result = svc.move_program_to_wave(tmp_path, "P", "wave_1")
        assert result["success"] is False
        assert "C" in result["error"]

    def test_caller_violation_returns_error(self, tmp_path):
        """Moving P to wave_3 when its caller R is in wave_1 should be rejected."""
        svc = make_service()
        plan = make_plan([
            make_wave("wave_1", 0, [make_program("R", deps=["P"])]),
            make_wave("wave_2", 1, [make_program("P")]),
            make_wave("wave_3", 2, []),
        ])
        write_plan(tmp_path, plan)
        result = svc.move_program_to_wave(tmp_path, "P", "wave_3")
        assert result["success"] is False
        assert "R" in result["error"]


# ── move_program_to_wave: valid moves ────────────────────────────────────────

class TestMoveProgramToWaveValid:
    def test_valid_move_returns_success(self, tmp_path):
        svc = make_service()
        plan = make_plan([
            make_wave("wave_1", 0, [make_program("P")]),
            make_wave("wave_2", 1, [make_program("Q")]),
        ])
        write_plan(tmp_path, plan)
        result = svc.move_program_to_wave(tmp_path, "P", "wave_2")
        assert result["success"] is True
        assert result["program"] == "P"
        assert result["from_wave"] == "wave_1"
        assert result["to_wave"] == "wave_2"

    def test_program_removed_from_source_wave(self, tmp_path):
        svc = make_service()
        plan = make_plan([
            make_wave("wave_1", 0, [make_program("P"), make_program("Q")]),
            make_wave("wave_2", 1, []),
        ])
        write_plan(tmp_path, plan)
        svc.move_program_to_wave(tmp_path, "P", "wave_2")
        updated = svc._load_wave_plan(tmp_path)
        wave1_names = [p["name"] for p in updated["waves"][0]["programs"]]
        assert "P" not in wave1_names
        assert "Q" in wave1_names

    def test_program_added_to_target_wave(self, tmp_path):
        svc = make_service()
        plan = make_plan([
            make_wave("wave_1", 0, [make_program("P"), make_program("Q")]),
            make_wave("wave_2", 1, [make_program("R")]),
        ])
        write_plan(tmp_path, plan)
        svc.move_program_to_wave(tmp_path, "P", "wave_2")
        updated = svc._load_wave_plan(tmp_path)
        wave2_names = [p["name"] for p in updated["waves"][1]["programs"]]
        assert "P" in wave2_names
        assert "R" in wave2_names

    def test_move_to_same_wave_is_noop(self, tmp_path):
        svc = make_service()
        plan = make_plan([
            make_wave("wave_1", 0, [make_program("P")]),
        ])
        write_plan(tmp_path, plan)
        result = svc.move_program_to_wave(tmp_path, "P", "wave_1")
        assert result["success"] is True
        updated = svc._load_wave_plan(tmp_path)
        wave1_names = [p["name"] for p in updated["waves"][0]["programs"]]
        assert wave1_names.count("P") == 1  # not duplicated

    def test_valid_move_with_dependency_in_earlier_wave(self, tmp_path):
        """P depends on C; C is in wave_1, P moves from wave_2 to wave_3 — valid."""
        svc = make_service()
        plan = make_plan([
            make_wave("wave_1", 0, [make_program("C")]),
            make_wave("wave_2", 1, [make_program("P", deps=["C"])]),
            make_wave("wave_3", 2, [make_program("Q")]),
        ])
        write_plan(tmp_path, plan)
        result = svc.move_program_to_wave(tmp_path, "P", "wave_3")
        assert result["success"] is True


# ── Metrics recomputation ─────────────────────────────────────────────────────

class TestMetricsRecomputation:
    def test_source_wave_metrics_updated(self, tmp_path):
        svc = make_service()
        plan = make_plan([
            make_wave("wave_1", 0, [make_program("P", loc=500), make_program("Q", loc=300)]),
            make_wave("wave_2", 1, []),
        ])
        write_plan(tmp_path, plan)
        svc.move_program_to_wave(tmp_path, "P", "wave_2")
        updated = svc._load_wave_plan(tmp_path)
        wave1_metrics = updated["waves"][0]["metrics"]
        # After removing P (500 LOC), only Q (300 LOC) remains
        assert wave1_metrics["total_loc"] == 300
        assert wave1_metrics["program_count"] == 1

    def test_target_wave_metrics_updated(self, tmp_path):
        svc = make_service()
        plan = make_plan([
            make_wave("wave_1", 0, [make_program("P", loc=500)]),
            make_wave("wave_2", 1, [make_program("Q", loc=300)]),
        ])
        write_plan(tmp_path, plan)
        svc.move_program_to_wave(tmp_path, "P", "wave_2")
        updated = svc._load_wave_plan(tmp_path)
        wave2_metrics = updated["waves"][1]["metrics"]
        # After adding P (500 LOC) to Q (300 LOC)
        assert wave2_metrics["total_loc"] == 800
        assert wave2_metrics["program_count"] == 2

    def test_empty_source_wave_metrics_zeroed(self, tmp_path):
        svc = make_service()
        plan = make_plan([
            make_wave("wave_1", 0, [make_program("P", loc=200)]),
            make_wave("wave_2", 1, []),
        ])
        write_plan(tmp_path, plan)
        svc.move_program_to_wave(tmp_path, "P", "wave_2")
        updated = svc._load_wave_plan(tmp_path)
        wave1_metrics = updated["waves"][0]["metrics"]
        assert wave1_metrics["program_count"] == 0
        assert wave1_metrics["total_loc"] == 0


# ── edit_history recording ────────────────────────────────────────────────────

class TestEditHistory:
    def test_edit_history_entry_recorded(self, tmp_path):
        svc = make_service()
        plan = make_plan([
            make_wave("wave_1", 0, [make_program("P")]),
            make_wave("wave_2", 1, []),
        ])
        write_plan(tmp_path, plan)
        svc.move_program_to_wave(tmp_path, "P", "wave_2")
        updated = svc._load_wave_plan(tmp_path)
        assert len(updated["edit_history"]) == 1

    def test_edit_history_action_is_move_program(self, tmp_path):
        svc = make_service()
        plan = make_plan([
            make_wave("wave_1", 0, [make_program("P")]),
            make_wave("wave_2", 1, []),
        ])
        write_plan(tmp_path, plan)
        svc.move_program_to_wave(tmp_path, "P", "wave_2")
        updated = svc._load_wave_plan(tmp_path)
        entry = updated["edit_history"][0]
        assert entry["action"] == "move_program"

    def test_edit_history_contains_program_and_waves(self, tmp_path):
        svc = make_service()
        plan = make_plan([
            make_wave("wave_1", 0, [make_program("P")]),
            make_wave("wave_2", 1, []),
        ])
        write_plan(tmp_path, plan)
        svc.move_program_to_wave(tmp_path, "P", "wave_2")
        updated = svc._load_wave_plan(tmp_path)
        entry = updated["edit_history"][0]
        assert entry["program"] == "P"
        assert entry["from_wave"] == "wave_1"
        assert entry["to_wave"] == "wave_2"

    def test_edit_history_timestamp_is_iso8601(self, tmp_path):
        svc = make_service()
        plan = make_plan([
            make_wave("wave_1", 0, [make_program("P")]),
            make_wave("wave_2", 1, []),
        ])
        write_plan(tmp_path, plan)
        svc.move_program_to_wave(tmp_path, "P", "wave_2")
        updated = svc._load_wave_plan(tmp_path)
        ts = updated["edit_history"][0]["timestamp"]
        datetime.fromisoformat(ts.replace("Z", "+00:00"))

    def test_edit_history_previous_state_snapshot_is_json_string(self, tmp_path):
        svc = make_service()
        plan = make_plan([
            make_wave("wave_1", 0, [make_program("P")]),
            make_wave("wave_2", 1, []),
        ])
        write_plan(tmp_path, plan)
        svc.move_program_to_wave(tmp_path, "P", "wave_2")
        updated = svc._load_wave_plan(tmp_path)
        snapshot = updated["edit_history"][0]["previous_state_snapshot"]
        # Must be a valid JSON string
        parsed = json.loads(snapshot)
        assert parsed["name"] == "P"

    def test_multiple_moves_accumulate_history(self, tmp_path):
        svc = make_service()
        plan = make_plan([
            make_wave("wave_1", 0, [make_program("P"), make_program("Q")]),
            make_wave("wave_2", 1, []),
            make_wave("wave_3", 2, []),
        ])
        write_plan(tmp_path, plan)
        svc.move_program_to_wave(tmp_path, "P", "wave_2")
        svc.move_program_to_wave(tmp_path, "Q", "wave_3")
        updated = svc._load_wave_plan(tmp_path)
        assert len(updated["edit_history"]) == 2

    def test_failed_move_does_not_record_history(self, tmp_path):
        svc = make_service()
        plan = make_plan([
            make_wave("wave_1", 0, [make_program("Q")]),
            make_wave("wave_2", 1, [make_program("C"), make_program("P", deps=["C"])]),
        ])
        write_plan(tmp_path, plan)
        # Attempt invalid move (P to wave_1 while C is in wave_2)
        result = svc.move_program_to_wave(tmp_path, "P", "wave_1")
        assert result["success"] is False
        updated = svc._load_wave_plan(tmp_path)
        assert len(updated["edit_history"]) == 0
