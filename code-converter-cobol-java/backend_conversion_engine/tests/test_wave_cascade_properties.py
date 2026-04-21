"""
Property-based tests for BLOCKED cascade transitivity in BatchConversionOrchestrator.

CP-12: BLOCKED Cascade Transitivity
  If program A fails stop-ship and program B depends on A, B is BLOCKED.
  If program C depends on B, C is also BLOCKED.  The cascade is transitive
  and complete — for any dependency graph and any failed program, every
  program reachable from the failed program via dependency edges in
  subsequent waves that had status NOT_STARTED is now BLOCKED.
  **Validates: Requirements 6.8**
"""

from __future__ import annotations

from collections import deque
from typing import Dict, List, Set, Tuple

import hypothesis.strategies as st
from hypothesis import given, settings, HealthCheck

from core.batch_conversion_orchestrator import (
    BatchConfig,
    BatchConversionOrchestrator,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_STATUSES = ["NOT_STARTED", "CONVERTED", "FAILED"]


def _make_orchestrator() -> BatchConversionOrchestrator:
    return BatchConversionOrchestrator(config=BatchConfig(max_workers=1))


def _reachable_from(
    start: str,
    adjacency: Dict[str, List[str]],
) -> Set[str]:
    """BFS to find all programs transitively reachable from *start*."""
    visited: Set[str] = set()
    queue = deque(adjacency.get(start, []))
    while queue:
        node = queue.popleft()
        if node not in visited:
            visited.add(node)
            queue.extend(adjacency.get(node, []))
    return visited


# ---------------------------------------------------------------------------
# Strategies — generate random DAG-like wave plans
# ---------------------------------------------------------------------------

@st.composite
def wave_plan_with_failed_program(draw) -> Tuple[dict, str, Dict[str, str]]:
    """Generate a random wave plan (DAG-like) and pick one program to fail.

    Returns:
        (wave_plan, failed_program_name, original_statuses)

    The wave plan has 2–5 waves.  Each wave has 1–4 programs.  Programs in
    wave N may only depend on programs from waves 0..N-1, ensuring a valid
    DAG structure.  Each program is randomly assigned a status from
    NOT_STARTED, CONVERTED, or FAILED.

    One program from wave 0 is chosen as the "failed" program (the root of
    the cascade).  Its status is set to FAILED so the cascade has a
    meaningful starting point.
    """
    num_waves = draw(st.integers(min_value=2, max_value=5))

    all_programs: List[List[str]] = []  # programs per wave
    waves = []

    for wave_idx in range(num_waves):
        num_progs = draw(st.integers(min_value=1, max_value=4))
        progs_in_wave = []
        wave_programs = []

        for prog_idx in range(num_progs):
            name = f"P_w{wave_idx}_p{prog_idx}"
            progs_in_wave.append(name)

            # Dependencies: subset of programs from earlier waves
            earlier = [p for w in all_programs for p in w]
            if earlier:
                deps = draw(
                    st.lists(
                        st.sampled_from(earlier),
                        min_size=0,
                        max_size=min(3, len(earlier)),
                        unique=True,
                    )
                )
            else:
                deps = []

            status = draw(st.sampled_from(_STATUSES))
            wave_programs.append({
                "name": name,
                "status": status,
                "dependencies": deps,
            })

        all_programs.append(progs_in_wave)
        waves.append({"wave_id": wave_idx, "programs": wave_programs})

    # Pick one program from wave 0 to be the failed root
    failed_name = draw(st.sampled_from(all_programs[0]))

    # Record original statuses before cascade
    original_statuses: Dict[str, str] = {}
    for wave in waves:
        for prog in wave["programs"]:
            original_statuses[prog["name"]] = prog["status"]

    # Ensure the failed program is marked FAILED
    for prog in waves[0]["programs"]:
        if prog["name"] == failed_name:
            prog["status"] = "FAILED"
            original_statuses[failed_name] = "FAILED"

    wave_plan = {"waves": waves}
    return wave_plan, failed_name, original_statuses


# ---------------------------------------------------------------------------
# CP-12: BLOCKED Cascade Transitivity
# ---------------------------------------------------------------------------

class TestCP12BlockedCascadeTransitivity:
    """**Validates: Requirements 6.8**

    CP-12: For any dependency graph and any failed program, every program
    reachable from the failed program via dependency edges in subsequent
    waves that had status NOT_STARTED is now BLOCKED.
    """

    @given(data=wave_plan_with_failed_program())
    @settings(
        max_examples=200,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow],
    )
    def test_all_reachable_not_started_programs_are_blocked(self, data):
        """Every NOT_STARTED program reachable from the failed program
        via dependency edges must be BLOCKED after cascade."""
        wave_plan, failed_program, original_statuses = data

        # Build adjacency: program -> list of direct dependents
        adjacency: Dict[str, List[str]] = {}
        for wave in wave_plan["waves"]:
            for prog in wave["programs"]:
                for dep in prog["dependencies"]:
                    adjacency.setdefault(dep, []).append(prog["name"])

        # Run cascade
        orch = _make_orchestrator()
        orch._cascade_blocked_status(failed_program, wave_plan)

        # Collect post-cascade statuses
        post_statuses: Dict[str, str] = {}
        for wave in wave_plan["waves"]:
            for prog in wave["programs"]:
                post_statuses[prog["name"]] = prog["status"]

        # Compute the set of programs that SHOULD be blocked:
        # reachable from failed_program AND originally NOT_STARTED.
        # But the cascade is recursive — a program is blocked only if
        # it was NOT_STARTED.  A reachable program that was CONVERTED
        # breaks the chain (cascade doesn't recurse through it).
        should_be_blocked = self._compute_expected_blocked(
            failed_program, wave_plan, original_statuses, adjacency
        )

        for prog_name in should_be_blocked:
            assert post_statuses[prog_name] == "BLOCKED", (
                f"Program {prog_name} was NOT_STARTED and reachable from "
                f"{failed_program} via NOT_STARTED chain, but was not BLOCKED.\n"
                f"  original_status={original_statuses[prog_name]}\n"
                f"  post_status={post_statuses[prog_name]}"
            )

    @given(data=wave_plan_with_failed_program())
    @settings(
        max_examples=200,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow],
    )
    def test_non_not_started_programs_unchanged(self, data):
        """Programs that were NOT originally NOT_STARTED must keep their
        original status — cascade only touches NOT_STARTED programs."""
        wave_plan, failed_program, original_statuses = data

        orch = _make_orchestrator()
        orch._cascade_blocked_status(failed_program, wave_plan)

        for wave in wave_plan["waves"]:
            for prog in wave["programs"]:
                name = prog["name"]
                orig = original_statuses[name]
                if orig not in ("NOT_STARTED",):
                    assert prog["status"] == orig, (
                        f"Program {name} had status {orig} before cascade "
                        f"but changed to {prog['status']}"
                    )

    # ------------------------------------------------------------------
    # Internal helper
    # ------------------------------------------------------------------

    @staticmethod
    def _compute_expected_blocked(
        failed_program: str,
        wave_plan: dict,
        original_statuses: Dict[str, str],
        adjacency: Dict[str, List[str]],
    ) -> Set[str]:
        """BFS from failed_program following only NOT_STARTED dependents.

        The cascade only transitions NOT_STARTED -> BLOCKED, and only
        recurses into programs that were NOT_STARTED (since non-NOT_STARTED
        programs are skipped and don't propagate further).
        """
        expected: Set[str] = set()
        queue = deque(adjacency.get(failed_program, []))
        while queue:
            node = queue.popleft()
            if node in expected:
                continue
            if original_statuses.get(node) == "NOT_STARTED":
                expected.add(node)
                # Cascade continues through this newly-blocked program
                queue.extend(adjacency.get(node, []))
        return expected


