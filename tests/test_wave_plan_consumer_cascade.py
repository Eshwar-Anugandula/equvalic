"""
Property-based test P10: BLOCKED cascade.

Generates random wave plans with mixed statuses and dependency graphs.
Calls `reset_failed_with_cascade()` and verifies:
1. All FAILED programs become PENDING after reset
2. BLOCKED programs whose only blockers were FAILED programs become PENDING
3. BLOCKED programs with non-FAILED blockers remain BLOCKED
4. CONVERTED, PENDING, IN_PROGRESS, SKIPPED statuses are unchanged
5. When dependency_graph is missing, only FAILED→PENDING happens (no cascade)

Validates: Requirements 5.5
"""

import json
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest
from hypothesis import given, settings, assume, HealthCheck
from hypothesis import strategies as st


# --- Constants ---

ALL_STATUSES = ["PENDING", "IN_PROGRESS", "CONVERTED", "FAILED", "BLOCKED", "SKIPPED"]
NON_BLOCKED_STATUSES = ["PENDING", "IN_PROGRESS", "CONVERTED", "FAILED", "SKIPPED"]


# --- Strategies ---

program_name_st = st.text(
    alphabet=st.characters(whitelist_categories=("Lu",), whitelist_characters="_"),
    min_size=3,
    max_size=8,
).map(lambda s: f"PROG_{s}")

status_st = st.sampled_from(ALL_STATUSES)
non_blocked_status_st = st.sampled_from(NON_BLOCKED_STATUSES)


@st.composite
def wave_plan_st(draw):
    """Generate a wave plan with 2-8 programs across 1-3 waves, with a dependency graph."""
    num_programs = draw(st.integers(min_value=2, max_value=8))
    # Generate unique program names
    names = [f"PROG_{i:03d}" for i in range(num_programs)]

    # Assign statuses — ensure at least one FAILED for interesting tests
    statuses = {}
    for name in names:
        statuses[name] = draw(status_st)

    # Build dependency graph: later programs can depend on earlier ones
    dep_graph = {}
    for i, name in enumerate(names):
        if i > 0:
            possible_deps = names[:i]
            num_deps = draw(st.integers(min_value=0, max_value=min(len(possible_deps), 3)))
            if num_deps > 0:
                deps = draw(
                    st.lists(
                        st.sampled_from(possible_deps),
                        min_size=num_deps,
                        max_size=num_deps,
                        unique=True,
                    )
                )
                dep_graph[name] = deps

    # Split programs into waves (1-3 waves)
    num_waves = draw(st.integers(min_value=1, max_value=min(3, num_programs)))
    wave_sizes = []
    remaining = num_programs
    for w in range(num_waves - 1):
        size = draw(st.integers(min_value=1, max_value=max(1, remaining - (num_waves - w - 1))))
        wave_sizes.append(size)
        remaining -= size
    wave_sizes.append(remaining)

    waves = []
    idx = 0
    for w_idx, size in enumerate(wave_sizes):
        programs = []
        for _ in range(size):
            name = names[idx]
            programs.append({
                "program_name": name,
                "status": statuses[name],
                "error_message": f"error for {name}" if statuses[name] == "FAILED" else None,
            })
            idx += 1
        waves.append({
            "wave_id": f"wave_{w_idx + 1}",
            "programs": programs,
        })

    data = {
        "project_id": "test_project",
        "created_at": "2024-01-01T00:00:00Z",
        "waves": waves,
        "dependency_graph": dep_graph,
    }

    return data, names, statuses, dep_graph


@st.composite
def wave_plan_no_dep_graph_st(draw):
    """Generate a wave plan WITHOUT a dependency graph."""
    num_programs = draw(st.integers(min_value=2, max_value=6))
    names = [f"PROG_{i:03d}" for i in range(num_programs)]

    statuses = {}
    for name in names:
        statuses[name] = draw(status_st)

    programs = []
    for name in names:
        programs.append({
            "program_name": name,
            "status": statuses[name],
            "error_message": f"error for {name}" if statuses[name] == "FAILED" else None,
        })

    data = {
        "project_id": "test_project",
        "created_at": "2024-01-01T00:00:00Z",
        "waves": [{"wave_id": "wave_1", "programs": programs}],
        # No dependency_graph key at all
    }

    return data, names, statuses


