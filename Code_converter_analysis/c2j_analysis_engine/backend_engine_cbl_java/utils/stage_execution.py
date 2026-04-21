"""
Stage Execution Context Manager

Provides context manager for stage execution with automatic observability logging.
"""

from __future__ import annotations
import logging

import time
from typing import Dict, Any, Optional, List, ContextManager
from pathlib import Path
from contextlib import contextmanager

from utils.pipeline_observability import (
    PipelineObservabilityManager,
    StageStatus,
    get_observability_manager
)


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
) -> ContextManager[PipelineObservabilityManager]:
    """
    Context manager for stage execution with automatic observability logging.
    
    Usage:
        with stage_execution("parse_cobol", output_dir, conversion_id) as obs:
            # Stage code here
            obs.log_stage_end("parse_cobol", StageStatus.COMPLETED, output_artifacts=[...])
    
    Args:
        stage_name: Name of the stage
        output_dir: Base output directory
        conversion_id: Conversion ID
        project_id: Optional project ID
        input_artifacts: List of input artifact paths
        metadata: Optional metadata
        enable_caching: Whether to enable caching
        cache_inputs: Inputs for cache key generation
        
    Yields:
        PipelineObservabilityManager instance
    """
    obs_manager = get_observability_manager(output_dir, conversion_id, project_id)
    
    # Check cache if enabled
    cached_result = None
    if enable_caching and cache_inputs:
        input_hash = obs_manager.compute_input_hash(cache_inputs)
        cached_result = obs_manager.get_cached_result(stage_name, input_hash)
        
        if cached_result:
            # Use cached result
            obs_manager.log_stage_start(stage_name, input_artifacts, metadata)
            obs_manager.log_stage_end(
                stage_name,
                StageStatus.CACHED,
                output_artifacts=cached_result.output_artifacts,
                metadata={"cache_key": cached_result.cache_key, "cached_at": cached_result.created_at}
            )
            yield obs_manager
            return
    
    # Log stage start
    obs_manager.log_stage_start(stage_name, input_artifacts, metadata)
    
    start_time = time.time()
    error = None
    output_artifacts = []
    final_status = StageStatus.COMPLETED
    
    try:
        yield obs_manager
    except Exception as e:
        error = str(e)
        final_status = StageStatus.FAILED
        raise
    finally:
        # Log stage end
        obs_manager.log_stage_end(
            stage_name,
            final_status,
            output_artifacts=output_artifacts,
            error=error,
            metadata=metadata
        )
        
        # Cache result if enabled and successful
        if enable_caching and cache_inputs and final_status == StageStatus.COMPLETED:
            input_hash = obs_manager.compute_input_hash(cache_inputs)
            obs_manager.set_cached_result(
                stage_name,
                input_hash,
                output_artifacts,
                metadata
            )


def get_artifact_path(
    output_dir: Path,
    conversion_id: str,
    artifact_name: str,
    subdir: Optional[str] = None
) -> Path:
    """
    Get predictable artifact path based on conversion_id.
    
    Args:
        output_dir: Base output directory
        conversion_id: Conversion ID
        artifact_name: Name of the artifact file
        subdir: Optional subdirectory
        
    Returns:
        Path to artifact
    """
    obs_manager = get_observability_manager(output_dir, conversion_id)
    return obs_manager.get_artifact_path(artifact_name, subdir)

