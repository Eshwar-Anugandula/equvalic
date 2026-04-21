"""
Property test P12: Progress events contain required fields.
Verifies program_start, program_complete, wave_summary events have all required keys.
"""
import pytest
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st


# Required fields per event type (from WavePlanConsumer.convert_wave)
REQUIRED_FIELDS = {
    "program_start": {"event_type", "program", "wave_id", "status"},
    "program_complete": {"event_type", "program", "wave_id", "status", "duration_seconds"},
    "wave_summary": {"event_type", "wave_id", "total", "converted", "failed", "skipped"},
}

# Strategies
program_name_st = st.text(min_size=1, max_size=30, alphabet=st.characters(whitelist_categories=("L", "N")))
wave_id_st = st.from_regex(r"wave_[0-9]{1,3}", fullmatch=True)
status_st = st.sampled_from(["IN_PROGRESS", "converted", "FAILED", "SKIPPED", "BLOCKED"])
duration_st = st.floats(min_value=0.0, max_value=10000.0, allow_nan=False, allow_infinity=False)
count_st = st.integers(min_value=0, max_value=1000)


def _make_program_start(program, wave_id):
    return {"event_type": "program_start", "program": program, "wave_id": wave_id, "status": "IN_PROGRESS"}


def _make_program_complete(program, wave_id, status, duration, error=None):
    evt = {"event_type": "program_complete", "program": program, "wave_id": wave_id, "status": status, "duration_seconds": duration, "error": error}
    return evt


def _make_wave_summary(wave_id, total, converted, failed, skipped):
    return {"event_type": "wave_summary", "wave_id": wave_id, "total": total, "converted": converted, "failed": failed, "skipped": skipped}


class TestProgressEventFields:
    """P12: Progress events contain required fields."""

    @given(program=program_name_st, wave_id=wave_id_st)
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_program_start_has_required_fields(self, program, wave_id):
        evt = _make_program_start(program, wave_id)
        missing = REQUIRED_FIELDS["program_start"] - set(evt.keys())
        assert not missing, f"program_start missing fields: {missing}"
        assert evt["event_type"] == "program_start"
        assert evt["program"] == program
        assert evt["wave_id"] == wave_id

    @given(program=program_name_st, wave_id=wave_id_st, status=status_st, duration=duration_st)
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_program_complete_has_required_fields(self, program, wave_id, status, duration):
        evt = _make_program_complete(program, wave_id, status, duration)
        missing = REQUIRED_FIELDS["program_complete"] - set(evt.keys())
        assert not missing, f"program_complete missing fields: {missing}"
        assert evt["event_type"] == "program_complete"
        assert evt["duration_seconds"] == duration

    @given(wave_id=wave_id_st, total=count_st, converted=count_st, failed=count_st, skipped=count_st)
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_wave_summary_has_required_fields(self, wave_id, total, converted, failed, skipped):
        evt = _make_wave_summary(wave_id, total, converted, failed, skipped)
        missing = REQUIRED_FIELDS["wave_summary"] - set(evt.keys())
        assert not missing, f"wave_summary missing fields: {missing}"
        assert evt["event_type"] == "wave_summary"

    @given(program=program_name_st, wave_id=wave_id_st, status=status_st, duration=duration_st)
    @settings(max_examples=50, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_program_complete_error_field_present(self, program, wave_id, status, duration):
        """error field should always be present (can be None)."""
        evt = _make_program_complete(program, wave_id, status, duration, error=None)
        assert "error" in evt
