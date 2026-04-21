"""
Unit tests for WavePlannerService._compute_strangler_fig_bridges (Task 2).

Tests cover:
  - JAVA_TO_COBOL bridge when a converted program calls a DEFERRED program
  - COBOL_TO_JAVA bridge when a DEFERRED program calls a converted program
  - wrapper_type: REST_API for ONLINE callees, MQ for BATCH callees
  - stub_complexity: LOW / MEDIUM / HIGH based on callee equivalic_score
  - needed_in_wave: correct wave assignment
  - Deduplication of duplicate edges
  - No bridge when both programs are DEFERRED
  - No bridge when no cross-boundary edges exist
"""

import pytest
import sys
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.wave_planner_service import WavePlannerService


def make_service() -> WavePlannerService:
    return WavePlannerService()


def make_wave(wave_id: str, programs: list) -> dict:
    """Helper to build a minimal wave dict."""
    return {
        "wave_id": wave_id,
        "wave_index": int(wave_id.split("_")[1]) - 1,
        "programs": programs,
    }


def make_program(name: str, equivalic_score: float = 20.0, execution_env: str = "ONLINE") -> dict:
    return {
        "name": name,
        "equivalic_score": equivalic_score,
        "execution_env": execution_env,
    }


def make_statuses(*args, deferred=()) -> dict:
    """Build conversion_statuses dict. Programs in `deferred` get DEFERRED status."""
    result = {}
    for name in args:
        result[name] = {"status": "DEFERRED" if name in deferred else "NOT_STARTED"}
    return result


# ── JAVA_TO_COBOL bridges ─────────────────────────────────────────────────────

class TestJavaToCobolBridges:
    def test_converted_calls_deferred_generates_bridge(self):
        svc = make_service()
        forward_adj = {"CALLER": ["DEFERRED_PROG"], "DEFERRED_PROG": []}
        reverse_adj = {"DEFERRED_PROG": ["CALLER"], "CALLER": []}
        statuses = make_statuses("CALLER", "DEFERRED_PROG", deferred=("DEFERRED_PROG",))
        waves = [make_wave("wave_1", [make_program("CALLER")])]

        bridges = svc._compute_strangler_fig_bridges(forward_adj, reverse_adj, statuses, waves)

        assert len(bridges) == 1
        b = bridges[0]
        assert b["caller"] == "CALLER"
        assert b["callee"] == "DEFERRED_PROG"
        assert b["direction"] == "JAVA_TO_COBOL"
        assert b["needed_in_wave"] == "wave_1"
        assert b["wrapper_type"] is None

    def test_needed_in_wave_matches_caller_wave(self):
        svc = make_service()
        forward_adj = {"PROG_A": ["DEFERRED_X"], "DEFERRED_X": []}
        reverse_adj = {"DEFERRED_X": ["PROG_A"], "PROG_A": []}
        statuses = make_statuses("PROG_A", "DEFERRED_X", deferred=("DEFERRED_X",))
        waves = [
            make_wave("wave_1", [make_program("SOME_OTHER")]),
            make_wave("wave_2", [make_program("PROG_A")]),
        ]

        bridges = svc._compute_strangler_fig_bridges(forward_adj, reverse_adj, statuses, waves)

        assert len(bridges) == 1
        assert bridges[0]["needed_in_wave"] == "wave_2"

    def test_no_bridge_when_callee_not_deferred(self):
        svc = make_service()
        forward_adj = {"A": ["B"], "B": []}
        reverse_adj = {"B": ["A"], "A": []}
        statuses = make_statuses("A", "B")  # neither DEFERRED
        waves = [make_wave("wave_1", [make_program("A"), make_program("B")])]

        bridges = svc._compute_strangler_fig_bridges(forward_adj, reverse_adj, statuses, waves)
        assert bridges == []


# ── COBOL_TO_JAVA bridges ─────────────────────────────────────────────────────

