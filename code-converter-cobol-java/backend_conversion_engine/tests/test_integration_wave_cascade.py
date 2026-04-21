"""
Integration tests: Wave stop-ship cascade.

End-to-end flow: program failure -> stop-ship validation -> BLOCKED cascade ->
transitive BLOCKED propagation.

Validates: Requirements 6.5, 6.8, 21.7

NOTE: Does NOT import ConversionEngine directly (too many dependencies).
Uses BatchConversionOrchestrator directly with minimal stubs for the
stop-ship cascade flow.
"""

import json
import logging
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import Dict, List, Optional
from unittest.mock import MagicMock, patch

import pytest

from core.batch_conversion_orchestrator import (
    BatchConfig,
    BatchConversionOrchestrator,
    BatchConversionResult,
    BatchStatus,
    ConversionStatus,
    ProgramConversionResult,
)
from core.system_dependency_graph import ConversionOrder, SystemDependencyGraph


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_orchestrator() -> BatchConversionOrchestrator:
    """Create a minimal orchestrator for integration testing."""
    return BatchConversionOrchestrator(config=BatchConfig(max_workers=1))


def _wave(wave_id: int, programs: list) -> dict:
    return {"wave_id": wave_id, "programs": programs}


def _prog(name: str, deps: list = None, status: str = "NOT_STARTED") -> dict:
    return {"name": name, "status": status, "dependencies": deps or []}


def _make_wave_plan(waves: list) -> dict:
    return {"waves": waves}


def _batch_result(program_results: list = None) -> BatchConversionResult:
    return BatchConversionResult(
        batch_id="integ-cascade",
        status=BatchStatus.CONVERTING,
        program_results=program_results or [],
    )


def _prog_result(
    name: str,
    status: ConversionStatus,
    **kwargs,
) -> ProgramConversionResult:
    return ProgramConversionResult(
        program_name=name,
        source_path=f"/src/{name}.cob",
        status=status,
        **kwargs,
    )


def _write_wave_plan(tmp_dir: Path, wave_plan: dict) -> Path:
    """Write a wave_plan.json to a temp directory and return the dir path."""
    wp_path = tmp_dir / "wave_plan.json"
    wp_path.write_text(json.dumps(wave_plan, indent=2))
    return tmp_dir


# ---------------------------------------------------------------------------
# Integration Test: Program failure triggers stop-ship validation
# ---------------------------------------------------------------------------

class TestProgramFailureTriggersStopShip:
    """A program with STOP_SHIP status triggers the cascade flow.

    Validates: Requirements 6.5, 21.7
    """

    def test_stop_ship_program_triggers_cascade(self, tmp_path):
        """When a program has STOP_SHIP status, _execute_stop_ship_cascade
        marks its dependents as BLOCKED in the wave plan."""
        orch = _make_orchestrator()
        orch._system_graph = None

        wave_plan = _make_wave_plan([
            _wave(1, [_prog("PROG_A", status="NOT_STARTED")]),
            _wave(2, [_prog("PROG_B", deps=["PROG_A"])]),
        ])
        repo_path = _write_wave_plan(tmp_path, wave_plan)

        batch_result = _batch_result([
            _prog_result("PROG_A", ConversionStatus.STOP_SHIP,
                         stop_ship_reasons=["repository_missing"]),
        ])

        orch._execute_stop_ship_cascade(batch_result, wave_plan, repo_path)

        # PROG_A should be marked FAILED in wave plan
        prog_a = wave_plan["waves"][0]["programs"][0]
        assert prog_a["status"] == "FAILED"

        # PROG_B should be BLOCKED
        prog_b = wave_plan["waves"][1]["programs"][0]
        assert prog_b["status"] == "BLOCKED"

    def test_non_stop_ship_programs_do_not_trigger_cascade(self, tmp_path):
        """Programs with SUCCESS status do not trigger any cascade."""
        orch = _make_orchestrator()
        orch._system_graph = None

        wave_plan = _make_wave_plan([
            _wave(1, [_prog("PROG_A", status="NOT_STARTED")]),
            _wave(2, [_prog("PROG_B", deps=["PROG_A"])]),
        ])
        repo_path = _write_wave_plan(tmp_path, wave_plan)

        batch_result = _batch_result([
            _prog_result("PROG_A", ConversionStatus.SUCCESS),
        ])

        orch._execute_stop_ship_cascade(batch_result, wave_plan, repo_path)

        prog_b = wave_plan["waves"][1]["programs"][0]
        assert prog_b["status"] == "NOT_STARTED"


