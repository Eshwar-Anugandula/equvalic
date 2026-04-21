"""
Central runtime policy: environment-aware allow/deny for LLM, HTTP discovery, and bad IR.

Inspired by operational "policy layer" patterns — keeps decisions in one place with
explicit reasons for logs and conversion_report.json (no scattered env checks).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional, Tuple


def detect_runtime_environment() -> str:
    """Return a coarse label: ci, test, production, or development."""
    if os.environ.get("CI", "").lower() in ("1", "true", "yes"):
        return "ci"
    if os.environ.get("GITHUB_ACTIONS", "").lower() in ("1", "true", "yes"):
        return "ci"
    if os.environ.get("GITLAB_CI", "").lower() in ("1", "true", "yes"):
        return "ci"
    if os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("PYTEST_VERSION"):
        return "test"
    dep = (os.environ.get("DEPLOYMENT_ENV") or os.environ.get("ENV") or "").strip().lower()
    if dep in ("prod", "production"):
        return "production"
    return "development"


def _env_bool(name: str) -> Optional[bool]:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return None
    return raw.lower() in ("1", "true", "yes", "on")


def _merge_ci_overrides(
    base: Mapping[str, Any], environment: str
) -> Dict[str, Any]:
    out = dict(base)
    if environment == "ci" and isinstance(base.get("ci"), dict):
        for k, v in base["ci"].items():
            if k != "ci":
                out[k] = v
    return out


@dataclass(frozen=True)
class RuntimePolicy:
    """Immutable policy snapshot for one ConversionEngine / orchestrator run."""

    environment: str
    allow_llm: bool
    allow_external_dependency_discovery_http: bool
    block_conversion_on_fallback_ir: bool

    def allows_llm(self) -> Tuple[bool, str]:
        if self.allow_llm:
            return True, "runtime_policy.allow_llm"
        return False, "runtime_policy denies LLM (set generation.runtime_policy.allow_llm or unset CI override)"

    def allows_http_dependency_graph(self) -> Tuple[bool, str]:
        if self.allow_external_dependency_discovery_http:
            return True, "runtime_policy.allow_external_dependency_discovery_http"
        return (
            False,
            "runtime_policy denies HTTP dependency-graph fetch (air-gapped / CI)",
        )

    def blocks_fallback_ir_conversion(self) -> Tuple[bool, str]:
        if self.block_conversion_on_fallback_ir:
            return True, "runtime_policy.block_conversion_on_fallback_ir"
        return False, "fallback IR allowed (policy does not block)"

    def to_public_dict(self) -> Dict[str, Any]:
        """Safe to embed in conversion_report.json (no secrets)."""
        return {
            "environment": self.environment,
            "allow_llm": self.allow_llm,
            "allow_external_dependency_discovery_http": self.allow_external_dependency_discovery_http,
            "block_conversion_on_fallback_ir": self.block_conversion_on_fallback_ir,
        }


def load_runtime_policy(config: Mapping[str, Any]) -> RuntimePolicy:
    """
    Load from ``generation.runtime_policy`` with optional ``ci:`` nested overrides,
    then environment variables (highest precedence):

    - RUNTIME_POLICY_ALLOW_LLM
    - RUNTIME_POLICY_ALLOW_DEP_HTTP
    - RUNTIME_POLICY_BLOCK_FALLBACK_IR
    """
    gen = config.get("generation") or {}
    raw: Dict[str, Any] = dict(gen.get("runtime_policy") or {})
    env_label = detect_runtime_environment()
    raw = _merge_ci_overrides(raw, env_label)

    allow_llm = bool(raw.get("allow_llm", True))
    allow_http = bool(raw.get("allow_external_dependency_discovery_http", True))
    block_fb = bool(raw.get("block_conversion_on_fallback_ir", False))

    eb = _env_bool("RUNTIME_POLICY_ALLOW_LLM")
    if eb is not None:
        allow_llm = eb
    eb = _env_bool("RUNTIME_POLICY_ALLOW_DEP_HTTP")
    if eb is not None:
        allow_http = eb
    eb = _env_bool("RUNTIME_POLICY_BLOCK_FALLBACK_IR")
    if eb is not None:
        block_fb = eb

    return RuntimePolicy(
        environment=env_label,
        allow_llm=allow_llm,
        allow_external_dependency_discovery_http=allow_http,
        block_conversion_on_fallback_ir=block_fb,
    )
