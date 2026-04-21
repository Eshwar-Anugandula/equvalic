"""
Pipeline Observability

Centralized observability system for tracking stage execution, artifacts, and caching.
"""

from __future__ import annotations

import json
import hashlib
import time
from typing import Dict, Any, Optional, List
from pathlib import Path
from datetime import datetime
from enum import Enum
from dataclasses import dataclass, field, asdict


class StageStatus(str, Enum):
    """Stage execution status"""
    STARTED = "STARTED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"
    CACHED = "CACHED"


@dataclass
class StageExecution:
    """Single stage execution record"""
    
    conversion_id: str
    stage_name: str
    status: StageStatus
    start_time: str
    end_time: Optional[str] = None
    duration_seconds: Optional[float] = None
    input_artifacts: List[str] = field(default_factory=list)
    output_artifacts: List[str] = field(default_factory=list)
    error: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class CacheEntry:
    """Cache entry with version and hash"""
    
    conversion_id: str
    cache_key: str
    input_hash: str
    schema_version: str
    output_artifacts: List[str] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class PipelineObservability:
    """Complete pipeline observability data"""
    
    conversion_id: str
    project_id: Optional[str] = None
    schema_version: str = "1.0"
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())
    stages: List[StageExecution] = field(default_factory=list)
    cache_entries: List[CacheEntry] = field(default_factory=list)
    review_decisions: List[Dict[str, Any]] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