# ---------------------------------------------------------------------------
# Integration Test: Stop-ship marks direct dependents as BLOCKED
# ---------------------------------------------------------------------------

class TestStopShipMarksDirectDependentsBlocked:
    """Stop-ship failure cascades BLOCKED to direct dependents.

    Validates: Requirements 6.5, 6.8
    """

    def test_direct_dependent_blocked_with_reason(self, tmp_path):
        """Direct dependent gets BLOCKED with a reason referencing the failed program."""
        orch = _make_orchestrator()
        orch._system_graph = None

        wave_plan = _make_wave_plan([
            _wave(1, [_prog("PAYROLL", status="NOT_STARTED")]),
            _wave(2, [_prog("REPORT_GEN", deps=["PAYROLL"])]),
        ])
        repo_path = _write_wave_plan(tmp_path, wave_plan)

        batch_result = _batch_result([
            _prog_result("PAYROLL", ConversionStatus.STOP_SHIP,
                         stop_ship_reasons=["critical_compilation_error"]),
        ])

        orch._execute_stop_ship_cascade(batch_result, wave_plan, repo_path)

        report_gen = wave_plan["waves"][1]["programs"][0]
        assert report_gen["status"] == "BLOCKED"
        assert "PAYROLL" in report_gen["blocked_reason"]

    def test_multiple_direct_dependents_all_blocked(self, tmp_path):
        """All direct dependents of a failed program get BLOCKED."""
        orch = _make_orchestrator()
        orch._system_graph = None

        wave_plan = _make_wave_plan([
            _wave(1, [_prog("CORE_LIB", status="NOT_STARTED")]),
            _wave(2, [
                _prog("SVC_A", deps=["CORE_LIB"]),
                _prog("SVC_B", deps=["CORE_LIB"]),
                _prog("SVC_C", deps=["CORE_LIB"]),
            ]),
        ])
        repo_path = _write_wave_plan(tmp_path, wave_plan)

        batch_result = _batch_result([
            _prog_result("CORE_LIB", ConversionStatus.STOP_SHIP,
                         stop_ship_reasons=["dao_missing"]),
        ])

        orch._execute_stop_ship_cascade(batch_result, wave_plan, repo_path)

        for prog in wave_plan["waves"][1]["programs"]:
            assert prog["status"] == "BLOCKED", f"{prog['name']} should be BLOCKED"
            assert "CORE_LIB" in prog["blocked_reason"]


# ---------------------------------------------------------------------------
# Integration Test: Transitive cascade A->B->C all BLOCKED when A fails
# ---------------------------------------------------------------------------

