"""
Unit tests for HealthAggregator (Task 4.1).
Tests Req 6.1–6.5: HEALTHY, DEGRADED, UNHEALTHY status derivation.
"""

import sys
from pathlib import Path

# Add the backend_engine_cbl_java directory to sys.path so that
# `from services.xxx` imports inside the Analysis Engine resolve correctly.
_backend_dir = str(
    Path(__file__).resolve().parent.parent
    / "Code_converter_analysis"
    / "c2j_analysis_engine"
    / "backend_engine_cbl_java"
)
if _backend_dir not in sys.path:
    sys.path.insert(0, _backend_dir)

import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from services.health_aggregator import (
    HealthAggregator,
    PlatformHealthResponse,
)


@pytest.fixture
def aggregator():
    return HealthAggregator()


class TestPlatformHealthResponse:
    def test_dataclass_fields(self):
        resp = PlatformHealthResponse(
            overall="HEALTHY",
            analysis_engine={"status": "up", "version": "1.0.0"},
            conversion_engine={"status": "up", "uptime": 100.0, "last_health_check": None},
            timestamp="2024-01-01T00:00:00+00:00",
        )
        assert resp.overall == "HEALTHY"
        assert resp.analysis_engine["status"] == "up"
        assert resp.conversion_engine["status"] == "up"
        assert resp.timestamp == "2024-01-01T00:00:00+00:00"


class TestHealthyStatus:
    @pytest.mark.asyncio
    async def test_returns_healthy_when_ce_is_up(self, aggregator):
        mock_manager = MagicMock()
        mock_manager.is_healthy = AsyncMock(return_value=True)
        mock_manager.uptime = 120.5
        mock_manager.last_health_check = datetime(2024, 1, 1, tzinfo=timezone.utc)

        with patch(
            "services.health_aggregator.get_conversion_engine_manager",
            return_value=mock_manager,
        ):
            result = await aggregator.check()

        assert result.overall == "HEALTHY"
        assert result.analysis_engine == {"status": "up", "version": "1.0.0"}
        assert result.conversion_engine["status"] == "up"
        assert result.conversion_engine["uptime"] == 120.5
        assert result.conversion_engine["last_health_check"] is not None
        assert result.timestamp  # non-empty ISO string

    @pytest.mark.asyncio
    async def test_healthy_with_no_last_health_check(self, aggregator):
        mock_manager = MagicMock()
        mock_manager.is_healthy = AsyncMock(return_value=True)
        mock_manager.uptime = 10.0
        mock_manager.last_health_check = None

        with patch(
            "services.health_aggregator.get_conversion_engine_manager",
            return_value=mock_manager,
        ):
            result = await aggregator.check()

        assert result.overall == "HEALTHY"
        assert result.conversion_engine["last_health_check"] is None


class TestDegradedStatus:
    @pytest.mark.asyncio
    async def test_returns_degraded_when_ce_is_down(self, aggregator):
        mock_manager = MagicMock()
        mock_manager.is_healthy = AsyncMock(return_value=False)
        mock_manager.uptime = 300.0
        mock_manager.last_health_check = datetime(2024, 6, 15, 12, 0, 0, tzinfo=timezone.utc)

        with patch(
            "services.health_aggregator.get_conversion_engine_manager",
            return_value=mock_manager,
        ):
            result = await aggregator.check()

        assert result.overall == "DEGRADED"
        assert result.analysis_engine == {"status": "up", "version": "1.0.0"}
        assert result.conversion_engine["status"] == "down"
        assert result.conversion_engine["uptime"] == 300.0


class TestUnhealthyStatus:
    @pytest.mark.asyncio
    async def test_returns_unhealthy_on_exception(self, aggregator):
        with patch(
            "services.health_aggregator.get_conversion_engine_manager",
            side_effect=RuntimeError("Manager init failed"),
        ):
            result = await aggregator.check()

        assert result.overall == "UNHEALTHY"
        assert result.analysis_engine["status"] == "error"
        assert "Manager init failed" in result.analysis_engine["error"]
        assert result.conversion_engine == {"status": "unknown"}
        assert result.timestamp  # non-empty

    @pytest.mark.asyncio
    async def test_returns_unhealthy_when_is_healthy_raises(self, aggregator):
        mock_manager = MagicMock()
        mock_manager.is_healthy = AsyncMock(side_effect=ConnectionError("Connection refused"))

        with patch(
            "services.health_aggregator.get_conversion_engine_manager",
            return_value=mock_manager,
        ):
            result = await aggregator.check()

        assert result.overall == "UNHEALTHY"
        assert result.analysis_engine["status"] == "error"
        assert "Connection refused" in result.analysis_engine["error"]
        assert result.conversion_engine == {"status": "unknown"}
