"""
Property-based test P9: Retry limits.

Mocks `run_conversion()` to fail N times then optionally succeed.
Uses hypothesis to generate random `max_retry` values (0–5) and verifies:
1. Total attempt count = 1 + max_retries when all attempts fail
2. Final status = 'failed' when all retries exhausted
3. Final status = 'converted' when succeeds within retry limit

Validates: Requirements 5.1–5.3
"""

import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest
from hypothesis import given, settings, assume, HealthCheck
from hypothesis import strategies as st


# --- Strategies ---

max_retries_st = st.integers(min_value=0, max_value=5)


# --- Helpers ---

def _make_artifacts_dir():
    """
    Create a temporary directory structure that passes the pre-validation
    checks in _convert_program_with_retry (unified/ dir + enriched_manifest.json).
    """
    tmp = tempfile.mkdtemp()
    unified_dir = Path(tmp) / "unified"
    unified_dir.mkdir(parents=True)
    manifest = unified_dir / "enriched_manifest.json"
    manifest.write_text(json.dumps({"project_id": "test", "programs": []}))
    return tmp


def _run_retry_test(max_retries, fail_count):
    """
    Run _convert_program_with_retry with run_conversion mocked to fail
    `fail_count` times then succeed (if fail_count <= max_retries).

    Returns (result_dict, attempt_count).
    """
    import core.wave_plan_consumer as wpc_module
    from core.wave_plan_consumer import WavePlanConsumer

    artifacts_dir = _make_artifacts_dir()
    wave_output = Path(tempfile.mkdtemp())

    consumer = WavePlanConsumer(
        wave_plan_path=os.path.join(artifacts_dir, "wave_plan.json"),
        artifacts_base_dir=artifacts_dir,
        output_base_dir=str(wave_output),
        config_path=None,
        project_id="test_project",
    )

    # Track how many times run_conversion is called
    call_count = 0

    def mock_run_conversion(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count <= fail_count:
            raise RuntimeError(f"Simulated failure #{call_count}")
        return {"files_written": 1}

    with patch.object(wpc_module, "_MAX_RETRIES", max_retries), \
         patch("core.runner.run_conversion", side_effect=mock_run_conversion), \
         patch("core.wave_plan_consumer.time.sleep"), \
         patch.object(consumer, "_update_status"), \
         patch("core.wave_plan_consumer.emit_event"):

        result = consumer._convert_program_with_retry(
            program_name="TEST_PROG",
            wave_id="wave_1",
            art_dir=artifacts_dir,
            wave_output=wave_output,
        )

    return result, call_count


# --- Property Tests ---


class TestWavePlanConsumerRetryProperties:
    """P9: Retry limits property tests."""

    @given(max_retries=max_retries_st)
    @settings(max_examples=100, deadline=None)
    def test_attempt_count_on_exhaustion(self, max_retries):
        """
        **Validates: Requirements 5.1–5.3**

        When all attempts fail, total attempt count = 1 + max_retries.
        """
        # fail_count exceeds max_retries so all attempts fail
        fail_count = max_retries + 10

        result, attempt_count = _run_retry_test(max_retries, fail_count)

        expected_attempts = 1 + max_retries
        assert attempt_count == expected_attempts, (
            f"max_retries={max_retries}: expected {expected_attempts} attempts, "
            f"got {attempt_count}"
        )

    @given(max_retries=max_retries_st)
    @settings(max_examples=100, deadline=None)
    def test_status_failed_on_exhaustion(self, max_retries):
        """
        **Validates: Requirements 5.1–5.3**

        When all retry attempts are exhausted, final status = 'failed'.
        """
        fail_count = max_retries + 10

        result, _ = _run_retry_test(max_retries, fail_count)

        assert result["status"] == "failed", (
            f"max_retries={max_retries}: expected status 'failed', got '{result['status']}'"
        )
        assert "error" in result, (
            f"max_retries={max_retries}: expected 'error' key in result"
        )

    @given(
        max_retries=st.integers(min_value=1, max_value=5),
        fail_count=st.integers(min_value=0, max_value=5),
    )
    @settings(max_examples=100, deadline=None)
    def test_status_converted_when_succeeds_within_limit(self, max_retries, fail_count):
        """
        **Validates: Requirements 5.1–5.3**

        When run_conversion succeeds within the retry limit,
        final status = 'converted' and attempt count = fail_count + 1.
        """
        assume(fail_count <= max_retries)

        result, attempt_count = _run_retry_test(max_retries, fail_count)

        assert result["status"] == "converted", (
            f"max_retries={max_retries}, fail_count={fail_count}: "
            f"expected status 'converted', got '{result['status']}'"
        )
        expected_attempts = fail_count + 1
        assert attempt_count == expected_attempts, (
            f"max_retries={max_retries}, fail_count={fail_count}: "
            f"expected {expected_attempts} attempts, got {attempt_count}"
        )