class TestTransitiveCascade:
    """Transitive cascade: A->B->C all BLOCKED when A fails.

    Validates: Requirements 6.8, 21.7
    """

    def test_three_level_transitive_cascade(self, tmp_path):
        """A fails stop-ship -> B BLOCKED -> C BLOCKED (transitive)."""
        orch = _make_orchestrator()
        orch._system_graph = None

        wave_plan = _make_wave_plan([
            _wave(1, [_prog("A", status="NOT_STARTED")]),
            _wave(2, [_prog("B", deps=["A"])]),
            _wave(3, [_prog("C", deps=["B"])]),
        ])
        repo_path = _write_wave_plan(tmp_path, wave_plan)

        batch_result = _batch_result([
            _prog_result("A", ConversionStatus.STOP_SHIP,
                         stop_ship_reasons=["repository_missing"]),
        ])

        orch._execute_stop_ship_cascade(batch_result, wave_plan, repo_path)

        assert wave_plan["waves"][1]["programs"][0]["status"] == "BLOCKED"
        assert wave_plan["waves"][2]["programs"][0]["status"] == "BLOCKED"

    def test_deep_chain_four_levels(self, tmp_path):
        """A->B->C->D: all get BLOCKED when A fails stop-ship."""
        orch = _make_orchestrator()
        orch._system_graph = None

        wave_plan = _make_wave_plan([
            _wave(1, [_prog("A", status="NOT_STARTED")]),
            _wave(2, [_prog("B", deps=["A"])]),
            _wave(3, [_prog("C", deps=["B"])]),
            _wave(4, [_prog("D", deps=["C"])]),
        ])
        repo_path = _write_wave_plan(tmp_path, wave_plan)

        batch_result = _batch_result([
            _prog_result("A", ConversionStatus.STOP_SHIP,
                         stop_ship_reasons=["critical_compilation_error"]),
        ])

        orch._execute_stop_ship_cascade(batch_result, wave_plan, repo_path)

        for i, name in enumerate(["B", "C", "D"], start=1):
            prog = wave_plan["waves"][i]["programs"][0]
            assert prog["status"] == "BLOCKED", f"{name} should be BLOCKED"

    def test_fan_out_then_reconverge(self, tmp_path):
        """A fails -> B,C BLOCKED -> D (depends on B) BLOCKED."""
        orch = _make_orchestrator()
        orch._system_graph = None

        wave_plan = _make_wave_plan([
            _wave(1, [_prog("A", status="NOT_STARTED")]),
            _wave(2, [
                _prog("B", deps=["A"]),
                _prog("C", deps=["A"]),
            ]),
            _wave(3, [_prog("D", deps=["B"])]),
        ])
        repo_path = _write_wave_plan(tmp_path, wave_plan)

        batch_result = _batch_result([
            _prog_result("A", ConversionStatus.STOP_SHIP,
                         stop_ship_reasons=["dao_missing"]),
        ])

        orch._execute_stop_ship_cascade(batch_result, wave_plan, repo_path)

        assert wave_plan["waves"][1]["programs"][0]["status"] == "BLOCKED"  # B
        assert wave_plan["waves"][1]["programs"][1]["status"] == "BLOCKED"  # C
        assert wave_plan["waves"][2]["programs"][0]["status"] == "BLOCKED"  # D


# ---------------------------------------------------------------------------
# Integration Test: CONVERTED programs remain unchanged during cascade
# ---------------------------------------------------------------------------

class TestConvertedProgramsUnchangedDuringCascade:
    """CONVERTED programs remain unchanged during cascade.

    Validates: Requirements 6.8, 21.7
    """

    def test_converted_dependent_stays_converted(self, tmp_path):
        """A program already CONVERTED is not overwritten to BLOCKED."""
        orch = _make_orchestrator()
        orch._system_graph = None

        wave_plan = _make_wave_plan([
            _wave(1, [_prog("A", status="NOT_STARTED")]),
            _wave(2, [
                _prog("B", deps=["A"], status="CONVERTED"),
                _prog("C", deps=["A"], status="NOT_STARTED"),
            ]),
        ])
        repo_path = _write_wave_plan(tmp_path, wave_plan)

        batch_result = _batch_result([
            _prog_result("A", ConversionStatus.STOP_SHIP,
                         stop_ship_reasons=["repository_missing"]),
        ])

        orch._execute_stop_ship_cascade(batch_result, wave_plan, repo_path)

        progs = {p["name"]: p for p in wave_plan["waves"][1]["programs"]}
        assert progs["B"]["status"] == "CONVERTED"
        assert "blocked_reason" not in progs["B"]
        assert progs["C"]["status"] == "BLOCKED"

    def test_mixed_statuses_only_not_started_blocked(self, tmp_path):
        """Only NOT_STARTED dependents get BLOCKED; CONVERTED and FAILED stay."""
        orch = _make_orchestrator()
        orch._system_graph = None

        wave_plan = _make_wave_plan([
            _wave(1, [_prog("ROOT", status="NOT_STARTED")]),
            _wave(2, [
                _prog("DONE", deps=["ROOT"], status="CONVERTED"),
                _prog("BROKEN", deps=["ROOT"], status="FAILED"),
                _prog("WAITING", deps=["ROOT"], status="NOT_STARTED"),
            ]),
        ])
        repo_path = _write_wave_plan(tmp_path, wave_plan)

        batch_result = _batch_result([
            _prog_result("ROOT", ConversionStatus.STOP_SHIP,
                         stop_ship_reasons=["critical_compilation_error"]),
        ])

        orch._execute_stop_ship_cascade(batch_result, wave_plan, repo_path)

        progs = {p["name"]: p for p in wave_plan["waves"][1]["programs"]}
        assert progs["DONE"]["status"] == "CONVERTED"
        assert progs["BROKEN"]["status"] == "FAILED"
        assert progs["WAITING"]["status"] == "BLOCKED"


