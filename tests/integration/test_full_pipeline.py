"""End-to-end integration test for the full COBOL-to-Java pipeline."""

import json, shutil, sys, tempfile, types
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

_bd = str(
    Path(__file__).resolve().parent.parent.parent
    / "Code_converter_analysis" / "c2j_analysis_engine"
    / "backend_engine_cbl_java"
)
# Workspace root MUST be before _bd so workspace shared/ takes precedence
# over the backend's internal shared/ directory
_ws = str(Path(__file__).resolve().parent.parent.parent)
if _ws not in sys.path:
    sys.path.insert(0, _ws)
if _bd not in sys.path:
    sys.path.insert(1, _bd)

# Ensure the correct shared package is loaded (workspace root, not backend's)
# The backend has its own shared/ that shadows our installed shared package
for _k in list(sys.modules):
    if _k == "shared" or _k.startswith("shared."):
        del sys.modules[_k]

FIX = Path(__file__).resolve().parent.parent.parent / "test_fixtures"


def _cp(dest):
    shutil.copytree(FIX / "analysis", dest / "analysis")


def _mock_ce():
    mi = AsyncMock()
    mc = MagicMock(return_value=mi)
    mod = types.ModuleType("services.conversion_engine_client")
    mod.ConversionEngineClient = mc
    return mod


class TestFullPipelineIntegration:

    @pytest.mark.asyncio
    async def test_pipeline_runs_to_completed(self):
        from services.pipeline_manager import (
            PipelineManager, PipelineStatus, _active_pipelines,
        )
        mod = _mock_ce()
        with tempfile.TemporaryDirectory() as tmp:
            pd = Path(tmp)
            _cp(pd)
            _active_pipelines.clear()
            mgr = PipelineManager.start_pipeline("HT", pd, {})
            with patch.object(mgr, "_run_analysis", new_callable=AsyncMock), \
                 patch.object(mgr, "_run_planning", new_callable=AsyncMock), \
                 patch.dict(sys.modules, {"services.conversion_engine_client": mod}):
                state = await mgr.run({})
            assert state.status == PipelineStatus.COMPLETED
            assert state.started_at is not None
            assert state.completed_at is not None
            assert state.error_step is None
            assert "HT" not in _active_pipelines

    @pytest.mark.asyncio
    async def test_pipeline_rejects_concurrent(self):
        from services.pipeline_manager import (
            PipelineManager, PipelineAlreadyRunningError, _active_pipelines,
        )
        _active_pipelines.clear()
        with tempfile.TemporaryDirectory() as tmp:
            pd = Path(tmp)
            _cp(pd)
            PipelineManager.start_pipeline("HT", pd, {})
            with pytest.raises(PipelineAlreadyRunningError):
                PipelineManager.start_pipeline("HT", pd, {})
            _active_pipelines.clear()

    @pytest.mark.asyncio
    async def test_pipeline_state_sequence(self):
        from services.pipeline_manager import (
            PipelineManager, PipelineStatus, _active_pipelines,
        )
        _active_pipelines.clear()
        obs = []
        mod = _mock_ce()
        with tempfile.TemporaryDirectory() as tmp:
            pd = Path(tmp)
            _cp(pd)
            mgr = PipelineManager.start_pipeline("HT", pd, {})
            orig = mgr._set_status
            async def track(s, st):
                obs.append(s)
                await orig(s, st)
            with patch.object(mgr, "_set_status", side_effect=track), \
                 patch.object(mgr, "_run_analysis", new_callable=AsyncMock), \
                 patch.object(mgr, "_run_planning", new_callable=AsyncMock), \
                 patch.dict(sys.modules, {"services.conversion_engine_client": mod}):
                await mgr.run({})
            assert obs == [
                PipelineStatus.ANALYZING, PipelineStatus.PLANNING,
                PipelineStatus.VALIDATING, PipelineStatus.CONVERTING,
            ]
            _active_pipelines.clear()

    @pytest.mark.asyncio
    async def test_pipeline_failure_halts(self):
        from services.pipeline_manager import (
            PipelineManager, PipelineStatus, _active_pipelines,
        )
        _active_pipelines.clear()
        mod = _mock_ce()
        with tempfile.TemporaryDirectory() as tmp:
            pd = Path(tmp)
            _cp(pd)
            mgr = PipelineManager.start_pipeline("HT", pd, {})
            async def fail(_):
                raise RuntimeError("Analysis engine unavailable")
            with patch.object(mgr, "_run_analysis", side_effect=fail), \
                 patch.object(mgr, "_run_planning", new_callable=AsyncMock) as mp, \
                 patch.dict(sys.modules, {"services.conversion_engine_client": mod}):
                state = await mgr.run({})
            assert state.status == PipelineStatus.FAILED
            assert state.error_step == "Analyzing COBOL source"
            assert "Analysis engine unavailable" in state.error_details
            mp.assert_not_called()
            _active_pipelines.clear()

    @pytest.mark.asyncio
    async def test_pipeline_cancel(self):
        from services.pipeline_manager import (
            PipelineManager, PipelineStatus, _active_pipelines,
        )
        _active_pipelines.clear()
        with tempfile.TemporaryDirectory() as tmp:
            mgr = PipelineManager.start_pipeline("HT", Path(tmp), {})
            assert "HT" in _active_pipelines
            mgr.cancel()
            assert mgr.get_state().status == PipelineStatus.FAILED
            assert "HT" not in _active_pipelines


