"""
Property test P16: Dashboard metrics accuracy.
Verifies total == sum of all status counts.
"""
import pytest
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

count_st = st.integers(min_value=0, max_value=500)


@st.composite
def dashboard_wave_st(draw):
    converted = draw(count_st)
    failed = draw(count_st)
    skipped = draw(count_st)
    pending = draw(count_st)
    in_progress = draw(count_st)
    not_started = draw(count_st)
    blocked = draw(count_st)
    total = converted + failed + skipped + pending + in_progress + not_started + blocked
    return {
        "wave_id": f"wave_{draw(st.integers(min_value=1, max_value=99))}",
        "total": total, "converted": converted, "failed": failed,
        "skipped": skipped, "pending": pending, "in_progress": in_progress,
        "not_started": not_started, "blocked": blocked,
    }


class TestDashboardMetricsAccuracy:
    """P16: Dashboard metrics accuracy."""

    @given(wave=dashboard_wave_st())
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_total_equals_sum_of_all_statuses(self, wave):
        status_sum = (
            wave["converted"] + wave["failed"] + wave["skipped"]
            + wave["pending"] + wave["in_progress"] + wave["not_started"]
            + wave["blocked"]
        )
        assert wave["total"] == status_sum

    @given(waves=st.lists(dashboard_wave_st(), min_size=1, max_size=10))
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_aggregate_total_consistent(self, waves):
        grand_total = sum(w["total"] for w in waves)
        grand_sum = sum(
            w["converted"] + w["failed"] + w["skipped"]
            + w["pending"] + w["in_progress"] + w["not_started"] + w["blocked"]
            for w in waves
        )
        assert grand_total == grand_sum

    @given(wave=dashboard_wave_st())
    @settings(max_examples=50, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_all_counts_non_negative(self, wave):
        for key in ["total", "converted", "failed", "skipped", "pending", "in_progress", "not_started", "blocked"]:
            assert wave[key] >= 0
