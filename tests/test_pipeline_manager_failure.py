"""
Property-based test P6: Pipeline failure halts.
For each step index (0-3): mock that step to raise an exception.
Verify: status = FAILED, error_step = failing step name, no subsequent steps executed.
Validates: Requirements 3.3
"""
import sys
from pathlib import Path
_backend_dir = str(Path(__file__).resolve().parent.parent / "Code_converter_analysis" / "c2j_analysis_engine" / "backend_engine_cbl_java")
if _backend_dir not in sys.path:
    sys.path.insert(0, _backend_dir)
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st
from services.pipeline_manager import PipelineManager, PipelineStatus, _active_pipelines

STEP_DESCRIPTIONS = ["Analyzing COBOL source", "Generating wave plan", "Validating artifacts", "Converting waves"]


def _make_mocks():
    mock_cfg = MagicMock()
    mock_cfg.get = MagicMock(return_value="shared/schemas")
    mock_validator = MagicMock()
    mock_validator.validate_project_artifacts.return_value = []
    mock_client = MagicMock()
    mock_client.convert_all_waves = AsyncMock(return_value={})
    mock_resolver = MagicMock()
    mock_resolver.resolve_wave_plan_path.return_value = Path("/tmp/p/analysis/wave_plan.json")
    mock_resolver.resolve_artifacts_dir.return_value = Path("/tmp/p/analysis")
    return mock_cfg, mock_validator, mock_client, mock_resolver


def _patch_imports(cfg, val, cli, res):
    return patch.dict("sys.modules", {
        "shared.artifact_validator": MagicMock(ArtifactValidator=MagicMock(return_value=val)),
        "shared.platform_config": MagicMock(PlatformConfig=MagicMock(load=MagicMock(return_value=cfg))),
        "services.conversion_engine_client": MagicMock(ConversionEngineClient=MagicMock(return_value=cli)),
        "shared.path_resolver": MagicMock(PathResolver=res),
        "services.progress_hub": MagicMock(progress_hub=MagicMock()),
    })


def _make_step_fail(mgr, step_index, mock_validator, mock_client):
    executed = []
    err = f"Injected failure at step {step_index}"
    orig_a = mgr._run_analysis
    orig_p = mgr._run_planning

    async def ta(config):
        executed.append(0)
        if step_index == 0:
            raise RuntimeError(err)
        return await orig_a(config)

    async def tp(config):
        executed.append(1)
        if step_index == 1:
            raise RuntimeError(err)
        return await orig_p(config)

    if step_index == 2:
        mock_validator.validate_project_artifacts.return_value = [MagicMock(file_path="bad.json", message="err")]
    else:
        mock_validator.validate_project_artifacts.return_value = []
    if step_index == 3:
        mock_client.convert_all_waves = AsyncMock(side_effect=RuntimeError(err))
    else:
        mock_client.convert_all_waves = AsyncMock(return_value={})

    ov = mock_validator.validate_project_artifacts

    def tv(*a, **kw):
        executed.append(2)
        return ov(*a, **kw)

    mock_validator.validate_project_artifacts = tv
    oc = mock_client.convert_all_waves

    async def tc(*a, **kw):
        executed.append(3)
        return await oc(*a, **kw)

    mock_client.convert_all_waves = tc
    mgr._run_analysis = ta
    mgr._run_planning = tp
    return executed


class TestPipelineFailureHalts:
    """P6: Pipeline failure halts at the failing step."""

    @pytest.fixture(autouse=True)
    def clear_registry(self):
        _active_pipelines.clear()
        yield
        _active_pipelines.clear()

    @given(step_index=st.integers(min_value=0, max_value=3))
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_failure_halts_at_step(self, step_index):
        _active_pipelines.clear()
        cfg, val, cli, res = _make_mocks()
        mgr = PipelineManager.start_pipeline("pf", Path("/tmp/p"), {})
        executed = _make_step_fail(mgr, step_index, val, cli)
        with _patch_imports(cfg, val, cli, res):
            state = asyncio.get_event_loop().run_until_complete(mgr.run({}))
        assert state.status == PipelineStatus.FAILED
        assert state.error_step == STEP_DESCRIPTIONS[step_index]
        assert state.error_details is not None and len(state.error_details) > 0
        for s in executed:
            assert s <= step_index
        assert executed == list(range(step_index + 1))
        assert "pf" not in _active_pipelines

    @pytest.mark.parametrize("step_index", [0, 1, 2, 3])
    def test_failure_deterministic(self, step_index):
        _active_pipelines.clear()
        cfg, val, cli, res = _make_mocks()
        mgr = PipelineManager.start_pipeline("pd", Path("/tmp/p"), {})
        executed = _make_step_fail(mgr, step_index, val, cli)
        with _patch_imports(cfg, val, cli, res):
            state = asyncio.get_event_loop().run_until_complete(mgr.run({}))
        assert state.status == PipelineStatus.FAILED
        assert state.error_step == STEP_DESCRIPTIONS[step_index]
        assert state.error_details is not None
        for s in executed:
            assert s <= step_index
        assert executed == list(range(step_index + 1))
        assert "pd" not in _active_pipelines

    def test_failure_preserves_timestamps(self):
        _active_pipelines.clear()
        cfg, val, cli, res = _make_mocks()
        mgr = PipelineManager.start_pipeline("pt", Path("/tmp/p"), {})
        _make_step_fail(mgr, 0, val, cli)
        with _patch_imports(cfg, val, cli, res):
            state = asyncio.get_event_loop().run_until_complete(mgr.run({}))
        assert state.status == PipelineStatus.FAILED
        assert state.completed_at is not None
        assert state.started_at is not None
        assert state.completed_at >= state.started_at
