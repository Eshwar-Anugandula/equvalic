"""Regression tests: compiler message corpus + normalization helpers."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from core.deep_agent_models import CompileResult, ComplexityTier, GateBErrorType
from core.gate_b_deep_agent import GateBDeepAgent
from core.gate_b_error_normalization import (
    normalize_compiler_message,
    syntax_error_observability_fingerprint,
    syntax_error_observability_tags,
)

_CORPUS_PATH = Path(__file__).resolve().parent / "fixtures" / "gate_b_compiler_error_corpus.yaml"


def _make_agent():
    blueprint = {
        "entities": [{"class_name": "AccountEntity"}],
        "context_class": "ProgramContext",
    }
    ir_data = {"procedure_division": {"paragraphs": []}}
    return GateBDeepAgent(
        config={},
        llm_client=None,
        enhanced_registry=None,
        blueprint=blueprint,
        ir_data=ir_data,
        classpath="",
        compile_fn=lambda *a, **kw: CompileResult(success=True),
        tier=ComplexityTier.STANDARD,
    )


def _err(msg: str, ctx: str = ""):
    return {"message": msg, "context_line": ctx, "line_number": 1, "file_path": "X.java"}


@pytest.mark.parametrize(
    "raw, expected_substring",
    [
        (
            "[ERROR] /p/Foo.java:[1,2] variable x might not have been initialized",
            "variable x might not have been initialized",
        ),
        (
            "C:\\a\\B.java:9: error: cannot find symbol\n  symbol: class Z",
            "cannot find symbol",
        ),
    ],
)
def test_normalize_compiler_message_strips_noise(raw, expected_substring):
    norm = normalize_compiler_message(raw)
    assert expected_substring in norm
    assert norm == norm.lower()
    assert "  " not in norm


def test_syntax_observability_tags_and_fingerprint():
    m = normalize_compiler_message("cannot find symbol: class Foo")
    assert "contains_cannot_find_symbol" in syntax_error_observability_tags(m)
    assert len(syntax_error_observability_fingerprint(m)) == 12


def test_corpus_expected_types():
    data = yaml.safe_load(_CORPUS_PATH.read_text(encoding="utf-8"))
    agent = _make_agent()
    for case in data["cases"]:
        eid = case["id"]
        msg = case["message"]
        ctx = case.get("context_line") or ""
        expected_name = case["expected"]
        expected = GateBErrorType[expected_name]
        got = agent._classify_error(_err(msg, ctx))
        assert got == expected, f"case {eid}: got {got} expected {expected}"


def test_corpus_messages_are_not_syntax_only_when_specific():
    """Corpus entries that fix a known pattern must not classify as SYNTAX_ERROR."""
    data = yaml.safe_load(_CORPUS_PATH.read_text(encoding="utf-8"))
    agent = _make_agent()
    for case in data["cases"]:
        if case["expected"] == "SYNTAX_ERROR":
            continue
        msg = case["message"]
        ctx = case.get("context_line") or ""
        got = agent._classify_error(_err(msg, ctx))
        assert got != GateBErrorType.SYNTAX_ERROR, case["id"]
