"""Unit tests for Gate B grouping, ErrorCollapser wiring, and helper utilities."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.deep_agent_models import CompileError, ComplexityTier, CompileResult, GateBErrorType
from core.gate_b_deep_agent import GateBDeepAgent


def _agent(**cfg):
    blueprint = {"entities": [], "context_class": "ProgramContext"}
    ir_data = {"procedure_division": {"paragraphs": []}}
    return GateBDeepAgent(
        config=cfg,
        llm_client=None,
        enhanced_registry=None,
        blueprint=blueprint,
        ir_data=ir_data,
        classpath="",
        compile_fn=lambda *a, **kw: CompileResult(success=True),
        tier=ComplexityTier.STANDARD,
    )


def test_is_cross_file_only_failure_true():
    errors = [
        CompileError(
            file_path="Svc.java",
            line_number=0,
            error_type="x",
            message="Maven reported 3 error(s) outside this service file; first: boom",
        ),
    ]
    assert GateBDeepAgent._is_cross_file_only_failure(errors) is True


def test_is_cross_file_only_failure_false_mixed():
    errors = [
        CompileError(
            file_path="Svc.java",
            line_number=0,
            error_type="x",
            message="outside this service file",
        ),
        CompileError(
            file_path="Svc.java",
            line_number=10,
            error_type="x",
            message="cannot find symbol",
        ),
    ]
    assert GateBDeepAgent._is_cross_file_only_failure(errors) is False


def test_collapse_classified_skips_derivatives():
    agent = _agent(use_error_collapser=True)
    classified = [
        {
            "error": {"message": "cannot find symbol\n  symbol: class Zorg"},
            "error_type": GateBErrorType.MISSING_IMPORT,
            "method_name": "a",
        },
        {
            "error": {"message": "cannot find symbol\n  symbol: class Zorg"},
            "error_type": GateBErrorType.MISSING_IMPORT,
            "method_name": "b",
        },
    ]
    out = agent._collapse_classified(classified)
    assert len(out) == 1


def test_collapse_disabled_returns_original():
    agent = _agent(use_error_collapser=False)
    classified = [
        {
            "error": {"message": "cannot find symbol\n  symbol: class Zorg"},
            "error_type": GateBErrorType.MISSING_IMPORT,
            "method_name": "a",
        },
        {
            "error": {"message": "cannot find symbol\n  symbol: class Zorg"},
            "error_type": GateBErrorType.MISSING_IMPORT,
            "method_name": "b",
        },
    ]
    out = agent._collapse_classified(classified)
    assert len(out) == 2


def test_annotate_body_with_errors_multiple_lines():
    body = "int x = 1;\nint y = 2;\nreturn x;"
    errs = [
        {"line_number": 10, "message": "bad a"},
        {"line_number": 12, "message": "bad b"},
    ]
    ann = GateBDeepAgent._annotate_body_with_errors(body, errs, body_start_line=10)
    assert ">>> int x" in ann
    assert ">>> return x" in ann
    assert "bad a" in ann and "bad b" in ann


def test_scan_balanced_brace_ignores_brace_inside_string():
    # Closing `}` appears inside the string literal — must not end the method body early.
    src = 'void m() { String s = "}"; }'
    open_idx = src.index("{")
    end = GateBDeepAgent._scan_balanced_brace(src, open_idx)
    assert end > 0
    assert src[end - 1] == "}"


def test_peer_method_signatures_from_source_finds_ctx_calls():
    svc = """
public class S {
    public void run(ProgramContext ctx) {
        helper(ctx);
    }
    public void helper(ProgramContext ctx) { }
}
"""
    body = "        helper(ctx);\n"
    agent = _agent(peer_signatures_in_correction=True)
    block = agent._peer_method_signatures_from_source(svc, body)
    assert "helper" in block
    assert "public void helper" in block


def test_get_called_method_signatures_disabled_peer():
    agent = _agent(peer_signatures_in_correction=False)
    body = "foo(ctx);"
    svc = "public void foo(X ctx) { }"
    out = agent._get_called_method_signatures(body, svc)
    assert "Peer methods" not in out
