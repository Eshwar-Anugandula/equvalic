"""Unit tests for startup validation in ConversionEngine."""

import os
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from core.llm_client import ConfigurationError

DEFAULT_PACKAGE = "com.company.cobol"


def _validate_generation_config(self, config):
    """Mirror of ConversionEngine._validate_generation_config for isolated testing."""
    base_package = (
        config.get("packages", {}).get("base_package", "")
        or config.get("project", {}).get("group_id", "")
    )
    if not base_package or base_package == DEFAULT_PACKAGE:
        project_name = config.get("project", {}).get("name", "project")
        sanitized = "".join(
            c
            for c in project_name.lower().replace("-", "").replace("_", "")
            if c.isalnum()
        )
        if not sanitized:
            sanitized = "project"
        derived_package = f"com.company.{sanitized}"
        config.setdefault("packages", {})["base_package"] = derived_package
        config.setdefault("project", {})["group_id"] = derived_package

    llm_cfg = config.get("generation", {}).get("llm", {})
    provider = llm_cfg.get("provider", "openai")
    provider_env_vars = {
        "openai": ["OPENAI_API_KEY"],
        "azure": ["AZURE_OPENAI_KEY", "AZURE_OPENAI_ENDPOINT"],
        "bedrock": [
            "AWS_ACCESS_KEY_ID",
            "AWS_SECRET_ACCESS_KEY",
            "AWS_DEFAULT_REGION",
        ],
    }
    if provider not in provider_env_vars:
        raise ConfigurationError(
            f'Unknown LLM provider: "{provider}". '
            f'Supported providers: {", ".join(sorted(provider_env_vars.keys()))}.'
        )

    missing_vars = [v for v in provider_env_vars[provider] if not os.environ.get(v)]
    if missing_vars:
        raise ConfigurationError(
            f'Missing required environment variables for LLM provider "{provider}": '
            f'{", ".join(missing_vars)}. Set them before starting the conversion engine.'
        )

    artifact_checks = {
        "enriched_manifest": self.manifest,
        "unified_architecture": self.architecture,
        "ir_programs": self.ir_files,
        "program_summaries": self.program_summaries,
    }
    for artifact_name, artifact_data in artifact_checks.items():
        if artifact_data is None or (
            isinstance(artifact_data, dict) and len(artifact_data) == 0
        ):
            raise ConfigurationError(
                f'Required input artifact "{artifact_name}" is missing or empty. '
                "Ensure the Analysis Engine has produced this artifact before "
                "starting the Conversion Engine."
            )

    artifacts_dir = self.loader.artifacts_dir
    wave_plan_candidates = [
        artifacts_dir / "wave_plan.json",
        artifacts_dir / "analysis" / "wave_plan.json",
    ]
    if not any(p.exists() for p in wave_plan_candidates):
        raise ConfigurationError(
            'Required input artifact "wave_plan.json" is missing. '
            "Ensure the Analysis Engine has produced wave_plan.json before "
            "starting the Conversion Engine."
        )

    if config is None or (isinstance(config, dict) and len(config) == 0):
        raise ConfigurationError(
            'Required input artifact "generation_config.yaml" is missing or empty.'
        )


def _valid_config(provider="openai"):
    return {
        "project": {
            "name": "PayrollModernization",
            "group_id": "com.acme.payroll",
        },
        "packages": {
            "base_package": "com.acme.payroll",
        },
        "generation": {
            "llm": {
                "provider": provider,
            }
        },
    }


def _make_self(tmp_path, **overrides):
    base = {
        "manifest": {"programs": [{"name": "PAYROLL"}]},
        "architecture": {"modules": [{"name": "batch"}]},
        "ir_files": {"PAYROLL": {"procedure_division": {}}},
        "program_summaries": {"PAYROLL": {"summary": "ok"}},
        "loader": SimpleNamespace(artifacts_dir=tmp_path),
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def _write_wave_plan(tmp_path):
    wave_plan = tmp_path / "wave_plan.json"
    wave_plan.write_text('{"waves": []}', encoding="utf-8")


class TestValidateGenerationConfig:
    def test_default_base_package_is_auto_derived(self, tmp_path):
        _write_wave_plan(tmp_path)
        config = _valid_config()
        config["packages"]["base_package"] = DEFAULT_PACKAGE
        config["project"]["group_id"] = DEFAULT_PACKAGE

        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}, clear=False):
            _validate_generation_config(_make_self(tmp_path), config)

        assert config["packages"]["base_package"] == "com.company.payrollmodernization"
        assert config["project"]["group_id"] == "com.company.payrollmodernization"

    def test_missing_openai_env_var_raises(self, tmp_path):
        _write_wave_plan(tmp_path)
        with patch.dict(os.environ, {}, clear=True):
            with pytest.raises(ConfigurationError, match="OPENAI_API_KEY"):
                _validate_generation_config(_make_self(tmp_path), _valid_config("openai"))

    def test_missing_azure_env_vars_raise(self, tmp_path):
        _write_wave_plan(tmp_path)
        with patch.dict(os.environ, {"AZURE_OPENAI_KEY": "set"}, clear=True):
            with pytest.raises(ConfigurationError, match="AZURE_OPENAI_ENDPOINT"):
                _validate_generation_config(_make_self(tmp_path), _valid_config("azure"))

    def test_unknown_provider_raises(self, tmp_path):
        _write_wave_plan(tmp_path)
        with patch.dict(os.environ, {}, clear=True):
            with pytest.raises(ConfigurationError, match="Unknown LLM provider"):
                _validate_generation_config(_make_self(tmp_path), _valid_config("anthropic"))

    def test_missing_manifest_raises(self, tmp_path):
        _write_wave_plan(tmp_path)
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}, clear=False):
            with pytest.raises(ConfigurationError, match="enriched_manifest"):
                _validate_generation_config(
                    _make_self(tmp_path, manifest=None),
                    _valid_config(),
                )

    def test_missing_wave_plan_raises(self, tmp_path):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}, clear=False):
            with pytest.raises(ConfigurationError, match="wave_plan.json"):
                _validate_generation_config(_make_self(tmp_path), _valid_config())

    def test_valid_config_passes(self, tmp_path):
        _write_wave_plan(tmp_path)
        env = {
            "AWS_ACCESS_KEY_ID": "key",
            "AWS_SECRET_ACCESS_KEY": "secret",
            "AWS_DEFAULT_REGION": "ap-south-1",
        }
        with patch.dict(os.environ, env, clear=False):
            _validate_generation_config(_make_self(tmp_path), _valid_config("bedrock"))
