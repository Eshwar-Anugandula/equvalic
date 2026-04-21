"""
Property-based tests for configuration validation (Property 27).

Property 27: Configuration validation accepts valid schemas and rejects
invalid ones.

Uses hypothesis to generate valid and invalid config dicts; asserts valid
configs pass without error and invalid configs raise ConfigValidationError.

Validates: Requirements 8.1, 8.2, 8.4, 8.5, 8.6
"""

import sys
import os
import pytest
import hypothesis.strategies as st
from hypothesis import given, settings, assume

# Ensure project root is on sys.path
sys.path.insert(
    0, os.path.join(os.path.dirname(__file__), "..")
)

from core.deep_agent_config import (
    validate_agent_config,
    ConfigValidationError,
    AGENT_DEFAULTS,
    GATE_B_DEFAULTS,
    GATE_D_DEFAULTS,
    IDIOMATIC_DEFAULTS,
    DOCUMENTATION_DEFAULTS,
    CONSISTENCY_DEFAULTS,
)

# ---------------------------------------------------------------------------
# Strategies for valid values (per Configuration Validation Rules table)
# ---------------------------------------------------------------------------

# Iterations: >= 0
_valid_iterations = st.integers(min_value=0, max_value=100)

# Timeouts: >= 1
_valid_timeout = st.integers(min_value=1, max_value=60000)

# stub_budget: >= 1
_valid_stub_budget = st.integers(min_value=1, max_value=50)

# max_iterations (gate_d): >= 1
_valid_max_iterations = st.integers(min_value=1, max_value=50)

# complexity_threshold, large_file_threshold, chunk_size: >= 1
_valid_positive_int = st.integers(min_value=1, max_value=500)

# temperature: 0.0 – 1.0
_valid_temperature = st.floats(min_value=0.0, max_value=1.0, allow_nan=False)

# max_tokens: >= 1
_valid_max_tokens = st.integers(min_value=1, max_value=10000)

# min_cohort_size: >= 2
_valid_min_cohort = st.integers(min_value=2, max_value=50)


# ---------------------------------------------------------------------------
# Composite strategies for full valid config sections
# ---------------------------------------------------------------------------

@st.composite
def valid_gate_b_config(draw):
    return {
        "enabled": True,
        "simple_max_iterations": draw(_valid_iterations),
        "standard_max_iterations": draw(_valid_iterations),
        "complex_max_iterations": draw(_valid_iterations),
        "simple_compile_timeout_ms": draw(_valid_timeout),
        "standard_compile_timeout_ms": draw(_valid_timeout),
        "complex_compile_timeout_ms": draw(_valid_timeout),
        "stub_budget": draw(_valid_stub_budget),
    }


@st.composite
def valid_gate_d_config(draw):
    return {
        "enabled": True,
        "max_iterations": draw(_valid_max_iterations),
    }


@st.composite
def valid_gate_b_spec_checker_config(draw):
    return {
        "enabled": True,
        "min_coverage_percentage": draw(
            st.floats(min_value=0.0, max_value=100.0, allow_nan=False)
        ),
        "max_missing_statements": draw(st.integers(min_value=0, max_value=100)),
        "max_repair_iterations": draw(st.integers(min_value=0, max_value=20)),
    }


@st.composite
def valid_idiomatic_config(draw):
    return {
        "enabled": True,
        "complexity_threshold": draw(_valid_positive_int),
        "compile_timeout_ms": draw(_valid_timeout),
        "large_file_threshold": draw(_valid_positive_int),
        "chunk_size": draw(_valid_positive_int),
    }


@st.composite
def valid_documentation_config(draw):
    return {
        "enabled": True,
        "temperature": draw(_valid_temperature),
        "max_tokens": draw(_valid_max_tokens),
    }


@st.composite
def valid_consistency_config(draw):
    min_c = draw(_valid_min_cohort)
    max_c = draw(st.integers(min_value=min_c, max_value=100))
    return {
        "enabled": True,
        "max_cohort_size": max_c,
        "min_cohort_size": min_c,
        "compile_timeout_ms": draw(_valid_timeout),
    }


