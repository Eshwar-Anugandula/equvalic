"""
Property test P11: Health status derivation.
Verifies all 3 combinations: HEALTHY, DEGRADED, UNHEALTHY.
Uses hypothesis to generate random uptime/timestamp values and verify
the derivation logic is consistent.
"""
import sys
from pathlib import Path
_backend_dir = str(Path(__file__).resolve().parent.parent / "Code_converter_analysis" / "c2j_analysis_engine" / "backend_engine_cbl_java")
if _backend_dir not in sys.path:
    sys.path.insert(0, _backend_dir)

import asyncio
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st
from services.health_aggregator import HealthAggregator, PlatformHealthResponse


# Strategies
uptime_st = st.floats(min_value=0.0, max_value=1_000_000.0, allow_nan=False, allow_infinity=False)
health_check_offset_st = st.integers(min_value=0, max_value=86400)


def _mock_manager(healthy, uptime_val, hc_offset):
    m = MagicMock()
    m.is_healthy = AsyncMock(return_value=healthy)
    m.uptime = uptime_val
    if hc_offset is not None:
        m.last_health_check = datetime(2025, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=hc_offset)
    else:
        m.last_health_check = None
    return m


class TestHealthStatusDerivation:
    """P11: Health status derivation property tests."""

    @pytest.fixture(autouse=True)
    def aggregator(self):
        self.agg = HealthAggregator()

    @given(uptime_val=uptime_st, hc_offset=health_check_offset_st)
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_healthy_when_ce_up(self, uptime_val, hc_offset):
        """CE healthy -> overall HEALTHY, AE up, CE up."""
        mgr = _mock_manager(True, uptime_val, hc_offset)
        with patch("services.health_aggregator.get_conversion_engine_manager", return_value=mgr):
            result = asyncio.get_event_loop().run_until_complete(self.agg.check())
        assert result.overall == "HEALTHY"
        assert result.analysis_engine["status"] == "up"
        assert result.conversion_engine["status"] == "up"
        assert result.conversion_engine["uptime"] == uptime_val
        assert result.timestamp is not None

    @given(uptime_val=uptime_st, hc_offset=health_check_offset_st)
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_degraded_when_ce_down(self, uptime_val, hc_offset):
        """CE not healthy -> overall DEGRADED, AE up, CE down."""
        mgr = _mock_manager(False, uptime_val, hc_offset)
        with patch("services.health_aggregator.get_conversion_engine_manager", return_value=mgr):
            result = asyncio.get_event_loop().run_until_complete(self.agg.check())
        assert result.overall == "DEGRADED"
        assert result.analysis_engine["status"] == "up"
        assert result.conversion_engine["status"] == "down"
        assert result.conversion_engine["uptime"] == uptime_val

    @given(err_msg=st.text(min_size=1, max_size=200, alphabet=st.characters(whitelist_categories=("L", "N", "P", "Z"))))
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_unhealthy_on_exception(self, err_msg):
        """Unhandled exception -> overall UNHEALTHY."""
        with patch("services.health_aggregator.get_conversion_engine_manager", side_effect=RuntimeError(err_msg)):
            result = asyncio.get_event_loop().run_until_complete(self.agg.check())
        assert result.overall == "UNHEALTHY"
        assert result.analysis_engine["status"] == "error"
        assert err_msg in result.analysis_engine["error"]
        assert result.conversion_engine == {"status": "unknown"}
        assert result.timestamp is not None

    @given(uptime_val=uptime_st)
    @settings(max_examples=50, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_healthy_with_none_last_health_check(self, uptime_val):
        """CE healthy but no last_health_check -> still HEALTHY, field is None."""
        mgr = _mock_manager(True, uptime_val, None)
        with patch("services.health_aggregator.get_conversion_engine_manager", return_value=mgr):
            result = asyncio.get_event_loop().run_until_complete(self.agg.check())
        assert result.overall == "HEALTHY"
        assert result.conversion_engine["last_health_check"] is None

    @given(healthy=st.booleans(), uptime_val=uptime_st, hc_offset=health_check_offset_st)
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_response_always_has_required_fields(self, healthy, uptime_val, hc_offset):
        """Every response must have overall, analysis_engine, conversion_engine, timestamp."""
        mgr = _mock_manager(healthy, uptime_val, hc_offset)
        with patch("services.health_aggregator.get_conversion_engine_manager", return_value=mgr):
            result = asyncio.get_event_loop().run_until_complete(self.agg.check())
        assert isinstance(result, PlatformHealthResponse)
        assert result.overall in ("HEALTHY", "DEGRADED", "UNHEALTHY")
        assert isinstance(result.analysis_engine, dict)
        assert isinstance(result.conversion_engine, dict)
        assert isinstance(result.timestamp, str) and len(result.timestamp) > 0