class TestCobolToJavaBridges:
    def test_deferred_calls_converted_generates_bridge(self):
        svc = make_service()
        forward_adj = {"DEFERRED_PROG": ["CONVERTED"], "CONVERTED": []}
        reverse_adj = {"CONVERTED": ["DEFERRED_PROG"], "DEFERRED_PROG": []}
        statuses = make_statuses("DEFERRED_PROG", "CONVERTED", deferred=("DEFERRED_PROG",))
        waves = [make_wave("wave_1", [make_program("CONVERTED")])]

        bridges = svc._compute_strangler_fig_bridges(forward_adj, reverse_adj, statuses, waves)

        assert len(bridges) == 1
        b = bridges[0]
        assert b["caller"] == "DEFERRED_PROG"
        assert b["callee"] == "CONVERTED"
        assert b["direction"] == "COBOL_TO_JAVA"
        assert b["needed_in_wave"] == "wave_1"

    def test_wrapper_type_rest_api_for_online_callee(self):
        svc = make_service()
        forward_adj = {"DEF": ["ONLINE_SVC"], "ONLINE_SVC": []}
        reverse_adj = {"ONLINE_SVC": ["DEF"], "DEF": []}
        statuses = make_statuses("DEF", "ONLINE_SVC", deferred=("DEF",))
        waves = [make_wave("wave_1", [make_program("ONLINE_SVC", execution_env="ONLINE")])]

        bridges = svc._compute_strangler_fig_bridges(forward_adj, reverse_adj, statuses, waves)

        assert len(bridges) == 1
        assert bridges[0]["wrapper_type"] == "REST_API"

    def test_wrapper_type_mq_for_batch_callee(self):
        svc = make_service()
        forward_adj = {"DEF": ["BATCH_SVC"], "BATCH_SVC": []}
        reverse_adj = {"BATCH_SVC": ["DEF"], "DEF": []}
        statuses = make_statuses("DEF", "BATCH_SVC", deferred=("DEF",))
        waves = [make_wave("wave_1", [make_program("BATCH_SVC", execution_env="BATCH")])]

        bridges = svc._compute_strangler_fig_bridges(forward_adj, reverse_adj, statuses, waves)

        assert len(bridges) == 1
        assert bridges[0]["wrapper_type"] == "MQ"

    def test_needed_in_wave_matches_callee_wave(self):
        svc = make_service()
        forward_adj = {"DEF": ["CALLEE"], "CALLEE": []}
        reverse_adj = {"CALLEE": ["DEF"], "DEF": []}
        statuses = make_statuses("DEF", "CALLEE", deferred=("DEF",))
        waves = [
            make_wave("wave_1", [make_program("OTHER")]),
            make_wave("wave_3", [make_program("CALLEE")]),
        ]

        bridges = svc._compute_strangler_fig_bridges(forward_adj, reverse_adj, statuses, waves)

        assert len(bridges) == 1
        assert bridges[0]["needed_in_wave"] == "wave_3"


# ── stub_complexity ───────────────────────────────────────────────────────────

class TestStubComplexity:
    def _bridge_for_callee_score(self, score: float) -> dict:
        svc = make_service()
        forward_adj = {"CALLER": ["DEF_CALLEE"], "DEF_CALLEE": []}
        reverse_adj = {"DEF_CALLEE": ["CALLER"], "CALLER": []}
        statuses = make_statuses("CALLER", "DEF_CALLEE", deferred=("DEF_CALLEE",))
        waves = [make_wave("wave_1", [make_program("CALLER", equivalic_score=score)])]
        # Note: stub_complexity is based on CALLEE score; callee is DEFERRED so not in waves.
        # We need to test with a COBOL_TO_JAVA bridge where callee IS in waves.
        # Use reverse direction instead.
        forward_adj2 = {"DEF": ["CALLEE"], "CALLEE": []}
        reverse_adj2 = {"CALLEE": ["DEF"], "DEF": []}
        statuses2 = make_statuses("DEF", "CALLEE", deferred=("DEF",))
        waves2 = [make_wave("wave_1", [make_program("CALLEE", equivalic_score=score)])]
        bridges = svc._compute_strangler_fig_bridges(forward_adj2, reverse_adj2, statuses2, waves2)
        return bridges[0]

    def test_low_complexity_score_30(self):
        b = self._bridge_for_callee_score(30.0)
        assert b["stub_complexity"] == "LOW"

    def test_low_complexity_score_below_30(self):
        b = self._bridge_for_callee_score(15.0)
        assert b["stub_complexity"] == "LOW"

    def test_medium_complexity_score_31(self):
        b = self._bridge_for_callee_score(31.0)
        assert b["stub_complexity"] == "MEDIUM"

    def test_medium_complexity_score_50(self):
        b = self._bridge_for_callee_score(50.0)
        assert b["stub_complexity"] == "MEDIUM"

    def test_high_complexity_score_51(self):
        b = self._bridge_for_callee_score(51.0)
        assert b["stub_complexity"] == "HIGH"

    def test_high_complexity_score_100(self):
        b = self._bridge_for_callee_score(100.0)
        assert b["stub_complexity"] == "HIGH"


