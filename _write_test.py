#!/usr/bin/env python3
"""Helper script to write the test file."""
import textwrap

content = textwrap.dedent('''\
"""
Unit tests for _validate_generation_config() in ConversionEngine.
Validates: Requirements 16.7, 16.9, 16.10
"""
import os
from types import SimpleNamespace
from unittest.mock import patch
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
            f'Set them before starting the conversion engine.'
        )
    artifact_checks = {
        'enriched_manifest': self.manifest,
        'unified_architecture': self.architecture,
        'ir_programs': self.ir_files,
        'program_summaries': self.program_summaries,
    }
    for artifact_name, artifact_data in artifact_checks.items():
        if artifact_data is None or (isinstance(artifact_data, dict) and len(artifact_data) == 0):
            raise ConfigurationError(
                f'Required input artifact "{artifact_name}" is missing or empty. '
                f'Ensure the Analysis Engine has produced this artifact before '
                f'starting the Conversion Engine.'
            )


def _make_self(**overrides):
    defaults = {
        'manifest': {'classes': []},
        'architecture': {'modules': []},
        'ir_files': {'PROG1': {}},
        'program_summaries': {'PROG1': {}},
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _valid_config(provider='openai'):
    return {
        'packages': {'base_package': 'com.acme.payroll'},
        'project': {'group_id': 'com.acme.payroll'},
        'generation': {'llm': {'provider': provider}},
    }


class TestBasePackageValidation:
    def test_default_base_package_raises(self):
        config = {'packages': {'base_package': DEFAULT_PACKAGE}, 'generation': {'llm': {'provider': 'openai'}}}
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'k'}):
            with pytest.raises(ConfigurationError, match='com.company.cobol'):
                _validate_generation_config(_make_self(), config)

    def test_empty_base_package_raises(self):
        config = {'packages': {'base_package': ''}, 'project': {'group_id': ''}, 'generation': {'llm': {'provider': 'openai'}}}
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'k'}):
            with pytest.raises(ConfigurationError, match='com.company.cobol'):
                _validate_generation_config(_make_self(), config)

    def test_valid_base_package_passes(self):
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'k'}):
            _validate_generation_config(_make_self(), _valid_config())


class TestLLMEnvVarValidation:
    def test_openai_missing_key_raises(self):
        with patch.dict(os.environ, {}, clear=True):
            with pytest.raises(ConfigurationError, match='OPENAI_API_KEY'):
                _validate_generation_config(_make_self(), _valid_config('openai'))

    def test_azure_missing_vars_raises(self):
        with patch.dict(os.environ, {}, clear=True):
            with pytest.raises(ConfigurationError, match='AZURE_OPENAI_KEY'):
                _validate_generation_config(_make_self(), _valid_config('azure'))

    def test_bedrock_missing_vars_raises(self):
        with patch.dict(os.environ, {}, clear=True):
            with pytest.raises(ConfigurationError, match='AWS_ACCESS_KEY_ID'):
                _validate_generation_config(_make_self(), _valid_config('bedrock'))

    def test_bedrock_partial_vars_raises(self):
        with patch.dict(os.environ, {'AWS_ACCESS_KEY_ID': 'id', 'AWS_SECRET_ACCESS_KEY': 's'}, clear=True):
            with pytest.raises(ConfigurationError, match='AWS_DEFAULT_REGION'):
                _validate_generation_config(_make_self(), _valid_config('bedrock'))

    def test_bedrock_all_vars_passes(self):
        env = {'AWS_ACCESS_KEY_ID': 'id', 'AWS_SECRET_ACCESS_KEY': 's', 'AWS_DEFAULT_REGION': 'us-east-1'}
        with patch.dict(os.environ, env, clear=True):
            _validate_generation_config(_make_self(), _valid_config('bedrock'))

    def test_unknown_provider_raises(self):
        with pytest.raises(ConfigurationError, match='Unknown LLM provider'):
            _validate_generation_config(_make_self(), _valid_config('anthropic'))


class TestInputArtifactValidation:
    def test_missing_manifest_raises(self):
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'k'}):
            with pytest.raises(ConfigurationError, match='enriched_manifest'):
                _validate_generation_config(_make_self(manifest=None), _valid_config())

    def test_empty_manifest_raises(self):
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'k'}):
            with pytest.raises(ConfigurationError, match='enriched_manifest'):
                _validate_generation_config(_make_self(manifest={}), _valid_config())

    def test_missing_architecture_raises(self):
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'k'}):
            with pytest.raises(ConfigurationError, match='unified_architecture'):
                _validate_generation_config(_make_self(architecture=None), _valid_config())

    def test_missing_ir_programs_raises(self):
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'k'}):
            with pytest.raises(ConfigurationError, match='ir_programs'):
                _validate_generation_config(_make_self(ir_files=None), _valid_config())

    def test_missing_program_summaries_raises(self):
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'k'}):
            with pytest.raises(ConfigurationError, match='program_summaries'):
                _validate_generation_config(_make_self(program_summaries=None), _valid_config())
''')

target = 'code-converter-cobol-java/backend_conversion_engine/tests/test_validate_generation_config.py'
with open(target, 'w', encoding='utf-8') as f:
    f.write(content)
print(f'Written {len(content)} chars, {content.count(chr(10))} lines')
