"""
Single source of truth for Gate D iteration/time/circuit-breaker budgets.

Values come from ``generation.gate_d`` and ``generation.compilation`` (circuit breaker).
"""

from __future__ import annotations

from typing import Any, Dict, Mapping


def load_gate_d_budget(config: Mapping[str, Any]) -> Dict[str, Any]:
    """
    Load healing budgets for the legacy Gate D integration loop and LLM Governor.

    Keys:
      - max_iterations: outer healing loop cap
      - max_healing_time_seconds: wall-clock cap for Phase 3 healing
      - max_llm_attempts_per_error: passed to GateDLLMGovernor
      - circuit_breaker_threshold: skip repeated identical errors (from compilation.*)

    When ``retry_config_overrides.json`` exists in the output directory
    (written by the retry orchestrator), its ``gate_d`` values take
    precedence over the static config.
    """
    gen = config.get("generation") or {}
    gd = gen.get("gate_d") or {}
    comp = gen.get("compilation") or {}

    budget = {
        "max_iterations": int(gd.get("max_iterations", 5)),
        "max_healing_time_seconds": int(gd.get("max_healing_time_seconds", 300)),
        "max_llm_attempts_per_error": int(gd.get("max_llm_attempts_per_error", 4)),
        "circuit_breaker_threshold": int(
            comp.get("healing_circuit_breaker_failures", 3)
        ),
    }

    # §1.3 — Apply retry overrides when present
    import os, json as _json
    from pathlib import Path as _Path
    output_dir = os.environ.get("CONVERSION_OUTPUT_DIR", "")
    if output_dir:
        overrides_path = _Path(output_dir) / "retry_config_overrides.json"
        if overrides_path.is_file():
            try:
                overrides = _json.loads(overrides_path.read_text(encoding="utf-8"))
                gd_overrides = overrides.get("gate_d") or {}
                if "max_iterations" in gd_overrides:
                    budget["max_iterations"] = int(gd_overrides["max_iterations"])
                if "circuit_breaker_threshold" in gd_overrides:
                    budget["circuit_breaker_threshold"] = int(
                        gd_overrides["circuit_breaker_threshold"]
                    )
            except Exception:
                pass  # best-effort

    return budget
