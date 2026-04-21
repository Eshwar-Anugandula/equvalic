"""
Configuration validation for the Deep Agent Deployment feature.

Validates all agent sections in generation_config.yaml per the
Configuration Validation Rules table. Missing agent sections use
defaults and log a warning — they do NOT raise a validation error.

Requirements traced: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6
"""

from __future__ import annotations

import logging
from typing import Any, Dict

logger = logging.getLogger(__name__)


class ConfigValidationError(Exception):
    """Raised when an agent configuration value violates its valid range."""


# ---------------------------------------------------------------------------
# Default configuration values (from generation_config.yaml schema)
# ---------------------------------------------------------------------------

GATE_B_DEFAULTS: Dict[str, Any] = {
    "enabled": True,
    "simple_max_iterations": 0,
    "standard_max_iterations": 3,
    "complex_max_iterations": 3,
    "simple_compile_timeout_ms": 5000,
    "standard_compile_timeout_ms": 10000,
    "complex_compile_timeout_ms": 20000,
    "stub_budget": 3,
    # If true and use_maven_compile: Gate B.2 aborts when Maven/Docker is unavailable
    # (no silent fallback to validator). Default false for local dev.
    "require_maven_compile": False,
}

# Gate B.1.5 — IR vs Java drift detection + LLM repair (runs before Gate B.2 compile loop)
GATE_B_SPEC_CHECKER_DEFAULTS: Dict[str, Any] = {
    "enabled": False,
    "min_coverage_percentage": 80.0,
    "max_missing_statements": 2,
    "max_repair_iterations": 2,
}

GATE_D_DEFAULTS: Dict[str, Any] = {
    "enabled": True,
    "max_iterations": 5,
}

IDIOMATIC_DEFAULTS: Dict[str, Any] = {
    "enabled": True,
    "T1_cobolmath_to_bigdecimal": True,
    "T2_evaluate_to_switch": True,
    "T3_string_flag_to_boolean": True,
    "T4_ctx_to_local_var": True,
    "T5_flag_perform_to_while": True,
    "T6_optional_chaining": True,
    "T7_transactional_scope": True,
    "complexity_threshold": 15,
    "compile_timeout_ms": 10000,
    "large_file_threshold": 200,
    "chunk_size": 20,
}

DOCUMENTATION_DEFAULTS: Dict[str, Any] = {
    "enabled": True,
    "async_mode": True,
    "temperature": 0.2,
    "max_tokens": 2000,
}

CONSISTENCY_DEFAULTS: Dict[str, Any] = {
    "enabled": True,
    "max_cohort_size": 30,
    "min_cohort_size": 2,
    "scan_field_naming": True,
    "scan_business_rules": True,
    "scan_transaction_boundaries": True,
    "scan_error_handling": True,
    "apply_patches": True,
    "compile_timeout_ms": 30000,
}

AGENT_DEFAULTS: Dict[str, Dict[str, Any]] = {
    "gate_b_agent": GATE_B_DEFAULTS,
    "gate_b_spec_checker": GATE_B_SPEC_CHECKER_DEFAULTS,
    "gate_d_agent": GATE_D_DEFAULTS,
    "idiomatic_agent": IDIOMATIC_DEFAULTS,
    "documentation_agent": DOCUMENTATION_DEFAULTS,
    "consistency_agent": CONSISTENCY_DEFAULTS,
}


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------

def _check_min(section: str, key: str, value: Any, minimum: int) -> None:
    """Raise ConfigValidationError if value < minimum."""
    if not isinstance(value, (int, float)):
        raise ConfigValidationError(
            f"{section}.{key}: expected numeric value, got {type(value).__name__}"
        )
    if value < minimum:
        raise ConfigValidationError(
            f"{section}.{key}: {value} is below minimum {minimum}"
        )


def _check_non_negative(section: str, key: str, value: Any) -> None:
    """Raise ConfigValidationError if value < 0."""
    if not isinstance(value, (int, float)):
        raise ConfigValidationError(
            f"{section}.{key}: expected numeric value, got {type(value).__name__}"
        )
    if value < 0:
        raise ConfigValidationError(
            f"{section}.{key}: {value} is negative"
        )


def _check_range(section: str, key: str, value: Any,
                 low: float, high: float) -> None:
    """Raise ConfigValidationError if value outside [low, high]."""
    if not isinstance(value, (int, float)):
        raise ConfigValidationError(
            f"{section}.{key}: expected numeric value, got {type(value).__name__}"
        )
    if value < low or value > high:
        raise ConfigValidationError(
            f"{section}.{key}: {value} is outside valid range [{low}, {high}]"
        )


# ---------------------------------------------------------------------------
# Per-section validators
# ---------------------------------------------------------------------------

def _validate_gate_b_spec_checker(section: dict) -> None:
    """Validate gate_b_spec_checker configuration section."""
    name = "gate_b_spec_checker"
    if "min_coverage_percentage" in section:
        _check_range(name, "min_coverage_percentage", section["min_coverage_percentage"], 0.0, 100.0)
    if "max_missing_statements" in section:
        _check_non_negative(name, "max_missing_statements", section["max_missing_statements"])
    if "max_repair_iterations" in section:
        _check_non_negative(name, "max_repair_iterations", section["max_repair_iterations"])


