"""Gate D budget loader (single source for legacy healing loop)."""

from core.gate_d_budget import load_gate_d_budget


def test_defaults():
    b = load_gate_d_budget({})
    assert b["max_iterations"] == 5
    assert b["max_healing_time_seconds"] == 300
    assert b["max_llm_attempts_per_error"] == 4
    assert b["circuit_breaker_threshold"] == 3


def test_yaml_merge():
    cfg = {
        "generation": {
            "gate_d": {
                "max_iterations": 12,
                "max_healing_time_seconds": 120,
                "max_llm_attempts_per_error": 2,
            },
            "compilation": {"healing_circuit_breaker_failures": 5},
        }
    }
    b = load_gate_d_budget(cfg)
    assert b["max_iterations"] == 12
    assert b["max_healing_time_seconds"] == 120
    assert b["max_llm_attempts_per_error"] == 2
    assert b["circuit_breaker_threshold"] == 5
