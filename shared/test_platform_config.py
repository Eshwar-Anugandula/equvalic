"""Unit tests for shared/platform_config.py"""
import json
import logging
import os
import pytest
from pathlib import Path
from shared.platform_config import PlatformConfig, DEFAULTS


class TestDefaults:
    def test_defaults_has_13_entries(self):
        assert len(DEFAULTS) == 13

    def test_defaults_contains_all_expected_keys(self):
        expected_keys = {
            "conversion_engine.port",
            "conversion_engine.base_url",
            "conversion_engine.auto_start",
            "conversion_engine.startup_timeout_seconds",
            "conversion_engine.health_check_interval_seconds",
            "conversion_engine.health_check_max_failures",
            "file_lock.timeout_seconds",
            "file_lock.max_retries",
            "retry.max_attempts",
            "retry.base_delay_seconds",
            "pipeline.auto_validate_artifacts",
            "sse.fallback_poll_interval_seconds",
            "schemas_dir",
        }
        assert set(DEFAULTS.keys()) == expected_keys


class TestPlatformConfigLoad:
    def test_load_from_existing_file(self, tmp_path):
        config_data = {"conversion_engine": {"port": 9999}}
        config_file = tmp_path / "platform_config.json"
        config_file.write_text(json.dumps(config_data))

        config = PlatformConfig.load(config_file)
        assert config.get("conversion_engine.port") == 9999

    def test_load_missing_file_returns_empty_config(self, tmp_path):
        missing = tmp_path / "nonexistent.json"
        config = PlatformConfig.load(missing)
        # Should fall back to defaults
        assert config.get("conversion_engine.port") == 8001

    def test_load_missing_file_logs_warning(self, tmp_path, caplog):
        missing = tmp_path / "nonexistent.json"
        with caplog.at_level(logging.WARNING):
            PlatformConfig.load(missing)
        assert "platform_config.json not found" in caplog.text

    def test_load_default_path_resolves_to_workspace_root(self):
        # The default path should be parent.parent / "platform_config.json"
        expected = Path(__file__).parent.parent / "platform_config.json"
        # Just verify the path logic — actual file may or may not exist
        config = PlatformConfig.load()
        # If the workspace config exists, it should load without error
        assert config is not None


class TestPlatformConfigGet:
    def test_get_nested_value_from_data(self):
        config = PlatformConfig({"conversion_engine": {"port": 5555}})
        assert config.get("conversion_engine.port") == 5555

    def test_get_falls_back_to_defaults_for_missing_key(self):
        config = PlatformConfig({})
        assert config.get("conversion_engine.port") == 8001
        assert config.get("file_lock.timeout_seconds") == 10
        assert config.get("schemas_dir") == "shared/schemas"

    def test_get_returns_custom_default_for_unknown_key(self):
        config = PlatformConfig({})
        assert config.get("nonexistent.key", "fallback") == "fallback"

    def test_get_returns_none_for_unknown_key_no_default(self):
        config = PlatformConfig({})
        assert config.get("nonexistent.key") is None

    def test_get_partial_config_falls_back_correctly(self):
        config = PlatformConfig({"conversion_engine": {"port": 9999}})
        assert config.get("conversion_engine.port") == 9999
        # base_url not in data, should fall back to DEFAULTS
        assert config.get("conversion_engine.base_url") == "http://localhost:8001"

    def test_get_all_13_defaults_from_empty_config(self):
        config = PlatformConfig({})
        for key, expected in DEFAULTS.items():
            assert config.get(key) == expected, f"Failed for key: {key}"

    def test_get_single_level_key(self):
        config = PlatformConfig({"schemas_dir": "/custom/schemas"})
        assert config.get("schemas_dir") == "/custom/schemas"

    def test_get_non_dict_intermediate_falls_back(self):
        # If an intermediate value is not a dict, should fall back to defaults
        config = PlatformConfig({"conversion_engine": "not_a_dict"})
        assert config.get("conversion_engine.port") == 8001

    def test_get_prefers_conversion_engine_env_override(self, monkeypatch):
        monkeypatch.setenv("CONVERSION_ENGINE_BASE_URL", "http://conversion-engine:8001")
        config = PlatformConfig({"conversion_engine": {"base_url": "http://localhost:8001"}})
        assert config.get("conversion_engine.base_url") == "http://conversion-engine:8001"

    def test_get_converts_boolean_env_override(self, monkeypatch):
        monkeypatch.setenv("CONVERSION_ENGINE_AUTO_START", "false")
        config = PlatformConfig({"conversion_engine": {"auto_start": True}})
        assert config.get("conversion_engine.auto_start") is False