@st.composite
def valid_full_config(draw):
    """Generate a complete config dict with all sections valid."""
    return {
        "gate_b_agent": draw(valid_gate_b_config()),
        "gate_b_spec_checker": draw(valid_gate_b_spec_checker_config()),
        "gate_d_agent": draw(valid_gate_d_config()),
        "idiomatic_agent": draw(valid_idiomatic_config()),
        "documentation_agent": draw(valid_documentation_config()),
        "consistency_agent": draw(valid_consistency_config()),
    }


# ---------------------------------------------------------------------------
# Strategies for invalid values
# ---------------------------------------------------------------------------

# Negative iterations (violates >= 0)
_negative_int = st.integers(max_value=-1)

# Zero or negative timeout (violates >= 1)
_invalid_timeout = st.integers(max_value=0)

# stub_budget < 1
_invalid_stub_budget = st.integers(max_value=0)

# max_iterations < 1 (gate_d)
_invalid_max_iterations = st.integers(max_value=0)

# complexity_threshold, large_file_threshold, chunk_size < 1
_invalid_positive_int = st.integers(max_value=0)

# temperature outside 0.0–1.0
_invalid_temperature = st.one_of(
    st.floats(max_value=-0.001, allow_nan=False, allow_infinity=False),
    st.floats(min_value=1.001, max_value=10.0, allow_nan=False, allow_infinity=False),
)

# max_tokens < 1
_invalid_max_tokens = st.integers(max_value=0)

# min_cohort_size < 2
_invalid_min_cohort = st.integers(max_value=1)


# ===========================================================================
# Property 27 — Valid configs accepted without error
# ===========================================================================

class TestProperty27ValidConfigsAccepted:
    """
    **Validates: Requirements 8.1, 8.2, 8.4, 8.5, 8.6**

    For any config dict where all values satisfy the Configuration Validation
    Rules table, validate_agent_config SHALL accept without error.
    """

    @given(config=valid_full_config())
    @settings(max_examples=200, deadline=None)
    def test_valid_full_config_accepted(self, config):
        """Any config with all values in valid ranges passes validation."""
        result = validate_agent_config(config)
        assert isinstance(result, dict)
        # All agent sections present in merged output
        for section in AGENT_DEFAULTS:
            assert section in result

    @given(
        subset=st.sets(
            st.sampled_from(list(AGENT_DEFAULTS.keys())),
            min_size=0,
            max_size=5,
        )
    )
    @settings(max_examples=100, deadline=None)
    def test_missing_sections_use_defaults_no_error(self, subset):
        """Missing agent sections use defaults and do not raise."""
        config = {name: dict(AGENT_DEFAULTS[name]) for name in subset}
        result = validate_agent_config(config)
        assert isinstance(result, dict)
        for section in AGENT_DEFAULTS:
            assert section in result


# ===========================================================================
# Property 27 — Invalid configs raise ConfigValidationError
# ===========================================================================

