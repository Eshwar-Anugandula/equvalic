"""
Property-based test P1: Health check restart trigger.

Generates random sequences of True/False health check results using hypothesis.
Feeds them to start_health_loop() logic (mocking is_healthy()).
Verifies: restart() called exactly when 3 consecutive failures occur; not called otherwise.

Validates: Requirements 1.3
"""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

from Code_converter_analysis.c2j_analysis_engine.backend_engine_cbl_java.services.conversion_engine_manager import (
    ConversionEngineManager,
)


# --- Helpers ---

def _compute_expected_restart_count(health_results: list[bool], max_failures: int = 3) -> int:
    """
    Simulate the health loop logic to compute expected restart count.

    Rules (from start_health_loop):
    - On healthy (True): reset consecutive_failures to 0
    - On unhealthy (False): increment consecutive_failures
    - When consecutive_failures >= max_failures: call restart(), reset to 0
    """
    consecutive_failures = 0
    restart_count = 0
    for healthy in health_results:
        if healthy:
            consecutive_failures = 0
        else:
            consecutive_failures += 1
            if consecutive_failures >= max_failures:
                restart_count += 1
                consecutive_failures = 0
    return restart_count


async def _run_health_loop_with_sequence(
    health_results: list[bool],
    max_failures: int = 3,
) -> tuple[int, int]:
    """
    Run start_health_loop with a mocked is_healthy() that returns values
    from the given sequence, then raises CancelledError to stop the loop.

    Returns (restart_call_count, final_consecutive_failures).
    """
    manager = ConversionEngineManager(base_url="http://localhost:8001", port=8001)

    call_index = 0

    async def mock_is_healthy():
        nonlocal call_index
        if call_index >= len(health_results):
            raise asyncio.CancelledError()
        result = health_results[call_index]
        call_index += 1
        return result

    manager.is_healthy = AsyncMock(side_effect=mock_is_healthy)
    manager.restart = AsyncMock(return_value=True)

    with patch("shared.platform_config.PlatformConfig") as mock_config_cls:
        mock_config = MagicMock()
        mock_config.get.return_value = max_failures
        mock_config_cls.load.return_value = mock_config

        with pytest.raises(asyncio.CancelledError):
            await manager.start_health_loop(interval=0)

    return manager.restart.call_count, manager._consecutive_failures


# --- Property Tests ---


class TestHealthCheckRestartTriggerProperties:
    """P1: Health check restart trigger property tests."""

    @given(
        health_results=st.lists(
            st.just(True), min_size=1, max_size=20
        )
    )
    @settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_all_healthy_never_restarts(self, health_results):
        """
        **Validates: Requirements 1.3**

        When all health checks pass (True), restart() is never called.
        """
        restart_count, consecutive_failures = asyncio.get_event_loop().run_until_complete(
            _run_health_loop_with_sequence(health_results)
        )

        assert restart_count == 0, (
            f"Expected 0 restarts for all-healthy sequence of length "
            f"{len(health_results)}, got {restart_count}"
        )
        assert consecutive_failures == 0, (
            f"Expected 0 consecutive failures after all-healthy sequence, "
            f"got {consecutive_failures}"
        )

    @given(
        health_results=st.lists(
            st.booleans(), min_size=1, max_size=20
        )
    )
    @settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_restart_count_matches_expected(self, health_results):
        """
        **Validates: Requirements 1.3**

        For any random sequence of health check results, the number of
        restart() calls matches the expected count computed by simulating
        the consecutive-failure logic.
        """
        expected_restarts = _compute_expected_restart_count(health_results, max_failures=3)

        restart_count, _ = asyncio.get_event_loop().run_until_complete(
            _run_health_loop_with_sequence(health_results, max_failures=3)
        )

        assert restart_count == expected_restarts, (
            f"health_results={health_results}: "
            f"expected {expected_restarts} restarts, got {restart_count}"
        )

    @given(
        prefix=st.lists(st.just(True), min_size=0, max_size=10),
        suffix=st.lists(st.just(True), min_size=0, max_size=10),
    )
    @settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_exactly_three_consecutive_failures_triggers_one_restart(self, prefix, suffix):
        """
        **Validates: Requirements 1.3**

        A sequence with exactly 3 consecutive False values (surrounded by
        True values) triggers restart() exactly once.
        """
        # Build: [True...] + [False, False, False] + [True...]
        health_results = prefix + [False, False, False] + suffix

        expected_restarts = _compute_expected_restart_count(health_results, max_failures=3)

        restart_count, _ = asyncio.get_event_loop().run_until_complete(
            _run_health_loop_with_sequence(health_results, max_failures=3)
        )

        # At least 1 restart from the 3 consecutive failures
        assert restart_count >= 1, (
            f"Expected at least 1 restart for sequence with 3 consecutive failures, "
            f"got {restart_count}. Sequence: {health_results}"
        )
        # Exact count matches simulation
        assert restart_count == expected_restarts, (
            f"health_results={health_results}: "
            f"expected {expected_restarts} restarts, got {restart_count}"
        )