# ── Edge cases ────────────────────────────────────────────────────────────────

class TestEdgeCases:
    def test_no_bridges_when_no_deferred_programs(self):
        svc = make_service()
        forward_adj = {"A": ["B"], "B": ["C"], "C": []}
        reverse_adj = {"C": ["B"], "B": ["A"], "A": []}
        statuses = make_statuses("A", "B", "C")
        waves = [make_wave("wave_1", [make_program("C")]),
                 make_wave("wave_2", [make_program("B")]),
                 make_wave("wave_3", [make_program("A")])]

        bridges = svc._compute_strangler_fig_bridges(forward_adj, reverse_adj, statuses, waves)
        assert bridges == []

    def test_no_bridge_when_both_deferred(self):
        svc = make_service()
        forward_adj = {"DEF_A": ["DEF_B"], "DEF_B": []}
        reverse_adj = {"DEF_B": ["DEF_A"], "DEF_A": []}
        statuses = make_statuses("DEF_A", "DEF_B", deferred=("DEF_A", "DEF_B"))
        waves = []

        bridges = svc._compute_strangler_fig_bridges(forward_adj, reverse_adj, statuses, waves)
        assert bridges == []

    def test_deduplication_of_duplicate_edges(self):
        """Duplicate edges in adjacency should produce only one bridge."""
        svc = make_service()
        forward_adj = {"CALLER": ["DEF", "DEF"], "DEF": []}  # duplicate edge
        reverse_adj = {"DEF": ["CALLER"], "CALLER": []}
        statuses = make_statuses("CALLER", "DEF", deferred=("DEF",))
        waves = [make_wave("wave_1", [make_program("CALLER")])]

        bridges = svc._compute_strangler_fig_bridges(forward_adj, reverse_adj, statuses, waves)
        assert len(bridges) == 1

    def test_both_directions_in_same_graph(self):
        """A→DEFERRED (JAVA_TO_COBOL) and DEFERRED→B (COBOL_TO_JAVA) both generated."""
        svc = make_service()
        forward_adj = {
            "PROG_A": ["DEFERRED_X"],
            "DEFERRED_X": ["PROG_B"],
            "PROG_B": [],
        }
        reverse_adj = {
            "DEFERRED_X": ["PROG_A"],
            "PROG_B": ["DEFERRED_X"],
            "PROG_A": [],
        }
        statuses = make_statuses("PROG_A", "DEFERRED_X", "PROG_B", deferred=("DEFERRED_X",))
        waves = [
            make_wave("wave_1", [make_program("PROG_B")]),
            make_wave("wave_2", [make_program("PROG_A")]),
        ]

        bridges = svc._compute_strangler_fig_bridges(forward_adj, reverse_adj, statuses, waves)

        directions = {b["direction"] for b in bridges}
        assert "JAVA_TO_COBOL" in directions
        assert "COBOL_TO_JAVA" in directions
        assert len(bridges) == 2

        j2c = next(b for b in bridges if b["direction"] == "JAVA_TO_COBOL")
        assert j2c["caller"] == "PROG_A"
        assert j2c["callee"] == "DEFERRED_X"
        assert j2c["wrapper_type"] is None

        c2j = next(b for b in bridges if b["direction"] == "COBOL_TO_JAVA")
        assert c2j["caller"] == "DEFERRED_X"
        assert c2j["callee"] == "PROG_B"
        assert c2j["wrapper_type"] in ("REST_API", "MQ")

    def test_empty_graph_returns_empty(self):
        svc = make_service()
        bridges = svc._compute_strangler_fig_bridges({}, {}, {}, [])
        assert bridges == []

    def test_caller_not_in_any_wave_skipped(self):
        """If a non-DEFERRED caller has no wave assignment, skip it."""
        svc = make_service()
        forward_adj = {"ORPHAN": ["DEF"], "DEF": []}
        reverse_adj = {"DEF": ["ORPHAN"], "ORPHAN": []}
        statuses = make_statuses("ORPHAN", "DEF", deferred=("DEF",))
        waves = []  # ORPHAN not in any wave

        bridges = svc._compute_strangler_fig_bridges(forward_adj, reverse_adj, statuses, waves)
        assert bridges == []
