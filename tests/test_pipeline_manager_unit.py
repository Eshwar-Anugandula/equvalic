"""
Unit tests for PipelineManager (Task 4.3).
Tests Req 3.1–3.4: Pipeline state machine, registry, cancel, failure handling.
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
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from services.pipeline_manager import (
    PipelineManager,
    PipelineState,
    PipelineStatus,
    PipelineAlreadyRunningError,
    _active_pipelines,
)


@pytest.fixture(autouse=True)
def clear_registry():
    """Ensure the global registry is clean before and after each test."""
    _active_pipelines.clear()
    yield
    _active_pipelines.clear()


class TestPipelineStatus:
    def test_enum_values(self):
        assert PipelineStatus.IDLE == "IDLE"
        assert PipelineStatus.ANALYZING == "ANALYZING"
        assert PipelineStatus.PLANNING == "PLANNING"
        assert PipelineStatus.VALIDATING == "VALIDATING"
        assert PipelineStatus.CONVERTING == "CONVERTING"
        assert PipelineStatus.COMPLETED == "COMPLETED"
        assert PipelineStatus.FAILED == "FAILED"

    def test_all_statuses_are_strings(self):
        for status in PipelineStatus:
            assert isinstance(status, str)
            assert isinstance(status.value, str)


class TestPipelineState:
    def test_default_state(self):
        state = PipelineState(project_id="test-project")
        assert state.project_id == "test-project"
        assert state.status == PipelineStatus.IDLE
        assert state.current_step == ""
        assert state.started_at is None
        assert state.completed_at is None
        assert state.error_step is None
        assert state.error_details is None
        assert state.progress == {}

    def test_custom_state(self):
        now = datetime.now(timezone.utc)
        state = PipelineState(
            project_id="proj-1",
            status=PipelineStatus.ANALYZING,
            current_step="Analyzing COBOL source",
            started_at=now,
        )
        assert state.status == PipelineStatus.ANALYZING
        assert state.started_at == now


class TestStartPipeline:
    def test_start_pipeline_creates_manager(self):
        mgr = PipelineManager.start_pipeline("proj-1", Path("/tmp/proj"), {})
        assert isinstance(mgr, PipelineManager)
        assert "proj-1" in _active_pipelines
        assert _active_pipelines["proj-1"] is mgr

    def test_start_pipeline_raises_if_already_running(self):
        PipelineManager.start_pipeline("proj-1", Path("/tmp/proj"), {})
        with pytest.raises(PipelineAlreadyRunningError):
            PipelineManager.start_pipeline("proj-1", Path("/tmp/proj"), {})

    def test_start_pipeline_allows_different_projects(self):
        mgr1 = PipelineManager.start_pipeline("proj-1", Path("/tmp/proj1"), {})
        mgr2 = PipelineManager.start_pipeline("proj-2", Path("/tmp/proj2"), {})
        assert "proj-1" in _active_pipelines
        assert "proj-2" in _active_pipelines
        assert mgr1 is not mgr2

    def test_initial_state_is_idle(self):
        mgr = PipelineManager.start_pipeline("proj-1", Path("/tmp/proj"), {})
        state = mgr.get_state()
        assert state.status == PipelineStatus.IDLE
        assert state.project_id == "proj-1"


class TestGetState:
    def test_get_state_returns_pipeline_state(self):
        mgr = PipelineManager("proj-1", Path("/tmp/proj"))
        state = mgr.get_state()
        assert isinstance(state, PipelineState)
        assert state.project_id == "proj-1"


class TestCancel:
    def test_cancel_sets_failed_status(self):
        mgr = PipelineManager.start_pipeline("proj-1", Path("/tmp/proj"), {})
        mgr.cancel()
        state = mgr.get_state()
        assert state.status == PipelineStatus.FAILED
        assert state.error_details == "Cancelled by user"
        assert state.completed_at is not None

    def test_cancel_removes_from_registry(self):
        mgr = PipelineManager.start_pipeline("proj-1", Path("/tmp/proj"), {})
        assert "proj-1" in _active_pipelines
        mgr.cancel()
        assert "proj-1" not in _active_pipelines

    def test_cancel_records_current_step(self):
        mgr = PipelineManager("proj-1", Path("/tmp/proj"))
        mgr._state.current_step = "Analyzing COBOL source"
        _active_pipelines["proj-1"] = mgr
        mgr.cancel()
        assert mgr.get_state().error_step == "Analyzing COBOL source"

    def test_cancel_when_not_in_registry_does_not_raise(self):
        mgr = PipelineManager("proj-1", Path("/tmp/proj"))
        # Not in registry — cancel should still work without error
        mgr.cancel()
        assert mgr.get_state().status == PipelineStatus.FAILED


def _make_mock_config():
    """Create a mock PlatformConfig that returns defaults."""
    mock_cfg = MagicMock()
    mock_cfg.get = MagicMock(return_value="shared/schemas")
    return mock_cfg


def _make_mock_validator(errors=None):
    """Create a mock ArtifactValidator."""
    mock_validator = MagicMock()
    mock_validator.validate_project_artifacts.return_value = errors or []
    return mock_validator


def _make_mock_client():
    """Create a mock ConversionEngineClient."""
    mock_client = MagicMock()
    mock_client.convert_all_waves = AsyncMock(return_value={})
    return mock_client


def _make_mock_resolver():
    """Create a mock PathResolver."""
    mock_resolver = MagicMock()
    mock_resolver.resolve_wave_plan_path.return_value = Path("/tmp/proj/analysis/wave_plan.json")
    mock_resolver.resolve_artifacts_dir.return_value = Path("/tmp/proj/analysis")
    return mock_resolver


def _patch_run_imports(mock_cfg, mock_validator, mock_client, mock_resolver):
    """Return a combined patch context for the lazy imports inside run()."""
    import contextlib

    @contextlib.contextmanager
    def combined():
        # Patch at the module level where the lazy imports resolve
        with patch.dict("sys.modules", {
            "shared.artifact_validator": MagicMock(ArtifactValidator=MagicMock(return_value=mock_validator)),
            "shared.platform_config": MagicMock(PlatformConfig=MagicMock(load=MagicMock(return_value=mock_cfg))),
            "services.conversion_engine_client": MagicMock(ConversionEngineClient=MagicMock(return_value=mock_client)),
            "shared.path_resolver": MagicMock(PathResolver=mock_resolver),
            "services.progress_hub": MagicMock(progress_hub=MagicMock()),
        }):
            yield

    return combined()


class TestRunSuccess:
    @pytest.mark.asyncio
    async def test_run_completes_all_steps(self):
        mgr = PipelineManager.start_pipeline("proj-1", Path("/tmp/proj"), {})

        mock_cfg = _make_mock_config()
        mock_validator = _make_mock_validator()
        mock_client = _make_mock_client()
        mock_resolver = _make_mock_resolver()

        with _patch_run_imports(mock_cfg, mock_validator, mock_client, mock_resolver):
            state = await mgr.run({})

        assert state.status == PipelineStatus.COMPLETED
        assert state.started_at is not None
        assert state.completed_at is not None
        assert state.error_step is None
        assert state.error_details is None
        assert "proj-1" not in _active_pipelines

    @pytest.mark.asyncio
    async def test_run_removes_from_registry_on_success(self):
        mgr = PipelineManager.start_pipeline("proj-1", Path("/tmp/proj"), {})

        mock_cfg = _make_mock_config()
        mock_validator = _make_mock_validator()
        mock_client = _make_mock_client()
        mock_resolver = _make_mock_resolver()

        with _patch_run_imports(mock_cfg, mock_validator, mock_client, mock_resolver):
            await mgr.run({})

        assert "proj-1" not in _active_pipelines


class TestRunFailure:
    @pytest.mark.asyncio
    async def test_run_sets_failed_on_analysis_error(self):
        mgr = PipelineManager.start_pipeline("proj-1", Path("/tmp/proj"), {})

        mock_cfg = _make_mock_config()
        mock_validator = _make_mock_validator()
        mock_client = _make_mock_client()
        mock_resolver = _make_mock_resolver()

        # Make _run_analysis raise
        mgr._run_analysis = AsyncMock(side_effect=RuntimeError("Analysis failed"))

        with _patch_run_imports(mock_cfg, mock_validator, mock_client, mock_resolver):
            state = await mgr.run({})

        assert state.status == PipelineStatus.FAILED
        assert state.error_step == "Analyzing COBOL source"
        assert "Analysis failed" in state.error_details
        assert state.completed_at is not None
        assert "proj-1" not in _active_pipelines

    @pytest.mark.asyncio
    async def test_run_sets_failed_on_validation_error(self):
        mgr = PipelineManager.start_pipeline("proj-1", Path("/tmp/proj"), {})

        mock_error = MagicMock()
        mock_error.file_path = "/tmp/test.json"
        mock_error.message = "Missing required field"
        mock_validator = _make_mock_validator(errors=[mock_error])
        mock_cfg = _make_mock_config()
        mock_client = _make_mock_client()
        mock_resolver = _make_mock_resolver()

        with _patch_run_imports(mock_cfg, mock_validator, mock_client, mock_resolver):
            state = await mgr.run({})

        assert state.status == PipelineStatus.FAILED
        assert state.error_step == "Validating artifacts"
        assert "Artifact validation failed" in state.error_details
        assert "proj-1" not in _active_pipelines

    @pytest.mark.asyncio
    async def test_run_removes_from_registry_on_failure(self):
        mgr = PipelineManager.start_pipeline("proj-1", Path("/tmp/proj"), {})

        mock_cfg = _make_mock_config()
        mock_validator = _make_mock_validator()
        mock_client = _make_mock_client()
        mock_resolver = _make_mock_resolver()

        mgr._run_analysis = AsyncMock(side_effect=RuntimeError("boom"))

        with _patch_run_imports(mock_cfg, mock_validator, mock_client, mock_resolver):
            await mgr.run({})

        assert "proj-1" not in _active_pipelines
