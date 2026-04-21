"""
Property-based test P8: FileLock retry.

Simulates lock contention and verifies:
1. Total attempt count = 1 + max_retries when all attempts fail
2. Delay sequence follows exponential backoff: delay = 1.0 * (2 ** attempt)
3. Each retry is logged at WARNING level

Validates: Requirements 4.1–4.5
"""

import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st
from filelock import Timeout

from shared.file_lock import locked_file_operation, FileLockTimeoutError


# --- Strategies ---

max_retries_st = st.integers(min_value=0, max_value=5)


# --- Helpers ---

def _make_temp_file():
    """Create a temporary file with empty JSON content for testing."""
    tmp = tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False, encoding="utf-8")
    tmp.write("{}")
    tmp.close()
    return Path(tmp.name)


# --- Property Tests ---


class TestFileLockRetryProperties:
    """P8: FileLock retry property tests."""

    @given(max_retries=max_retries_st)
    @settings(max_examples=100)
    def test_total_attempt_count_equals_one_plus_max_retries(self, max_retries):
        """
        **Validates: Requirements 4.1–4.5**

        For any max_retries value (0–5), when all lock acquisition attempts fail,
        the total number of attempts equals 1 + max_retries.
        """
        f = _make_temp_file()

        with patch("shared.file_lock.FileLock") as MockLock:
            mock_lock = MagicMock()
            mock_lock.acquire.side_effect = Timeout(str(f))
            MockLock.return_value = mock_lock

            with patch("shared.file_lock.time.sleep"):
                with pytest.raises(FileLockTimeoutError):
                    with locked_file_operation(f, timeout=1.0, max_retries=max_retries, mode="r"):
                        pass  # pragma: no cover

                expected_attempts = 1 + max_retries
                assert mock_lock.acquire.call_count == expected_attempts, (
                    f"max_retries={max_retries}: expected {expected_attempts} attempts, "
                    f"got {mock_lock.acquire.call_count}"
                )

    @given(max_retries=st.integers(min_value=1, max_value=5))
    @settings(max_examples=100)
    def test_delay_sequence_follows_exponential_backoff(self, max_retries):
        """
        **Validates: Requirements 4.1–4.5**

        The delay sequence follows exponential backoff: delay = 1.0 * (2 ** attempt)
        for the first max_retries delays. E.g. for max_retries=3: [1.0, 2.0, 4.0].
        """
        f = _make_temp_file()

        with patch("shared.file_lock.FileLock") as MockLock:
            mock_lock = MagicMock()
            mock_lock.acquire.side_effect = Timeout(str(f))
            MockLock.return_value = mock_lock

            with patch("shared.file_lock.time.sleep") as mock_sleep:
                with pytest.raises(FileLockTimeoutError):
                    with locked_file_operation(f, timeout=1.0, max_retries=max_retries, mode="r"):
                        pass  # pragma: no cover

                # Sleep is called max_retries times (once per retry, not on the final failure)
                assert mock_sleep.call_count == max_retries, (
                    f"max_retries={max_retries}: expected {max_retries} sleeps, "
                    f"got {mock_sleep.call_count}"
                )

                expected_delays = [1.0 * (2 ** attempt) for attempt in range(max_retries)]
                actual_delays = [c.args[0] for c in mock_sleep.call_args_list]
                assert actual_delays == expected_delays, (
                    f"max_retries={max_retries}: expected delays {expected_delays}, "
                    f"got {actual_delays}"
                )

    @given(max_retries=st.integers(min_value=1, max_value=5))
    @settings(max_examples=100)
    def test_each_retry_logged_at_warning_level(self, max_retries):
        """
        **Validates: Requirements 4.1–4.5**

        Each retry attempt (before the final failure) is logged at WARNING level.
        The number of WARNING logs equals max_retries.
        """
        f = _make_temp_file()

        with patch("shared.file_lock.FileLock") as MockLock:
            mock_lock = MagicMock()
            mock_lock.acquire.side_effect = Timeout(str(f))
            MockLock.return_value = mock_lock

            with patch("shared.file_lock.time.sleep"):
                with patch("shared.file_lock.logger") as mock_logger:
                    with pytest.raises(FileLockTimeoutError):
                        with locked_file_operation(f, timeout=1.0, max_retries=max_retries, mode="r"):
                            pass  # pragma: no cover

                    assert mock_logger.warning.call_count == max_retries, (
                        f"max_retries={max_retries}: expected {max_retries} warnings, "
                        f"got {mock_logger.warning.call_count}"
                    )
