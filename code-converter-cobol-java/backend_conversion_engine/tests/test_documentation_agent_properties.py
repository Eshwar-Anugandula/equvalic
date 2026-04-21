"""
Property-based and unit tests for the Documentation Agent.

Tests cover:
  - Property 20: Naming hint transformation (Validates: Requirements 5.4)
  - Property 21: Async/sync mode by tier (Validates: Requirements 5.7, 5.10)
  - Property 22: Graceful fallback on malformed JSON (Validates: Requirements 5.8, 5.9)
  - Unit tests for naming and @throws emission (Validates: Requirements 5.3, 5.4, 5.9, 5.10)
"""

from __future__ import annotations

import json
import re
from concurrent.futures import Future
from unittest.mock import MagicMock

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from core.documentation_agent import DocumentationAgent
from core.deep_agent_models import ComplexityTier, DocumentationPlan, MethodDocPlan


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_valid_llm_json() -> str:
    """Return minimal valid JSON that _parse_response can handle."""
    return json.dumps({
        "class_javadoc": "Test",
        "methods": {},
        "inline_comments": {},
    })


def _make_agent(tier: ComplexityTier) -> DocumentationAgent:
    """Create a DocumentationAgent with a mocked llm_client."""
    mock_llm = MagicMock()
    mock_llm.generate.return_value = _make_valid_llm_json()
    config: dict = {"temperature": 0.2, "max_tokens": 2000}
    return DocumentationAgent(config=config, llm_client=mock_llm, tier=tier)


def _make_blueprint() -> dict:
    return {"program_name": "TEST-PROGRAM", "paragraphs": []}


def _make_ir_data() -> dict:
    return {"procedure_division": {"paragraphs": []}}


def _make_program_summary() -> dict:
    return {"summary": "Test program", "methods": {}}


# ---------------------------------------------------------------------------
# Hypothesis strategies
# ---------------------------------------------------------------------------

# Generate COBOL-style segments: 2-8 uppercase alpha chars
_cobol_segment = st.text(
    alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ",
    min_size=2,
    max_size=8,
)

# Generate a COBOL field name with WS- or WS_ prefix and 1-4 segments
_ws_prefixed_field = st.tuples(
    st.sampled_from(["WS-", "WS_"]),
    st.lists(_cobol_segment, min_size=1, max_size=4),
).map(lambda t: t[0] + "-".join(t[1]))



# ===========================================================================
# Property 20 — Naming hint transformation
# **Validates: Requirements 5.4**
# ===========================================================================


class TestProperty20NamingHintTransformation:
    """Property 20: Documentation Agent naming hint transformation.

    **Validates: Requirements 5.4**
    """

    # --- Explicit known-value tests ---

    def test_ws_dash_account_number(self):
        assert DocumentationAgent._strip_cobol_prefix("WS-ACCOUNT-NUMBER") == "accountNumber"

    def test_ws_underscore_net_pay(self):
        assert DocumentationAgent._strip_cobol_prefix("WS_NET_PAY") == "netPay"

    def test_ws_dash_gross_pay_amount(self):
        assert DocumentationAgent._strip_cobol_prefix("WS-GROSS-PAY-AMOUNT") == "grossPayAmount"

    def test_no_ws_prefix(self):
        assert DocumentationAgent._strip_cobol_prefix("SOME-FIELD") == "someField"

    def test_ws_dash_alone(self):
        assert DocumentationAgent._strip_cobol_prefix("WS-") == ""

    # --- Hypothesis property tests ---

    @given(field_name=_ws_prefixed_field)
    @settings(max_examples=100)
    def test_prefix_stripped_and_camel_case(self, field_name: str):
        """Generated COBOL field names with WS-/WS_ prefixes produce valid
        camelCase results with the prefix stripped."""
        result = DocumentationAgent._strip_cobol_prefix(field_name)

        # Prefix must be stripped — result should not start with ws
        assert not result.lower().startswith("ws-")
        assert not result.lower().startswith("ws_")

        # Result should be camelCase: first char lowercase (if non-empty)
        if result:
            assert result[0].islower(), f"Expected camelCase, got '{result}'"
            # Must be a valid Java identifier (alphanumeric, no hyphens/underscores)
            assert re.match(r"^[a-z][a-zA-Z0-9]*$", result), (
                f"Not a valid Java identifier: '{result}'"
            )

    @given(field_name=_cobol_segment)
    @settings(max_examples=50)
    def test_no_prefix_still_camel_case(self, field_name: str):
        """Fields without WS- prefix are still converted to camelCase."""
        result = DocumentationAgent._strip_cobol_prefix(field_name)
        if result:
            assert result[0].islower()