class PipelineObservabilityManager:
    """
    Manages pipeline observability: stage logging, artifact tracking, and caching.
    """
    
    SCHEMA_VERSION = "1.0"
    
    def __init__(self, output_dir: Path, conversion_id: str, project_id: Optional[str] = None):
        """
        Initialize observability manager.
        
        Args:
            output_dir: Base output directory
            conversion_id: Conversion ID for this run
            project_id: Optional project ID
        """
        self.output_dir = Path(output_dir)
        self.conversion_id = conversion_id
        self.project_id = project_id
        self.observability_path = self.output_dir / "pipeline_observability.json"
        self.observability_data: Optional[PipelineObservability] = None
        self._load_observability()
    
    def _load_observability(self):
        """Load existing observability data"""
        if self.observability_path.exists():
            try:
                with open(self.observability_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                
                # Check schema version
                schema_version = data.get("schema_version", "0.0")
                if schema_version != self.SCHEMA_VERSION:
                    # Schema mismatch - create new observability
                    self.observability_data = PipelineObservability(
                        conversion_id=self.conversion_id,
                        project_id=self.project_id
                    )
                else:
                    # Load existing data
                    self.observability_data = self._deserialize_observability(data)
            except Exception as e:
                # On error, create new observability
                self.observability_data = PipelineObservability(
                    conversion_id=self.conversion_id,
                    project_id=self.project_id
                )
        else:
            # Create new observability
            self.observability_data = PipelineObservability(
                conversion_id=self.conversion_id,
                project_id=self.project_id
            )
    
    def _deserialize_observability(self, data: Dict[str, Any]) -> PipelineObservability:
        """Deserialize observability data from JSON"""
        stages = []
        for stage_data in data.get("stages", []):
            stage = StageExecution(
                conversion_id=stage_data.get("conversion_id", ""),
                stage_name=stage_data.get("stage_name", ""),
                status=StageStatus(stage_data.get("status", "STARTED")),
                start_time=stage_data.get("start_time", ""),
                end_time=stage_data.get("end_time"),
                duration_seconds=stage_data.get("duration_seconds"),
                input_artifacts=stage_data.get("input_artifacts", []),
                output_artifacts=stage_data.get("output_artifacts", []),
                error=stage_data.get("error"),
                metadata=stage_data.get("metadata", {})
            )
            stages.append(stage)
        
        cache_entries = []
        for cache_data in data.get("cache_entries", []):
            cache = CacheEntry(
                conversion_id=cache_data.get("conversion_id", ""),
                cache_key=cache_data.get("cache_key", ""),
                input_hash=cache_data.get("input_hash", ""),
                schema_version=cache_data.get("schema_version", ""),
                output_artifacts=cache_data.get("output_artifacts", []),
                created_at=cache_data.get("created_at", ""),
                metadata=cache_data.get("metadata", {})
            )
            cache_entries.append(cache)
        
        return PipelineObservability(
            conversion_id=data.get("conversion_id", ""),
            project_id=data.get("project_id"),
            schema_version=data.get("schema_version", self.SCHEMA_VERSION),
            created_at=data.get("created_at", ""),
            updated_at=data.get("updated_at", ""),
            stages=stages,
            cache_entries=cache_entries,
            review_decisions=data.get("review_decisions", []),
            metadata=data.get("metadata", {})
        )
    
    def log_stage_start(
        self,
        stage_name: str,
        input_artifacts: Optional[List[str]] = None,
        metadata: Optional[Dict[str, Any]] = None
    ) -> str:
        """
        Log stage start.
        
        Args:
            stage_name: Name of the stage
            input_artifacts: List of input artifact paths
            metadata: Optional metadata
            
        Returns:
            Stage execution ID (for tracking)
        """
        stage = StageExecution(
            conversion_id=self.conversion_id,
            stage_name=stage_name,
            status=StageStatus.STARTED,
            start_time=datetime.now().isoformat(),
            input_artifacts=input_artifacts or [],
            metadata=metadata or {}
        )
        
        self.observability_data.stages.append(stage)
        self._save_observability()
        
        return stage.stage_name
    
    def log_stage_end(
        self,
        stage_name: str,
        status: StageStatus,
        output_artifacts: Optional[List[str]] = None,
        error: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None
    ):
        """
        Log stage end.
        
        Args:
            stage_name: Name of the stage
            status: Stage status
            output_artifacts: List of output artifact paths
            error: Error message if failed
            metadata: Optional metadata
        """
        # Find the most recent stage with this name
        stage = None
        for s in reversed(self.observability_data.stages):
            if s.stage_name == stage_name and s.status == StageStatus.STARTED:
                stage = s
                break
        
        if stage:
            stage.status = status
            stage.end_time = datetime.now().isoformat()
            
            # Calculate duration
            if stage.start_time:
                start = datetime.fromisoformat(stage.start_time)
                end = datetime.fromisoformat(stage.end_time)
                stage.duration_seconds = (end - start).total_seconds()
            
            if output_artifacts:
                stage.output_artifacts = output_artifacts
            if error:
                stage.error = error
            if metadata:
                stage.metadata.update(metadata)
        else:
            # Create new stage entry if not found
            stage = StageExecution(
                conversion_id=self.conversion_id,
                stage_name=stage_name,
                status=status,
                start_time=datetime.now().isoformat(),
                end_time=datetime.now().isoformat(),
                duration_seconds=0.0,
                output_artifacts=output_artifacts or [],
                error=error,
                metadata=metadata or {}
            )
            self.observability_data.stages.append(stage)
        
        self.observability_data.updated_at = datetime.now().isoformat()
        self._save_observability()
    
    def get_artifact_path(self, artifact_name: str, subdir: Optional[str] = None) -> Path:
        """
        Get predictable artifact path based on conversion_id.
        
        Args:
            artifact_name: Name of the artifact file
            subdir: Optional subdirectory
            
        Returns:
            Path to artifact
        """
        if subdir:
            artifact_dir = self.output_dir / self.conversion_id / subdir
        else:
            artifact_dir = self.output_dir / self.conversion_id
        
        artifact_dir.mkdir(parents=True, exist_ok=True)
        return artifact_dir / artifact_name
    
    def compute_input_hash(self, inputs: Dict[str, Any]) -> str:
        """
        Compute hash of inputs for caching.
        
        Args:
            inputs: Dictionary of input values
            
        Returns:
            SHA256 hash string
        """
        # Sort keys for consistent hashing
        sorted_inputs = json.dumps(inputs, sort_keys=True, default=str)
        return hashlib.sha256(sorted_inputs.encode()).hexdigest()
    
    def get_cache_key(
        self,
        stage_name: str,
        input_hash: str,
        schema_version: Optional[str] = None
    ) -> str:
        """
        Generate cache key.
        
        Args:
            stage_name: Name of the stage
            input_hash: Hash of inputs
            schema_version: Optional schema version (defaults to current)
            
        Returns:
            Cache key string
        """
        if schema_version is None:
            schema_version = self.SCHEMA_VERSION
        
        return f"{self.conversion_id}:{stage_name}:{input_hash}:{schema_version}"
    
    def get_cached_result(
        self,
        stage_name: str,
        input_hash: str,
        schema_version: Optional[str] = None
    ) -> Optional[CacheEntry]:
        """
        Get cached result if available.
        
        Args:
            stage_name: Name of the stage
            input_hash: Hash of inputs
            schema_version: Optional schema version (defaults to current)
            
        Returns:
            CacheEntry if found, None otherwise
        """
        cache_key = self.get_cache_key(stage_name, input_hash, schema_version)
        
        # Check schema version
        if schema_version is None:
            schema_version = self.SCHEMA_VERSION
        
        # Find matching cache entry
        for entry in self.observability_data.cache_entries:
            if (entry.cache_key == cache_key and 
                entry.conversion_id == self.conversion_id and
                entry.schema_version == schema_version):
                return entry
        
        return None
    
    def set_cached_result(
        self,
        stage_name: str,
        input_hash: str,
        output_artifacts: List[str],
        metadata: Optional[Dict[str, Any]] = None,
        schema_version: Optional[str] = None
    ):
        """
        Cache stage result.
        
        Args:
            stage_name: Name of the stage
            input_hash: Hash of inputs
            output_artifacts: List of output artifact paths
            metadata: Optional metadata
            schema_version: Optional schema version (defaults to current)
        """
        if schema_version is None:
            schema_version = self.SCHEMA_VERSION
        
        cache_key = self.get_cache_key(stage_name, input_hash, schema_version)
        
        # Remove old cache entries with same key
        self.observability_data.cache_entries = [
            e for e in self.observability_data.cache_entries
            if not (e.cache_key == cache_key and e.conversion_id == self.conversion_id)
        ]
        
        # Add new cache entry
        cache_entry = CacheEntry(
            conversion_id=self.conversion_id,
            cache_key=cache_key,
            input_hash=input_hash,
            schema_version=schema_version,
            output_artifacts=output_artifacts,
            metadata=metadata or {}
        )
        
        self.observability_data.cache_entries.append(cache_entry)
        self.observability_data.updated_at = datetime.now().isoformat()
        self._save_observability()
    
    def add_review_decision(self, decision: Dict[str, Any]):
        """Add review decision to observability"""
        decision["conversion_id"] = self.conversion_id
        decision["timestamp"] = datetime.now().isoformat()
        self.observability_data.review_decisions.append(decision)
        self.observability_data.updated_at = datetime.now().isoformat()
        self._save_observability()
    
    def _save_observability(self):
        """Save observability data to JSON"""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        
        # Convert to dict
        data = asdict(self.observability_data)
        
        # Convert enums to strings
        def convert_enums(obj):
            if isinstance(obj, dict):
                return {k: convert_enums(v) for k, v in obj.items()}
            elif isinstance(obj, list):
                return [convert_enums(item) for item in obj]
            elif isinstance(obj, Enum):
                return obj.value
            else:
                return obj
        
        data = convert_enums(data)
        
        with open(self.observability_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    
    def get_stage_summary(self) -> Dict[str, Any]:
        """Get summary of all stages"""
        summary = {
            "conversion_id": self.conversion_id,
            "total_stages": len(self.observability_data.stages),
            "completed_stages": sum(1 for s in self.observability_data.stages if s.status == StageStatus.COMPLETED),
            "failed_stages": sum(1 for s in self.observability_data.stages if s.status == StageStatus.FAILED),
            "cached_stages": sum(1 for s in self.observability_data.stages if s.status == StageStatus.CACHED),
            "stages": []
        }
        
        for stage in self.observability_data.stages:
            summary["stages"].append({
                "stage_name": stage.stage_name,
                "status": stage.status.value,
                "duration_seconds": stage.duration_seconds,
                "output_artifacts_count": len(stage.output_artifacts)
            })
        
        return summary


def get_observability_manager(
    output_dir: Path,
    conversion_id: str,
    project_id: Optional[str] = None
) -> PipelineObservabilityManager:
    """
    Get or create observability manager.
    
    Args:
        output_dir: Base output directory
        conversion_id: Conversion ID
        project_id: Optional project ID
        
    Returns:
        PipelineObservabilityManager instance
    """
    return PipelineObservabilityManager(output_dir, conversion_id, project_id)

