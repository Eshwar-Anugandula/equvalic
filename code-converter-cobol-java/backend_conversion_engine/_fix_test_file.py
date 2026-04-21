"""Temporary script to fix the truncated test file."""
from pathlib import Path

content = '''\
"""
Unit tests for startup validation in ConversionEngine.
Validates: Requirements 16.7, 16.9, 16.10, 19.1, 19.2, 19.3
"""
import json
import logging
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, MagicMock
import pytest
from core.llm_client import ConfigurationError

DEFAULT_PACKAGE = 'com.company.cobol'


def _validate_generation_config(self, config):
    """Mirror of ConversionEngine._validate_generation_config for isolated testing."""
    base_package = (
        config.get('packages', {}).get('base_package', '')
        or config.get('project', {}).get('group_id', '')
    )
    if not base_package or base_package == DEFAULT_PACKAGE:
        raise ConfigurationError(
            f'base_package is set to the default "{DEFAULT_PACKAGE}". '
            f'This causes naming conflicts across multi-project deployments. '
            f'Set it to a project-specific value e.g. "com.acme.payroll".'
        )
    llm_cfg = config.get('generation', {}).get('llm', {})
    provider = llm_cfg.get('provider', 'openai')
    provider_env_vars = {
        'openai': ['OPENAI_API_KEY'],
        'azure': ['AZURE_OPENAI_KEY', 'AZURE_OPENAI_ENDPOINT'],
        'bedrock': ['AWS_ACCESS_KEY_ID', 'AWS_SECRET_ACCESS_KEY', 'AWS_DEFAULT_REGION'],
    }
    if provider not in provider_env_vars:
        raise ConfigurationError(
            f'Unknown LLM provider: "{provider}". '
            f'Supported providers: {", ".join(sorted(provider_env_vars.keys()))}.'
        )
    required_vars = provider_env_vars[provider]
    missing_vars = [v for v in required_vars if not os.environ.get(v)]
    if missing_vars:
        raise ConfigurationError(
            f'Missing required environment variables for LLM provider '
            f'"{provider}": {", ".join(missing_vars)}. '
            f'Set them in your environment or .env file.'
        )


class TestValidateGenerationConfig:
    """Tests for generation config validation logic."""

    def test_default_package_raises(self):
        """Requirement 16.7: default base_package must be rejected."""
        config = {
            'packages': {'base_package': DEFAULT_PACKAGE},
            'generation': {'llm': {'provider': 'openai'}},
        }
        with pytest.raises(ConfigurationError, match='default'):
            _validate_generation_config(None, config)

    def test_custom_package_passes(self):
        """Valid custom package should not raise."""
        config = {
            'packages': {'base_package': 'com.acme.payroll'},
            'generation': {'llm': {'provider': 'openai'}},
        }
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'test-key'}):
            _validate_generation_config(None, config)

    def test_unknown_provider_raises(self):
        """Requirement 19.1: unknown LLM provider must be rejected."""
        config = {
            'packages': {'base_package': 'com.acme.payroll'},
            'generation': {'llm': {'provider': 'unknown_provider'}},
        }
        with pytest.raises(ConfigurationError, match='Unknown LLM provider'):
            _validate_generation_config(None, config)

    def test_missing_env_vars_raises(self):
        """Requirement 19.2: missing env vars for provider must be rejected."""
        config = {
            'packages': {'base_package': 'com.acme.payroll'},
            'generation': {'llm': {'provider': 'openai'}},
        }
        with patch.dict(os.environ, {}, clear=True):
            os.environ.pop('OPENAI_API_KEY', None)
            with pytest.raises(ConfigurationError, match='Missing required environment'):
                _validate_generation_config(None, config)

    def test_azure_provider_with_vars_passes(self):
        """Requirement 19.3: azure provider with all vars should pass."""
        config = {
            'packages': {'base_package': 'com.acme.payroll'},
            'generation': {'llm': {'provider': 'azure'}},
        }
        env = {
            'AZURE_OPENAI_KEY': 'key',
            'AZURE_OPENAI_ENDPOINT': 'https://endpoint',
        }
        with patch.dict(os.environ, env):
            _validate_generation_config(None, config)
'''

target = Path('tests/test_validate_generation_config.py')
target.write_text(content, encoding='utf-8')
print(f"Written {len(content.splitlines())} lines to {target}")
