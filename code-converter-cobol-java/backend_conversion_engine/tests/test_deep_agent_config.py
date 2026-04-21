"""
Unit tests for deep_agent_config.py — configuration validation module.

Validates: Requirements 8.1, 8.2, 8.3, 8.4, 8.5, 8.6
"""

import logging

import pytest

from core.deep_agent_config import (
    AGENT_DEFAULTS,
    CONSISTENCY_DEFAULTS,
    DOCUMENTATION_DEFAULTS,
    GATE_B_DEFAULTS,
    GATE_B_SPEC_CHECKER_DEFAULTS,
    GATE_D_DEFAULTS,
    IDIOMATIC_DEFAULTS,
    ConfigValidationError,
    validate_agent_config,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _valid_config() -> dict:
    """Return a fully valid config with all agent sections."""
    return {
        "gate_b_agent": dict(GATE_B_DEFAULTS),
        "gate_b_spec_checker": dict(GATE_B_SPEC_CHECKER_DEFAULTS),
        "gate_d_agent": dict(GATE_D_DEFAULTS),
        "idiomatic_agent": dict(IDIOMATIC_DEFAULTS),
        "documentation_agent": dict(DOCUMENTATION_DEFAULTS),
        "consistency_agent": dict(CONSISTENCY_DEFAULTS),
    }


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------

class TestValidConfigAccepted:
    """Valid configurations pass without error."""

    def test_all_defaults_pass(self):
        result = validate_agent_config(_valid_config())
        assert "gate_b_agent" in result
        assert "consistency_agent" in result

    def test_empty_config_uses_defaults(self, caplog):
        with caplog.at_level(logging.WARNING):
            result = validate_agent_config({})
        assert result["gate_b_agent"] == GATE_B_DEFAULTS
        assert "gate_b_agent" in caplog.text

    def test_partial_section_merges_defaults(self):
        config = {"gate_b_agent": {"stub_budget": 5}}
        result = validate_agent_config(config)
        assert result["gate_b_agent"]["stub_budget"] == 5
        assert result["gate_b_agent"]["simple_max_iterations"] == 0  # default


# ---------------------------------------------------------------------------
# Missing sections log warnings (no error)
# ---------------------------------------------------------------------------

class TestMissingSectionsLogWarning:
    """Missing agent sections use defaults and log a warning."""

    def test_missing_gate_b_logs_warning(self, caplog):
        config = _valid_config()
        del config["gate_b_agent"]
        with caplog.at_level(logging.WARNING):
            result = validate_agent_config(config)
        assert result["gate_b_agent"] == GATE_B_DEFAULTS
        assert "gate_b_agent" in caplog.text

    def test_missing_all_sections_logs_per_section_warnings(self, caplog):
        with caplog.at_level(logging.WARNING):
            result = validate_agent_config({})
        for section in AGENT_DEFAULTS:
            assert section in caplog.text
            assert result[section] == AGENT_DEFAULTS[section]


# ---------------------------------------------------------------------------
# gate_b_agent validation
# ---------------------------------------------------------------------------

class TestGateBValidation:
    """gate_b_agent section validation rules."""

    def test_negative_iterations_rejected(self):
        config = _valid_config()
        config["gate_b_agent"]["simple_max_iterations"] = -1
        with pytest.raises(ConfigValidationError, match="simple_max_iterations"):
            validate_agent_config(config)

    def test_negative_standard_iterations_rejected(self):
        config = _valid_config()
        config["gate_b_agent"]["standard_max_iterations"] = -1
        with pytest.raises(ConfigValidationError, match="standard_max_iterations"):
            validate_agent_config(config)

    def test_negative_complex_iterations_rejected(self):
        config = _valid_config()
        config["gate_b_agent"]["complex_max_iterations"] = -1
        with pytest.raises(ConfigValidationError, match="complex_max_iterations"):
            validate_agent_config(config)

    def test_zero_iterations_accepted(self):
        """Zero iterations is valid (SIMPLE tier uses 0)."""
        config = _valid_config()
        config["gate_b_agent"]["simple_max_iterations"] = 0
        result = validate_agent_config(config)
        assert result["gate_b_agent"]["simple_max_iterations"] == 0

    def test_zero_timeout_rejected(self):
        config = _valid_config()
        config["gate_b_agent"]["simple_compile_timeout_ms"] = 0
        with pytest.raises(ConfigValidationError, match="simple_compile_timeout_ms"):
            validate_agent_config(config)

    def test_zero_standard_timeout_rejected(self):
        config = _valid_config()
        config["gate_b_agent"]["standard_compile_timeout_ms"] = 0
        with pytest.raises(ConfigValidationError, match="standard_compile_timeout_ms"):
            validate_agent_config(config)

    def test_zero_complex_timeout_rejected(self):
        config = _valid_config()
        config["gate_b_agent"]["complex_compile_timeout_ms"] = 0
        with pytest.raises(ConfigValidationError, match="complex_compile_timeout_ms"):
            validate_agent_config(config)

    def test_stub_budget_zero_rejected(self):
        config = _valid_config()
        config["gate_b_agent"]["stub_budget"] = 0
        with pytest.raises(ConfigValidationError, match="stub_budget"):
            validate_agent_config(config)

    def test_stub_budget_one_accepted(self):
        config = _valid_config()
        config["gate_b_agent"]["stub_budget"] = 1
        result = validate_agent_config(config)
        assert result["gate_b_agent"]["stub_budget"] == 1


# ---------------------------------------------------------------------------
# gate_d_agent validation
# ---------------------------------------------------------------------------

class TestGateDValidation:
    """gate_d_agent section validation rules."""

    def test_max_iterations_zero_rejected(self):
        config = _valid_config()
        config["gate_d_agent"]["max_iterations"] = 0
        with pytest.raises(ConfigValidationError, match="max_iterations"):
            validate_agent_config(config)

    def test_max_iterations_one_accepted(self):
        config = _valid_config()
        config["gate_d_agent"]["max_iterations"] = 1
        result = validate_agent_config(config)
        assert result["gate_d_agent"]["max_iterations"] == 1


# ---------------------------------------------------------------------------
# idiomatic_agent validation
# ---------------------------------------------------------------------------

class TestIdiomaticValidation:
    """idiomatic_agent section validation rules."""

    def test_complexity_threshold_zero_rejected(self):
        config = _valid_config()
        config["idiomatic_agent"]["complexity_threshold"] = 0
        with pytest.raises(ConfigValidationError, match="complexity_threshold"):
            validate_agent_config(config)

    def test_large_file_threshold_zero_rejected(self):
        config = _valid_config()
        config["idiomatic_agent"]["large_file_threshold"] = 0
        with pytest.raises(ConfigValidationError, match="large_file_threshold"):
            validate_agent_config(config)

    def test_chunk_size_zero_rejected(self):
        config = _valid_config()
        config["idiomatic_agent"]["chunk_size"] = 0
        with pytest.raises(ConfigValidationError, match="chunk_size"):
            validate_agent_config(config)

    def test_compile_timeout_zero_rejected(self):
        config = _valid_config()
        config["idiomatic_agent"]["compile_timeout_ms"] = 0
        with pytest.raises(ConfigValidationError, match="compile_timeout_ms"):
            validate_agent_config(config)


# ---------------------------------------------------------------------------
# documentation_agent validation
# ---------------------------------------------------------------------------

class TestDocumentationValidation:
    """documentation_agent section validation rules."""

    def test_temperature_negative_rejected(self):
        config = _valid_config()
        config["documentation_agent"]["temperature"] = -0.1
        with pytest.raises(ConfigValidationError, match="temperature"):
            validate_agent_config(config)

    def test_temperature_above_one_rejected(self):
        config = _valid_config()
        config["documentation_agent"]["temperature"] = 1.5
        with pytest.raises(ConfigValidationError, match="temperature"):
            validate_agent_config(config)

    def test_temperature_zero_accepted(self):
        config = _valid_config()
        config["documentation_agent"]["temperature"] = 0.0
        result = validate_agent_config(config)
        assert result["documentation_agent"]["temperature"] == 0.0

    def test_temperature_one_accepted(self):
        config = _valid_config()
        config["documentation_agent"]["temperature"] = 1.0
        result = validate_agent_config(config)
        assert result["documentation_agent"]["temperature"] == 1.0

    def test_max_tokens_zero_rejected(self):
        config = _valid_config()
        config["documentation_agent"]["max_tokens"] = 0
        with pytest.raises(ConfigValidationError, match="max_tokens"):
            validate_agent_config(config)

    def test_max_tokens_one_accepted(self):
        config = _valid_config()
        config["documentation_agent"]["max_tokens"] = 1
        result = validate_agent_config(config)
        assert result["documentation_agent"]["max_tokens"] == 1


# ---------------------------------------------------------------------------
# consistency_agent validation
# ---------------------------------------------------------------------------

class TestConsistencyValidation:
    """consistency_agent section validation rules."""

    def test_min_cohort_size_one_rejected(self):
        config = _valid_config()
        config["consistency_agent"]["min_cohort_size"] = 1
        with pytest.raises(ConfigValidationError, match="min_cohort_size"):
            validate_agent_config(config)

    def test_min_cohort_size_two_accepted(self):
        config = _valid_config()
        config["consistency_agent"]["min_cohort_size"] = 2
        result = validate_agent_config(config)
        assert result["consistency_agent"]["min_cohort_size"] == 2

    def test_max_less_than_min_rejected(self):
        config = _valid_config()
        config["consistency_agent"]["max_cohort_size"] = 1
        config["consistency_agent"]["min_cohort_size"] = 2
        with pytest.raises(ConfigValidationError, match="max_cohort_size"):
            validate_agent_config(config)

    def test_max_equals_min_accepted(self):
        config = _valid_config()
        config["consistency_agent"]["max_cohort_size"] = 5
        config["consistency_agent"]["min_cohort_size"] = 5
        result = validate_agent_config(config)
        assert result["consistency_agent"]["max_cohort_size"] == 5

    def test_max_without_min_uses_default_min(self):
        """max_cohort_size validated against default min_cohort_size when min not provided."""
        config = _valid_config()
        # Only override max, leave min at default (2)
        config["consistency_agent"] = {"max_cohort_size": 3}
        result = validate_agent_config(config)
        assert result["consistency_agent"]["max_cohort_size"] == 3

    def test_max_below_default_min_rejected(self):
        config = _valid_config()
        config["consistency_agent"] = {"max_cohort_size": 1}
        with pytest.raises(ConfigValidationError, match="max_cohort_size"):
            validate_agent_config(config)

    def test_compile_timeout_zero_rejected(self):
        config = _valid_config()
        config["consistency_agent"]["compile_timeout_ms"] = 0
        with pytest.raises(ConfigValidationError, match="compile_timeout_ms"):
            validate_agent_config(config)