# ---------------------------------------------------------------------------
# Integration Test: Circular dependency programs are skipped and surfaced
# ---------------------------------------------------------------------------

class TestCircularDependencySkippedAndSurfaced:
    """Circular dependency programs are skipped and surfaced in stop-ship report.

    Validates: Requirements 6.5, 21.7
    """

    def test_circular_programs_marked_skipped(self, tmp_path):
        """Programs in circular dependency cycles are marked SKIPPED."""
        orch = _make_orchestrator()

        conv_order = ConversionOrder(
            layers=[["PROG_A"]],
            external_programs=[],
            circular_dependencies=[["CIRC_X", "CIRC_Y"]],
        )
        orch._system_graph = SystemDependencyGraph(
            conversion_order=conv_order,
        )

        wave_plan = _make_wave_plan([
            _wave(1, [_prog("PROG_A", status="CONVERTED")]),
        ])
        repo_path = _write_wave_plan(tmp_path, wave_plan)

        batch_result = _batch_result([
            _prog_result("CIRC_X", ConversionStatus.PENDING),
            _prog_result("CIRC_Y", ConversionStatus.PENDING),
            _prog_result("PROG_A", ConversionStatus.SUCCESS),
        ])

        orch._execute_stop_ship_cascade(batch_result, wave_plan, repo_path)

        results = {r.program_name: r for r in batch_result.program_results}
        assert results["CIRC_X"].status == ConversionStatus.SKIPPED
        assert results["CIRC_Y"].status == ConversionStatus.SKIPPED
        assert results["PROG_A"].status == ConversionStatus.SUCCESS

    def test_circular_programs_surfaced_in_errors(self, tmp_path):
        """Circular dependency programs appear in the batch_result errors."""
        orch = _make_orchestrator()

        conv_order = ConversionOrder(
            layers=[],
            external_programs=[],
            circular_dependencies=[["CYC_A", "CYC_B"]],
        )
        orch._system_graph = SystemDependencyGraph(
            conversion_order=conv_order,
        )

        wave_plan = _make_wave_plan([_wave(1, [])])
        repo_path = _write_wave_plan(tmp_path, wave_plan)

        batch_result = _batch_result([
            _prog_result("CYC_A", ConversionStatus.PENDING),
            _prog_result("CYC_B", ConversionStatus.PENDING),
        ])

        orch._execute_stop_ship_cascade(batch_result, wave_plan, repo_path)

        assert any("circular" in e.lower() for e in batch_result.errors)
        assert any("CYC_A" in e for e in batch_result.errors)
        assert any("CYC_B" in e for e in batch_result.errors)


# ---------------------------------------------------------------------------
# Integration Test: blocked_reason references the original failed dependency
# ---------------------------------------------------------------------------

class TestBlockedReasonReferencesOriginalFailure:
    """blocked_reason references the original failed dependency.

    Validates: Requirements 6.8, 21.7
    """

    def test_blocked_reason_mentions_failed_program(self, tmp_path):
        """The blocked_reason field references the program that failed stop-ship."""
        orch = _make_orchestrator()
        orch._system_graph = None

        wave_plan = _make_wave_plan([
            _wave(1, [_prog("ACCT_MASTER", status="NOT_STARTED")]),
            _wave(2, [_prog("ACCT_REPORT", deps=["ACCT_MASTER"])]),
        ])
        repo_path = _write_wave_plan(tmp_path, wave_plan)

        batch_result = _batch_result([
            _prog_result("ACCT_MASTER", ConversionStatus.STOP_SHIP,
                         stop_ship_reasons=["dao_missing"]),
        ])

        orch._execute_stop_ship_cascade(batch_result, wave_plan, repo_path)

        report = wave_plan["waves"][1]["programs"][0]
        assert report["blocked_reason"] == (
            "Dependency ACCT_MASTER failed stop-ship validation"
        )

    def test_transitive_blocked_reason_references_immediate_dependency(self, tmp_path):
        """In A->B->C, C's blocked_reason references B (its immediate dependency)."""
        orch = _make_orchestrator()
        orch._system_graph = None

        wave_plan = _make_wave_plan([
            _wave(1, [_prog("A", status="NOT_STARTED")]),
            _wave(2, [_prog("B", deps=["A"])]),
            _wave(3, [_prog("C", deps=["B"])]),
        ])
        repo_path = _write_wave_plan(tmp_path, wave_plan)

        batch_result = _batch_result([
            _prog_result("A", ConversionStatus.STOP_SHIP,
                         stop_ship_reasons=["repository_missing"]),
        ])

        orch._execute_stop_ship_cascade(batch_result, wave_plan, repo_path)

        prog_c = wave_plan["waves"][2]["programs"][0]
        # C is blocked because B is blocked (B is its dependency)
        assert "B" in prog_c["blocked_reason"]


