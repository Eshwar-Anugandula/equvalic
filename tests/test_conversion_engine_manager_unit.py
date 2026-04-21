"""
Unit tests for ConversionEngineManager health loop, restart, and properties.
Tests task 3.2: health loop, auto-restart, uptime/last_health_check/consecutive_failures properties.
"""

import asyncio
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from Code_converter_analysis.c2j_analysis_engine.backend_engine_cbl_java.services.conversion_engine_manager import (
    ConversionEngineManager,
)


@pytest.fixture
def manager():
    """Create a ConversionEngineManager instance for testing."""
    return ConversionEngineManager(base_url="http://localhost:8001", port=8001)


class TestInitInstanceVariables:
    def test_started_at_initially_none(self, manager):
        assert manager._started_at is None

    def test_consecutive_failures_initially_zero(self, manager):
        assert manager._consecutive_failures == 0

    def test_last_health_check_initially_none(self, manager):
        assert manager._last_health_check is None

    def test_health_task_initially_none(self, manager):
        assert manager._health_task is None


class TestProperties:
    def test_uptime_none_when_not_started(self, manager):
        assert manager.uptime is None

    def test_uptime_positive_when_started(self, manager):
        manager._started_at = datetime.utcnow()
        assert manager.uptime is not None
        assert manager.uptime >= 0

    def test_last_health_check_property(self, manager):
        assert manager.last_health_check is None
        now = datetime.utcnow()
        manager._last_health_check = now
        assert manager.last_health_check == now

    def test_consecutive_failures_property(self, manager):
        assert manager.consecutive_failures == 0
        manager._consecutive_failures = 5
        assert manager.consecutive_failures == 5


class TestRestart:
    @pytest.mark.asyncio
    async def test_restart_calls_stop_then_start(self, manager):
        manager.stop = MagicMock()
        manager.start = AsyncMock(return_value=True)
        result = await manager.restart()
        assert result is True
        manager.stop.assert_called_once()
        manager.start.assert_called_once()
        assert manager._started_at is not None

    @pytest.mark.asyncio
    async def test_restart_sets_started_at_on_success(self, manager):
        manager.stop = MagicMock()
        manager.start = AsyncMock(return_value=True)
        before = datetime.utcnow()
        await manager.restart()
        after = datetime.utcnow()
        assert before <= manager._started_at <= after

    @pytest.mark.asyncio
    async def test_restart_does_not_set_started_at_on_failure(self, manager):
        manager.stop = MagicMock()
        manager.start = AsyncMock(return_value=False)
        manager._started_at = None
        result = await manager.restart()
        assert result is False
        assert manager._started_at is None


class TestStartSetsStartedAt:
    @pytest.mark.asyncio
    async def test_start_sets_started_at_when_already_running(self, manager):
        manager.is_running = AsyncMock(return_value=True)
        manager.is_healthy = AsyncMock(return_value=True)
        manager._started_at = None
        result = await manager.start()
        assert result is True
        assert manager._started_at is not None


class TestStartHealthLoop:
    """Test the start_health_loop() method using side_effect to control iteration count."""

    @pytest.mark.asyncio
    async def test_health_loop_resets_failures_on_success(self, manager):
        """When is_healthy returns True, consecutive_failures resets to 0."""
        manager._consecutive_failures = 2
        call_count = 0

        async def healthy_then_cancel(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count > 1:
                raise asyncio.CancelledError()
            return True

        manager.is_healthy = AsyncMock(side_effect=healthy_then_cancel)

        with patch("shared.platform_config.PlatformConfig") as mock_config_cls:
            mock_config = MagicMock()
            mock_config.get.return_value = 3
            mock_config_cls.load.return_value = mock_config

            with pytest.raises(asyncio.CancelledError):
                await manager.start_health_loop(interval=0)

        assert manager._consecutive_failures == 0
        assert manager._last_health_check is not None

    @pytest.mark.asyncio
    async def test_health_loop_increments_failures_on_unhealthy(self, manager):
        """When is_healthy returns False, consecutive_failures increments."""
        manager._consecutive_failures = 0
        call_count = 0

        async def unhealthy_then_cancel(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count > 1:
                raise asyncio.CancelledError()
            return False

        manager.is_healthy = AsyncMock(side_effect=unhealthy_then_cancel)
        manager.restart = AsyncMock(return_value=True)

        with patch("shared.platform_config.PlatformConfig") as mock_config_cls:
            mock_config = MagicMock()
            mock_config.get.return_value = 3
            mock_config_cls.load.return_value = mock_config

            with pytest.raises(asyncio.CancelledError):
                await manager.start_health_loop(interval=0)

        assert manager._consecutive_failures == 1
        manager.restart.assert_not_called()

    @pytest.mark.asyncio
    async def test_health_loop_triggers_restart_after_max_failures(self, manager):
        """After max_failures consecutive failures, restart() is called and counter resets."""
        manager._consecutive_failures = 2  # Already at 2, next failure = 3 = max
        call_count = 0

        async def unhealthy_then_cancel(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count > 1:
                raise asyncio.CancelledError()
            return False

        manager.is_healthy = AsyncMock(side_effect=unhealthy_then_cancel)
        manager.restart = AsyncMock(return_value=True)

        with patch("shared.platform_config.PlatformConfig") as mock_config_cls:
            mock_config = MagicMock()
            mock_config.get.return_value = 3
            mock_config_cls.load.return_value = mock_config

            with pytest.raises(asyncio.CancelledError):
                await manager.start_health_loop(interval=0)

        manager.restart.assert_called_once()
        assert manager._consecutive_failures == 0