def _validate_gate_b(section: dict) -> None:
    """Validate gate_b_agent configuration section."""
    name = "gate_b_agent"

    # Iteration counts: >= 0 (negative is invalid)
    for key in ("simple_max_iterations", "standard_max_iterations",
                "complex_max_iterations"):
        if key in section:
            _check_non_negative(name, key, section[key])

    # Timeouts: >= 1 (zero means immediate abort)
    for key in ("simple_compile_timeout_ms", "standard_compile_timeout_ms",
                "complex_compile_timeout_ms"):
        if key in section:
            _check_min(name, key, section[key], 1)

    # stub_budget: >= 1
    if "stub_budget" in section:
        _check_min(name, "stub_budget", section["stub_budget"], 1)

    if "require_maven_compile" in section and not isinstance(
        section["require_maven_compile"], bool
    ):
        raise ConfigValidationError(f"{name}.require_maven_compile: expected boolean")


def _validate_gate_d(section: dict) -> None:
    """Validate gate_d_agent configuration section."""
    name = "gate_d_agent"

    # max_iterations: >= 1
    if "max_iterations" in section:
        _check_min(name, "max_iterations", section["max_iterations"], 1)

    # compile_timeout_ms: >= 1 (if present)
    if "compile_timeout_ms" in section:
        _check_min(name, "compile_timeout_ms", section["compile_timeout_ms"], 1)


def _validate_idiomatic(section: dict) -> None:
    """Validate idiomatic_agent configuration section."""
    name = "idiomatic_agent"

    if "complexity_threshold" in section:
        _check_min(name, "complexity_threshold", section["complexity_threshold"], 1)

    if "compile_timeout_ms" in section:
        _check_min(name, "compile_timeout_ms", section["compile_timeout_ms"], 1)

    if "large_file_threshold" in section:
        _check_min(name, "large_file_threshold", section["large_file_threshold"], 1)

    if "chunk_size" in section:
        _check_min(name, "chunk_size", section["chunk_size"], 1)


def _validate_documentation(section: dict) -> None:
    """Validate documentation_agent configuration section."""
    name = "documentation_agent"

    if "temperature" in section:
        _check_range(name, "temperature", section["temperature"], 0.0, 1.0)

    if "max_tokens" in section:
        _check_min(name, "max_tokens", section["max_tokens"], 1)


def _validate_consistency(section: dict) -> None:
    """Validate consistency_agent configuration section."""
    name = "consistency_agent"

    min_cohort = section.get("min_cohort_size")
    max_cohort = section.get("max_cohort_size")

    # min_cohort_size: >= 2
    if min_cohort is not None:
        _check_min(name, "min_cohort_size", min_cohort, 2)

    # max_cohort_size: >= min_cohort_size
    if max_cohort is not None:
        effective_min = min_cohort if min_cohort is not None else CONSISTENCY_DEFAULTS["min_cohort_size"]
        if not isinstance(max_cohort, (int, float)):
            raise ConfigValidationError(
                f"{name}.max_cohort_size: expected numeric value, "
                f"got {type(max_cohort).__name__}"
            )
        if max_cohort < effective_min:
            raise ConfigValidationError(
                f"{name}.max_cohort_size: {max_cohort} is less than "
                f"min_cohort_size ({effective_min})"
            )

    if "compile_timeout_ms" in section:
        _check_min(name, "compile_timeout_ms", section["compile_timeout_ms"], 1)


# ---------------------------------------------------------------------------
# Section validator dispatch
# ---------------------------------------------------------------------------

_SECTION_VALIDATORS = {
    "gate_b_agent": _validate_gate_b,
    "gate_b_spec_checker": _validate_gate_b_spec_checker,
    "gate_d_agent": _validate_gate_d,
    "idiomatic_agent": _validate_idiomatic,
    "documentation_agent": _validate_documentation,
    "consistency_agent": _validate_consistency,
}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def validate_agent_config(config: dict) -> dict:
    """Validate all agent configuration sections and return merged config.

    For each known agent section:
      - If the section is missing entirely, use defaults and log a warning.
      - If the section is present, merge with defaults (user values override)
        and validate all values per the Configuration Validation Rules table.

    Returns the fully merged config dict with defaults applied.

    Raises:
        ConfigValidationError: If any value violates its valid range.
    """
    merged: Dict[str, Any] = {}

    for section_name, defaults in AGENT_DEFAULTS.items():
        if section_name not in config:
            logger.warning(
                "Agent config section '%s' missing — using defaults",
                section_name,
            )
            merged[section_name] = dict(defaults)
        else:
            # Merge: defaults first, then user overrides
            section = {**defaults, **config[section_name]}
            # Validate the merged section
            validator = _SECTION_VALIDATORS[section_name]
            validator(section)
            merged[section_name] = section

    return merged
