"""
Property-based tests for Gate B.2 seed correction assist.
Properties 11, 12, 13.

Feature: deterministic-seed-generation
"""

from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

from core.gate_b_deep_agent import GateBDeepAgent
from core.deep_agent_models import (
    GateBErrorType,
    ComplexityTier,
    CompileResult,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_agent(seed_cache=None, seed_enabled=True, ir_paragraphs=None):
    """Create a GateBDeepAgent with seed support."""
    config = {
        "generation": {
            "deterministic_seed": {"enabled": seed_enabled},
        },
    }
    blueprint = {
        "entities": [{"class_name": "CustomerEntity"}],
        "context_class": "ProgramContext",
        "services": [{
            "methods": [
                {"name": "processCustomer", "cobol_paragraph_name": "PROCESS-CUSTOMER"},
                {"name": "calculateTotal", "cobol_paragraph_name": "CALCULATE-TOTAL"},
            ],
        }],
    }
    ir_data = {
        "procedure_division": {
            "paragraphs": ir_paragraphs or [],
        },
    }
    return GateBDeepAgent(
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


def _cics_paragraph(name="PROCESS-CUSTOMER"):
    """An IR paragraph with CICS statements."""
    return {
        "name": name,
        "statements": [
            {
                "stmt_type": "EXEC_CICS",
                "metadata": {
                    "cics_context": {
                        "command": "READ",
                        "file_name": "CUSTFILE",
                    },
                },
            },
        ],
    }


def _non_cics_paragraph(name="CALCULATE-TOTAL"):
    """An IR paragraph with no CICS statements."""
    return {
        "name": name,
        "statements": [
            {"stmt_type": "COMPUTE", "metadata": {}},
        ],
    }


def _err(message="cannot find symbol", context_line=""):
    return {"message": message, "context_line": context_line}


# ---------------------------------------------------------------------------
# Property 11: Gate B.2 correction includes seed for CICS methods
# Feature: deterministic-seed-generation, Property 11
# ---------------------------------------------------------------------------

class TestProperty11CorrectionIncludesSeed:
    """When seed is enabled, method is CICS-related, and cache has a snippet,
    the correction prompt SHALL contain 'KNOWN-GOOD REFERENCE'.
    Validates: Requirements 3.1, 3.2"""

    @given(
        snippet=st.text(
            alphabet="abcdefghijklmnopqrstuvwxyz .;(){}",
            min_size=5, max_size=100,
        ),
        error_type=st.sampled_from(list(GateBErrorType)),
    )
    @settings(max_examples=100, deadline=None,
              suppress_health_check=[HealthCheck.too_slow])
    def test_property_11_seed_in_correction(self, snippet, error_type):
        cache = {"processCustomer": snippet}
        agent = _make_agent(
            seed_cache=cache,
            seed_enabled=True,
            ir_paragraphs=[_cics_paragraph("PROCESS-CUSTOMER")],
        )
        prompt = agent._generate_correction_prompt(
            "processCustomer", error_type, _err()
        )
        assert "KNOWN-GOOD REFERENCE" in prompt
        assert snippet in prompt


# ---------------------------------------------------------------------------
# Property 12: Gate B.2 fallback on cache miss
# Feature: deterministic-seed-generation, Property 12
# ---------------------------------------------------------------------------

class TestProperty12FallbackOnCacheMiss:
    """When cache does NOT contain a snippet, or method is not CICS-related,
    or seed is disabled, the prompt SHALL NOT contain 'KNOWN-GOOD REFERENCE'.
    Validates: Requirements 3.3, 9.3"""

    @given(error_type=st.sampled_from(list(GateBErrorType)))
    @settings(max_examples=100, deadline=None,
              suppress_health_check=[HealthCheck.too_slow])
    def test_property_12_cache_miss(self, error_type):
        # Cache has no entry for the method
        agent = _make_agent(
            seed_cache={},
            seed_enabled=True,
            ir_paragraphs=[_cics_paragraph("PROCESS-CUSTOMER")],
        )
        prompt = agent._generate_correction_prompt(
            "processCustomer", error_type, _err()
        )
        assert "KNOWN-GOOD REFERENCE" not in prompt

    @given(error_type=st.sampled_from(list(GateBErrorType)))
    @settings(max_examples=100, deadline=None,
              suppress_health_check=[HealthCheck.too_slow])
    def test_property_12_seed_disabled(self, error_type):
        cache = {"processCustomer": "some snippet"}
        agent = _make_agent(
            seed_cache=cache,
            seed_enabled=False,
            ir_paragraphs=[_cics_paragraph("PROCESS-CUSTOMER")],
        )
        prompt = agent._generate_correction_prompt(
            "processCustomer", error_type, _err()
        )
        assert "KNOWN-GOOD REFERENCE" not in prompt

    @given(error_type=st.sampled_from(list(GateBErrorType)))
    @settings(max_examples=100, deadline=None,
              suppress_health_check=[HealthCheck.too_slow])
    def test_property_12_non_cics_method(self, error_type):
        # Cache has entry but paragraph is not CICS-related
        cache = {"calculateTotal": "some snippet"}
        agent = _make_agent(
            seed_cache=cache,
            seed_enabled=True,
            ir_paragraphs=[_non_cics_paragraph("CALCULATE-TOTAL")],
        )
        prompt = agent._generate_correction_prompt(
            "calculateTotal", error_type, _err()
        )
        assert "KNOWN-GOOD REFERENCE" not in prompt


# ---------------------------------------------------------------------------
# Property 13: CICS-related detection accuracy
# Feature: deterministic-seed-generation, Property 13
# ---------------------------------------------------------------------------

class TestProperty13CicsDetectionAccuracy:
    """The CICS-related check SHALL return True iff the paragraph contains
    at least one CICS-type statement.
    Validates: Requirements 3.4"""

    def test_property_13_cics_paragraph_detected(self):
        agent = _make_agent(
            seed_cache={"processCustomer": "snippet"},
            seed_enabled=True,
            ir_paragraphs=[_cics_paragraph("PROCESS-CUSTOMER")],
        )
        ref = agent._get_seed_reference("processCustomer")
        assert ref is not None
        assert "KNOWN-GOOD REFERENCE" in ref

    def test_property_13_non_cics_paragraph_not_detected(self):
        agent = _make_agent(
            seed_cache={"calculateTotal": "snippet"},
            seed_enabled=True,
            ir_paragraphs=[_non_cics_paragraph("CALCULATE-TOTAL")],
        )
        ref = agent._get_seed_reference("calculateTotal")
        assert ref is None

    def test_property_13_no_paragraph_found_returns_none(self):
        """Cache hit but _find_ir_paragraph returns None -> skip injection."""
        agent = _make_agent(
            seed_cache={"unknownMethod": "snippet"},
            seed_enabled=True,
            ir_paragraphs=[],  # no paragraphs at all
        )
        ref = agent._get_seed_reference("unknownMethod")
        assert ref is None
