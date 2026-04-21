"""
Unit tests for BLOCKED cascade in BatchConversionOrchestrator.

Validates: Requirements 21.5
- Single dependency failure produces BLOCKED on direct dependent
- Transitive chain (A->B->C) produces all BLOCKED when A fails
- CONVERTED programs remain unchanged during cascade
- Circular dependency programs are skipped and surfaced
"""

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional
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
    """Create a minimal orchestrator for testing."""
    return BatchConversionOrchestrator(config=BatchConfig(max_workers=1))


def _make_wave_plan(waves: list) -> dict:
    """Build a wave plan dict from a simplified wave list."""
    return {"waves": waves}


def _wave(wave_id: int, programs: list) -> dict:
    return {"wave_id": wave_id, "programs": programs}


def _prog(name: str, deps: list = None, status: str = "NOT_STARTED") -> dict:
    return {"name": name, "status": status, "dependencies": deps or []}


def _batch_result(program_results: list = None) -> BatchConversionResult:
    return BatchConversionResult(
        batch_id="test-batch",
        status=BatchStatus.CONVERTING,
        program_results=program_results or [],
    )


def _prog_result(name: str, status: ConversionStatus, **kwargs) -> ProgramConversionResult:
    return ProgramConversionResult(
        program_name=name,
        source_path=f"/src/{name}.cob",
        status=status,
        **kwargs,
    )


# ---------------------------------------------------------------------------
# Tests: Single dependency failure produces BLOCKED on direct dependent
# ---------------------------------------------------------------------------

class TestSingleDependencyBlocked:
    """Single dependency failure produces BLOCKED on direct dependent."""

    def test_direct_dependent_gets_blocked(self):
        """PROG_A fails -> PROG_B (depends on A) gets BLOCKED."""
        orch = _make_orchestrator()
        wave_plan = _make_wave_plan([
            _wave(1, [_prog("PROG_A", status="FAILED")]),
            _wave(2, [_prog("PROG_B", deps=["PROG_A"])]),
        ])

        orch._cascade_blocked_status("PROG_A", wave_plan)

        prog_b = wave_plan["waves"][1]["programs"][0]
        assert prog_b["status"] == "BLOCKED"
        assert "PROG_A" in prog_b["blocked_reason"]

    def test_non_dependent_program_unchanged(self):
        """PROG_C has no dependency on PROG_A and stays NOT_STARTED."""
        orch = _make_orchestrator()
        wave_plan = _make_wave_plan([
            _wave(1, [_prog("PROG_A", status="FAILED")]),
            _wave(2, [
                _prog("PROG_B", deps=["PROG_A"]),
                _prog("PROG_C", deps=[]),
            ]),
        ])

        orch._cascade_blocked_status("PROG_A", wave_plan)

        prog_c = wave_plan["waves"][1]["programs"][1]
        assert prog_c["status"] == "NOT_STARTED"

    def test_blocked_reason_references_failed_dependency(self):
        """blocked_reason mentions the original failed program."""
        orch = _make_orchestrator()
        wave_plan = _make_wave_plan([
            _wave(1, [_prog("PROG_X", status="FAILED")]),
            _wave(2, [_prog("PROG_Y", deps=["PROG_X"])]),
        ])

        orch._cascade_blocked_status("PROG_X", wave_plan)

        prog_y = wave_plan["waves"][1]["programs"][0]
        assert prog_y["blocked_reason"] == (
            "Dependency PROG_X failed stop-ship validation"
        )


# ---------------------------------------------------------------------------
# Tests: Transitive chain (A->B->C) produces all BLOCKED when A fails
# ---------------------------------------------------------------------------

