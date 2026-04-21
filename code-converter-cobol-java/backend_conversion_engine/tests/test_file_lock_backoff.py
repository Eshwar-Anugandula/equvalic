"""
Unit tests for file-lock backoff in WavePlanConsumer.

Validates: Requirements 21.4
- Lock acquired on first try succeeds
- Timeout triggers retry with correct delay sequence
- All 3 retries exhausted raises RuntimeError with actionable message
"""

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, mock_open, patch

import pytest
from filelock import Timeout


# Stub out heavy dependencies that wave_plan_consumer imports at module level
# so we can import the class without needing the full runtime environment.
sys.modules.setdefault("shared", MagicMock())
sys.modules.setdefault("shared.path_resolver", MagicMock())
sys.modules.setdefault("shared.platform_config", MagicMock())
sys.modules.setdefault("api", MagicMock())
sys.modules.setdefault("api.app", MagicMock())

from core.wave_plan_consumer import LOCK_BACKOFF_DELAYS, WavePlanConsumer


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_consumer(tmp_path) -> WavePlanConsumer:
    """Create a WavePlanConsumer with temp paths."""
    wave_plan = tmp_path / "wave_plan.json"
    wave_plan.write_text(json.dumps({"waves": []}))
    return WavePlanConsumer(
        wave_plan_path=str(wave_plan),
        artifacts_base_dir=str(tmp_path / "artifacts"),
        output_base_dir=str(tmp_path / "output"),
    )


def _timeout_context():
    """Return a context manager that raises Timeout on __enter__."""
    ctx = MagicMock()
    ctx.__enter__ = MagicMock(side_effect=Timeout("/fake.lock"))
    ctx.__exit__ = MagicMock(return_value=False)
    return ctx


# ---------------------------------------------------------------------------
# Tests: Lock acquired on first try succeeds
# ---------------------------------------------------------------------------

class TestLockAcquiredOnFirstTry:
    """Lock acquired on first try succeeds."""

    def test_load_returns_data_on_first_acquire(self, tmp_path):
        consumer = _make_consumer(tmp_path)
        plan_path = str(tmp_path / "wp.json")
        expected = {"waves": [{"wave_id": "w1"}]}
        Path(plan_path).write_text(json.dumps(expected))

        result = consumer._load_wave_plan_locked(plan_path)
        assert result == expected

    def test_save_writes_data_on_first_acquire(self, tmp_path):
        consumer = _make_consumer(tmp_path)
        plan_path = str(tmp_path / "wp.json")
        Path(plan_path).write_text("{}")

        data = {"waves": [{"wave_id": "w2", "programs": []}]}
        consumer._save_wave_plan_locked(plan_path, data)

        written = json.loads(Path(plan_path).read_text())
        assert written == data


# ---------------------------------------------------------------------------
# Tests: Timeout triggers retry with correct delay sequence
# ---------------------------------------------------------------------------

class TestTimeoutTriggersRetry:
    """Timeout triggers retry with correct delay sequence."""

    @patch("core.wave_plan_consumer.FileLock")
    def test_load_retries_on_timeout_then_succeeds(
        self, mock_filelock_cls, tmp_path
    ):
        """First attempt times out, second succeeds."""
        consumer = _make_consumer(tmp_path)
        mock_lock = MagicMock()
        mock_filelock_cls.return_value = mock_lock

        expected_data = {"waves": [{"wave_id": "w1"}]}

        ctx_ok = MagicMock()
        ctx_ok.__enter__ = MagicMock(return_value=None)
        ctx_ok.__exit__ = MagicMock(return_value=False)

        mock_lock.acquire.side_effect = [
            _timeout_context(),  # 1st attempt (delay=1): timeout
            ctx_ok,              # 2nd attempt (delay=2): success
        ]

        m = mock_open(read_data=json.dumps(expected_data))
        with patch("builtins.open", m):
            result = consumer._load_wave_plan_locked("/fake/path.json")

        assert result == expected_data
        # No time.sleep — lock.acquire(timeout=delay) already provides the wait

    @patch("core.wave_plan_consumer.FileLock")
    def test_save_retries_twice_then_succeeds(
        self, mock_filelock_cls, tmp_path
    ):
        """First two attempts time out, third succeeds."""
        consumer = _make_consumer(tmp_path)
        mock_lock = MagicMock()
        mock_filelock_cls.return_value = mock_lock

        ctx_ok = MagicMock()
        ctx_ok.__enter__ = MagicMock(return_value=None)
        ctx_ok.__exit__ = MagicMock(return_value=False)

        mock_lock.acquire.side_effect = [
            _timeout_context(),  # delay=1: timeout
            _timeout_context(),  # delay=2: timeout
            ctx_ok,              # delay=4: success
        ]

        m = mock_open()
        with patch("builtins.open", m):
            consumer._save_wave_plan_locked("/fake/path.json", {"waves": []})

        # No time.sleep — lock.acquire(timeout=delay) already provides the wait

    def test_backoff_delays_match_hld_spec(self):
        """LOCK_BACKOFF_DELAYS matches HLD v7.0 spec [1, 2, 4]."""
        assert LOCK_BACKOFF_DELAYS == [1, 2, 4]


# ---------------------------------------------------------------------------
# Tests: All 3 retries exhausted raises RuntimeError
# ---------------------------------------------------------------------------

class TestAllRetriesExhaustedRaisesRuntimeError:
    """All 3 retries exhausted raises RuntimeError with actionable message."""

    @patch("core.wave_plan_consumer.FileLock")
    def test_load_raises_after_all_retries(
        self, mock_filelock_cls, tmp_path
    ):
        consumer = _make_consumer(tmp_path)
        mock_lock = MagicMock()
        mock_filelock_cls.return_value = mock_lock
        mock_lock.acquire.side_effect = [
            _timeout_context(),
            _timeout_context(),
            _timeout_context(),
        ]

        with pytest.raises(RuntimeError, match="lock failed after 3 attempts"):
            consumer._load_wave_plan_locked("/fake/path.json")

    @patch("core.wave_plan_consumer.FileLock")
    def test_save_raises_after_all_retries(
        self, mock_filelock_cls, tmp_path
    ):
        consumer = _make_consumer(tmp_path)
        mock_lock = MagicMock()
        mock_filelock_cls.return_value = mock_lock
        mock_lock.acquire.side_effect = [
            _timeout_context(),
            _timeout_context(),
            _timeout_context(),
        ]

        with pytest.raises(RuntimeError, match="lock.*after 3 attempts"):
            consumer._save_wave_plan_locked("/fake/path.json", {"waves": []})

    @patch("core.wave_plan_consumer.FileLock")
    def test_error_message_mentions_stale_locks(
        self, mock_filelock_cls, tmp_path
    ):
        consumer = _make_consumer(tmp_path)
        mock_lock = MagicMock()
        mock_filelock_cls.return_value = mock_lock
        mock_lock.acquire.side_effect = [
            _timeout_context(),
            _timeout_context(),
            _timeout_context(),
        ]

        with pytest.raises(RuntimeError, match="stale locks"):
            consumer._load_wave_plan_locked("/fake/path.json")