# ---------------------------------------------------------------------------
# Integration Test: End-to-end failure -> stop-ship -> cascade -> verify state
# ---------------------------------------------------------------------------

class TestEndToEndStopShipCascade:
    """End-to-end: failure -> stop-ship -> cascade -> verify final wave plan state.

    Validates: Requirements 6.5, 6.8, 21.7
    """

    def test_full_flow_with_wave_plan_persistence(self, tmp_path):
        """Full flow: STOP_SHIP program -> cascade -> wave_plan.json updated on disk."""
        orch = _make_orchestrator()
        orch._system_graph = None

        wave_plan = _make_wave_plan([
            _wave(1, [
                _prog("MAIN_PGM", status="NOT_STARTED"),
                _prog("UTIL_PGM", status="CONVERTED"),
            ]),
            _wave(2, [
                _prog("CHILD_A", deps=["MAIN_PGM"]),
                _prog("CHILD_B", deps=["UTIL_PGM"]),
            ]),
            _wave(3, [
                _prog("GRANDCHILD", deps=["CHILD_A"]),
            ]),
        ])
        repo_path = _write_wave_plan(tmp_path, wave_plan)

        batch_result = _batch_result([
            _prog_result("MAIN_PGM", ConversionStatus.STOP_SHIP,
                         stop_ship_reasons=["repository_missing"]),
            _prog_result("UTIL_PGM", ConversionStatus.SUCCESS),
        ])

        orch._execute_stop_ship_cascade(batch_result, wave_plan, repo_path)

        # Verify in-memory state
        progs_w2 = {p["name"]: p for p in wave_plan["waves"][1]["programs"]}
        assert progs_w2["CHILD_A"]["status"] == "BLOCKED"
        assert progs_w2["CHILD_B"]["status"] == "NOT_STARTED"  # no dep on MAIN_PGM

        grandchild = wave_plan["waves"][2]["programs"][0]
        assert grandchild["status"] == "BLOCKED"

        # Verify wave_plan.json was persisted to disk
        saved = json.loads((tmp_path / "wave_plan.json").read_text())
        saved_progs_w2 = {p["name"]: p for p in saved["waves"][1]["programs"]}
        assert saved_progs_w2["CHILD_A"]["status"] == "BLOCKED"
        assert saved_progs_w2["CHILD_B"]["status"] == "NOT_STARTED"

    def test_multiple_stop_ship_programs_cascade_independently(self, tmp_path):
        """Two programs fail stop-ship; each cascades to its own dependents."""
        orch = _make_orchestrator()
        orch._system_graph = None

        wave_plan = _make_wave_plan([
            _wave(1, [
                _prog("FAIL_1", status="NOT_STARTED"),
                _prog("FAIL_2", status="NOT_STARTED"),
            ]),
            _wave(2, [
                _prog("DEP_OF_1", deps=["FAIL_1"]),
                _prog("DEP_OF_2", deps=["FAIL_2"]),
                _prog("DEP_OF_BOTH", deps=["FAIL_1", "FAIL_2"]),
                _prog("INDEPENDENT", deps=[]),
            ]),
        ])
        repo_path = _write_wave_plan(tmp_path, wave_plan)

        batch_result = _batch_result([
            _prog_result("FAIL_1", ConversionStatus.STOP_SHIP,
                         stop_ship_reasons=["dao_missing"]),
            _prog_result("FAIL_2", ConversionStatus.STOP_SHIP,
                         stop_ship_reasons=["critical_compilation_error"]),
        ])

        orch._execute_stop_ship_cascade(batch_result, wave_plan, repo_path)

        progs = {p["name"]: p for p in wave_plan["waves"][1]["programs"]}
        assert progs["DEP_OF_1"]["status"] == "BLOCKED"
        assert progs["DEP_OF_2"]["status"] == "BLOCKED"
        assert progs["DEP_OF_BOTH"]["status"] == "BLOCKED"
        assert progs["INDEPENDENT"]["status"] == "NOT_STARTED"

    def test_end_to_end_with_circular_deps_and_stop_ship(self, tmp_path):
        """Circular deps are skipped AND stop-ship cascade runs for failed programs."""
        orch = _make_orchestrator()

        conv_order = ConversionOrder(
            layers=[["GOOD_PGM"]],
            external_programs=[],
            circular_dependencies=[["LOOP_A", "LOOP_B"]],
        )
        orch._system_graph = SystemDependencyGraph(
            conversion_order=conv_order,
        )

        wave_plan = _make_wave_plan([
            _wave(1, [
                _prog("GOOD_PGM", status="NOT_STARTED"),
                _prog("BAD_PGM", status="NOT_STARTED"),
            ]),
            _wave(2, [
                _prog("DEPENDS_ON_BAD", deps=["BAD_PGM"]),
            ]),
        ])
        repo_path = _write_wave_plan(tmp_path, wave_plan)

        batch_result = _batch_result([
            _prog_result("GOOD_PGM", ConversionStatus.SUCCESS),
            _prog_result("BAD_PGM", ConversionStatus.STOP_SHIP,
                         stop_ship_reasons=["repository_missing"]),
            _prog_result("LOOP_A", ConversionStatus.PENDING),
            _prog_result("LOOP_B", ConversionStatus.PENDING),
        ])

        orch._execute_stop_ship_cascade(batch_result, wave_plan, repo_path)

        # Circular deps skipped
        results = {r.program_name: r for r in batch_result.program_results}
        assert results["LOOP_A"].status == ConversionStatus.SKIPPED
        assert results["LOOP_B"].status == ConversionStatus.SKIPPED

        # Stop-ship cascade ran
        dep = wave_plan["waves"][1]["programs"][0]
        assert dep["status"] == "BLOCKED"
        assert "BAD_PGM" in dep["blocked_reason"]

        # Circular deps surfaced in errors
        assert any("circular" in e.lower() for e in batch_result.errors)

    def test_no_wave_plan_skips_cascade_gracefully(self):
        """When wave_plan is None, cascade is skipped without error."""
        orch = _make_orchestrator()
        orch._system_graph = None

        batch_result = _batch_result([
            _prog_result("X", ConversionStatus.STOP_SHIP,
                         stop_ship_reasons=["dao_missing"]),
        ])

        # Should not raise
        orch._execute_stop_ship_cascade(batch_result, None, Path("/tmp"))

    def test_stop_ship_reason_persisted_in_wave_plan(self, tmp_path):
        """The stop_ship_reason is written to the wave plan for the failed program."""
        orch = _make_orchestrator()
        orch._system_graph = None

        wave_plan = _make_wave_plan([
            _wave(1, [_prog("FAIL_PGM", status="NOT_STARTED")]),
            _wave(2, [_prog("DEP_PGM", deps=["FAIL_PGM"])]),
        ])
        repo_path = _write_wave_plan(tmp_path, wave_plan)

        batch_result = _batch_result([
            _prog_result("FAIL_PGM", ConversionStatus.STOP_SHIP,
                         stop_ship_reasons=["repository_missing", "dao_missing"]),
        ])

        orch._execute_stop_ship_cascade(batch_result, wave_plan, repo_path)

        fail_pgm = wave_plan["waves"][0]["programs"][0]
        assert fail_pgm["status"] == "FAILED"
        assert "repository_missing" in fail_pgm["stop_ship_reason"]
        assert "dao_missing" in fail_pgm["stop_ship_reason"]