class TestTransitiveChainBlocked:
    """Transitive chain (A->B->C) produces all BLOCKED when A fails."""

    def test_transitive_chain_all_blocked(self):
        """PROG_A fails -> PROG_B BLOCKED -> PROG_C BLOCKED."""
        orch = _make_orchestrator()
        wave_plan = _make_wave_plan([
            _wave(1, [_prog("PROG_A", status="FAILED")]),
            _wave(2, [_prog("PROG_B", deps=["PROG_A"])]),
            _wave(3, [_prog("PROG_C", deps=["PROG_B"])]),
        ])

        orch._cascade_blocked_status("PROG_A", wave_plan)

        prog_b = wave_plan["waves"][1]["programs"][0]
        prog_c = wave_plan["waves"][2]["programs"][0]
        assert prog_b["status"] == "BLOCKED"
        assert prog_c["status"] == "BLOCKED"

    def test_deep_transitive_chain(self):
        """A->B->C->D: all get BLOCKED when A fails."""
        orch = _make_orchestrator()
        wave_plan = _make_wave_plan([
            _wave(1, [_prog("A", status="FAILED")]),
            _wave(2, [_prog("B", deps=["A"])]),
            _wave(3, [_prog("C", deps=["B"])]),
            _wave(4, [_prog("D", deps=["C"])]),
        ])

        orch._cascade_blocked_status("A", wave_plan)

        for i, name in enumerate(["B", "C", "D"], start=1):
            prog = wave_plan["waves"][i]["programs"][0]
            assert prog["status"] == "BLOCKED", f"{name} should be BLOCKED"

    def test_fan_out_cascade(self):
        """A fails -> B and C (both depend on A) BLOCKED -> D (depends on B) BLOCKED."""
        orch = _make_orchestrator()
        wave_plan = _make_wave_plan([
            _wave(1, [_prog("A", status="FAILED")]),
            _wave(2, [
                _prog("B", deps=["A"]),
                _prog("C", deps=["A"]),
            ]),
            _wave(3, [_prog("D", deps=["B"])]),
        ])

        orch._cascade_blocked_status("A", wave_plan)

        assert wave_plan["waves"][1]["programs"][0]["status"] == "BLOCKED"  # B
        assert wave_plan["waves"][1]["programs"][1]["status"] == "BLOCKED"  # C
        assert wave_plan["waves"][2]["programs"][0]["status"] == "BLOCKED"  # D


# ---------------------------------------------------------------------------
# Tests: CONVERTED programs remain unchanged during cascade
# ---------------------------------------------------------------------------

class TestConvertedProgramsUnchanged:
    """CONVERTED programs remain unchanged during cascade."""

    def test_converted_program_not_blocked(self):
        """PROG_B has status CONVERTED and depends on failed PROG_A -> stays CONVERTED."""
        orch = _make_orchestrator()
        wave_plan = _make_wave_plan([
            _wave(1, [_prog("PROG_A", status="FAILED")]),
            _wave(2, [_prog("PROG_B", deps=["PROG_A"], status="CONVERTED")]),
        ])

        orch._cascade_blocked_status("PROG_A", wave_plan)

        prog_b = wave_plan["waves"][1]["programs"][0]
        assert prog_b["status"] == "CONVERTED"
        assert "blocked_reason" not in prog_b

    def test_mixed_statuses_only_not_started_blocked(self):
        """Only NOT_STARTED dependents get BLOCKED; CONVERTED and FAILED stay."""
        orch = _make_orchestrator()
        wave_plan = _make_wave_plan([
            _wave(1, [_prog("A", status="FAILED")]),
            _wave(2, [
                _prog("B", deps=["A"], status="NOT_STARTED"),
                _prog("C", deps=["A"], status="CONVERTED"),
                _prog("D", deps=["A"], status="FAILED"),
            ]),
        ])

        orch._cascade_blocked_status("A", wave_plan)

        progs = {p["name"]: p for p in wave_plan["waves"][1]["programs"]}
        assert progs["B"]["status"] == "BLOCKED"
        assert progs["C"]["status"] == "CONVERTED"
        assert progs["D"]["status"] == "FAILED"


# ---------------------------------------------------------------------------
# Tests: Circular dependency programs are skipped and surfaced
# ---------------------------------------------------------------------------

