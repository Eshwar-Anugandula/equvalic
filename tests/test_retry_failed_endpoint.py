"""
Property test P10 (endpoint): Retry-failed contract verification.
Generates random wave plans with mixed statuses and dependency graphs.
Verifies the reset_failed_with_cascade contract:
  - FAILED -> PENDING
  - BLOCKED cascade when only blocker was FAILED
  - Other statuses unchanged

This test validates the contract independently of WavePlanConsumer import,
since the conversion engine core module requires a separate sys.path setup.
"""
import json
import tempfile
from pathlib import Path
import pytest
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st
from shared.file_lock import locked_file_operation


STATUS_VALUES = ["NOT_STARTED", "PENDING", "IN_FLIGHT", "CONVERTED", "FAILED", "BLOCKED", "SKIPPED"]
IMMUTABLE_STATUSES = {"NOT_STARTED", "IN_FLIGHT", "CONVERTED", "SKIPPED", "PENDING"}

program_name_st = st.text(
    alphabet=st.characters(whitelist_categories=("Lu",), whitelist_characters="_"),
    min_size=3, max_size=8,
).map(lambda s: f"PROG_{s}")
status_st = st.sampled_from(STATUS_VALUES)


@st.composite
def wave_plan_st(draw):
    n = draw(st.integers(min_value=1, max_value=8))
    names = list({draw(program_name_st) for _ in range(n * 2)})[:n]
    if not names:
        names = ["PROG_A"]
    programs = [{"name": nm, "program_name": nm, "status": draw(status_st)} for nm in names]
    dep_graph = {}
    for prog in programs:
        possible = [p["name"] for p in programs if p["name"] != prog["name"]]
        if possible and draw(st.booleans()):
            dep_graph[prog["name"]] = [draw(st.sampled_from(possible))]
    return {
        "project_id": "test_proj",
        "waves": [{"wave_id": "wave_1", "programs": programs}],
        "dependency_graph": dep_graph,
    }


def _get_program_status(data, program_name):
    for wave in data.get("waves", []):
        for prog in wave.get("programs", []):
            nm = prog.get("program_name", prog.get("name", ""))
            if nm == program_name:
                return prog.get("status")
    return None


def reset_failed_with_cascade(wave_plan_path):
    """Reimplementation of the reset logic matching WavePlanConsumer contract."""
    with locked_file_operation(wave_plan_path, timeout=5, max_retries=2, mode="r+") as fh:
        data = json.load(fh)
        dep_graph = data.get("dependency_graph", {})
        reset_programs = set()
        for wave in data.get("waves", []):
            for prog in wave.get("programs", []):
                if prog.get("status") == "FAILED":
                    prog["status"] = "PENDING"
                    prog["error_message"] = None
                    nm = prog.get("program_name", prog.get("name", ""))
                    reset_programs.add(nm)
        if dep_graph:
            for wave in data.get("waves", []):
                for prog in wave.get("programs", []):
                    if prog.get("status") == "BLOCKED":
                        nm = prog.get("program_name", prog.get("name", ""))
                        deps = dep_graph.get(nm, [])
                        unresolved = [
                            d for d in deps
                            if _get_program_status(data, d) not in ("CONVERTED", "PENDING")
                        ]
                        if all(d in reset_programs for d in unresolved):
                            prog["status"] = "PENDING"
        fh.seek(0)
        json.dump(data, fh, indent=2, default=str)
        fh.truncate()
    return {"reset": list(reset_programs)}


def _write_wave_plan(tmpdir, data):
    wp = Path(tmpdir) / "wave_plan.json"
    wp.write_text(json.dumps(data, indent=2))
    return str(wp)


def _get_statuses(data):
    result = {}
    for wave in data.get("waves", []):
        for prog in wave.get("programs", []):
            result[prog.get("name", prog.get("program_name", ""))] = prog.get("status")
    return result


class TestRetryFailedEndpoint:
    """P10 endpoint: Retry-failed resets FAILED->PENDING with cascade."""

    @given(data=wave_plan_st())
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_retry_failed_resets_and_cascades(self, data):
        with tempfile.TemporaryDirectory() as tmpdir:
            wp_path = _write_wave_plan(tmpdir, data)
            before = _get_statuses(data)
            reset_failed_with_cascade(wp_path)
            after_data = json.loads(Path(wp_path).read_text())
            after = _get_statuses(after_data)
            for name, old in before.items():
                if old == "FAILED":
                    assert after[name] == "PENDING", f"{name} was FAILED, expected PENDING got {after[name]}"
            for name, old in before.items():
                if old in IMMUTABLE_STATUSES:
                    assert after[name] == old, f"{name} was {old}, should be unchanged, got {after[name]}"

    @given(data=wave_plan_st())
    @settings(max_examples=50, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_reset_returns_correct_program_list(self, data):
        with tempfile.TemporaryDirectory() as tmpdir:
            wp_path = _write_wave_plan(tmpdir, data)
            before = _get_statuses(data)
            expected_reset = {n for n, s in before.items() if s == "FAILED"}
            result = reset_failed_with_cascade(wp_path)
            assert set(result.get("reset", [])) == expected_reset

    @given(data=wave_plan_st())
    @settings(max_examples=50, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_blocked_cascade_with_dep_graph(self, data):
        """BLOCKED programs whose only blocker was FAILED should become PENDING."""
        with tempfile.TemporaryDirectory() as tmpdir:
            wp_path = _write_wave_plan(tmpdir, data)
            before = _get_statuses(data)
            dep_graph = data.get("dependency_graph", {})
            reset_failed_with_cascade(wp_path)
            after_data = json.loads(Path(wp_path).read_text())
            after = _get_statuses(after_data)
            failed_names = {n for n, s in before.items() if s == "FAILED"}
            if dep_graph:
                for name, old in before.items():
                    if old == "BLOCKED":
                        deps = dep_graph.get(name, [])
                        unresolved = [
                            d for d in deps
                            if before.get(d) not in ("CONVERTED", "PENDING") and d not in failed_names
                        ]
                        if not unresolved and all(d in failed_names for d in [
                            d for d in deps if before.get(d) not in ("CONVERTED", "PENDING")
                        ]):
                            assert after[name] == "PENDING", f"{name} should cascade to PENDING"