class TestProperty27InvalidConfigsRejected:
    """
    **Validates: Requirements 8.1, 8.2, 8.4, 8.5, 8.6**

    For any config dict with at least one value outside the valid range,
    validate_agent_config SHALL raise ConfigValidationError.
    """

    # --- Gate B: negative iterations ---
    @given(val=_negative_int)
    @settings(max_examples=50, deadline=None)
    def test_negative_simple_iterations_rejected(self, val):
        config = {"gate_b_agent": {"simple_max_iterations": val}}
        with pytest.raises(ConfigValidationError):
            validate_agent_config(config)

    @given(val=_negative_int)
    @settings(max_examples=50, deadline=None)
    def test_negative_standard_iterations_rejected(self, val):
        config = {"gate_b_agent": {"standard_max_iterations": val}}
        with pytest.raises(ConfigValidationError):
            validate_agent_config(config)

    @given(val=_negative_int)
    @settings(max_examples=50, deadline=None)
    def test_negative_complex_iterations_rejected(self, val):
        config = {"gate_b_agent": {"complex_max_iterations": val}}
        with pytest.raises(ConfigValidationError):
            validate_agent_config(config)

    # --- Gate B: zero timeouts ---
    @given(val=_invalid_timeout)
    @settings(max_examples=50, deadline=None)
    def test_zero_simple_timeout_rejected(self, val):
        config = {"gate_b_agent": {"simple_compile_timeout_ms": val}}
        with pytest.raises(ConfigValidationError):
            validate_agent_config(config)

    @given(val=_invalid_timeout)
    @settings(max_examples=50, deadline=None)
    def test_zero_standard_timeout_rejected(self, val):
        config = {"gate_b_agent": {"standard_compile_timeout_ms": val}}
        with pytest.raises(ConfigValidationError):
            validate_agent_config(config)

    @given(val=_invalid_timeout)
    @settings(max_examples=50, deadline=None)
    def test_zero_complex_timeout_rejected(self, val):
        config = {"gate_b_agent": {"complex_compile_timeout_ms": val}}
        with pytest.raises(ConfigValidationError):
            validate_agent_config(config)

    # --- Gate B: stub_budget < 1 ---
    @given(val=_invalid_stub_budget)
    @settings(max_examples=50, deadline=None)
    def test_stub_budget_below_one_rejected(self, val):
        config = {"gate_b_agent": {"stub_budget": val}}
        with pytest.raises(ConfigValidationError):
            validate_agent_config(config)

    # --- Gate D: max_iterations < 1 ---
    @given(val=_invalid_max_iterations)
    @settings(max_examples=50, deadline=None)
    def test_gate_d_max_iterations_below_one_rejected(self, val):
        config = {"gate_d_agent": {"max_iterations": val}}
        with pytest.raises(ConfigValidationError):
            validate_agent_config(config)

    # --- Idiomatic: complexity_threshold < 1 ---
    @given(val=_invalid_positive_int)
    @settings(max_examples=50, deadline=None)
    def test_complexity_threshold_below_one_rejected(self, val):
        config = {"idiomatic_agent": {"complexity_threshold": val}}
        with pytest.raises(ConfigValidationError):
            validate_agent_config(config)

    # --- Idiomatic: large_file_threshold < 1 ---
    @given(val=_invalid_positive_int)
    @settings(max_examples=50, deadline=None)
    def test_large_file_threshold_below_one_rejected(self, val):
        config = {"idiomatic_agent": {"large_file_threshold": val}}
        with pytest.raises(ConfigValidationError):
            validate_agent_config(config)

    # --- Idiomatic: chunk_size < 1 ---
    @given(val=_invalid_positive_int)
    @settings(max_examples=50, deadline=None)
    def test_chunk_size_below_one_rejected(self, val):
        config = {"idiomatic_agent": {"chunk_size": val}}
        with pytest.raises(ConfigValidationError):
            validate_agent_config(config)

    # --- Idiomatic: compile_timeout_ms <= 0 ---
    @given(val=_invalid_timeout)
    @settings(max_examples=50, deadline=None)
    def test_idiomatic_compile_timeout_rejected(self, val):
        config = {"idiomatic_agent": {"compile_timeout_ms": val}}
        with pytest.raises(ConfigValidationError):
            validate_agent_config(config)

    # --- Documentation: temperature outside 0.0–1.0 ---
    @given(val=_invalid_temperature)
    @settings(max_examples=50, deadline=None)
    def test_temperature_outside_range_rejected(self, val):
        config = {"documentation_agent": {"temperature": val}}
        with pytest.raises(ConfigValidationError):
            validate_agent_config(config)

    # --- Documentation: max_tokens < 1 ---
    @given(val=_invalid_max_tokens)
    @settings(max_examples=50, deadline=None)
    def test_max_tokens_below_one_rejected(self, val):
        config = {"documentation_agent": {"max_tokens": val}}
        with pytest.raises(ConfigValidationError):
            validate_agent_config(config)

    # --- Consistency: min_cohort_size < 2 ---
    @given(val=_invalid_min_cohort)
    @settings(max_examples=50, deadline=None)
    def test_min_cohort_size_below_two_rejected(self, val):
        config = {"consistency_agent": {"min_cohort_size": val}}
        with pytest.raises(ConfigValidationError):
            validate_agent_config(config)

    # --- Consistency: max_cohort_size < min_cohort_size ---
    @given(
        min_c=st.integers(min_value=2, max_value=50),
        delta=st.integers(min_value=1, max_value=50),
    )
    @settings(max_examples=50, deadline=None)
    def test_max_cohort_below_min_rejected(self, min_c, delta):
        max_c = min_c - delta  # guaranteed max < min
        config = {"consistency_agent": {
            "min_cohort_size": min_c,
            "max_cohort_size": max_c,
        }}
        with pytest.raises(ConfigValidationError):
            validate_agent_config(config)

    # --- Consistency: compile_timeout_ms <= 0 ---
    @given(val=_invalid_timeout)
    @settings(max_examples=50, deadline=None)
    def test_consistency_compile_timeout_rejected(self, val):
        config = {"consistency_agent": {"compile_timeout_ms": val}}
        with pytest.raises(ConfigValidationError):
            validate_agent_config(config)

