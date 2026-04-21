"""Gate D routing decision tree (single path selection)."""

from core.gate_d_path import PATH_DEEP_AGENT, PATH_LEGACY_INTEGRATION, resolve_gate_d_routing
from core.runtime_policy import RuntimePolicy


def _cfg(**gen_kw):
    return {"generation": {"gate_d": {"force_legacy": False}, "gate_d_agent": {"enabled": True}}}


def test_deep_when_llm_and_policy():
    pol = RuntimePolicy(
        environment="development",
        allow_llm=True,
        allow_external_dependency_discovery_http=True,
        block_conversion_on_fallback_ir=False,
    )
    d = resolve_gate_d_routing(_cfg(), llm_available=True, runtime_policy=pol)
    assert d.primary_path == PATH_DEEP_AGENT


def test_legacy_when_no_llm():
    d = resolve_gate_d_routing(_cfg(), llm_available=False, runtime_policy=None)
    assert d.primary_path == PATH_LEGACY_INTEGRATION
    assert "LLM" in d.reason


def test_legacy_when_policy_denies_llm():
    pol = RuntimePolicy(
        environment="ci",
        allow_llm=False,
        allow_external_dependency_discovery_http=True,
        block_conversion_on_fallback_ir=False,
    )
    d = resolve_gate_d_routing(_cfg(), llm_available=True, runtime_policy=pol)
    assert d.primary_path == PATH_LEGACY_INTEGRATION
    assert d.policy_allows_llm is False


def test_legacy_force_legacy():
    cfg = {
        "generation": {
            "gate_d": {"force_legacy": True},
            "gate_d_agent": {"enabled": True},
        }
    }
    d = resolve_gate_d_routing(cfg, llm_available=True, runtime_policy=None)
    assert d.primary_path == PATH_LEGACY_INTEGRATION
    assert d.force_legacy is True


def test_legacy_agent_disabled():
    cfg = {"generation": {"gate_d_agent": {"enabled": False}}}
    d = resolve_gate_d_routing(cfg, llm_available=True, runtime_policy=None)
    assert d.primary_path == PATH_LEGACY_INTEGRATION


def test_to_report_dict():
    d = resolve_gate_d_routing(_cfg(), llm_available=True, runtime_policy=None)
    r = d.to_report_dict()
    assert r["decision_tree_version"] == 1
    assert "steps" in r