# ===========================================================================
# Property 21 — Async/sync mode by tier
# **Validates: Requirements 5.7, 5.10**
# ===========================================================================


class TestProperty21AsyncSyncModeByTier:
    """Property 21: Documentation Agent async/sync mode by tier.

    **Validates: Requirements 5.7, 5.10**
    """

    def test_simple_tier_returns_future(self):
        """SIMPLE tier returns a Future[DocumentationPlan]."""
        agent = _make_agent(ComplexityTier.SIMPLE)
        result = agent.enrich(_make_blueprint(), _make_ir_data(), _make_program_summary())
        assert isinstance(result, Future), f"Expected Future, got {type(result)}"
        # Resolve the future and verify it's a DocumentationPlan
        plan = result.result(timeout=5)
        assert isinstance(plan, DocumentationPlan)

    def test_standard_tier_returns_future(self):
        """STANDARD tier returns a Future[DocumentationPlan]."""
        agent = _make_agent(ComplexityTier.STANDARD)
        result = agent.enrich(_make_blueprint(), _make_ir_data(), _make_program_summary())
        assert isinstance(result, Future), f"Expected Future, got {type(result)}"
        plan = result.result(timeout=5)
        assert isinstance(plan, DocumentationPlan)

    def test_complex_tier_returns_documentation_plan_directly(self):
        """COMPLEX tier returns DocumentationPlan directly (not a Future)."""
        agent = _make_agent(ComplexityTier.COMPLEX)
        result = agent.enrich(_make_blueprint(), _make_ir_data(), _make_program_summary())
        assert isinstance(result, DocumentationPlan), (
            f"Expected DocumentationPlan, got {type(result)}"
        )
        assert not isinstance(result, Future)

    def test_future_can_be_resolved(self):
        """Verify that the Future from SIMPLE/STANDARD can be resolved with .result()."""
        for tier in (ComplexityTier.SIMPLE, ComplexityTier.STANDARD):
            agent = _make_agent(tier)
            future = agent.enrich(_make_blueprint(), _make_ir_data(), _make_program_summary())
            assert isinstance(future, Future)
            plan = future.result(timeout=5)
            assert isinstance(plan, DocumentationPlan)
            assert plan.class_javadoc == "Test"



# ===========================================================================
# Property 22 — Graceful fallback on malformed JSON
# **Validates: Requirements 5.8, 5.9**
# ===========================================================================


class TestProperty22GracefulFallback:
    """Property 22: Documentation Agent graceful fallback on malformed JSON.

    **Validates: Requirements 5.8, 5.9**
    """

    def test_truncated_json_raises_value_error(self):
        """Truncated JSON raises ValueError."""
        agent = _make_agent(ComplexityTier.COMPLEX)
        with pytest.raises(ValueError):
            agent._parse_response('{"class_javadoc": "test')

    def test_invalid_json_no_quotes_raises_value_error(self):
        """JSON without quoted keys raises ValueError."""
        agent = _make_agent(ComplexityTier.COMPLEX)
        with pytest.raises(ValueError):
            agent._parse_response('{class_javadoc: test}')

    def test_plain_text_raises_value_error(self):
        """Plain text (not JSON) raises ValueError."""
        agent = _make_agent(ComplexityTier.COMPLEX)
        with pytest.raises(ValueError):
            agent._parse_response("This is not JSON")

    def test_empty_string_raises_value_error(self):
        """Empty string raises ValueError."""
        agent = _make_agent(ComplexityTier.COMPLEX)
        with pytest.raises(ValueError):
            agent._parse_response("")

    def test_valid_json_parses_correctly(self):
        """Valid JSON parses into a DocumentationPlan."""
        agent = _make_agent(ComplexityTier.COMPLEX)
        valid_json = json.dumps({
            "class_javadoc": "/** Main service class */",
            "methods": {
                "processAccount": {
                    "javadoc": "/** Process account */",
                    "param_tags": ["@param ctx ProgramContext"],
                    "naming_hints": {"getAccountNumber": "accountNumber"},
                    "has_stop_run": True,
                    "has_cics_return": False,
                }
            },
            "inline_comments": {
                "processAccount": ["// Execute CICS READ for account"]
            },
        })
        plan = agent._parse_response(valid_json)
        assert isinstance(plan, DocumentationPlan)
        assert plan.class_javadoc == "/** Main service class */"
        assert "processAccount" in plan.method_plans
        method_plan = plan.method_plans["processAccount"]
        assert method_plan.has_stop_run is True
        assert method_plan.has_cics_return is False
        assert method_plan.naming_hints == {"getAccountNumber": "accountNumber"}
        assert plan.inline_comments["processAccount"] == [
            "// Execute CICS READ for account"
        ]