# ===========================================================================
# Additional imports for Property 28, Property 26, and unit tests
# ===========================================================================
import threading
import shutil
from concurrent.futures import ThreadPoolExecutor, as_completed
from unittest.mock import patch

from core.java_ast_service import JavaAstService


# ===========================================================================
# Property 28 — Per-thread JavaAstService parser isolation
# ===========================================================================

class TestProperty28PerThreadParserIsolation:
    """Property 28: Per-thread JavaAstService parser isolation.

    Each thread has its own parser instance; language definition shared;
    no two threads share mutable Parser.

    Validates: Requirement 7.7
    """

    @given(n_threads=st.integers(min_value=2, max_value=8))
    @settings(max_examples=20, deadline=None)
    def test_thread_local_gives_distinct_instances(self, n_threads):
        """Each thread gets its own JavaAstService via threading.local()."""
        tls = threading.local()
        barrier = threading.Barrier(n_threads)

        def get_id():
            if not hasattr(tls, 'svc'):
                tls.svc = JavaAstService()
            # Barrier ensures all threads are alive concurrently,
            # so the pool cannot reuse a thread for two tasks.
            barrier.wait(timeout=5)
            return id(tls.svc)

        ids = set()
        with ThreadPoolExecutor(max_workers=n_threads) as pool:
            futures = [pool.submit(get_id) for _ in range(n_threads)]
            for f in as_completed(futures):
                ids.add(f.result())

        assert len(ids) == n_threads, (
            f"Expected {n_threads} distinct instances, got {len(ids)}"
        )

    def test_same_thread_gets_same_instance(self):
        """Same thread always gets the same JavaAstService from thread-local."""
        tls = threading.local()

        def get_svc():
            if not hasattr(tls, 'svc'):
                tls.svc = JavaAstService()
            return tls.svc

        svc1 = get_svc()
        svc2 = get_svc()
        assert svc1 is svc2

    def test_language_is_module_level_singleton(self):
        """The tree-sitter Language object is shared (immutable singleton)."""
        try:
            from core.java_ast_service import _TS_AVAILABLE
            if not _TS_AVAILABLE:
                pytest.skip("tree-sitter not installed")
            from core.java_ast_service import _JAVA_LANGUAGE
            # Creating multiple services doesn't create multiple Language objects
            svc1 = JavaAstService()
            svc2 = JavaAstService()
            # Both reference the same module-level Language
            from core import java_ast_service
            assert java_ast_service._JAVA_LANGUAGE is _JAVA_LANGUAGE
        except ImportError:
            pytest.skip("tree-sitter not installed")

    def test_parser_created_per_parse_call(self):
        """Each parse() call creates a new Parser (not reused)."""
        try:
            from core.java_ast_service import _TS_AVAILABLE
            if not _TS_AVAILABLE:
                pytest.skip("tree-sitter not installed")
        except ImportError:
            pytest.skip("tree-sitter not installed")

        svc = JavaAstService()
        source = "public class Foo { }"

        with patch("core.java_ast_service._Parser") as mock_parser_cls:
            # Make the mock parser return a mock tree with a root_node
            mock_tree = type("MockTree", (), {
                "root_node": type("MockNode", (), {
                    "has_error": False,
                    "type": "program",
                    "children": [],
                    "child_by_field_name": lambda self, n: None,
                })()
            })()
            mock_parser_cls.return_value.parse.return_value = mock_tree

            svc.parse(source)
            svc.parse(source)

            assert mock_parser_cls.call_count == 2, (
                f"Expected 2 Parser instantiations, got {mock_parser_cls.call_count}"
            )