# --- Helpers ---

def _create_consumer_with_data(wave_plan_data):
    """Create a WavePlanConsumer with a temp wave_plan.json containing the given data."""
    tmp_dir = tempfile.mkdtemp()
    wave_plan_path = Path(tmp_dir) / "wave_plan.json"
    wave_plan_path.write_text(json.dumps(wave_plan_data, indent=2))

    import core.wave_plan_consumer as wpc_module
    from core.wave_plan_consumer import WavePlanConsumer

    consumer = WavePlanConsumer(
        wave_plan_path=str(wave_plan_path),
        artifacts_base_dir=tmp_dir,
        output_base_dir=tmp_dir,
        config_path=None,
        project_id="test_project",
    )
    return consumer, wave_plan_path


def _read_wave_plan(wave_plan_path):
    """Read the wave plan JSON from disk after reset."""
    return json.loads(Path(wave_plan_path).read_text())


def _get_status_map(data):
    """Extract program_name → status mapping from wave plan data."""
    result = {}
    for wave in data.get("waves", []):
        for prog in wave.get("programs", []):
            result[prog["program_name"]] = prog["status"]
    return result


def _get_program_status_from_data(data, program_name):
    """Get status of a specific program from wave plan data."""
    for wave in data.get("waves", []):
        for prog in wave.get("programs", []):
            if prog.get("program_name") == program_name:
                return prog.get("status", "UNKNOWN")
    return "UNKNOWN"


# --- Property Tests ---

