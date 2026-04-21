"""
Async analysis job endpoints
"""
from fastapi import APIRouter, HTTPException, BackgroundTasks
from pathlib import Path
import logging
import time
from datetime import datetime, timezone

from api.models.job_schemas import (
    JobCreateResponse, 
    JobStatusResponse, 
    JobResultResponse,
    JobStatus
)
from api.services.job_manager import job_manager
from api.routers.projects import projects_db
from modules.batch import BatchModule

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/analysis", tags=["analysis-jobs"])


def _analysis_failure_message(result: dict) -> str:
    """Build a user-visible message when analyze_repository returns success=False."""
    msg = result.get("error")
    if msg:
        return str(msg)
    errs = result.get("errors") or []
    if errs:
        first = errs[0]
        if isinstance(first, str):
            return first
        if isinstance(first, dict):
            return str(first.get("message") or first.get("error") or first)
        return str(first)
    return "Analysis failed (no error details in result)"


def run_analysis_job(job_id: str, project_id: str, project_name: str, project_dir: Path):
    """
    Background task that runs the actual analysis
    """
    try:
        logger.info(f"[Job {job_id}] Starting analysis for project {project_id}")
        
        # Update status to RUNNING
        job_manager.update_status(job_id, JobStatus.RUNNING)
        
        # Find sources directory
        sources_dir = project_dir / "sources"
        if not sources_dir.exists():
            raise Exception("Sources directory not found")
        
        # Initialize batch module
        batch_module = BatchModule()
        
        # Run batch conversion (analysis only)
        start_time = time.time()
        result = batch_module.analyze_repository(
            source_dir=sources_dir,
            project_name=project_name,
            output_dir=project_dir,
            options={
                'parallel_processing': True,
                'max_workers': 4
            }
        )
        
        processing_time = time.time() - start_time
        
        if result['success']:
            # Update project status in DB
            projects_db[project_id]["status"] = "batch_converted"
            projects_db[project_id]["has_converted_code"] = False
            projects_db[project_id]["batch_conversion"] = {
                "files_processed": result['files_processed'],
                "modules_identified": result.get('modules_identified', 0),
                "output_artifacts": result.get('output_artifacts', {}),
                "conversion_order": result['conversion_order'],
                "completed_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            }
            
            # Set job result
            job_result = {
                "success": True,
                "files_processed": result['files_processed'],
                "modules_generated": result.get('modules_identified', 0),
                "output_path": result.get('output_artifacts', {}).get('analysis_dir', ''),
                "conversion_order": result['conversion_order'],
                "processing_time": processing_time
            }
            job_manager.set_result(job_id, job_result)
            job_manager.update_status(job_id, JobStatus.COMPLETED)

            # ISSUE-10: wave plan available for GET /wave-plan without a separate generate call
            try:
                from services.wave_planner_service import WavePlannerService
                wp = WavePlannerService().generate_wave_plan(project_id, project_dir)
                if not wp.get("success"):
                    logger.warning(
                        f"[Job {job_id}] Wave plan auto-generation: {wp.get('error', '')}"
                    )
            except Exception as wp_err:
                logger.warning(f"[Job {job_id}] Wave plan auto-generation failed: {wp_err}")
            
            logger.info(f"[Job {job_id}] ✅ Analysis completed successfully in {processing_time:.1f}s")
        else:
            error_msg = _analysis_failure_message(result)
            logger.error(f"[Job {job_id}] ❌ Analysis failed: {error_msg}")
            job_manager.update_status(job_id, JobStatus.FAILED, error=error_msg)
    
    except Exception as e:
        error_msg = str(e)
        logger.error(f"[Job {job_id}] ❌ Analysis exception: {error_msg}", exc_info=True)
        job_manager.update_status(job_id, JobStatus.FAILED, error=error_msg)


@router.post("", response_model=JobCreateResponse)
async def start_analysis(
    project_id: str,
    background_tasks: BackgroundTasks
):
    """
    Start an async analysis job
    Returns immediately with job_id
    """
    # Check if project exists
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
    
    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])
    project_name = project["name"]
    
    # Create job
    job_id = job_manager.create_job(project_id, project_name)
    
    # Start background task
    background_tasks.add_task(
        run_analysis_job,
        job_id=job_id,
        project_id=project_id,
        project_name=project_name,
        project_dir=project_dir
    )
    
    logger.info(f"✅ Created analysis job {job_id} for project {project_id}")
    
    return JobCreateResponse(
        job_id=job_id,
        status=JobStatus.QUEUED,
        message=f"Analysis job created for project {project_name}",
        created_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    )


@router.get("/status/{job_id}", response_model=JobStatusResponse)
async def get_job_status(job_id: str):
    """
    Get status of an analysis job
    """
    job = job_manager.get_job(job_id)
    
    if not job:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
    
    return JobStatusResponse(
        job_id=job.job_id,
        status=job.status,
        project_id=job.project_id,
        project_name=job.project_name,
        created_at=job.created_at,
        started_at=job.started_at,
        completed_at=job.completed_at,
        progress=job.progress,
        error=job.error
    )


@router.get("/result/{job_id}", response_model=JobResultResponse)
async def get_job_result(job_id: str):
    """
    Get result of a completed analysis job
    """
    job = job_manager.get_job(job_id)
    
    if not job:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
    
    if job.status != JobStatus.COMPLETED:
        raise HTTPException(
            status_code=400, 
            detail=f"Job is not completed yet. Current status: {job.status.value}"
        )
    
    return JobResultResponse(
        job_id=job.job_id,
        status=job.status,
        project_id=job.project_id,
        result=job.result,
        error=job.error,
        completed_at=job.completed_at
    )
