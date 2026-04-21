import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Dict, Optional, Any

logger = logging.getLogger(__name__)


class PipelineStatus(str, Enum):
    IDLE       = "IDLE"
    ANALYZING  = "ANALYZING"
    PLANNING   = "PLANNING"
    VALIDATING = "VALIDATING"
    CONVERTING = "CONVERTING"
    COMPLETED  = "COMPLETED"
    FAILED     = "FAILED"


@dataclass
class PipelineState:
    project_id: str
    status: PipelineStatus = PipelineStatus.IDLE
    current_step: str = ""
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    error_step: Optional[str] = None
    error_details: Optional[str] = None
    progress: Dict[str, Any] = field(default_factory=dict)


class PipelineAlreadyRunningError(Exception):
    pass


# Project-scoped registry [F-02]
_active_pipelines: Dict[str, "PipelineManager"] = {}


class PipelineManager:
    def __init__(self, project_id: str, project_dir: Path):
        self._project_id = project_id
        self._project_dir = project_dir
        self._state = PipelineState(project_id=project_id)

    @classmethod
    def start_pipeline(cls, project_id: str, project_dir: Path, config: dict) -> "PipelineManager":
        if project_id in _active_pipelines:
            raise PipelineAlreadyRunningError(project_id)
        mgr = cls(project_id, project_dir)
        _active_pipelines[project_id] = mgr
        return mgr

    def get_state(self) -> PipelineState:
        return self._state

    async def run(self, config: dict) -> PipelineState:
        # Lazy imports to avoid circular dependencies
        from shared.artifact_validator import ArtifactValidator
        from shared.platform_config import PlatformConfig
        from services.conversion_engine_client import ConversionEngineClient
        from services.progress_hub import progress_hub

        self._state.started_at = datetime.now(timezone.utc)
        cfg = PlatformConfig.load()
        schemas_dir = Path(cfg.get("schemas_dir", "shared/schemas"))
        validator = ArtifactValidator(schemas_dir)

        try:
            # Step 1: ANALYZING
            await self._set_status(PipelineStatus.ANALYZING, "Analyzing COBOL source")
            await self._run_analysis(config)

            # Step 2: PLANNING
            await self._set_status(PipelineStatus.PLANNING, "Generating wave plan")
            await self._run_planning(config)

            # Step 3: VALIDATING
            await self._set_status(PipelineStatus.VALIDATING, "Validating artifacts")
            artifacts_dir = self._project_dir / "analysis"
            errors = validator.validate_project_artifacts(artifacts_dir)
            if errors:
                raise ValueError(
                    f"Artifact validation failed with {len(errors)} errors: "
                    + "; ".join(f"{e.file_path}: {e.message}" for e in errors[:3])
                )

            # Step 4: CONVERTING
            await self._set_status(PipelineStatus.CONVERTING, "Converting waves")
            client = ConversionEngineClient()
            from shared.path_resolver import PathResolver
            wave_plan_path = str(PathResolver.resolve_wave_plan_path(self._project_dir))
            artifacts_dir_str = str(PathResolver.resolve_artifacts_dir(self._project_dir))
            output_dir = str(self._project_dir / "conversion_output")
            await client.convert_all_waves(
                self._project_id, wave_plan_path, artifacts_dir_str, output_dir,
                progress_hub=progress_hub
            )

            self._state.status = PipelineStatus.COMPLETED
            self._state.completed_at = datetime.now(timezone.utc)

        except PipelineAlreadyRunningError:
            raise
        except Exception as e:
            self._state.status = PipelineStatus.FAILED
            self._state.error_step = self._state.current_step
            self._state.error_details = str(e)
            self._state.completed_at = datetime.now(timezone.utc)
            logger.error(f"Pipeline FAILED at {self._state.error_step}: {e}")
        finally:
            _active_pipelines.pop(self._project_id, None)

        return self._state

    async def _set_status(self, status: PipelineStatus, step: str) -> None:
        self._state.status = status
        self._state.current_step = step
        logger.info(f"[{self._project_id}] Pipeline → {status.value}: {step}")

    async def _run_analysis(self, config: dict) -> None:
        # Calls existing batch analysis logic
        # (delegates to BatchModule.analyze_repository or single-file analyze)
        pass  # wired in Task 7.5a

    async def _run_planning(self, config: dict) -> None:
        # Calls WavePlannerService.generate_wave_plan()
        pass  # wired in Task 7.5a

    def cancel(self) -> None:
        """Cancel the pipeline and remove from registry."""
        self._state.status = PipelineStatus.FAILED
        self._state.error_step = self._state.current_step
        self._state.error_details = "Cancelled by user"
        self._state.completed_at = datetime.now(timezone.utc)
        _active_pipelines.pop(self._project_id, None)
        logger.info(f"[{self._project_id}] Pipeline cancelled")
