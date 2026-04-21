"""
Property-based test P5: Pipeline state machine.

Generates random pipeline configs and verifies:
1. State sequence is always ANALYZING → PLANNING → VALIDATING → CONVERTING → COMPLETED
2. No step is skipped (all 4 intermediate states appear)
3. Final state is always COMPLETED when all steps succeed

Validates: Requirements 3.1–3.2
"""

import sys
from pathlib import Path

_backend_dir = str(
    Path(__file__).resolve().parent.parent
    / "Code_converter_analysis"
    / "c2j_analysis_engine"
    / "backend_engine_cbl_java"
)
if _backend_dir not in sys.path:
    sys.path.insert(0, _backend_dir)

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

from services.pipeline_manager import (
    PipelineManager,
    PipelineStatus,
    _active_pipelines,
)


# --- Strategies ---

# Generate random config dicts to feed into pipeline.run()
random_config_st = st.dictionaries(
    keys=st.text(min_size=1, max_size=5, alphabet=st.characters(whitelist_categories=("L", "N"))),
    values=st.integers(min_value=-1000, max_value=1000),
    min_size=0,
    max_size=5,
)


# --- Helpers ---

def _make_mocks():
    """Create all mocks needed for a successful pipeline run."""
    mock_cfg = MagicMock()
    mock_cfg.get = MagicMock(return_value="shared/schemas")

    mock_validator = MagicMock()
    mock_validator.validate_project_artifacts.return_value = []

    mock_client = MagicMock()
    mock_client.convert_all_waves = AsyncMock(return_value={})

    mock_resolver = MagicMock()
    mock_resolver.resolve_wave_plan_path.return_value = Path("/tmp/proj/analysis/wave_plan.json")
    mock_resolver.resolve_artifacts_dir.return_value = Path("/tmp/proj/analysis")

    return mock_cfg, mock_validator, mock_client, mock_resolver


def _patch_run_imports(mock_cfg, mock_validator, mock_client, mock_resolver):
    """Patch the lazy imports inside PipelineManager.run()."""
    return patch.dict("sys.modules", {
        "shared.artifact_validator": MagicMock(
            ArtifactValidator=MagicMock(return_value=mock_validator)
        ),
        "shared.platform_config": MagicMock(
            PlatformConfig=MagicMock(load=MagicMock(return_value=mock_cfg))
        ),
        "services.conversion_engine_client": MagicMock(
            ConversionEngineClient=MagicMock(return_value=mock_client)
        ),
        "shared.path_resolver": MagicMock(PathResolver=mock_resolver),
        "services.progress_hub": MagicMock(progress_hub=MagicMock()),
    })


# --- Property Tests ---


class TestPipelineStateMachineProperties:
    """P5: Pipeline state machine property tests."""

    @pytest.fixture(autouse=True)
    def clear_registry(self):
        _active_pipelines.clear()
        yield
        _active_pipelines.clear()

    @given(config=random_config_st)
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_state_sequence_is_always_correct(self, config):
        """
        **Validates: Requirements 3.1–3.2**

        For any random config dict, when all pipeline steps succeed,
        the state transitions must follow the exact sequence:
        ANALYZING → PLANNING → VALIDATING → CONVERTING, ending at COMPLETED.
        """
        _active_pipelines.clear()
        mock_cfg, mock_validator, mock_client, mock_resolver = _make_mocks()
        mgr = PipelineManager.start_pipeline("test-proj", Path("/tmp/proj"), config)

        # Track state transitions by wrapping _set_status
        recorded_statuses = []
        original_set_status = mgr._set_status

        async def tracking_set_status(status, step):
            recorded_statuses.append(status)
            await original_set_status(status, step)

        mgr._set_status = tracking_set_status

        with _patch_run_imports(mock_cfg, mock_validator, mock_client, mock_resolver):
            state = asyncio.get_event_loop().run_until_complete(mgr.run(config))

        expected_sequence = [
            PipelineStatus.ANALYZING,
            PipelineStatus.PLANNING,
            PipelineStatus.VALIDATING,
            PipelineStatus.CONVERTING,
        ]
        assert recorded_statuses == expected_sequence, (
            f"Expected state sequence {[s.value for s in expected_sequence]}, "
            f"got {[s.value for s in recorded_statuses]}"
        )
        assert state.status == PipelineStatus.COMPLETED

    @given(config=random_config_st)
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_no_step_is_skipped(self, config):
        """
        **Validates: Requirements 3.1–3.2**

        For any random config dict, when all pipeline steps succeed,
        all 4 intermediate states (ANALYZING, PLANNING, VALIDATING, CONVERTING)
        must appear in the recorded transitions — none are skipped.
        """
        _active_pipelines.clear()
        mock_cfg, mock_validator, mock_client, mock_resolver = _make_mocks()
        mgr = PipelineManager.start_pipeline("test-proj", Path("/tmp/proj"), config)

        recorded_statuses = []
        original_set_status = mgr._set_status

        async def tracking_set_status(status, step):
            recorded_statuses.append(status)
            await original_set_status(status, step)

        mgr._set_status = tracking_set_status

        with _patch_run_imports(mock_cfg, mock_validator, mock_client, mock_resolver):
            asyncio.get_event_loop().run_until_complete(mgr.run(config))

        required_states = {
            PipelineStatus.ANALYZING,
            PipelineStatus.PLANNING,
            PipelineStatus.VALIDATING,
            PipelineStatus.CONVERTING,
        }
        recorded_set = set(recorded_statuses)
        missing = required_states - recorded_set
        assert not missing, (
            f"Steps were skipped! Missing states: {[s.value for s in missing]}. "
            f"Recorded: {[s.value for s in recorded_statuses]}"
        )

    @given(config=random_config_st)
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_final_state_is_always_completed(self, config):
        """
        **Validates: Requirements 3.1–3.2**

        For any random config dict, when all pipeline steps succeed,
        the final pipeline state must always be COMPLETED.
        """
        _active_pipelines.clear()
        mock_cfg, mock_validator, mock_client, mock_resolver = _make_mocks()
        mgr = PipelineManager.start_pipeline("test-proj", Path("/tmp/proj"), config)

        with _patch_run_imports(mock_cfg, mock_validator, mock_client, mock_resolver):
            state = asyncio.get_event_loop().run_until_complete(mgr.run(config))

        assert state.status == PipelineStatus.COMPLETED, (
            f"Expected final status COMPLETED, got {state.status.value}"
        )
        assert state.completed_at is not None, "completed_at should be set on success"
        assert state.error_step is None, "error_step should be None on success"
        assert state.error_details is None, "error_details should be None on success"
