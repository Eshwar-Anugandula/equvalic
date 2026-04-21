"""
Unit tests for ConversionEngineClient after task 3.3 refactoring.

Validates:
- _get_config() and resolve_paths() are removed
- BASE_URL is loaded from PlatformConfig
- __init__ reads config from PlatformConfig (not _get_config)
- convert_all_waves() accepts project_id and progress_hub params
- _relay_sse_events() emits DEGRADED_RELAY on stream failure
"""
from __future__ import annotations

import asyncio
import importlib
import inspect
import json
import sys
from types import ModuleType
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# Full module path from workspace root
MOD_PATH = "Code_converter_analysis.c2j_analysis_engine.backend_engine_cbl_java.services.conversion_engine_client"


def _make_fake_config():
    fake_config = MagicMock()
    fake_config.get = MagicMock(side_effect=lambda key, default=None: {
        "conversion_engine.base_url": "http://test-host:9999",
        "conversion_engine.timeout_seconds": 120,
        "conversion_engine.max_workers": 2,
        "conversion_engine.stop_on_wave_failure": False,
        "conversion_engine.poll_interval_seconds": 3,
        "sse.fallback_poll_interval_seconds": 1,
    }.get(key, default))
    return fake_config


@pytest.fixture
def client_module():
    """Import the module under test, mocking PlatformConfig and SystemLogger."""
    fake_config = _make_fake_config()

    # Mock utils.system_logging so the module can be imported from workspace root
    mock_logging_mod = ModuleType("utils.system_logging")
    mock_logging_mod.SystemLogger = MagicMock(return_value=MagicMock())
    sys.modules.setdefault("utils", ModuleType("utils"))
    sys.modules["utils.system_logging"] = mock_logging_mod

    with patch("shared.platform_config.PlatformConfig.load", return_value=fake_config):
        # Remove cached module so reload picks up the patch
        if MOD_PATH in sys.modules:
            del sys.modules[MOD_PATH]
        mod = importlib.import_module(MOD_PATH)

    yield mod, fake_config


class TestLegacyCodeRemoved:
    """Verify _get_config() and resolve_paths() are deleted."""

    def test_no_get_config_function(self, client_module):
        mod, _ = client_module
        assert not hasattr(mod, "_get_config"), (
            "_get_config() should be deleted — replaced by PlatformConfig"
        )

    def test_no_resolve_paths_method(self, client_module):
        mod, _ = client_module
        assert not hasattr(mod.ConversionEngineClient, "resolve_paths"), (
            "resolve_paths() should be deleted — replaced by PathResolver"
        )


class TestPlatformConfigIntegration:
    """Verify BASE_URL and __init__ use PlatformConfig."""

    def test_base_url_from_config(self, client_module):
        mod, _ = client_module
        assert mod.BASE_URL == "http://test-host:9999"

    def test_init_uses_config_base_url(self, client_module):
        mod, _ = client_module
        client = mod.ConversionEngineClient()
        assert client.base_url == "http://test-host:9999"

    def test_init_allows_override(self, client_module):
        mod, _ = client_module
        client = mod.ConversionEngineClient(base_url="http://custom:1234/")
        assert client.base_url == "http://custom:1234"

    def test_init_reads_timeout_from_config(self, client_module):
        mod, _ = client_module
        client = mod.ConversionEngineClient()
        assert client.timeout == 120.0

    def test_init_reads_max_workers_from_config(self, client_module):
        mod, _ = client_module
        client = mod.ConversionEngineClient()
        assert client.max_workers == 2


class TestConvertAllWavesSignature:
    """Verify convert_all_waves() accepts SSE relay params."""

    def test_accepts_project_id_param(self, client_module):
        mod, _ = client_module
        sig = inspect.signature(mod.ConversionEngineClient.convert_all_waves)
        assert "project_id" in sig.parameters

    def test_accepts_progress_hub_param(self, client_module):
        mod, _ = client_module
        sig = inspect.signature(mod.ConversionEngineClient.convert_all_waves)
        assert "progress_hub" in sig.parameters

    def test_project_id_defaults_to_none(self, client_module):
        mod, _ = client_module
        sig = inspect.signature(mod.ConversionEngineClient.convert_all_waves)
        assert sig.parameters["project_id"].default is None

    def test_progress_hub_defaults_to_none(self, client_module):
        mod, _ = client_module
        sig = inspect.signature(mod.ConversionEngineClient.convert_all_waves)
        assert sig.parameters["progress_hub"].default is None


class TestSSERelay:
    """Verify _relay_sse_events emits DEGRADED_RELAY on failure."""

    @pytest.mark.asyncio
    async def test_degraded_relay_on_stream_failure(self, client_module):
        mod, _ = client_module
        client = mod.ConversionEngineClient()

        mock_hub = AsyncMock()

        # Patch httpx.AsyncClient to raise ConnectionError on stream
        original_httpx = mod.httpx

        class FakeAsyncClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                raise ConnectionError("SSE down")

            async def __aexit__(self, *args):
                pass

        with patch.object(mod, "httpx") as mock_httpx:
            mock_httpx.AsyncClient = FakeAsyncClient

            # Patch health_check to break the polling fallback loop
            client.health_check = AsyncMock(return_value={"reachable": False})

            await client._relay_sse_events("proj-1", mock_hub)

        # Verify DEGRADED_RELAY was emitted
        mock_hub.emit.assert_called()
        calls = mock_hub.emit.call_args_list
        degraded_call = [c for c in calls if c[0][1].get("status") == "DEGRADED_RELAY"]
        assert len(degraded_call) == 1
        assert degraded_call[0][0][0] == "proj-1"
        assert "SSE down" in degraded_call[0][0][1]["message"]


class TestPreservedMethods:
    """Verify all existing methods that should NOT be removed are still present."""

    def test_health_check_exists(self, client_module):
        mod, _ = client_module
        assert hasattr(mod.ConversionEngineClient, "health_check")

    def test_convert_wave_exists(self, client_module):
        mod, _ = client_module
        assert hasattr(mod.ConversionEngineClient, "convert_wave")

    def test_convert_program_exists(self, client_module):
        mod, _ = client_module
        assert hasattr(mod.ConversionEngineClient, "convert_program")

    def test_get_job_status_exists(self, client_module):
        mod, _ = client_module
        assert hasattr(mod.ConversionEngineClient, "get_job_status")

    def test_list_jobs_exists(self, client_module):
        mod, _ = client_module
        assert hasattr(mod.ConversionEngineClient, "list_jobs")

    def test_get_wave_plan_info_exists(self, client_module):
        mod, _ = client_module
        assert hasattr(mod.ConversionEngineClient, "get_wave_plan_info")
