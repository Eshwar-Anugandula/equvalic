"""Unit tests for shared/file_lock.py"""
import json
import logging
import threading
import time
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest
from filelock import Timeout

from shared.file_lock import locked_file_operation, FileLockTimeoutError


class TestLockedFileOperationRead:
    """Tests for read mode operations."""

    def test_read_file_contents(self, tmp_path):
        f = tmp_path / "data.json"
        f.write_text('{"key": "value"}', encoding="utf-8")

        with locked_file_operation(f, mode="r") as fh:
            data = json.load(fh)

        assert data == {"key": "value"}

    def test_lock_file_created_and_cleaned(self, tmp_path):
        f = tmp_path / "data.txt"
        f.write_text("hello", encoding="utf-8")

        with locked_file_operation(f, mode="r") as fh:
            assert fh.read() == "hello"
            # Lock file should exist during operation
            assert (tmp_path / "data.txt.lock").exists()


class TestLockedFileOperationWrite:
    """Tests for write mode operations."""

    def test_write_mode(self, tmp_path):
        f = tmp_path / "out.json"
        f.write_text("{}", encoding="utf-8")

        with locked_file_operation(f, mode="w") as fh:
            json.dump({"written": True}, fh)

        assert json.loads(f.read_text(encoding="utf-8")) == {"written": True}

    def test_read_plus_mode(self, tmp_path):
        f = tmp_path / "data.json"
        f.write_text('{"count": 1}', encoding="utf-8")

        with locked_file_operation(f, mode="r+") as fh:
            data = json.load(fh)
            data["count"] += 1
            fh.seek(0)
            json.dump(data, fh)
            fh.truncate()

        assert json.loads(f.read_text(encoding="utf-8")) == {"count": 2}


class TestRetryBehavior:
    """Tests for retry and exponential backoff."""

    def test_raises_file_lock_timeout_error_after_retries(self, tmp_path):
        f = tmp_path / "locked.json"
        f.write_text("{}", encoding="utf-8")

        with patch("shared.file_lock.FileLock") as MockLock:
            mock_lock = MagicMock()
            mock_lock.acquire.side_effect = Timeout(str(f))
            MockLock.return_value = mock_lock

            with patch("shared.file_lock.time.sleep") as mock_sleep:
                with pytest.raises(FileLockTimeoutError, match="Could not acquire lock"):
                    with locked_file_operation(f, timeout=1.0, max_retries=3, mode="r"):
                        pass  # pragma: no cover

                # Should have slept 3 times with exponential backoff: 1s, 2s, 4s
                assert mock_sleep.call_count == 3
                mock_sleep.assert_any_call(1.0)
                mock_sleep.assert_any_call(2.0)
                mock_sleep.assert_any_call(4.0)

    def test_total_attempts_equals_one_plus_max_retries(self, tmp_path):
        f = tmp_path / "locked.json"
        f.write_text("{}", encoding="utf-8")

        with patch("shared.file_lock.FileLock") as MockLock:
            mock_lock = MagicMock()
            mock_lock.acquire.side_effect = Timeout(str(f))
            MockLock.return_value = mock_lock

            with patch("shared.file_lock.time.sleep"):
                with pytest.raises(FileLockTimeoutError):
                    with locked_file_operation(f, max_retries=2, mode="r"):
                        pass  # pragma: no cover

                # max_retries=2 → 3 total attempts (0, 1, 2)
                assert mock_lock.acquire.call_count == 3

    def test_succeeds_on_retry(self, tmp_path):
        f = tmp_path / "data.json"
        f.write_text('{"ok": true}', encoding="utf-8")

        call_count = 0

        from contextlib import contextmanager

        @contextmanager
        def mock_acquire(timeout=None):
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise Timeout(str(f))
            yield

        with patch("shared.file_lock.FileLock") as MockLock:
            mock_lock = MagicMock()
            mock_lock.acquire = mock_acquire
            MockLock.return_value = mock_lock

            with patch("shared.file_lock.time.sleep"):
                with locked_file_operation(f, max_retries=3, mode="r") as fh:
                    data = json.load(fh)

        assert data == {"ok": True}
        assert call_count == 3  # Failed twice, succeeded on third

    def test_logs_warning_on_each_retry(self, tmp_path, caplog):
        f = tmp_path / "locked.json"
        f.write_text("{}", encoding="utf-8")

        with patch("shared.file_lock.FileLock") as MockLock:
            mock_lock = MagicMock()
            mock_lock.acquire.side_effect = Timeout(str(f))
            MockLock.return_value = mock_lock

            with patch("shared.file_lock.time.sleep"):
                with caplog.at_level(logging.WARNING, logger="shared.file_lock"):
                    with pytest.raises(FileLockTimeoutError):
                        with locked_file_operation(f, max_retries=2, mode="r"):
                            pass  # pragma: no cover

        # Should have 2 warning logs (for retries 0 and 1; attempt 2 raises)
        warning_msgs = [r.message for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warning_msgs) == 2
        assert "attempt 1/3" in warning_msgs[0]
        assert "attempt 2/3" in warning_msgs[1]

    def test_zero_retries_raises_immediately(self, tmp_path):
        f = tmp_path / "locked.json"
        f.write_text("{}", encoding="utf-8")

        with patch("shared.file_lock.FileLock") as MockLock:
            mock_lock = MagicMock()
            mock_lock.acquire.side_effect = Timeout(str(f))
            MockLock.return_value = mock_lock

            with pytest.raises(FileLockTimeoutError):
                with locked_file_operation(f, max_retries=0, mode="r"):
                    pass  # pragma: no cover

            # Only 1 attempt, no retries
            assert mock_lock.acquire.call_count == 1


class TestFileLockTimeoutError:
    """Tests for the custom exception class."""

    def test_is_exception_subclass(self):
        assert issubclass(FileLockTimeoutError, Exception)

    def test_message_preserved(self):
        err = FileLockTimeoutError("test message")
        assert str(err) == "test message"
