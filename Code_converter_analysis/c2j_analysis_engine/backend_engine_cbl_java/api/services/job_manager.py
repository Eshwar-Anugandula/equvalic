"""
In-memory job manager for async analysis operations.
Can be replaced with Redis/database for production.
All timestamps are stored in UTC (with Z suffix) so behaviour is correct
whether the server runs in UTC, IST, or any other timezone.
"""
import uuid
from datetime import datetime, timezone
from typing import Dict, Any, Optional
from api.models.job_schemas import JobStatus
import threading
import logging

logger = logging.getLogger(__name__)


class Job:
    """Represents an analysis job"""
    
    def __init__(self, job_id: str, project_id: str, project_name: str):
        self.job_id = job_id
        self.project_id = project_id
        self.project_name = project_name
        self.status = JobStatus.QUEUED
        self.created_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        self.started_at: Optional[str] = None
        self.completed_at: Optional[str] = None
        self.progress: Dict[str, Any] = {}
        self.result: Optional[Dict[str, Any]] = None
        self.error: Optional[str] = None
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert job to dictionary"""
        return {
            "job_id": self.job_id,
            "project_id": self.project_id,
            "project_name": self.project_name,
            "status": self.status.value,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "progress": self.progress,
            "result": self.result,
            "error": self.error
        }


class JobManager:
    """Manages analysis jobs in memory"""
    
    def __init__(self):
        self.jobs: Dict[str, Job] = {}
        self.lock = threading.Lock()
    
    def create_job(self, project_id: str, project_name: str) -> str:
        """Create a new job and return job_id"""
        job_id = str(uuid.uuid4())
        
        with self.lock:
            job = Job(job_id, project_id, project_name)
            self.jobs[job_id] = job
            logger.info(f"Created job {job_id} for project {project_id}")
        
        return job_id
    
    def get_job(self, job_id: str) -> Optional[Job]:
        """Get job by ID"""
        with self.lock:
            return self.jobs.get(job_id)
    
    def update_status(self, job_id: str, status: JobStatus, error: Optional[str] = None):
        """Update job status"""
        with self.lock:
            job = self.jobs.get(job_id)
            if not job:
                logger.warning(f"Job {job_id} not found")
                return
            
            job.status = status
            
            if status == JobStatus.RUNNING and not job.started_at:
                job.started_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            
            if status in (JobStatus.COMPLETED, JobStatus.FAILED):
                job.completed_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            
            if error:
                job.error = error
            
            logger.info(f"Job {job_id} status updated to {status.value}")
    
    def update_progress(self, job_id: str, progress: Dict[str, Any]):
        """Update job progress"""
        with self.lock:
            job = self.jobs.get(job_id)
            if job:
                job.progress = progress
    
    def set_result(self, job_id: str, result: Dict[str, Any]):
        """Set job result"""
        with self.lock:
            job = self.jobs.get(job_id)
            if job:
                job.result = result
                logger.info(f"Job {job_id} result set")
    
    def cleanup_old_jobs(self, max_age_hours: int = 24):
        """Remove jobs older than max_age_hours (for memory management). Uses UTC so safe in any server TZ."""
        with self.lock:
            now = datetime.now(timezone.utc)
            to_remove = []
            
            for job_id, job in self.jobs.items():
                created = datetime.fromisoformat(job.created_at.replace("Z", "+00:00"))
                age_hours = (now - created).total_seconds() / 3600
                
                if age_hours > max_age_hours:
                    to_remove.append(job_id)
            
            for job_id in to_remove:
                del self.jobs[job_id]
                logger.info(f"Cleaned up old job {job_id}")


# Global job manager instance
job_manager = JobManager()