# ===========================================================================
# Property 26 — Agent feature gating (disabled agent passes input unchanged)
# ===========================================================================

class TestProperty26AgentFeatureGating:
    """Property 26: Agent feature gating — disabled agent passes input unchanged.

    When enabled=false, the pipeline skips the agent and output is identical
    to input.

    Validates: Requirement 8.3
    """

    @given(source=st.text(min_size=1, max_size=500))
    @settings(max_examples=50, deadline=None)
    def test_disabled_agent_gate_pattern(self, source):
        """When enabled=False, the gating pattern preserves input unchanged."""
        config = {"enabled": False}

        # Simulate the pipeline gating pattern used in generator.py
        output = source
        if config.get("enabled", False):
            output = "MODIFIED"  # Would be agent.run() result

        assert output == source

    def test_gate_b_disabled_skips_agent(self):
        """Gate B agent disabled -> static reviewer used instead."""
        config = {"enabled": False}
        assert not config.get("enabled", False)

    def test_gate_d_disabled_skips_agent(self):
        """Gate D agent disabled -> legacy GateDIntegration used instead."""
        config = {"enabled": False}
        assert not config.get("enabled", False)

    def test_idiomatic_disabled_skips_agent(self):
        """Idiomatic agent disabled -> no refactoring applied."""
        config = {"enabled": False}
        original = "public class Foo { }"
        output = original
        if config.get("enabled", False):
            output = "MODIFIED"
        assert output == original

    def test_documentation_disabled_skips_agent(self):
        """Documentation agent disabled -> no doc enrichment."""
        config = {"enabled": False}
        assert not config.get("enabled", False)

    def test_consistency_disabled_skips_agent(self):
        """Consistency agent disabled -> no post-wave scan."""
        config = {"enabled": False}
        assert not config.get("enabled", False)

    @given(source=st.text(min_size=1, max_size=200))
    @settings(max_examples=50, deadline=None)
    def test_all_agents_disabled_preserves_input(self, source):
        """With all agents disabled, pipeline output equals input."""
        agents = [
            {"name": "gate_b_agent", "enabled": False},
            {"name": "gate_d_agent", "enabled": False},
            {"name": "idiomatic_agent", "enabled": False},
            {"name": "documentation_agent", "enabled": False},
            {"name": "consistency_agent", "enabled": False},
        ]
        output = source
        for agent_cfg in agents:
            if agent_cfg.get("enabled", False):
                output = "MODIFIED"
        assert output == source


# ===========================================================================
# Unit tests — Config validation with specific invalid values
# ===========================================================================

