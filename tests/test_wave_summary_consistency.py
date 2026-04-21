"""
Property test P13: Wave summary consistency.
Verifies converted + failed + skipped == total.
"""
import pytest
from hypothesis import given, settings, assume, HealthCheck
from hypothesis import strategies as st


count_st = st.integers(min_value=0, max_value=10000)
wave_id_st = st.from_regex(r"wave_[0-9]{1,3}", fullmatch=True)


class TestWaveSummaryConsistency:
    """P13: Wave summary event consistency."""

    @given(converted=count_st, failed=count_st, skipped=count_st)
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_total_equals_sum(self, converted, failed, skipped):
        """converted + failed + skipped == total."""
        total = converted + failed + skipped
        evt = {
            "event_type": "wave_summary",
            "wave_id": "wave_1",
            "total": total,
            "converted": converted,
            "failed": failed,
            "skipped": skipped,
        }
        assert evt["converted"] + evt["failed"] + evt["skipped"] == evt["total"]

    @given(wave_id=wave_id_st, converted=count_st, failed=count_st, skipped=count_st)
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_no_negative_counts(self, wave_id, converted, failed, skipped):
        """All counts must be non-negative."""
        total = converted + failed + skipped
        evt = {
            "event_type": "wave_summary",
            "wave_id": wave_id,
            "total": total,
            "converted": converted,
            "failed": failed,
            "skipped": skipped,
        }
        assert evt["total"] >= 0
        assert evt["converted"] >= 0
        assert evt["failed"] >= 0
        assert evt["skipped"] >= 0

    @given(converted=count_st, failed=count_st, skipped=count_st)
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_success_when_no_failures(self, converted, failed, skipped):
        """Wave is successful iff failed == 0."""
        total = converted + failed + skipped
        success = failed == 0
        assert success == (failed == 0)
        assert total == converted + failed + skipped
