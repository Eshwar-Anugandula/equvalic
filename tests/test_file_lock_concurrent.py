"""
Property-based test P7: Concurrent wave plan writes.

Simulates 5 concurrent writers to a temp wave_plan.json using
locked_file_operation(mode="w") from shared.file_lock.

Verifies:
1. Concurrent writes produce valid JSON (no corruption)
2. Final file content is exactly one of the written values
3. All writers complete without exceptions (no deadlocks)

Validates: Requirements 4.1–4.2
"""

import json
import tempfile
import threading
from pathlib import Path
from typing import List, Any

import pytest
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

from shared.file_lock import locked_file_operation


# --- Strategies ---

# Generate 5 distinct JSON-serializable values for concurrent writers
json_value_st = st.one_of(
    st.dictionaries(
        keys=st.text(
            alphabet=st.characters(whitelist_categories=("L", "N")),
            min_size=1,
            max_size=10,
        ),
        values=st.one_of(
            st.integers(min_value=-1000, max_value=1000),
            st.text(min_size=0, max_size=20),
            st.booleans(),
        ),
        min_size=1,
        max_size=5,
    ),
    st.lists(
        st.integers(min_value=-1000, max_value=1000),
        min_size=1,
        max_size=10,
    ),
)

five_values_st = st.lists(json_value_st, min_size=5, max_size=5)


# --- Helpers ---

def _write_value(file_path: Path, value: Any, errors: List[Exception], index: int) -> None:
    """Writer function for each thread. Writes JSON value using locked_file_operation."""
    try:
        with locked_file_operation(file_path, timeout=10.0, max_retries=3, mode="w") as fh:
            json.dump(value, fh)
    except Exception as e:
        errors[index] = e


def _run_concurrent_writes(file_path: Path, values: List[Any]) -> List[Exception]:
    """Spawn 5 threads that concurrently write to the same file. Returns list of errors (None if no error)."""
    errors: List[Exception] = [None] * len(values)
    threads = []
    for i, value in enumerate(values):
        t = threading.Thread(target=_write_value, args=(file_path, value, errors, i))
        threads.append(t)

    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)

    return errors


# --- Property Tests ---


class TestFileLockConcurrentProperties:
    """P7: Concurrent wave plan writes property tests."""

    @given(values=five_values_st)
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow],
        deadline=None,
    )
    def test_concurrent_writes_produce_valid_json(self, values):
        """
        **Validates: Requirements 4.1–4.2**

        When 5 threads concurrently write different JSON data to the same file
        using locked_file_operation(mode="w"), the resulting file must contain
        valid JSON (no corruption or interleaving).
        """
        tmp_dir = tempfile.mkdtemp()
        file_path = Path(tmp_dir) / "wave_plan.json"
        # Create the file so it exists for the first writer
        file_path.write_text("{}", encoding="utf-8")

        _run_concurrent_writes(file_path, values)

        # File must be valid JSON
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()
        parsed = json.loads(content)  # Must not raise
        assert parsed is not None

    @given(values=five_values_st)
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow],
        deadline=None,
    )
    def test_final_content_is_exactly_one_written_value(self, values):
        """
        **Validates: Requirements 4.1–4.2**

        After 5 concurrent writers complete, the file content must match
        exactly one of the 5 written values — no partial writes or
        interleaved content.
        """
        tmp_dir = tempfile.mkdtemp()
        file_path = Path(tmp_dir) / "wave_plan.json"
        file_path.write_text("{}", encoding="utf-8")

        _run_concurrent_writes(file_path, values)

        with open(file_path, "r", encoding="utf-8") as f:
            final_content = json.load(f)

        # Serialize each value to compare consistently
        serialized_values = [json.loads(json.dumps(v)) for v in values]
        assert final_content in serialized_values, (
            f"Final file content {final_content} does not match any of the "
            f"5 written values: {serialized_values}"
        )

    @given(values=five_values_st)
    @settings(
        max_examples=100,
        suppress_health_check=[HealthCheck.too_slow],
        deadline=None,
    )
    def test_all_writers_complete_without_exceptions(self, values):
        """
        **Validates: Requirements 4.1–4.2**

        All 5 concurrent writer threads must complete without raising
        any exceptions — no deadlocks, no unhandled errors.
        """
        tmp_dir = tempfile.mkdtemp()
        file_path = Path(tmp_dir) / "wave_plan.json"
        file_path.write_text("{}", encoding="utf-8")

        errors = _run_concurrent_writes(file_path, values)

        for i, err in enumerate(errors):
            assert err is None, (
                f"Writer thread {i} raised an exception: {err}"
            )
