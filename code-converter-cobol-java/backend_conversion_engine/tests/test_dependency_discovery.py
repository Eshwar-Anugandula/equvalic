"""Unit tests for dependency_discovery (local graph + resolve)."""

import json
from pathlib import Path

import pytest

from core.dependency_discovery import (
    load_local_dependency_graph,
    resolve_missing_batch_program,
)


def test_load_local_graph_nested_analysis(tmp_path: Path):
    base = tmp_path / "analysis"
    graph_path = base / "analysis" / "project_dependency_graph.json"
    graph_path.parent.mkdir(parents=True)
    graph_path.write_text(json.dumps({"nodes": [], "edges": []}), encoding="utf-8")
    g = load_local_dependency_graph(base)
    assert g is not None
    assert g.get("nodes") == []


def test_resolve_from_ir_path(tmp_path: Path):
    """Graph ir_path points at batch_XXX; directory exists under base/analysis/."""
    base = tmp_path / "analysis"
    batch = base / "analysis" / "batch_PROG1"
    (batch / "ir").mkdir(parents=True)
    (batch / "ir" / "IR.json").write_text("{}", encoding="utf-8")

    graph = {
        "nodes": [
            {
                "id": "PROG1",
                "type": "program",
                "ir_path": str(batch / "ir" / "IR.json"),
            }
        ],
        "edges": [],
    }
    dr = resolve_missing_batch_program(base, "PROG1", graph)
    assert dr.resolved is True
    assert dr.alternate_batch_dir is not None
    assert dr.alternate_batch_dir.resolve() == batch.resolve()


def test_copybook_node_suggestion(tmp_path: Path):
    base = tmp_path / "analysis"
    graph = {
        "nodes": [
            {
                "id": "MYCPY",
                "type": "copybook",
                "consumers": ["PROG1"],
            }
        ],
        "edges": [],
    }
    dr = resolve_missing_batch_program(base, "MYCPY", graph)
    assert dr.resolved is False
    assert "PROG1" in dr.related_programs
