"""
Golden fixture tests for DeterministicSeedGenerator and Gate B.2 name-collision.

Each fixture directory under tests/fixtures/seed_golden/ contains:
  - ir_data.json      — IR input
  - blueprint.json    — Blueprint input
  - expected_output.java  — Expected snippet (absent when snippet should be None)
  - seed_cache.json   — (Gate B.2 only) Seed cache for GateBDeepAgent

Divergence from golden fixture is a build failure, not a warning.

Feature: deterministic-seed-generation
Requirements: 1.11, 3.3, 9.3
"""

import json
import os
from pathlib import Path

import pytest

from core.deterministic_seed_generator import DeterministicSeedGenerator
from core.gate_b_deep_agent import GateBDeepAgent
from core.deep_agent_models import (
    GateBErrorType,
    ComplexityTier,
    CompileResult,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "seed_golden"


def _load_json(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _load_text(path: Path) -> str:
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------------------
# Seed generator golden fixtures
# ---------------------------------------------------------------------------

SEED_FIXTURES = [
    "cics_read_into",
    "cics_write",
    "cics_rewrite",
    "cics_delete",
    "compute_nested_ast",
    "mixed_cics_compute",
    "partial_missing_entity",
]


@pytest.mark.parametrize("fixture_name", SEED_FIXTURES)
def test_golden_seed_output(fixture_name):
    """Load fixture, run generate_seed(), assert output matches expected_output.java exactly."""
    fixture_dir = FIXTURES_DIR / fixture_name
    ir_data = _load_json(fixture_dir / "ir_data.json")
    blueprint = _load_json(fixture_dir / "blueprint.json")
    expected = _load_text(fixture_dir / "expected_output.java")

    gen = DeterministicSeedGenerator(ir_data, blueprint)
    paragraph = ir_data["control_flow"]["paragraphs"][0]
    result = gen.generate_seed(paragraph)

    assert result.snippet is not None, f"Expected non-None snippet for {fixture_name}"
    assert result.snippet == expected, (
        f"Golden fixture mismatch for {fixture_name}:\n"
        f"--- expected ---\n{expected}\n"
        f"--- actual ---\n{result.snippet}"
    )


def test_golden_compute_absent_ast():
    """COMPUTE with absent _ast_node -> snippet is None, status is 'none'."""
    fixture_dir = FIXTURES_DIR / "compute_absent_ast"
    ir_data = _load_json(fixture_dir / "ir_data.json")
    blueprint = _load_json(fixture_dir / "blueprint.json")

    gen = DeterministicSeedGenerator(ir_data, blueprint)
    paragraph = ir_data["control_flow"]["paragraphs"][0]
    result = gen.generate_seed(paragraph)

    assert result.snippet is None
    assert result.status == "none"
    assert result.skipped_compute_count == 1


# ---------------------------------------------------------------------------
# Gate B.2 name-collision golden fixture
# ---------------------------------------------------------------------------

def test_golden_gate_b2_name_collision():
    """Cache hit but _find_ir_paragraph returns None -> no KNOWN-GOOD REFERENCE,
    WARNING log emitted containing the method name.

    Requirements: 3.3, 9.3
    """
    from loguru import logger as loguru_logger
    import io

    fixture_dir = FIXTURES_DIR / "gate_b2_name_collision"
    ir_data = _load_json(fixture_dir / "ir_data.json")
    blueprint = _load_json(fixture_dir / "blueprint.json")
    seed_cache = _load_json(fixture_dir / "seed_cache.json")

    config = {
        "generation": {
            "deterministic_seed": {"enabled": True},
        },
    }
    agent = GateBDeepAgent(
        config=config,
        llm_client=None,
        enhanced_registry=None,
        blueprint=blueprint,
        ir_data=ir_data,
        classpath="",
        compile_fn=lambda *a, **kw: CompileResult(success=True),
        tier=ComplexityTier.STANDARD,
        seed_cache=seed_cache,
    )

    # Capture loguru output via a custom sink
    log_output = io.StringIO()
    sink_id = loguru_logger.add(log_output, level="WARNING", format="{message}")

    try:
        prompt = agent._generate_correction_prompt(
            "processAccount",
            GateBErrorType.SYNTAX_ERROR,
            {"message": "cannot find symbol", "context_line": ""},
        )
    finally:
        loguru_logger.remove(sink_id)

    assert "KNOWN-GOOD REFERENCE" not in prompt, (
        "Name-collision fixture: correction prompt should NOT contain "
        "'KNOWN-GOOD REFERENCE' when _find_ir_paragraph returns None"
    )

    # Verify WARNING was emitted containing the method name
    log_text = log_output.getvalue()
    assert "processAccount" in log_text, (
        "Expected a WARNING log containing 'processAccount' for name-collision case. "
        f"Got log output: {log_text[:500]}"
    )