class TestCircularDependencyHandling:
    """Circular dependency programs are skipped and surfaced."""

    def test_circular_programs_skipped(self):
        """Programs in circular dependency cycles are marked SKIPPED."""
        orch = _make_orchestrator()

        # Set up system graph with circular dependencies
        conv_order = ConversionOrder(
            layers=[["PROG_A"], ["PROG_B"]],
            external_programs=[],
            circular_dependencies=[["PROG_X", "PROG_Y"]],
        )
        orch._system_graph = SystemDependencyGraph(
            conversion_order=conv_order,
        )

        batch_result = _batch_result([
            _prog_result("PROG_X", ConversionStatus.PENDING),
            _prog_result("PROG_Y", ConversionStatus.PENDING),
            _prog_result("PROG_A", ConversionStatus.SUCCESS),
        ])

        wave_plan = _make_wave_plan([
            _wave(1, [_prog("PROG_A", status="CONVERTED")]),
        ])

        orch._execute_stop_ship_cascade(batch_result, wave_plan, Path("/tmp"))

        results = {r.program_name: r for r in batch_result.program_results}
        assert results["PROG_X"].status == ConversionStatus.SKIPPED
        assert results["PROG_Y"].status == ConversionStatus.SKIPPED
        assert results["PROG_A"].status == ConversionStatus.SUCCESS

    def test_circular_programs_surfaced_in_report(self):
        """Circular dependency programs are surfaced in the stop-ship report."""
        orch = _make_orchestrator()

        conv_order = ConversionOrder(
            layers=[],
            external_programs=[],
            circular_dependencies=[["CIRC_A", "CIRC_B"]],
        )
        orch._system_graph = SystemDependencyGraph(
            conversion_order=conv_order,
        )

        batch_result = _batch_result([
            _prog_result("CIRC_A", ConversionStatus.PENDING),
            _prog_result("CIRC_B", ConversionStatus.PENDING),
        ])

        wave_plan = _make_wave_plan([_wave(1, [])])

        orch._execute_stop_ship_cascade(batch_result, wave_plan, Path("/tmp"))

        assert any("circular" in e.lower() for e in batch_result.errors)
        assert any("CIRC_A" in e for e in batch_result.errors)
        assert any("CIRC_B" in e for e in batch_result.errors)

    def test_circular_programs_have_warning(self):
        """Skipped circular programs get a warning explaining why."""
        orch = _make_orchestrator()

        conv_order = ConversionOrder(
            layers=[],
            external_programs=[],
            circular_dependencies=[["P1", "P2"]],
        )
        orch._system_graph = SystemDependencyGraph(
            conversion_order=conv_order,
        )

        batch_result = _batch_result([
            _prog_result("P1", ConversionStatus.PENDING),
            _prog_result("P2", ConversionStatus.PENDING),
        ])

        wave_plan = _make_wave_plan([_wave(1, [])])

        orch._execute_stop_ship_cascade(batch_result, wave_plan, Path("/tmp"))

        results = {r.program_name: r for r in batch_result.program_results}
        assert any("circular" in w.lower() for w in results["P1"].warnings)
        assert any("circular" in w.lower() for w in results["P2"].warnings)

    def test_no_circular_deps_no_skip(self):
        """When no circular dependencies exist, no programs are skipped."""
        orch = _make_orchestrator()
        orch._system_graph = None

        batch_result = _batch_result([
            _prog_result("PROG_A", ConversionStatus.STOP_SHIP, stop_ship_reasons=["dao_missing"]),
        ])

        wave_plan = _make_wave_plan([
            _wave(1, [_prog("PROG_A", status="NOT_STARTED")]),
            _wave(2, [_prog("PROG_B", deps=["PROG_A"])]),
        ])

        orch._execute_stop_ship_cascade(batch_result, wave_plan, Path("/tmp"))

        # PROG_B should be BLOCKED (from cascade), not SKIPPED
        prog_b = wave_plan["waves"][1]["programs"][0]
        assert prog_b["status"] == "BLOCKED"
