"""
Property-based tests for PromptBuilder reference implementation integration.
Properties 9, 10.

Feature: deterministic-seed-generation
"""

from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

from utils.prompt_builder import PromptBuilder


def _method_def():
    return {
        "name": "processCustomer",
        "mapped_from_paragraph": "PROCESS-CUSTOMER",
        "return_type": "void",
        "parameters": [{"type": "TestProgramContext", "name": "ctx"}],
    }


def _base_context(**overrides):
    ctx = {
        "ir_statements": [{"stmt_type": "MOVE", "metadata": {}}],
        "variable_mapping": {},
        "paragraph_summary": {"summary": "test", "business_rules": []},
        "entities": [],
        "repositories": [],
        "complexity": 1,
        "service_dependencies": [],
        "all_paragraphs": [],
        "perform_calls": [],
        "cursor_pattern": None,
    }
    ctx.update(overrides)
    return ctx


# ---------------------------------------------------------------------------
# Property 9: Prompt section ordering
# Feature: deterministic-seed-generation, Property 9: Prompt section ordering
# ---------------------------------------------------------------------------

class TestProperty9PromptSectionOrdering:
    """For any context with a non-empty reference_implementation, the prompt
    SHALL contain the reference implementation section AFTER all other content
    and BEFORE the requirements checklist. A system note reminder SHALL appear
    near the top.
    Validates: Requirements 2.5, 2.6"""

    @given(snippet=st.text(
        alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 .;(){}",
        min_size=5, max_size=200,
    ))
    @settings(max_examples=100, deadline=None,
              suppress_health_check=[HealthCheck.too_slow])
    def test_property_9_ordering_complete(self, snippet):
        pb = PromptBuilder()
        context = _base_context(reference_implementation=snippet)
        prompt = pb.build_prompt(_method_def(), context, "STANDARD")

        # Reference implementation section must be present
        assert "REFERENCE IMPLEMENTATION" in prompt

        # System note reminder must appear before the reference implementation section
        ref_idx = prompt.index("REFERENCE IMPLEMENTATION")
        assert "[SYSTEM NOTE:" in prompt
        note_idx = prompt.index("[SYSTEM NOTE:")
        assert note_idx < ref_idx

        # Requirements checklist must appear after reference implementation
        assert "CRITICAL REQUIREMENTS" in prompt
        req_idx = prompt.index("CRITICAL REQUIREMENTS")
        assert ref_idx < req_idx

    @given(snippet=st.text(
        alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 .;(){}",
        min_size=5, max_size=200,
    ))
    @settings(max_examples=100, deadline=None,
              suppress_health_check=[HealthCheck.too_slow])
    def test_property_9_ordering_partial(self, snippet):
        pb = PromptBuilder()
        context = _base_context(
            reference_implementation=snippet,
            reference_implementation_partial=True,
        )
        prompt = pb.build_prompt(_method_def(), context, "STANDARD")

        assert "REFERENCE IMPLEMENTATION (PARTIAL)" in prompt
        assert "[SYSTEM NOTE:" in prompt

        ref_idx = prompt.index("REFERENCE IMPLEMENTATION (PARTIAL)")
        req_idx = prompt.index("CRITICAL REQUIREMENTS")
        assert ref_idx < req_idx


# ---------------------------------------------------------------------------
# Property 10: Prompt omission when no seed
# Feature: deterministic-seed-generation, Property 10: Prompt omission when no seed
# ---------------------------------------------------------------------------

class TestProperty10PromptOmissionWhenNoSeed:
    """When reference_implementation is absent, empty, or None, the prompt
    SHALL NOT contain 'REFERENCE IMPLEMENTATION'.
    Validates: Requirements 2.7"""

    @given(tier=st.sampled_from(["MINIMAL", "STANDARD", "FULL", "FULL_WITH_REFACTORING"]))
    @settings(max_examples=100, deadline=None,
              suppress_health_check=[HealthCheck.too_slow])
    def test_property_10_absent(self, tier):
        pb = PromptBuilder()
        context = _base_context()  # no reference_implementation key
        prompt = pb.build_prompt(_method_def(), context, tier)
        assert "REFERENCE IMPLEMENTATION" not in prompt
        assert "[SYSTEM NOTE:" not in prompt

    @given(
        empty_val=st.sampled_from(["", "   ", None]),
        tier=st.sampled_from(["MINIMAL", "STANDARD", "FULL"]),
    )
    @settings(max_examples=100, deadline=None,
              suppress_health_check=[HealthCheck.too_slow])
    def test_property_10_empty_or_none(self, empty_val, tier):
        pb = PromptBuilder()
        context = _base_context(reference_implementation=empty_val)
        prompt = pb.build_prompt(_method_def(), context, tier)
        assert "REFERENCE IMPLEMENTATION" not in prompt
        assert "[SYSTEM NOTE:" not in prompt
