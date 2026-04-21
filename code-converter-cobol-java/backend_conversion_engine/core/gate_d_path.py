"""
Gate D routing — single documented decision tree for which implementation runs.

There are two production implementations:

1. **deep_agent** — ``GateDDeepAgent`` (LangGraph observe→plan→act, IR-grounded).
2. **legacy_integration** — ``GateDIntegration`` (LLM Governor + multi-phase Maven loop).

A third mode is **outside** this module: when ``generation.gate_d.enabled`` is false,
Phase 9 uses **basic_healing_only** (Maven compile + ``PostCompilationHealingModule`` only).

Decision tree (primary path for a normal run where ``gate_d`` is initialized)
================================================================================

1. If ``generation.gate_d.force_legacy`` is true → **legacy_integration**
   (debug / A-B tests; skips Deep Agent entirely).

2. Else if ``generation.gate_d_agent.enabled`` is false → **legacy_integration**
   (Deep Agent not selected in config).

3. Else if no LLM client (``llm_available`` is false) → **legacy_integration**
   (Deep Agent requires an LLM).

4. Else if ``runtime_policy.allows_llm()`` is false → **legacy_integration**
   (policy disables LLM; same engine as config-on but without burning tokens).

5. Else → **deep_agent** (preferred path).

Runtime fallbacks (handled in ``ConversionEngine``, not here)
============================================================

- **deep_agent** raises before legacy → run **legacy_integration** (same tree as step 2–4
  but Deep Agent already failed; see logs ``fallback_to_legacy``).

- **legacy_integration** leaves compile errors → **basic_healing** (Maven loop in generator).

- **Maven unavailable** → Gate D integration aborts compile-healing early (see
  ``gate_d_integration`` / logs).

This module only decides the **first** Gate D implementation to attempt.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Mapping, Optional

# Canonical path names (stable in conversion_report.json)
PATH_DEEP_AGENT = "deep_agent"
PATH_LEGACY_INTEGRATION = "legacy_integration"


@dataclass
class GateDRoutingDecision:
    """Result of :func:`resolve_gate_d_routing`."""

    primary_path: str
    reason: str
    steps: List[str] = field(default_factory=list)
    gate_d_agent_config_enabled: bool = False
    llm_available: bool = False
    policy_allows_llm: bool = True
    policy_llm_reason: str = ""
    force_legacy: bool = False

    def to_report_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["decision_tree_version"] = 1
        return d


def resolve_gate_d_routing(
    config: Mapping[str, Any],
    *,
    llm_available: bool,
    runtime_policy: Optional[Any] = None,
) -> GateDRoutingDecision:
    """
    Decide which Gate D **primary** path to run (Deep Agent vs legacy integration).

    Args:
        config: Full generation config (same root as ``generation_config.yaml``).
        llm_available: Whether ``ConversionEngine`` has a non-None LLM client.
        runtime_policy: Optional :class:`core.runtime_policy.RuntimePolicy`;
            if None, policy is treated as allowing LLM.
    """
    gen = config.get("generation") or {}
    gd = gen.get("gate_d") or {}
    gda = gen.get("gate_d_agent") or {}

    steps: List[str] = []
    agent_enabled = bool(gda.get("enabled", False))
    force_legacy = bool(gd.get("force_legacy", False))

    policy_allows = True
    policy_reason = ""
    if runtime_policy is not None:
        policy_allows, policy_reason = runtime_policy.allows_llm()

    steps.append("start")

    if force_legacy:
        steps.append("gate_d.force_legacy -> legacy_integration")
        return GateDRoutingDecision(
            primary_path=PATH_LEGACY_INTEGRATION,
            reason="generation.gate_d.force_legacy is true (Deep Agent skipped)",
            steps=steps,
            gate_d_agent_config_enabled=agent_enabled,
            llm_available=llm_available,
            policy_allows_llm=policy_allows,
            policy_llm_reason=policy_reason,
            force_legacy=True,
        )

    if not agent_enabled:
        steps.append("gate_d_agent.enabled false -> legacy_integration")
        return GateDRoutingDecision(
            primary_path=PATH_LEGACY_INTEGRATION,
            reason="generation.gate_d_agent.enabled is false",
            steps=steps,
            gate_d_agent_config_enabled=False,
            llm_available=llm_available,
            policy_allows_llm=policy_allows,
            policy_llm_reason=policy_reason,
            force_legacy=False,
        )

    if not llm_available:
        steps.append("no LLM client -> legacy_integration")
        return GateDRoutingDecision(
            primary_path=PATH_LEGACY_INTEGRATION,
            reason="gate_d_agent.enabled but LLM client unavailable",
            steps=steps,
            gate_d_agent_config_enabled=True,
            llm_available=False,
            policy_allows_llm=policy_allows,
            policy_llm_reason=policy_reason,
            force_legacy=False,
        )

    if not policy_allows:
        steps.append("runtime_policy denies LLM -> legacy_integration")
        return GateDRoutingDecision(
            primary_path=PATH_LEGACY_INTEGRATION,
            reason=f"runtime policy denies LLM ({policy_reason})",
            steps=steps,
            gate_d_agent_config_enabled=True,
            llm_available=True,
            policy_allows_llm=False,
            policy_llm_reason=policy_reason,
            force_legacy=False,
        )

    steps.append("gate_d_agent + LLM + policy -> deep_agent")
    return GateDRoutingDecision(
        primary_path=PATH_DEEP_AGENT,
        reason="gate_d_agent enabled with LLM and policy allows LLM",
        steps=steps,
        gate_d_agent_config_enabled=True,
        llm_available=True,
        policy_allows_llm=True,
        policy_llm_reason=policy_reason,
        force_legacy=False,
    )
