"""Unit tests for PlanningPhaseAgent (post–Gate A, pre–Gate B)."""

from __future__ import annotations

import json

from core.planning_phase_agent import (
    PlanningPhaseAgent,
    _extract_json_from_response,
    build_planning_context_from_engine,
    build_planning_prompt,
)


def test_extract_json_from_fenced_block():
    text = """# Plan\n\n```json\n{\"goals\": [\"a\"]}\n```\n"""
    assert _extract_json_from_response(text) == {"goals": ["a"]}


def test_extract_json_empty_when_missing():
    assert _extract_json_from_response("no json here") == {}


def test_planning_agent_mock_llm():
    class MockLLM:
        def generate(self, prompt, temperature=0.2, max_tokens=1000):
            return (
                "# Summary\n\nGoals here.\n\n```json\n"
                + json.dumps({"goals": ["x"], "assumptions": []})
                + "\n```"
            )

    agent = PlanningPhaseAgent({"temperature": 0.1, "max_tokens": 500}, MockLLM())
    r = agent.run({"ir_programs": ["P1"]})
    assert r.ok
    assert r.structured.get("goals") == ["x"]
    assert "Summary" in r.markdown_body


def test_planning_agent_no_llm():
    agent = PlanningPhaseAgent({}, None)
    r = agent.run({})
    assert not r.ok
    assert r.error == "no_llm_client"


def test_build_planning_context_truncates_large_architecture():
    big = {"blob": "x" * 20000}
    ctx = build_planning_context_from_engine(
        manifest={"classes": [], "services": []},
        architecture=big,
        program_summaries={},
        ir_program_names=[],
        classification_report={},
        project_dna={},
        project_meta={"name": "t"},
    )
    assert ctx["unified_architecture"].get("_truncated") is True


def test_build_planning_prompt_contains_context():
    p = build_planning_prompt({"project": {"name": "demo"}})
    assert "demo" in p
    assert "```json" in p
