#!/usr/bin/env python3
"""Helper script to write the Gate B property test file."""
import os

TARGET = os.path.join(
    "code-converter-cobol-java",
    "backend_conversion_engine",
    "tests",
    "test_gate_b_deep_agent_properties.py",
)

CONTENT = r'''"""
Property-based tests for Gate B Deep Agent error classification (Property 3).

Property 3: Gate B error classification is exhaustive with ordered evaluation.

For any javac error message string, GateBDeepAgent._classify_error() SHALL
return exactly one GateBErrorType. Specific patterns (SCOPE_ERROR,
WRONG_ENTITY_GETTER, WRONG_CTX_GETTER, MISSING_IMPORT, TYPE_MISMATCH,
WRONG_SIGNATURE) SHALL be matched before the SYNTAX_ERROR catch-all.

Validates: Requirements 2.2
"""

import sys
import os
import pytest
import hypothesis.strategies as st
from hypothesis import given, settings, assume

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.gate_b_deep_agent import GateBDeepAgent
from core.deep_agent_models import GateBErrorType, ComplexityTier, CompileResult

ALL_ERROR_TYPES = set(GateBErrorType)


def _make_agent():
    blueprint = {
        "entities": [
            {"class_name": "AccountEntity"},
            {"class_name": "CustomerEntity"},
        ],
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
'''

CONTENT += r'''

def _err(message, context_line=""):
    return {"message": message, "context_line": context_line}


class TestProperty3ErrorClassificationExhaustive:
    """Property 3: Gate B error classification is exhaustive with ordered evaluation."""

    @given(msg=st.text(min_size=0, max_size=300))
    @settings(max_examples=200, deadline=None)
    def test_arbitrary_message_returns_exactly_one_error_type(self, msg):
        agent = _make_agent()
        result = agent._classify_error(_err(msg))
        assert isinstance(result, GateBErrorType)
        assert result in ALL_ERROR_TYPES

    @given(msg=st.text(min_size=0, max_size=300))
    @settings(max_examples=200, deadline=None)
    def test_classification_is_deterministic(self, msg):
        agent = _make_agent()
        r1 = agent._classify_error(_err(msg))
        r2 = agent._classify_error(_err(msg))
        assert r1 == r2

    @given(var_name=st.from_regex(r"[a-zA-Z_]\w{0,30}", fullmatch=True))
    @settings(max_examples=50, deadline=None)
    def test_scope_error_matched_before_catch_all(self, var_name):
        agent = _make_agent()
        msg = f"variable {var_name} might not have been initialized"
        assert agent._classify_error(_err(msg)) == GateBErrorType.SCOPE_ERROR

    @given(
        entity=st.sampled_from(["AccountEntity", "CustomerEntity"]),
        method=st.from_regex(r"get[A-Z]\w{0,20}", fullmatch=True),
    )
    @settings(max_examples=50, deadline=None)
    def test_wrong_entity_getter_matched(self, entity, method):
        agent = _make_agent()
        msg = f"cannot find symbol: method {method}"
        ctx = f"        {entity}.{method}();"
        assert agent._classify_error(_err(msg, ctx)) == GateBErrorType.WRONG_ENTITY_GETTER

    @given(method=st.from_regex(r"get[A-Z]\w{0,20}", fullmatch=True))
    @settings(max_examples=50, deadline=None)
    def test_wrong_ctx_getter_matched(self, method):
        agent = _make_agent()
        msg = f"cannot find symbol: method {method}"
        ctx = f"        ProgramContext.{method}();"
        assert agent._classify_error(_err(msg, ctx)) == GateBErrorType.WRONG_CTX_GETTER

    @given(class_name=st.from_regex(r"[A-Z][a-zA-Z]{1,20}", fullmatch=True))
    @settings(max_examples=50, deadline=None)
    def test_missing_import_for_bare_symbol(self, class_name):
        assume(class_name not in {"AccountEntity", "CustomerEntity", "ProgramContext"})
        agent = _make_agent()
        msg = f"cannot find symbol: class {class_name}"
        ctx = f"        {class_name} obj = new {class_name}();"
        assert agent._classify_error(_err(msg, ctx)) == GateBErrorType.MISSING_IMPORT

    @given(
        src=st.from_regex(r"[A-Z][a-zA-Z]{1,15}", fullmatch=True),
        dst=st.from_regex(r"[A-Z][a-zA-Z]{1,15}", fullmatch=True),
    )
    @settings(max_examples=50, deadline=None)
    def test_type_mismatch_for_incompatible_types(self, src, dst):
        agent = _make_agent()
        msg = f"incompatible types: {src} cannot be converted to {dst}"
        assert agent._classify_error(_err(msg)) == GateBErrorType.TYPE_MISMATCH

    def test_cannot_be_applied_without_override_is_type_mismatch(self):
        agent = _make_agent()
        msg = "cannot be applied to given types"
        ctx = "        service.processAccount(accountId);"
        assert agent._classify_error(_err(msg, ctx)) == GateBErrorType.TYPE_MISMATCH

    def test_cannot_be_applied_with_override_is_wrong_signature(self):
        agent = _make_agent()
        msg = "cannot be applied to given types"
        ctx = "    @Override"
        assert agent._classify_error(_err(msg, ctx)) == GateBErrorType.WRONG_SIGNATURE

    def test_does_not_override_is_wrong_signature(self):
        agent = _make_agent()
        msg = "method does not override or implement a method from a supertype"
        assert agent._classify_error(_err(msg)) == GateBErrorType.WRONG_SIGNATURE

    @given(msg=st.text(min_size=0, max_size=200))
    @settings(max_examples=100, deadline=None)
    def test_unrecognised_messages_fall_to_syntax_error(self, msg):
        assume("might not have been initialized" not in msg)
        assume("cannot find symbol" not in msg)
        assume("incompatible types" not in msg)
        assume("cannot be applied to given types" not in msg)
        assume("does not override" not in msg)
        agent = _make_agent()
        assert agent._classify_error(_err(msg)) == GateBErrorType.SYNTAX_ERROR

    def test_scope_error_takes_priority_over_cannot_find_symbol(self):
        agent = _make_agent()
        msg = "cannot find symbol: variable x might not have been initialized"
        assert agent._classify_error(_err(msg)) == GateBErrorType.SCOPE_ERROR
'''

with open(TARGET, "w", encoding="utf-8") as f:
    f.write(CONTENT)

print(f"Written {len(CONTENT)} chars to {TARGET}")
