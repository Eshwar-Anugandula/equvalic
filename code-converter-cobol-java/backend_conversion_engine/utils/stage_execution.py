"""
Stage Execution Context Manager

Provides context manager for stage execution with automatic observability logging.
Lightweight version adapted for the new codebase pipeline.
"""

from __future__ import annotations

import time
import logging
from typing import Dict, Any, Optional, List
from pathlib import Path
from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import Enum

logger = logging.getLogger(__name__)


class StageStatus(str, Enum):
    """Status of a pipeline stage execution"""
    COMPLETED = "completed"
    FAILED = "failed"
    CACHED = "cached"
    SKIPPED = "skipped"


@dataclass
class StageExecutionResult:
    """Result of a stage execution"""
    stage_name: str
    status: StageStatus
    duration_seconds: float = 0.0
    output_artifacts: List[str] = field(default_factory=list)
    error: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


class ObservabilityContext:
    """Lightweight observability context for stage execution"""

    def __init__(self, output_dir: Path, conversion_id: str):
        self.output_dir = Path(output_dir)
        self.conversion_id = conversion_id
        self._artifacts_dir = self.output_dir / conversion_id
        self._artifacts_dir.mkdir(parents=True, exist_ok=True)

    def get_artifact_path(self, artifact_name: str, subdir: Optional[str] = None) -> Path:
        """Get predictable artifact path based on conversion_id."""
        base = self._artifacts_dir
        if subdir:
            base = base / subdir
            base.mkdir(parents=True, exist_ok=True)
        return base / artifact_name

    def log_stage_start(self, stage_name: str, input_artifacts: Optional[List[str]] = None,
                        metadata: Optional[Dict[str, Any]] = None):
        logger.info(f"[STAGE START] {stage_name} (conversion={self.conversion_id})")

    def log_stage_end(self, stage_name: str, status: StageStatus,
                      output_artifacts: Optional[List[str]] = None,
                      error: Optional[str] = None,
                      metadata: Optional[Dict[str, Any]] = None):
        if error:
            logger.error(f"[STAGE END] {stage_name} -> {status.value}: {error}")
        else:
            logger.info(f"[STAGE END] {stage_name} -> {status.value}")


@contextmanager
def stage_execution(
    stage_name: str,
    output_dir: Path,
    conversion_id: str,
    project_id: Optional[str] = None,
    input_artifacts: Optional[List[str]] = None,
    metadata: Optional[Dict[str, Any]] = None,
    enable_caching: bool = False,
    cache_inputs: Optional[Dict[str, Any]] = None
):
    """
    Context manager for stage execution with automatic observability logging.

    Usage:
        with stage_execution("parse_cobol", output_dir, conversion_id) as obs:
            # Stage code here
            obs.log_stage_end("parse_cobol", StageStatus.COMPLETED)
    """
    obs = ObservabilityContext(output_dir, conversion_id)
    obs.log_stage_start(stage_name, input_artifacts, metadata)

    start_time = time.time()
    error = None
    final_status = StageStatus.COMPLETED

    try:
        yield obs
    except Exception as e:
        error = str(e)
        final_status = StageStatus.FAILED
        raise
    finally:
        duration = time.time() - start_time
        obs.log_stage_end(stage_name, final_status, error=error,
                          metadata={"duration_seconds": duration})


def get_artifact_path(
    output_dir: Path,
    conversion_id: str,
    artifact_name: str,
    subdir: Optional[str] = None
) -> Path:
    """Get predictable artifact path based on conversion_id."""
    obs = ObservabilityContext(output_dir, conversion_id)
    return obs.get_artifact_path(artifact_name, subdir)