class TestWavePlanConsumerCascadeProperties:
    """P10: BLOCKED cascade property tests."""

    @given(data=wave_plan_st())
    @settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    def test_all_failed_become_pending(self, data):
        """
        **Validates: Requirements 5.5**

        Property 1: All FAILED programs become PENDING after reset.
        """
        wave_plan_data, names, original_statuses, dep_graph = data

        consumer, wave_plan_path = _create_consumer_with_data(wave_plan_data)
        consumer.reset_failed_with_cascade()

        result_data = _read_wave_plan(wave_plan_path)
        result_statuses = _get_status_map(result_data)

        for name in names:
            if original_statuses[name] == "FAILED":
                assert result_statuses[name] == "PENDING", (
                    f"Program {name} was FAILED but became {result_statuses[name]} "
                    f"instead of PENDING"
                )

    @given(data=wave_plan_st())
    @settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    def test_blocked_with_only_failed_blockers_become_pending(self, data):
        """
        **Validates: Requirements 5.5**

        Property 2: BLOCKED programs whose only unresolved blockers were FAILED
        programs become PENDING after cascade.
        """
        wave_plan_data, names, original_statuses, dep_graph = data

        # Identify which programs were FAILED (will be reset to PENDING)
        failed_programs = {n for n in names if original_statuses[n] == "FAILED"}

        consumer, wave_plan_path = _create_consumer_with_data(wave_plan_data)
        consumer.reset_failed_with_cascade()

        result_data = _read_wave_plan(wave_plan_path)
        result_statuses = _get_status_map(result_data)

        for name in names:
            if original_statuses[name] == "BLOCKED" and name in dep_graph:
                deps = dep_graph[name]
                # Unresolved deps: those not CONVERTED or PENDING in original data
                # But after Pass 1, FAILED programs are now PENDING, so we check
                # against the post-Pass-1 state
                unresolved = [
                    d for d in deps
                    if original_statuses.get(d, "UNKNOWN") not in ("CONVERTED", "PENDING")
                ]
                # If all unresolved deps were in the FAILED set (now reset)
                if unresolved and all(d in failed_programs for d in unresolved):
                    assert result_statuses[name] == "PENDING", (
                        f"BLOCKED program {name} with deps {deps} "
                        f"(unresolved={unresolved}, all in failed_programs={failed_programs}) "
                        f"should be PENDING but is {result_statuses[name]}"
                    )

    @given(data=wave_plan_st())
    @settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    def test_blocked_with_non_failed_blockers_remain_blocked(self, data):
        """
        **Validates: Requirements 5.5**

        Property 3: BLOCKED programs that depend on at least one IN_PROGRESS or
        SKIPPED program (statuses that are never reset) remain BLOCKED.
        These statuses are immutable during reset, so they are reliable blockers.
        """
        wave_plan_data, names, original_statuses, dep_graph = data

        consumer, wave_plan_path = _create_consumer_with_data(wave_plan_data)
        consumer.reset_failed_with_cascade()

        result_data = _read_wave_plan(wave_plan_path)
        result_statuses = _get_status_map(result_data)

        # Statuses that never change during reset_failed_with_cascade
        immutable_blocking_statuses = {"IN_PROGRESS", "SKIPPED"}

        for name in names:
            if original_statuses[name] == "BLOCKED" and name in dep_graph:
                deps = dep_graph[name]
                # If any dependency has an immutable blocking status, this
                # program must remain BLOCKED (that dep can never become
                # CONVERTED or PENDING during the reset)
                has_immutable_blocker = any(
                    original_statuses.get(d, "UNKNOWN") in immutable_blocking_statuses
                    for d in deps
                )
                if has_immutable_blocker:
                    assert result_statuses[name] == "BLOCKED", (
                        f"BLOCKED program {name} has a dependency with "
                        f"IN_PROGRESS/SKIPPED status and should remain BLOCKED "
                        f"but became {result_statuses[name]}. "
                        f"deps={deps}, dep_statuses="
                        f"{[(d, original_statuses.get(d)) for d in deps]}"
                    )

    @given(data=wave_plan_st())
    @settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    def test_other_statuses_unchanged(self, data):
        """
        **Validates: Requirements 5.5**

        Property 4: CONVERTED, PENDING, IN_PROGRESS, SKIPPED statuses are unchanged.
        """
        wave_plan_data, names, original_statuses, dep_graph = data

        consumer, wave_plan_path = _create_consumer_with_data(wave_plan_data)
        consumer.reset_failed_with_cascade()

        result_data = _read_wave_plan(wave_plan_path)
        result_statuses = _get_status_map(result_data)

        unchanged_statuses = {"CONVERTED", "PENDING", "IN_PROGRESS", "SKIPPED"}
        for name in names:
            if original_statuses[name] in unchanged_statuses:
                assert result_statuses[name] == original_statuses[name], (
                    f"Program {name} with status {original_statuses[name]} "
                    f"should be unchanged but became {result_statuses[name]}"
                )

    @given(data=wave_plan_no_dep_graph_st())
    @settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    def test_no_dep_graph_only_failed_to_pending(self, data):
        """
        **Validates: Requirements 5.5**

        Property 5: When dependency_graph is missing, only FAILED→PENDING happens.
        BLOCKED programs remain BLOCKED (no cascade).
        """
        wave_plan_data, names, original_statuses = data

        consumer, wave_plan_path = _create_consumer_with_data(wave_plan_data)
        consumer.reset_failed_with_cascade()

        result_data = _read_wave_plan(wave_plan_path)
        result_statuses = _get_status_map(result_data)

        for name in names:
            if original_statuses[name] == "FAILED":
                assert result_statuses[name] == "PENDING", (
                    f"Program {name} was FAILED but became {result_statuses[name]} "
                    f"(no dep graph: should still reset FAILED→PENDING)"
                )
            elif original_statuses[name] == "BLOCKED":
                assert result_statuses[name] == "BLOCKED", (
                    f"Program {name} was BLOCKED and should remain BLOCKED "
                    f"without dependency_graph, but became {result_statuses[name]}"
                )
            else:
                assert result_statuses[name] == original_statuses[name], (
                    f"Program {name} with status {original_statuses[name]} "
                    f"should be unchanged but became {result_statuses[name]}"
                )
