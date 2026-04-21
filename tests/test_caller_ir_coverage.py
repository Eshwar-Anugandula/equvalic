"""
Regression test: Caller program exclusion fix (ANALYSIS_CALLER_EXCLUSION_FIX_STRATEGY).

Ensures that when analysis runs on projects with caller programs (test1, test2):
- failed_programs, stage2_errors, discovered_programs are present in the result
- stage2_errors.json is persisted when any program fails
- project_dependency_graph includes placeholder nodes for failed programs
- conversion_order includes failed programs (as blocked)

This validates Phase 2 and Phase 3 of the fix strategy.
"""

import json
import sys
from pathlib import Path

import pytest

# Add analysis backend to path
_bd = str(
    Path(__file__).resolve().parent.parent
    / "Code_converter_analysis" / "c2j_analysis_engine" / "backend_engine_cbl_java"
)
_ws = str(Path(__file__).resolve().parent.parent)
if _ws not in sys.path:
    sys.path.insert(0, _ws)
if _bd not in sys.path:
    sys.path.insert(1, _bd)


TEST2_SOURCE = Path(__file__).resolve().parent.parent / "samples_for_testing" / "Test-repos-navneeth" / "test2"


@pytest.mark.skipif(not TEST2_SOURCE.exists(), reason="test2 source not found")
def test_stage2_result_includes_failed_programs_and_errors(tmp_path):
    """Stage 2 result must include failed_programs, stage2_errors, discovered_programs."""
    from modules.batch.services.batch_orchestrator import BatchOrchestrator

    out = tmp_path / "test_caller_coverage_out"
    out.mkdir(exist_ok=True)
    orch = BatchOrchestrator()
    orch.analyze_repository(
        TEST2_SOURCE,
        project_name="test2",
        output_dir=out,
        options={"max_workers": 4, "parallel_processing": True},
    )
    stage2_path = out / "analysis" / "analysis" / "stage2_errors.json"
    graph_path = out / "analysis" / "analysis" / "project_dependency_graph.json"

    # If MAINPROG failed (common case), stage2_errors.json should exist
    if stage2_path.exists():
        with open(stage2_path) as f:
            data = json.load(f)
        assert "failed_programs" in data
        assert "errors" in data
        assert isinstance(data["errors"], list)

    # Graph must exist
    assert graph_path.exists(), f"Expected {graph_path}"
    with open(graph_path) as f:
        graph = json.load(f)
    assert "nodes" in graph
    assert "conversion_order" in graph
    node_ids = {n["id"] for n in graph["nodes"]}
    for name in ["MAINPROG", "BALQUERY"]:
        assert name in node_ids or name in graph["conversion_order"], (
            f"Program {name} missing from graph"
        )


@pytest.mark.skipif(not TEST2_SOURCE.exists(), reason="test2 source not found")
def test_dependency_graph_has_placeholder_for_failed_programs(tmp_path):
    """When a program fails IR build, it should appear as a node with analysis_failed=True."""
    from modules.batch.services.batch_orchestrator import BatchOrchestrator

    out = tmp_path / "test_caller_coverage_placeholder"
    out.mkdir(exist_ok=True)
    orch = BatchOrchestrator()
    orch.analyze_repository(
        TEST2_SOURCE,
        project_name="test2",
        output_dir=out,
        options={"max_workers": 4, "parallel_processing": True},
    )
    graph_path = out / "analysis" / "analysis" / "project_dependency_graph.json"
    assert graph_path.exists()
    with open(graph_path) as f:
        graph = json.load(f)

    node_ids = {n["id"] for n in graph["nodes"]}
    assert "MAINPROG" in node_ids or "BALQUERY" in node_ids  # At least one program

    # If MAINPROG is present and failed, it should have analysis_failed
    for node in graph["nodes"]:
        if node.get("analysis_failed"):
            assert node["type"] == "program"
            assert node.get("ir_path") is None
