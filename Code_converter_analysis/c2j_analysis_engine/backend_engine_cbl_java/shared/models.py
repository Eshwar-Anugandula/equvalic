"""
Shared Data Models

Common data models used across modules.
"""
from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional
from pathlib import Path
from datetime import datetime


@dataclass
class ModuleResult:
    """Standard result structure for all modules"""
    
    success: bool
    conversion_id: str
    output_files: Dict[str, str] = field(default_factory=dict)
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary"""
        return {
            'success': self.success,
            'conversion_id': self.conversion_id,
            'output_files': self.output_files,
            'errors': self.errors,
            'warnings': self.warnings,
            'metadata': self.metadata
        }


@dataclass
class ArtifactInfo:
    """Information about an artifact file"""
    
    path: Path
    artifact_type: str
    conversion_id: str
    stage: int
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    size_bytes: Optional[int] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary"""
        return {
            'path': str(self.path),
            'artifact_type': self.artifact_type,
            'conversion_id': self.conversion_id,
            'stage': self.stage,
            'created_at': self.created_at,
            'size_bytes': self.size_bytes,
            'metadata': self.metadata
        }


@dataclass
class ConversionMetadata:
    """Metadata for a conversion run"""
    
    conversion_id: str
    project_name: str
    project_id: Optional[str] = None
    started_at: str = field(default_factory=lambda: datetime.now().isoformat())
    completed_at: Optional[str] = None
    status: str = "in_progress"  # in_progress, completed, failed
    modules_run: List[str] = field(default_factory=list)
    total_duration_seconds: Optional[float] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary"""
        return {
            'conversion_id': self.conversion_id,
            'project_name': self.project_name,
            'project_id': self.project_id,
            'started_at': self.started_at,
            'completed_at': self.completed_at,
            'status': self.status,
            'modules_run': self.modules_run,
            'total_duration_seconds': self.total_duration_seconds,
            'metadata': self.metadata
        }

