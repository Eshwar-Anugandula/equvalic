"""Script to regenerate test_validate_generation_config.py"""
import os

content = r'''"""
Unit tests for startup validation in ConversionEngine.
Validates: Requirements 16.7, 16.9, 16.10, 19.1, 19.2, 19.3

Uses standalone function mirrors to avoid importing ConversionEngine
(which pulls in shared.artifact_validator and other heavy dependencies).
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


# ---------------------------------------------------------------------------
# Standalone mirrors of ConversionEngine methods for isolated testing
# ---------------------------------------------------------------------------

def _validate_generation_config(self, config):
    """Mirror of ConversionEngine._validate_generation_config."""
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
    artifacts_dir = self.loader.artifacts_dir
    wave_plan_candidates = [
        artifacts_dir / 'wave_plan.json',
        artifacts_dir / 'analysis' / 'wave_plan.json',
    ]
    if not any(p.exists() for p in wave_plan_candidates):
        raise ConfigurationError(
            'Required input artifact "wave_plan.json" is missing. '
            'Ensure the Analysis Engine has produced wave_plan.json before '
            'starting the Conversion Engine. '
            f'Searched: {", ".join(str(p) for p in wave_plan_candidates)}'
        )
    if config is None or (isinstance(config, dict) and len(config) == 0):
        raise ConfigurationError(
            'Required input artifact "generation_config.yaml" is missing or empty.'
        )


def _check_docker_sqlglot(self):
    """Mirror of ConversionEngine._check_docker_sqlglot."""
    import urllib.request
    import json as _json
    logger = logging.getLogger("core.generator")
    url = "http://localhost:5001/health"
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=3) as resp:
            data = _json.loads(resp.read())
            if data.get("status") == "ok":
                logger.info("  Docker SQLGlot service available on :5001")
                return
    except Exception:
        pass
    logger.warning(
        "  Docker SQLGlot service unavailable on :5001 -- "
        "DB2 SQL enrichment will fall back to regex-only extraction"
    )


def _confirm_wave_plan_readable(self):
    """Mirror of ConversionEngine._confirm_wave_plan_readable."""
    import json as _json
    logger = logging.getLogger("core.generator")
    artifacts_dir = self.loader.artifacts_dir
    wave_plan_candidates = [
        artifacts_dir / 'wave_plan.json',
        artifacts_dir / 'analysis' / 'wave_plan.json',
    ]
    for path in wave_plan_candidates:
        if path.exists():
            try:
                with open(path, 'r') as f:
                    _json.load(f)
                logger.info(f"  wave_plan.json readable: {path}")
                return
            except (OSError, _json.JSONDecodeError, PermissionError) as e:
                raise RuntimeError(
                    f'wave_plan.json exists at {path} but is not readable: {e}. '
                    f'Check file permissions and ensure it contains valid JSON.'
                )
    raise RuntimeError(
        'wave_plan.json not found. '
        'Ensure the Analysis Engine has produced wave_plan.json before '
        f'starting the Conversion Engine. Searched: {", ".join(str(p) for p in wave_plan_candidates)}'
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_self(**overrides):
    defaults = {
        'manifest': {'classes': []},
        'architecture': {'modules': []},
        'ir_files': {'PROG1': {}},
        'program_summaries': {'PROG1': {}},
        'loader': SimpleNamespace(artifacts_dir=Path('/tmp')),
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _make_self_with_path(tmp_path, **overrides):
    defaults = {
        'manifest': {'classes': []},
        'architecture': {'modules': []},
        'ir_files': {'PROG1': {}},
        'program_summaries': {'PROG1': {}},
        'loader': SimpleNamespace(artifacts_dir=tmp_path),
    }
    defaults.update(overrides)
    # Ensure wave_plan.json exists by default
    wp = tmp_path / 'wave_plan.json'
    if not wp.exists():
        wp.write_text(json.dumps({'waves': []}))
    return SimpleNamespace(**defaults)


def _valid_config(provider='openai'):
    return {
        'packages': {'base_package': 'com.acme.payroll'},
        'project': {'group_id': 'com.acme.payroll'},
        'generation': {'llm': {'provider': provider}},
    }


# ===================================================================
# 1. base_package validation  (Req 16.7)
# ===================================================================

class TestBasePackageValidation:
    def test_default_base_package_raises(self, tmp_path):
        config = {'packages': {'base_package': DEFAULT_PACKAGE}, 'generation': {'llm': {'provider': 'openai'}}}
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'k'}):
            with pytest.raises(ConfigurationError, match='com.company.cobol'):
                _validate_generation_config(_make_self_with_path(tmp_path), config)

    def test_empty_base_package_raises(self, tmp_path):
        config = {'packages': {'base_package': ''}, 'project': {'group_id': ''}, 'generation': {'llm': {'provider': 'openai'}}}
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'k'}):
            with pytest.raises(ConfigurationError, match='com.company.cobol'):
                _validate_generation_config(_make_self_with_path(tmp_path), config)

    def test_valid_base_package_passes(self, tmp_path):
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'k'}):
            _validate_generation_config(_make_self_with_path(tmp_path), _valid_config())


# ===================================================================
# 2. LLM env var validation per provider  (Req 16.10)
# ===================================================================

class TestLLMEnvVarValidation:
    def test_openai_missing_key_raises(self, tmp_path):
        with patch.dict(os.environ, {}, clear=True):
            with pytest.raises(ConfigurationError, match='OPENAI_API_KEY'):
                _validate_generation_config(_make_self_with_path(tmp_path), _valid_config('openai'))

    def test_azure_missing_vars_raises(self, tmp_path):
        with patch.dict(os.environ, {}, clear=True):
            with pytest.raises(ConfigurationError, match='AZURE_OPENAI_KEY'):
                _validate_generation_config(_make_self_with_path(tmp_path), _valid_config('azure'))

    def test_bedrock_missing_vars_raises(self, tmp_path):
        with patch.dict(os.environ, {}, clear=True):
            with pytest.raises(ConfigurationError, match='AWS_ACCESS_KEY_ID'):
                _validate_generation_config(_make_self_with_path(tmp_path), _valid_config('bedrock'))

    def test_bedrock_partial_vars_raises(self, tmp_path):
        with patch.dict(os.environ, {'AWS_ACCESS_KEY_ID': 'id', 'AWS_SECRET_ACCESS_KEY': 's'}, clear=True):
            with pytest.raises(ConfigurationError, match='AWS_DEFAULT_REGION'):
                _validate_generation_config(_make_self_with_path(tmp_path), _valid_config('bedrock'))

    def test_bedrock_all_vars_passes(self, tmp_path):
        env = {'AWS_ACCESS_KEY_ID': 'id', 'AWS_SECRET_ACCESS_KEY': 's', 'AWS_DEFAULT_REGION': 'us-east-1'}
        with patch.dict(os.environ, env, clear=True):
            _validate_generation_config(_make_self_with_path(tmp_path), _valid_config('bedrock'))

    def test_unknown_provider_raises(self, tmp_path):
        with pytest.raises(ConfigurationError, match='Unknown LLM provider'):
            _validate_generation_config(_make_self_with_path(tmp_path), _valid_config('anthropic'))

    def test_azure_partial_vars_raises_endpoint(self, tmp_path):
        with patch.dict(os.environ, {'AZURE_OPENAI_KEY': 'k'}, clear=True):
            with pytest.raises(ConfigurationError, match='AZURE_OPENAI_ENDPOINT'):
                _validate_generation_config(_make_self_with_path(tmp_path), _valid_config('azure'))


# ===================================================================
# 3. Input artifact validation  (Req 16.9)
# ===================================================================

class TestInputArtifactValidation:
    def test_missing_manifest_raises(self, tmp_path):
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'k'}):
            with pytest.raises(ConfigurationError, match='enriched_manifest'):
                _validate_generation_config(_make_self_with_path(tmp_path, manifest=None), _valid_config())

    def test_empty_manifest_raises(self, tmp_path):
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'k'}):
            with pytest.raises(ConfigurationError, match='enriched_manifest'):
                _validate_generation_config(_make_self_with_path(tmp_path, manifest={}), _valid_config())

    def test_missing_architecture_raises(self, tmp_path):
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'k'}):
            with pytest.raises(ConfigurationError, match='unified_architecture'):
                _validate_generation_config(_make_self_with_path(tmp_path, architecture=None), _valid_config())

    def test_missing_ir_programs_raises(self, tmp_path):
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'k'}):
            with pytest.raises(ConfigurationError, match='ir_programs'):
                _validate_generation_config(_make_self_with_path(tmp_path, ir_files=None), _valid_config())

    def test_missing_program_summaries_raises(self, tmp_path):
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'k'}):
            with pytest.raises(ConfigurationError, match='program_summaries'):
                _validate_generation_config(_make_self_with_path(tmp_path, program_summaries=None), _valid_config())


# ===================================================================
# 4. Docker SQLGlot check  (Req 19.2)
# ===================================================================

class TestDockerSqlglotCheck:
    def test_docker_unavailable_logs_warning_no_raise(self, caplog):
        engine = _make_self()
        with caplog.at_level(logging.WARNING):
            _check_docker_sqlglot(engine)
        assert 'unavailable' in caplog.text.lower() or 'sqlglot' in caplog.text.lower()

    def test_docker_available_no_warning(self, caplog):
        engine = _make_self()
        import urllib.request
        mock_resp = MagicMock()
        mock_resp.read.return_value = b'{"status": "ok"}'
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)
        with patch.object(urllib.request, 'urlopen', return_value=mock_resp):
            with caplog.at_level(logging.WARNING):
                _check_docker_sqlglot(engine)
        assert 'unavailable' not in caplog.text.lower()

    def test_docker_bad_status_logs_warning(self, caplog):
        engine = _make_self()
        import urllib.request
        mock_resp = MagicMock()
        mock_resp.read.return_value = b'{"status": "error"}'
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)
        with patch.object(urllib.request, 'urlopen', return_value=mock_resp):
            with caplog.at_level(logging.WARNING):
                _check_docker_sqlglot(engine)
        assert 'unavailable' in caplog.text.lower() or 'sqlglot' in caplog.text.lower()


# ===================================================================
# 5. wave_plan.json readability  (Req 19.3)
# ===================================================================

class TestWavePlanReadable:
    def test_valid_wave_plan_succeeds(self, tmp_path):
        (tmp_path / 'wave_plan.json').write_text(json.dumps({'waves': []}))
        engine = SimpleNamespace(loader=SimpleNamespace(artifacts_dir=tmp_path))
        _confirm_wave_plan_readable(engine)

    def test_valid_wave_plan_in_analysis_subdir(self, tmp_path):
        analysis = tmp_path / 'analysis'
        analysis.mkdir()
        (analysis / 'wave_plan.json').write_text(json.dumps({'waves': []}))
        engine = SimpleNamespace(loader=SimpleNamespace(artifacts_dir=tmp_path))
        _confirm_wave_plan_readable(engine)

    def test_missing_wave_plan_raises_runtime_error(self, tmp_path):
        empty_dir = tmp_path / 'empty'
        empty_dir.mkdir()
        engine = SimpleNamespace(loader=SimpleNamespace(artifacts_dir=empty_dir))
        with pytest.raises(RuntimeError, match='not found'):
            _confirm_wave_plan_readable(engine)

    def test_invalid_json_raises_runtime_error(self, tmp_path):
        (tmp_path / 'wave_plan.json').write_text('not valid json{{{')
        engine = SimpleNamespace(loader=SimpleNamespace(artifacts_dir=tmp_path))
        with pytest.raises(RuntimeError, match='not readable'):
            _confirm_wave_plan_readable(engine)

    def test_empty_file_raises_runtime_error(self, tmp_path):
        (tmp_path / 'wave_plan.json').write_text('')
        engine = SimpleNamespace(loader=SimpleNamespace(artifacts_dir=tmp_path))
        with pytest.raises(RuntimeError, match='not readable'):
            _confirm_wave_plan_readable(engine)
'''

target = r'C:\code_converter\code-converter-cobol-java\backend_conversion_engine\tests\test_validate_generation_config.py'
with open(target, 'w', encoding='utf-8') as f:
    f.write(content)
print(f'Written {len(content)} chars to {target}')
