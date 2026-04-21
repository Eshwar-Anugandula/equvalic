"""
Property test P2: Artifact validation round trip.

Generates random valid artifacts, validates them against schemas,
verifies zero errors. Then mutates required fields and verifies
validation catches the errors.

Validates: Req 2.1-2.7
"""

import json
import tempfile
from pathlib import Path

import pytest
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

from shared.artifact_validator import ArtifactValidator, ValidationError

SCHEMAS_DIR = Path("shared/schemas")


def _validator():
    return ArtifactValidator(SCHEMAS_DIR)


# --- Strategies ---

_program_name = st.text(
    alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_",
    min_size=1, max_size=12,
)

_wave_plan_st = st.fixed_dictionaries({
    "project_id": st.text(min_size=1, max_size=20, alphabet="abcdefghijklmnopqrstuvwxyz0123456789_"),
    "created_at": st.just("2026-01-01T00:00:00Z"),
    "waves": st.lists(
        st.fixed_dictionaries({
            "wave_id": st.integers(min_value=1, max_value=99).map(lambda i: f"wave_{i}"),
            "programs": st.lists(
                st.fixed_dictionaries({
                    "program_name": _program_name,
                    "status": st.sampled_from(["PENDING", "NOT_STARTED", "CONVERTED", "FAILED"]),
                }),
                min_size=1, max_size=5,
            ),
        }),
        min_size=1, max_size=3,
    ),
})

_ir_st = st.fixed_dictionaries({
    "program_id": _program_name,
    "program_name": _program_name,
    "data_division": st.just({}),
    "procedure_division": st.just({}),
})

_manifest_st = st.fixed_dictionaries({
    "classes": st.lists(
        st.fixed_dictionaries({
            "name": st.text(min_size=1, max_size=20, alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ"),
            "type": st.sampled_from(["service", "entity", "repository", "domain"]),
        }),
        min_size=1, max_size=3,
    ),
    "programs": st.lists(
        st.fixed_dictionaries({
            "name": _program_name,
        }),
        min_size=1, max_size=5,
    ),
})


class TestArtifactValidationRoundTrip:

    @given(data=_wave_plan_st)
    @settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    def test_valid_wave_plan_passes(self, data):
        v = _validator()
        errors = v.validate(data, "wave_plan")
        assert errors == [], f"Valid wave plan failed: {errors}"

    @given(data=_ir_st)
    @settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    def test_valid_ir_passes(self, data):
        v = _validator()
        errors = v.validate(data, "ir")
        assert errors == [], f"Valid IR failed: {errors}"

    @given(data=_manifest_st)
    @settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    def test_valid_manifest_passes(self, data):
        v = _validator()
        errors = v.validate(data, "enriched_manifest")
        assert errors == [], f"Valid manifest failed: {errors}"

    def test_missing_project_id_caught(self):
        v = _validator()
        bad = {"created_at": "2026-01-01T00:00:00Z", "waves": [{"wave_id": "wave_1", "programs": [{"program_name": "X", "status": "PENDING"}]}]}
        errors = v.validate(bad, "wave_plan")
        assert len(errors) > 0
        assert any("project_id" in e.message for e in errors)

    def test_missing_waves_caught(self):
        v = _validator()
        bad = {"project_id": "test", "created_at": "2026-01-01T00:00:00Z"}
        errors = v.validate(bad, "wave_plan")
        assert len(errors) > 0

    def test_invalid_status_caught(self):
        v = _validator()
        bad = {
            "project_id": "test",
            "created_at": "2026-01-01T00:00:00Z",
            "waves": [{"wave_id": "wave_1", "programs": [{"program_name": "X", "status": "INVALID_STATUS"}]}],
        }
        errors = v.validate(bad, "wave_plan")
        assert len(errors) > 0

    def test_missing_ir_fields_caught(self):
        v = _validator()
        bad = {"program_id": "X"}  # missing program_name, data_division, procedure_division
        errors = v.validate(bad, "ir")
        assert len(errors) >= 3

    @given(data=_wave_plan_st)
    @settings(max_examples=30, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    def test_validate_file_round_trip(self, data):
        v = _validator()
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump(data, f)
            f.flush()
            errors = v.validate_file(f.name, "wave_plan")
        assert errors == []
