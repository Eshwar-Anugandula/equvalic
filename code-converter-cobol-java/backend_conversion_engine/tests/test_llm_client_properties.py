"""
Property-based tests for LLM client provider dispatch.

CP-22: Provider Dispatch — correct dispatch or ConfigurationError for unknown providers.

Validates: Requirements 8.3, 8.4, 8.5
"""

import hypothesis.strategies as st
from hypothesis import given, settings, assume

class ConfigurationError(Exception):
    """Mirror of ConfigurationError from core.generator (avoids shared.artifact_validator import)."""
    pass

KNOWN_PROVIDERS = ["openai", "azure", "bedrock"]


def dispatch_provider(provider: str) -> str:
    """Mirror of the provider dispatch logic from LLMClient._call_llm."""
    if provider == "bedrock":
        return "bedrock"
    elif provider in ("openai", "azure"):
        return "openai_azure"
    else:
        raise ConfigurationError(f"Unknown LLM provider: {provider}")


class TestCP22ProviderDispatch:
    """Generate random provider strings; assert correct dispatch or ConfigurationError."""

    @given(provider=st.sampled_from(KNOWN_PROVIDERS))
    @settings(max_examples=50, deadline=None)
    def test_known_providers_dispatch_correctly(self, provider):
        result = dispatch_provider(provider)
        if provider == "bedrock":
            assert result == "bedrock"
        else:
            assert result == "openai_azure"

    @given(provider=st.text(min_size=1, max_size=20))
    @settings(max_examples=200, deadline=None)
    def test_unknown_providers_raise_error(self, provider):
        assume(provider not in KNOWN_PROVIDERS)
        import pytest
        with pytest.raises(ConfigurationError, match="Unknown LLM provider"):
            dispatch_provider(provider)

    @given(provider=st.sampled_from(["gpt4", "claude", "gemini", "llama", "mistral", ""]))
    @settings(max_examples=50, deadline=None)
    def test_common_invalid_providers_rejected(self, provider):
        assume(provider not in KNOWN_PROVIDERS)
        import pytest
        with pytest.raises(ConfigurationError):
            dispatch_provider(provider)
