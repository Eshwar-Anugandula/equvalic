"""
Resolve Gate C settings from ``generation_config.yaml``.

Three related concepts (see ``ARCHITECTURE.md`` in the backend package):

1. **IR type consistency** — ``core/type_consistency_engine.py`` (pre-generation).
2. **Phase 8 light pass** — ``run_post_generation_type_consistency`` (regex-style fixes).
3. **Full Gate C engine** — ``AutomaticTypeConsistencyEngine.ensure_compilation_success``
   (compile loop + convergence). Optional in Phase 8 via ``generation.gate_c.full_engine_in_phase8``;
   always used inside ``GateDIntegration`` when that path runs.

``maven_preference`` for Gate C defaults to ``generation.compilation.maven_preference``
so fast classpath resolution and Maven compiles align with Gate D.
"""

from __future__ import annotations

from typing import Any, Dict, Optional


def resolve_maven_preference_for_gate_c(config: Optional[Dict[str, Any]]) -> Optional[str]:
    """Return Maven backend preference for Gate C / ErrorClassifier / fast javac.

    Order: ``generation.gate_c.maven_preference`` if set, else
    ``generation.compilation.maven_preference``.  ``None`` means
    ``docker_maven.check_maven_available`` uses env / default ``auto``.
    """
    if not config:
        return None
    gen = config.get("generation") or {}
    gc = gen.get("gate_c") or {}
    raw = gc.get("maven_preference")
    if raw is not None and str(raw).strip() != "":
        return str(raw).strip().lower()
    comp = gen.get("compilation") or {}
    pref = comp.get("maven_preference")
    if pref is not None and str(pref).strip() != "":
        return str(pref).strip().lower()
    return None


def resolve_gate_c_engine_options(config: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Kwargs for ``AutomaticTypeConsistencyEngine`` from generation config.

    Keys: ``max_fix_iterations`` (int, default 5), ``maven_preference`` (optional str).
    """
    out: Dict[str, Any] = {"max_fix_iterations": 5, "maven_preference": None}
    if not config:
        return out
    gen = config.get("generation") or {}
    gc = gen.get("gate_c") or {}
    if "max_fix_iterations" in gc:
        try:
            out["max_fix_iterations"] = max(1, int(gc["max_fix_iterations"]))
        except (TypeError, ValueError):
            pass
    out["maven_preference"] = resolve_maven_preference_for_gate_c(config)
    return out


def full_gate_c_engine_enabled(config: Optional[Dict[str, Any]]) -> bool:
    """True if Phase 8 should run ``ensure_compilation_success`` after the light pass."""
    if not config:
        return False
    gen = config.get("generation") or {}
    gc = gen.get("gate_c") or {}
    return bool(gc.get("full_engine_in_phase8", False))


def gate_c_result_for_stop_ship(
    gate_c_phase8_report: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Build the dict consumed by ``batch_conversion_orchestrator._check_stop_ship_issues``.

    Surfaces Phase 8 honesty: ``compilation_errors`` are populated only when the full
    Gate C engine ran in Phase 8 and returned errors; otherwise the list is empty
    (final compile state is still reflected after Gate D in the project).
    """
    if not gate_c_phase8_report:
        return {
            "compilation_errors": [],
            "gate_c_phase8": None,
        }
    full = gate_c_phase8_report.get("full_engine_result") or {}
    errors = list(full.get("compilation_errors") or [])
    return {
        "compilation_errors": errors,
        "gate_c_phase8": gate_c_phase8_report,
    }