class TestHealthAggregatorIntegration:

    @pytest.mark.asyncio
    async def test_healthy_when_ce_running(self):
        from services.health_aggregator import HealthAggregator
        mm = MagicMock()
        mm.is_healthy = AsyncMock(return_value=True)
        mm.uptime = 120.5
        mm.last_health_check = None
        with patch("services.health_aggregator.get_conversion_engine_manager", return_value=mm):
            r = await HealthAggregator().check()
        assert r.overall == "HEALTHY"
        assert r.analysis_engine["status"] == "up"
        assert r.conversion_engine["status"] == "up"

    @pytest.mark.asyncio
    async def test_degraded_when_ce_down(self):
        from services.health_aggregator import HealthAggregator
        mm = MagicMock()
        mm.is_healthy = AsyncMock(return_value=False)
        mm.uptime = 0
        mm.last_health_check = None
        with patch("services.health_aggregator.get_conversion_engine_manager", return_value=mm):
            r = await HealthAggregator().check()
        assert r.overall == "DEGRADED"
        assert r.conversion_engine["status"] == "down"

    @pytest.mark.asyncio
    async def test_unhealthy_on_exception(self):
        from services.health_aggregator import HealthAggregator
        with patch("services.health_aggregator.get_conversion_engine_manager", side_effect=Exception("x")):
            r = await HealthAggregator().check()
        assert r.overall == "UNHEALTHY"


class TestArtifactValidationIntegration:

    def test_fixtures_pass_schema_validation(self):
        from shared.artifact_validator import ArtifactValidator
        v = ArtifactValidator(Path("shared/schemas"))
        errors = v.validate_project_artifacts(FIX / "analysis")
        assert errors == []

    def test_wave_plan_has_required_fields(self):
        wp = json.loads((FIX / "analysis" / "wave_plan.json").read_text())
        assert "project_id" in wp
        assert "created_at" in wp
        assert "waves" in wp
        for w in wp["waves"]:
            assert "wave_id" in w
            for p in w["programs"]:
                assert "program_name" in p
                assert "status" in p
                assert "sequence" in p

    def test_source_file_present(self):
        from shared.artifact_validator import ArtifactValidator
        v = ArtifactValidator(Path("shared/schemas"))
        assert v.check_source_files(FIX / "analysis" / "analysis" / "batch_HELLO")

    def test_ir_has_required_fields(self):
        ir = json.loads(
            (FIX / "analysis" / "analysis" / "batch_HELLO" / "ir" / "IR.json").read_text()
        )
        for k in ("program_id", "program_name", "data_division", "procedure_division"):
            assert k in ir


class TestWavePlanSequenceField:

    def test_all_programs_have_sequence(self):
        wp = json.loads((FIX / "analysis" / "wave_plan.json").read_text())
        for w in wp["waves"]:
            for p in w["programs"]:
                assert "sequence" in p