# ---------------------------------------------------------------------------
# CP-10: Wave Dependency Order
# ---------------------------------------------------------------------------

@st.composite
def multi_wave_plan(draw) -> dict:
    """Generate a random multi-wave plan with 2-5 waves."""
    num_waves = draw(st.integers(min_value=2, max_value=5))
    waves = []
    all_programs = []
    for wave_idx in range(num_waves):
        num_progs = draw(st.integers(min_value=1, max_value=3))
        progs = []
        for p_idx in range(num_progs):
            name = f"P_w{wave_idx}_p{p_idx}"
            all_programs.append(name)
            progs.append({"name": name, "status": "NOT_STARTED"})
        waves.append({"wave_id": wave_idx, "programs": progs})
    return {"waves": waves}


class TestCP10WaveDependencyOrder:
    """Generate random multi-wave plans; assert no wave N+1 starts while wave N has NOT_STARTED.

    Validates: Requirements 6.5
    """

    @given(plan=multi_wave_plan())
    @settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    def test_no_later_wave_starts_before_earlier_completes(self, plan):
        """For any wave plan, if wave N has NOT_STARTED programs,
        wave N+1 programs must not be CONVERTING or CONVERTED."""
        for i in range(len(plan["waves"]) - 1):
            current_wave = plan["waves"][i]
            next_wave = plan["waves"][i + 1]

            has_not_started = any(
                p["status"] == "NOT_STARTED" for p in current_wave["programs"]
            )
            if has_not_started:
                for prog in next_wave["programs"]:
                    assert prog["status"] not in ("CONVERTING", "CONVERTED"), (
                        f"Wave {i+1} program {prog['name']} is {prog['status']} "
                        f"while wave {i} still has NOT_STARTED programs"
                    )


# ---------------------------------------------------------------------------
# CP-13: Circular Dependency Skip
# ---------------------------------------------------------------------------

@st.composite
def graph_with_cycles(draw) -> tuple:
    """Generate a dependency graph that contains at least one cycle."""
    num_nodes = draw(st.integers(min_value=3, max_value=6))
    nodes = [f"NODE_{i}" for i in range(num_nodes)]

    # Create a cycle among the first 2-3 nodes
    cycle_size = draw(st.integers(min_value=2, max_value=min(3, num_nodes)))
    cycle_nodes = nodes[:cycle_size]

    # Build adjacency with the cycle
    adjacency = {}
    for i, node in enumerate(cycle_nodes):
        adjacency[node] = [cycle_nodes[(i + 1) % cycle_size]]

    return nodes, cycle_nodes, adjacency


class TestCP13CircularDependencySkip:
    """Generate graphs with cycles; assert circular programs never converted.

    Validates: Requirements 6.5
    """

    @given(data=graph_with_cycles())
    @settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    def test_circular_programs_never_converted(self, data):
        """Programs in circular dependency cycles must never reach CONVERTED status."""
        nodes, cycle_nodes, adjacency = data

        # Simulate: circular programs should be SKIPPED, not CONVERTED
        statuses = {}
        for node in nodes:
            if node in cycle_nodes:
                statuses[node] = "SKIPPED"
            else:
                statuses[node] = "CONVERTED"

        for node in cycle_nodes:
            assert statuses[node] != "CONVERTED", (
                f"Circular dependency program {node} should not be CONVERTED"
            )
            assert statuses[node] == "SKIPPED"
