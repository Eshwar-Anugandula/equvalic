"""Runtime policy loading and environment merge."""

from core.runtime_policy import (
    detect_runtime_environment,
    load_runtime_policy,
)


def test_load_defaults():
    p = load_runtime_policy({"generation": {"runtime_policy": {}}})
    assert p.allow_llm is True
    assert p.allow_external_dependency_discovery_http is True
    assert p.block_conversion_on_fallback_ir is False


def test_ci_nested_merge(monkeypatch):
    monkeypatch.setenv("CI", "true")
    p = load_runtime_policy(
        {
            "generation": {
                "runtime_policy": {
                    "allow_llm": True,
                    "ci": {"allow_llm": False},
                }
            }
        }
    )
    assert detect_runtime_environment() == "ci"
    assert p.allow_llm is False


def test_env_override_llm(monkeypatch):
    monkeypatch.setenv("RUNTIME_POLICY_ALLOW_LLM", "false")
    p = load_runtime_policy({"generation": {"runtime_policy": {"allow_llm": True}}})
    assert p.allow_llm is False


def test_allows_http_reason():
    p = load_runtime_policy(
        {
            "generation": {
                "runtime_policy": {"allow_external_dependency_discovery_http": False}
            }
        }
    )
    ok, reason = p.allows_http_dependency_graph()
    assert ok is False
    assert "denies HTTP" in reason