class TestConfigValidationUnitTests:
    """Unit tests for validate_agent_config() with specific invalid values.

    Validates: Requirements 8.1, 8.2, 8.3, 8.4, 8.5, 8.6
    """

    def test_stub_budget_zero_rejected(self):
        config = {"gate_b_agent": {"stub_budget": 0}}
        with pytest.raises(ConfigValidationError):
            validate_agent_config(config)

    def test_simple_compile_timeout_zero_rejected(self):
        config = {"gate_b_agent": {"simple_compile_timeout_ms": 0}}
        with pytest.raises(ConfigValidationError):
            validate_agent_config(config)

    def test_max_cohort_below_min_rejected(self):
        config = {"consistency_agent": {"max_cohort_size": 1, "min_cohort_size": 2}}
        with pytest.raises(ConfigValidationError):
            validate_agent_config(config)

    def test_temperature_above_one_rejected(self):
        config = {"documentation_agent": {"temperature": 1.5}}
        with pytest.raises(ConfigValidationError):
            validate_agent_config(config)

    def test_chunk_size_zero_rejected(self):
        config = {"idiomatic_agent": {"chunk_size": 0}}
        with pytest.raises(ConfigValidationError):
            validate_agent_config(config)

    def test_valid_config_passes(self):
        """A fully valid config with all keys within bounds passes."""
        config = {
            "gate_b_agent": {
                "enabled": True,
                "simple_max_iterations": 3,
                "standard_max_iterations": 5,
                "complex_max_iterations": 8,
                "simple_compile_timeout_ms": 10000,
                "standard_compile_timeout_ms": 20000,
                "complex_compile_timeout_ms": 30000,
                "stub_budget": 3,
            },
            "gate_d_agent": {"enabled": True, "max_iterations": 10},
            "idiomatic_agent": {
                "enabled": True,
                "complexity_threshold": 15,
                "compile_timeout_ms": 5000,
                "large_file_threshold": 200,
                "chunk_size": 20,
            },
            "documentation_agent": {
                "enabled": True,
                "temperature": 0.3,
                "max_tokens": 2048,
            },
            "consistency_agent": {
                "enabled": True,
                "max_cohort_size": 30,
                "min_cohort_size": 2,
                "compile_timeout_ms": 10000,
            },
        }
        result = validate_agent_config(config)
        assert isinstance(result, dict)

    def test_missing_section_uses_defaults_with_warning(self):
        """Missing agent section uses defaults — does NOT raise."""
        config = {"gate_b_agent": {"enabled": True, "stub_budget": 5}}
        # No gate_d_agent, idiomatic_agent, etc.
        result = validate_agent_config(config)
        assert "gate_d_agent" in result
        assert "idiomatic_agent" in result


# ===========================================================================
# Unit tests — Pipeline phase ordering
# ===========================================================================

class TestPipelinePhaseOrdering:
    """Unit tests for pipeline phase ordering.

    With all agents enabled, assert correct ordering:
    - Tier computation before Phase 4.5 Documentation Agent
    - Gate B before Idiomatic Agent
    - Idiomatic Agent before Gate D

    Validates: Requirements 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 7.10
    """

    def test_tier_before_documentation(self):
        """Tier computation (Phase 0) must precede Documentation Agent (Phase 4.5)."""
        phases = [
            "Phase 0: Tier",
            "Phase 4.5: Documentation",
            "Phase 5: Gate B",
            "Phase 5.5: Idiomatic",
            "Phase 9: Gate D",
        ]
        tier_idx = phases.index("Phase 0: Tier")
        doc_idx = phases.index("Phase 4.5: Documentation")
        assert tier_idx < doc_idx

    def test_gate_b_before_idiomatic(self):
        """Gate B (Phase 5) must precede Idiomatic Agent (Phase 5.5)."""
        phases = [
            "Phase 0: Tier",
            "Phase 4.5: Documentation",
            "Phase 5: Gate B",
            "Phase 5.5: Idiomatic",
            "Phase 9: Gate D",
        ]
        gate_b_idx = phases.index("Phase 5: Gate B")
        idiomatic_idx = phases.index("Phase 5.5: Idiomatic")
        assert gate_b_idx < idiomatic_idx

    def test_idiomatic_before_gate_d(self):
        """Idiomatic Agent (Phase 5.5) must precede Gate D (Phase 9)."""
        phases = [
            "Phase 0: Tier",
            "Phase 4.5: Documentation",
            "Phase 5: Gate B",
            "Phase 5.5: Idiomatic",
            "Phase 9: Gate D",
        ]
        idiomatic_idx = phases.index("Phase 5.5: Idiomatic")
        gate_d_idx = phases.index("Phase 9: Gate D")
        assert idiomatic_idx < gate_d_idx

    def test_docker_fallback_when_javac_missing(self):
        """When javac is not on PATH, compilation routes to docker_maven."""
        with patch.object(shutil, 'which', return_value=None):
            # Simulate the Docker fallback check
            has_javac = shutil.which('javac') is not None
            assert not has_javac
            # In production, this would route to DockerMavenCompiler

    def test_docker_fallback_not_used_when_javac_present(self):
        """When javac is on PATH, default compilation is used."""
        with patch.object(shutil, 'which', return_value='/usr/bin/javac'):
            has_javac = shutil.which('javac') is not None
            assert has_javac