# ===========================================================================
# Unit tests for naming and @throws emission
# **Validates: Requirements 5.3, 5.4, 5.9, 5.10**
# ===========================================================================


class TestDocumentationAgentNamingAndThrows:
    """Unit tests for Documentation Agent naming and @throws emission.

    **Validates: Requirements 5.3, 5.4, 5.9, 5.10**
    """

    # --- _strip_cobol_prefix known cases ---

    def test_strip_ws_dash_account_number(self):
        assert DocumentationAgent._strip_cobol_prefix("WS-ACCOUNT-NUMBER") == "accountNumber"

    def test_strip_ws_underscore_net_pay(self):
        assert DocumentationAgent._strip_cobol_prefix("WS_NET_PAY") == "netPay"

    def test_strip_no_prefix_camel_case(self):
        """Field with no WS prefix is still converted to camelCase."""
        result = DocumentationAgent._strip_cobol_prefix("SOME-FIELD")
        assert result == "someField"

    def test_strip_ws_dash_alone_empty(self):
        """WS- alone returns empty string."""
        assert DocumentationAgent._strip_cobol_prefix("WS-") == ""

    # --- MethodDocPlan @throws tag fields ---

    def test_method_doc_plan_has_stop_run_true(self):
        """MethodDocPlan with has_stop_run=True should have the field set."""
        plan = MethodDocPlan(
            javadoc="/** Process */",
            param_tags=["@param ctx ProgramContext"],
            naming_hints={},
            has_stop_run=True,
            has_cics_return=False,
        )
        assert plan.has_stop_run is True

    def test_method_doc_plan_no_throws(self):
        """MethodDocPlan with has_stop_run=False and has_cics_return=False."""
        plan = MethodDocPlan(
            javadoc="/** Process */",
            param_tags=["@param ctx ProgramContext"],
            naming_hints={},
            has_stop_run=False,
            has_cics_return=False,
        )
        assert plan.has_stop_run is False
        assert plan.has_cics_return is False

    # --- _parse_response malformed JSON ---

    def test_parse_response_truncated_json(self):
        agent = _make_agent(ComplexityTier.COMPLEX)
        with pytest.raises(ValueError):
            agent._parse_response('{"class_javadoc": "test')

    def test_parse_response_mismatched_brackets(self):
        agent = _make_agent(ComplexityTier.COMPLEX)
        with pytest.raises(ValueError):
            agent._parse_response('{class_javadoc: test}')

    def test_parse_response_plain_text(self):
        agent = _make_agent(ComplexityTier.COMPLEX)
        with pytest.raises(ValueError):
            agent._parse_response("This is not JSON at all")

    # --- COMPLEX tier synchronous execution ---

    def test_complex_tier_synchronous(self):
        """COMPLEX tier enrich() returns DocumentationPlan directly, not a Future."""
        agent = _make_agent(ComplexityTier.COMPLEX)
        result = agent.enrich(_make_blueprint(), _make_ir_data(), _make_program_summary())
        assert isinstance(result, DocumentationPlan)
        assert not isinstance(result, Future)
