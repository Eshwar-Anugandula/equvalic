"""
FastAPI wrapper for the conversion engine.

Logging: All logs are written to the backend_conversion_engine/logs/ directory:
  - conversion_*.log: Main conversion logs
  - llm_calls_*.log: Detailed LLM request/response logs
  - flow_*.log: Pipeline flow tracking logs
  - debug_*.log: Verbose debug logs
  - llm_calls.jsonl: Structured LLM call logs for analysis
"""

import asyncio
import atexit
import io
import json
import logging
import os
import shutil
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Dict, List, Optional
from uuid import uuid4

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Workspace-level shared/ module loader
# The workspace has a top-level shared/ package (platform_config, file_lock,
# artifact_validator, path_resolver).  When running from backend_conversion_engine/
# it isn't on sys.path and `pip install -e ./shared` may not resolve.
# Pre-load the modules via importlib so later `from shared.X import Y` works.
# ---------------------------------------------------------------------------
import importlib.util as _ilu

_ws_shared = Path(__file__).parent.parent.parent.parent / "shared"

def _import_ws_shared(module_name: str):
    """Import a module from the workspace-level shared/ package."""
    _mod_path = _ws_shared / f"{module_name}.py"
    if not _mod_path.exists():
        return  # skip silently if not present
    spec = _ilu.spec_from_file_location(f"shared.{module_name}", _mod_path)
    mod = _ilu.module_from_spec(spec)
    sys.modules[f"shared.{module_name}"] = mod
    spec.loader.exec_module(mod)

# Ensure the shared namespace package exists in sys.modules
if "shared" not in sys.modules:
    import types as _types
    _shared_pkg = _types.ModuleType("shared")
    _shared_pkg.__path__ = [str(_ws_shared)]
    sys.modules["shared"] = _shared_pkg

_import_ws_shared("platform_config")
_import_ws_shared("file_lock")
_import_ws_shared("path_resolver")
_import_ws_shared("artifact_validator")
_import_ws_shared("sql_table_inference")
_import_ws_shared("semantic_tags")
_import_ws_shared("java_scaffold_preview")
_import_ws_shared("consolidation_rules")

# Initialize the centralized logging system BEFORE importing other modules
from utils.logging_config import (
    setup_logging,
    get_logger,
    FlowTracker,
    log_flow_event,
)

# Initialize logging with file handlers
# Logs are written to backend_conversion_engine/logs/
setup_logging(
    log_dir="logs",
    level="DEBUG",           # File logging captures everything
    console_level="INFO",    # Console shows INFO and above
    rotation="50 MB",        # Rotate when file reaches 50MB
    retention="30 days",     # Keep logs for 30 days
    enable_llm_logging=True, # Log all LLM calls
    enable_flow_logging=True, # Log pipeline flow
)

from core.artifacts_preparer import normalize_artifacts_root
from core.runner import run_conversion
from shared.platform_config import PlatformConfig

# Get logger using the new logging system
logger = get_logger(__name__)

# Load shared platform configuration at startup
platform_config = PlatformConfig.load()

# Validate platform config against schema at startup [Req 10.5]
try:
    from shared.artifact_validator import ArtifactValidator as _StartupValidator
    _schemas_dir = Path(__file__).parent.parent.parent.parent / "shared" / "schemas"
    _startup_validator = _StartupValidator(_schemas_dir)
    _config_path = Path("platform_config.json")
    if _config_path.exists():
        _cfg_errors = _startup_validator.validate_file(str(_config_path), "platform_config")
        if _cfg_errors:
            for _err in _cfg_errors:
                logger.warning(f"Config validation: {_err}")
        else:
            logger.info("Platform config validated successfully")
    else:
        logger.info("No platform_config.json found, using defaults")
except Exception as _e:
    logger.warning(f"Config schema validation skipped: {_e}")

# Use configured port instead of hardcoded value
CONVERSION_ENGINE_PORT = platform_config.get("conversion_engine.port", 8001)

app = FastAPI(title="COBOL Conversion API")

# Mount static files for frontend
FRONTEND_DIR = Path(__file__).parent.parent.parent / "frontend"
logger.debug(f"FRONTEND_DIR = {FRONTEND_DIR}, exists={FRONTEND_DIR.exists()}")
if FRONTEND_DIR.exists():
    logger.info(f"Mounting static files from {FRONTEND_DIR}")
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")
else:
    logger.warning(f"Frontend directory not found at {FRONTEND_DIR}")

# Set output directory to backend_conversion_engine/output
BACKEND_DIR = Path(__file__).parent.parent
DEFAULT_OUTPUT_DIR = BACKEND_DIR / "output"


def _derive_project_name_from_artifacts(artifacts_base_dir: str) -> Optional[str]:
    """
    Derive project name from artifacts path.
    Typical layout: .../output/{project_name}/analysis or .../output/{project_name}/analysis/unified
    """
    p = Path(artifacts_base_dir).resolve()
    parts = p.parts
    if "analysis" in parts:
        idx = parts.index("analysis")
        if idx > 0:
            return parts[idx - 1]
    # Fallback: use last non-generic segment
    for name in reversed(parts):
        if name not in ("", ".", "analysis", "unified", "output"):
            return name
    return None


def _resolve_conversion_output_dir(
    artifacts_base_dir: str,
    output_dir: Optional[str],
    project_name: Optional[str],
    run_id: Optional[str],
) -> str:
    """
    Resolve output directory: project-based and run-specific for separation.
    Actual Java output: output/{project_name}/{run_id}/batch/repo (single Maven repo;
    WavePlanConsumer writes consolidated modules under .../batch/repo).
    """
    if output_dir:
        return output_dir
    run_id = run_id or datetime.now().strftime("%Y%m%d_%H%M%S")
    project_name = project_name or _derive_project_name_from_artifacts(artifacts_base_dir) or "default"
    # Sanitize for filesystem
    safe_project = project_name.strip().replace("\\", "_").replace("/", "_") or "default"
    safe_run = run_id.strip().replace("\\", "_").replace("/", "_") or run_id
    out = DEFAULT_OUTPUT_DIR / safe_project / safe_run / "batch"
    out.mkdir(parents=True, exist_ok=True)
    return str(out)


# ── Persistent Job Registry ──────────────────────────────────────────
# Jobs are stored in a JSON file so status survives server restarts.
_JOBS_FILE = BACKEND_DIR / "jobs_registry.json"


def _load_jobs() -> Dict[str, Dict]:
    """Load job registry from disk."""
    if _JOBS_FILE.exists():
        try:
            data = json.loads(_JOBS_FILE.read_text(encoding="utf-8"))
            # Mark any previously-running jobs as interrupted
            for jid, job in data.items():
                if job.get("status") in ("queued", "running"):
                    job["status"] = "interrupted"
                    job["error"] = "Server restarted while job was in progress"
            return data
        except (json.JSONDecodeError, OSError) as e:
            logger.warning(f"Could not load jobs registry: {e}")
    return {}


def _save_jobs():
    """Persist job registry to disk."""
    try:
        _JOBS_FILE.write_text(json.dumps(jobs, indent=2, default=str), encoding="utf-8")
    except OSError as e:
        logger.warning(f"Could not save jobs registry: {e}")


jobs: Dict[str, Dict] = _load_jobs()


# ── Temp Directory Tracking & Cleanup ─────────────────────────────────
_temp_dirs: Dict[str, Path] = {}  # job_id -> temp dir


def _cleanup_temp(job_id: str):
    """Remove the temp directory associated with a job."""
    temp = _temp_dirs.pop(job_id, None)
    if temp and temp.exists():
        try:
            shutil.rmtree(temp, ignore_errors=True)
            logger.info(f"Cleaned up temp dir for job {job_id}: {temp}")
        except Exception as e:
            logger.warning(f"Failed to clean temp dir {temp}: {e}")


def _cleanup_stale_temps():
    """Remove any leftover artifacts_* temp dirs from previous runs."""
    tmp_root = Path(tempfile.gettempdir())
    for d in tmp_root.glob("artifacts_*"):
        if d.is_dir():
            try:
                shutil.rmtree(d, ignore_errors=True)
            except Exception:
                pass


# Clean stale temps on startup
_cleanup_stale_temps()

# Clean remaining temps on shutdown
atexit.register(lambda: [_cleanup_temp(jid) for jid in list(_temp_dirs.keys())])


# ── SSE Event Streaming ──────────────────────────────────────────────
# Per-project queues for Server-Sent Events (SSE) real-time progress relay.
_event_queues: Dict[str, asyncio.Queue] = {}


@app.get("/api/v1/events/{project_id}")
async def event_stream(project_id: str):
    """SSE stream for real-time progress events. [F-03]"""
    queue: asyncio.Queue = asyncio.Queue()
    _event_queues[project_id] = queue

    async def generate():
        try:
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=30.0)
                    if event is None:  # sentinel to close stream
                        break
                    yield f"data: {json.dumps(event)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            _event_queues.pop(project_id, None)

    return StreamingResponse(generate(), media_type="text/event-stream")


def emit_event(project_id: str, event: dict) -> None:
    """Called by WavePlanConsumer to push events to SSE queue."""
    if project_id in _event_queues:
        try:
            _event_queues[project_id].put_nowait(event)
        except asyncio.QueueFull:
            pass


def _ensure_dir(path: Path):
    path.mkdir(parents=True, exist_ok=True)


async def _run_job(
    job_id: str,
    artifacts_dir: str,
    output_dir: str,
    config_path: Optional[str]
):
    job = jobs[job_id]
    job["status"] = "running"
    job["started_at"] = Path(artifacts_dir).name
    _save_jobs()

    log_flow_event(
        event=f"JOB_START: {job_id}",
        gate="API",
        component="_run_job",
        details={"artifacts_dir": artifacts_dir, "output_dir": output_dir}
    )

    try:
        with FlowTracker("API", "run_conversion", job_id=job_id):
            summary = await asyncio.to_thread(
                run_conversion,
                artifacts_dir,
                output_dir,
                config_path
            )
        
        job["status"] = "completed"
        job["output_dir"] = output_dir
        job["summary"] = json.dumps(summary)
        job["download_url"] = f"/download/{job_id}"
        
        log_flow_event(
            event=f"JOB_COMPLETED: {job_id}",
            gate="API",
            component="_run_job",
            details={"files_written": summary.get("files_written", 0)}
        )
        
    except Exception as exc:
        logger.exception("Conversion job %s failed", job_id)
        job["status"] = "failed"
        job["error"] = str(exc)
        
        log_flow_event(
            event=f"JOB_FAILED: {job_id}",
            gate="API",
            component="_run_job",
            details={"error": str(exc)}
        )
    finally:
        _save_jobs()
        # Clean up temp artifacts (the output dir is kept)
        _cleanup_temp(job_id)


def _prepare_artifacts(
    upload_file: Optional[UploadFile],
    artifacts_dir: Optional[str],
    folder_files: Optional[List[UploadFile]],
    job_id: Optional[str] = None,
) -> str:
    """Prepare artifacts directory. Tracks temp dirs for cleanup when job_id is provided."""
    resolved_path: Optional[Path] = None

    if upload_file:
        temp_dir = Path(tempfile.mkdtemp(prefix="artifacts_"))
        if job_id:
            _temp_dirs[job_id] = temp_dir
        archive_path = temp_dir / upload_file.filename
        with open(archive_path, "wb") as f:
            f.write(upload_file.file.read())
        extract_dir = temp_dir / "extracted"
        extract_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(archive_path, "r") as z:
            z.extractall(extract_dir)
        resolved_path = extract_dir

    elif folder_files:
        temp_dir = Path(tempfile.mkdtemp(prefix="artifacts_"))
        if job_id:
            _temp_dirs[job_id] = temp_dir
        for uf in folder_files:
            relative_path = PurePosixPath(uf.filename)
            if not relative_path.parts:
                continue
            if relative_path.is_absolute() or ".." in relative_path.parts:
                raise HTTPException(status_code=400, detail="Invalid folder structure")
            target_path = temp_dir.joinpath(*relative_path.parts)
            target_path.parent.mkdir(parents=True, exist_ok=True)
            with open(target_path, "wb") as f:
                shutil.copyfileobj(uf.file, f)
        resolved_path = temp_dir

    elif artifacts_dir:
        path = Path(artifacts_dir)
        if not path.exists():
            raise HTTPException(status_code=400, detail="artifacts_dir does not exist")
        resolved_path = path

    else:
        raise HTTPException(status_code=400, detail="Provide either artifacts_zip or artifacts_dir")

    return str(normalize_artifacts_root(resolved_path))


def _zip_output_directory(path: Path):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for root, _, files in os.walk(path):
            for file in files:
                file_path = Path(root) / file
                archive.write(file_path, file_path.relative_to(path.parent))
    buffer.seek(0)
    chunk_size = 8192
    while chunk := buffer.read(chunk_size):
        yield chunk


@app.post("/convert")
async def convert(
    artifacts_dir: Optional[str] = Form(None),
    output_dir: Optional[str] = Form(None),
    config_path: Optional[str] = Form(None),
    artifacts_zip: Optional[UploadFile] = File(None),
    folder_files: Optional[List[UploadFile]] = File(None)
):
    job_id = uuid4().hex
    resolved_artifacts = _prepare_artifacts(artifacts_zip, artifacts_dir, folder_files, job_id=job_id)
    
    # Handle output directory - always create inside backend_conversion_engine/output
    if output_dir:
        # Sanitize the output_dir name
        sanitized_name = output_dir.strip().replace('\\', '_').replace('/', '_')
        resolved_output = str((DEFAULT_OUTPUT_DIR / sanitized_name).resolve())
    else:
        # Use job_id as folder name if no output_dir specified
        resolved_output = str((DEFAULT_OUTPUT_DIR / f"conversion_{job_id[:8]}").resolve())
    
    _ensure_dir(Path(resolved_output))

    jobs[job_id] = {
        "status": "queued",
        "artifacts_dir": resolved_artifacts,
        "output_dir": resolved_output,
        "error": None,
        "summary": None,
        "started_at": None,
        "download_url": None
    }

    asyncio.create_task(
        _run_job(job_id, resolved_artifacts, resolved_output, config_path)
    )
    _save_jobs()

    return {"job_id": job_id, "status": "queued", "output_dir": resolved_output}


@app.post("/scaffold-preview")
async def scaffold_preview(
    artifacts_dir: str = Form(..., description="Directory with analysis artifacts (unified/, IR, manifest)"),
    output_dir: Optional[str] = Form(None, description="Output directory for java_scaffold_preview.json only"),
    config_path: Optional[str] = Form(None),
):
    """
    Dry-run Java scaffolding: planned FQNs + collision report without generating sources.
    Writes ``java_scaffold_preview.json`` under the output directory and returns the preview dict.
    """
    if output_dir:
        sanitized = output_dir.strip().replace("\\", "_").replace("/", "_")
        resolved_output = str((DEFAULT_OUTPUT_DIR / sanitized).resolve())
    else:
        resolved_output = str((DEFAULT_OUTPUT_DIR / f"scaffold_preview_{uuid4().hex[:8]}").resolve())
    _ensure_dir(Path(resolved_output))
    try:
        summary = await asyncio.to_thread(
            run_conversion,
            artifacts_dir,
            resolved_output,
            config_path,
            None,
            None,
            True,
        )
        preview = summary.get("java_scaffold_preview") or {}
        return {
            "success": True,
            "output_dir": resolved_output,
            "preview": preview,
            "summary": summary,
        }
    except Exception as exc:
        logger.exception("scaffold-preview failed")
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/convert/{job_id}")
def get_job(job_id: str):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@app.get("/convert")
def list_jobs():
    return {"jobs": list(jobs.keys())}


@app.get("/download/{job_id}")
def download_job(job_id: str):
    job = jobs.get(job_id)
    if not job or job["status"] != "completed":
        raise HTTPException(status_code=404, detail="Job is not completed or not found")
    output_path = Path(job["output_dir"])
    if not output_path.exists():
        raise HTTPException(status_code=404, detail="Output directory missing")
    return StreamingResponse(
        _zip_output_directory(output_path),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{output_path.name}.zip"'
        }
    )


@app.get("/")
def root():
    """Serve the frontend index.html"""
    index_path = FRONTEND_DIR / "index.html"
    if index_path.exists():
        return FileResponse(index_path)
    raise HTTPException(status_code=404, detail=f"Frontend not found at {index_path}")


@app.get("/health")
def health():
    """Simple health check endpoint for the conversion engine."""
    return {"status": "healthy", "service": "COBOL Conversion Engine"}


@app.post("/analyze-artifacts")
async def analyze_artifacts(
    artifacts_zip: Optional[UploadFile] = File(None),
    folder_files: Optional[List[UploadFile]] = File(None)
):
    """
    Analyze uploaded artifacts to detect IR files, program summaries, and other metadata.
    This endpoint is called before conversion to show the user what will be processed.
    """
    try:
        # Prepare artifacts (no job_id — use a temp tracking key)
        _analyze_key = f"_analyze_{uuid4().hex[:8]}"
        resolved_artifacts = _prepare_artifacts(artifacts_zip, None, folder_files, job_id=_analyze_key)
        artifacts_path = Path(resolved_artifacts)

        # Analyze the artifacts
        analysis = {
            "success": True,
            "analysis": {
                "total_files": 0,
                "ir_files": 0,
                "program_summaries": 0,
                "enriched_manifest": False,
                "unified_architecture": False,
                "dependency_graph": False,
                "cobol_programs": [],
                "artifact_type": "unknown",
            }
        }
        
        # Count files and detect artifact types
        ir_files = []
        summary_files = []
        cobol_files = []
        
        for root, dirs, files in os.walk(artifacts_path):
            for file in files:
                analysis["analysis"]["total_files"] += 1
                file_lower = file.lower()
                
                # Check for IR files (JSON files in ir/ directory or with _ir suffix)
                if file_lower.endswith('.json'):
                    if 'ir' in Path(root).parts or '_ir' in file_lower:
                        ir_files.append(file)
                        analysis["analysis"]["ir_files"] += 1
                
                # Check for program summaries
                if 'summary' in file_lower and file_lower.endswith('.json'):
                    summary_files.append(file)
                    analysis["analysis"]["program_summaries"] += 1
                
                # Check for COBOL files
                if file_lower.endswith(('.cob', '.cbl', '.cobol')):
                    cobol_files.append(file.replace('.cob', '').replace('.cbl', '').replace('.cobol', ''))
                
                # Check for key artifacts
                if file_lower == 'enriched_manifest.json':
                    analysis["analysis"]["enriched_manifest"] = True
                if file_lower == 'unified_architecture.json':
                    analysis["analysis"]["unified_architecture"] = True
                if file_lower == 'dependency_graph.json':
                    analysis["analysis"]["dependency_graph"] = True
        
        # Determine artifact type
        if analysis["analysis"]["ir_files"] > 0 or analysis["analysis"]["program_summaries"] > 0:
            analysis["analysis"]["artifact_type"] = "processed"
        elif len(cobol_files) > 0:
            analysis["analysis"]["artifact_type"] = "raw_cobol"
        
        # Add program names
        analysis["analysis"]["cobol_programs"] = cobol_files[:10]  # Limit to 10 for display
        
        # Clean up temp artifacts (analysis is read-only, no need to keep)
        _cleanup_temp(_analyze_key)
        
        return analysis
        
    except Exception as e:
        logger.exception("Failed to analyze artifacts")
        _cleanup_temp(_analyze_key)
        return {
            "success": False,
            "error": str(e)
        }


@app.get("/convert/{job_id}/structure")
def get_conversion_structure(job_id: str):
    """
    Get the structure of the converted Java project.
    Returns a tree-like structure of modules, packages, and classes.
    """
    job = jobs.get(job_id)
    if not job or job["status"] != "completed":
        raise HTTPException(status_code=404, detail="Job not completed or not found")
    
    output_path = Path(job["output_dir"])
    if not output_path.exists():
        raise HTTPException(status_code=404, detail="Output directory not found")
    
    # Build structure
    structure = {
        "project_name": output_path.name,
        "modules": [],
        "total_classes": 0,
        "total_services": 0,
        "total_entities": 0
    }
    
    # Find all modules (directories with pom.xml)
    for item in output_path.iterdir():
        if item.is_dir() and (item / "pom.xml").exists():
            module_info = {
                "name": item.name,
                "file_count": 0,
                "packages": {}
            }
            
            # Find Java source files
            src_main_java = item / "src" / "main" / "java"
            if src_main_java.exists():
                for java_file in src_main_java.rglob("*.java"):
                    module_info["file_count"] += 1
                    structure["total_classes"] += 1
                    
                    # Get package path
                    rel_path = java_file.relative_to(src_main_java)
                    package = str(rel_path.parent).replace(os.sep, '.')
                    
                    # Classify file type
                    file_name = java_file.stem
                    file_type = "class"
                    if "Service" in file_name:
                        file_type = "service"
                        structure["total_services"] += 1
                    elif "Repository" in file_name:
                        file_type = "repository"
                    elif "Entity" in file_name or "DTO" in file_name:
                        file_type = "entity"
                        structure["total_entities"] += 1
                    elif "Exception" in file_name:
                        file_type = "exception"
                    elif "Mapper" in file_name:
                        file_type = "mapper"
                    elif "Application" in file_name:
                        file_type = "application"
                    elif "Config" in file_name:
                        file_type = "config"
                    
                    if package not in module_info["packages"]:
                        module_info["packages"][package] = []
                    
                    module_info["packages"][package].append({
                        "name": file_name,
                        "type": file_type
                    })
            
            structure["modules"].append(module_info)
    
    return structure


@app.get("/convert/{job_id}/conversion-health-card")
def get_conversion_health_card(job_id: str):
    """
    Conversion Health Card — developer-facing diagnostics summary.

    Reads ``conversion_report.json`` + ``semantic_equivalence_report.json``
    from the job's output directory and returns a structured health card
    with per-gate status, per-program outcomes, and actionable insights.
    """
    job = jobs.get(job_id)
    if not job or job["status"] != "completed":
        raise HTTPException(status_code=404, detail="Job not completed or not found")

    output_path = Path(job["output_dir"])
    if not output_path.exists():
        raise HTTPException(status_code=404, detail="Output directory not found")

    # Load conversion_report.json
    report_path = output_path / "conversion_report.json"
    report: dict = {}
    if report_path.is_file():
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
        except Exception:
            pass

    # Load semantic_equivalence_report.json
    sem_path = output_path / "semantic_equivalence_report.json"
    sem_report: dict = {}
    if sem_path.is_file():
        try:
            sem_report = json.loads(sem_path.read_text(encoding="utf-8"))
        except Exception:
            pass

    # Load testing_report.json
    test_path = output_path / "testing_report.json"
    test_report: dict = {}
    if test_path.is_file():
        try:
            test_report = json.loads(test_path.read_text(encoding="utf-8"))
        except Exception:
            pass

    # Build the health card
    card = _build_health_card(report, sem_report, test_report, output_path)
    return card


def _build_health_card(
    report: dict,
    sem_report: dict,
    test_report: dict,
    output_path: Path,
) -> dict:
    """Assemble the Conversion Health Card from raw reports."""

    # ── Overall status ──
    compile_ok = report.get("gate_d_maven_compile_ok")
    sem_coverage = sem_report.get("overall_coverage_pct", 0)
    test_result = test_report.get("test_result", {})
    test_ok = test_result.get("success")

    if compile_ok and sem_coverage >= 80 and test_ok is not False:
        overall = "healthy"
    elif compile_ok and sem_coverage >= 50:
        overall = "needs_review"
    else:
        overall = "needs_attention"

    # ── Gate summaries ──
    gates = []

    # Gate 0
    ir_keys = report.get("ir_program_keys") or []
    gates.append({
        "gate": "Gate 0 — IR Validation",
        "status": "pass" if ir_keys else "skip",
        "detail": f"{len(ir_keys)} program(s) validated",
    })

    # Gate A
    maven_val = report.get("maven_module_validation") or {}
    maven_errors = len(maven_val.get("errors", []))
    maven_fixes = len(maven_val.get("fixes_applied", []))
    gates.append({
        "gate": "Gate A — Code Generation + Maven Validation",
        "status": "pass" if maven_errors == 0 else "warning",
        "detail": f"{maven_errors} POM error(s), {maven_fixes} auto-fix(es)",
        "items": maven_val.get("errors", [])[:5] + maven_val.get("warnings", [])[:5],
    })

    # Gate B
    outcomes = report.get("program_outcomes") or {}
    dashboard = report.get("dashboard") or {}
    per_prog = dashboard.get("per_program") or {}
    total_stubs = sum(
        (p.get("gate_b", {}).get("stub_count", 0)) for p in per_prog.values()
    )
    total_llm = sum(p.get("llm_calls", 0) for p in per_prog.values())
    gates.append({
        "gate": "Gate B — LLM Service Generation",
        "status": "pass" if total_stubs == 0 else "warning",
        "detail": f"{total_llm} LLM call(s), {total_stubs} stubbed method(s)",
        "programs": _build_program_b_summary(per_prog),
    })

    # Gate C
    gate_c = report.get("gate_c_phase8_report") or {}
    gates.append({
        "gate": "Gate C — Type Consistency",
        "status": "pass" if gate_c.get("phase8_ran", False) else "skip",
        "detail": f"iterations={gate_c.get('iterations', 0)}, fixes={gate_c.get('fixes_applied', 0)}",
    })

    # Gate D
    comp_report = report.get("compilation_report") or {}
    phase1 = comp_report.get("phase1") or {}
    phase2 = comp_report.get("phase2") or {}
    gates.append({
        "gate": "Gate D — Compilation + Healing",
        "status": "pass" if compile_ok else "fail",
        "detail": f"compile={'OK' if compile_ok else 'FAILED'}, "
                  f"phase1={'pass' if phase1.get('all_passed') else 'fail'}, "
                  f"phase2={'pass' if phase2.get('success') else 'fail'}",
        "programs": _build_program_compile_summary(comp_report.get("programs") or {}),
    })

    # Semantic Equivalence
    sem_programs = []
    for p in sem_report.get("programs") or []:
        cov = p.get("overall_coverage", 100)
        entry = {
            "program": p.get("program_name"),
            "coverage_pct": cov,
            "matched": p.get("total_matched", 0),
            "total": p.get("total_statements", 0),
            "missing": p.get("missing_operations", [])[:10],
        }
        # Add paragraph-level detail for programs below threshold
        if cov < 80:
            para_details = []
            for pd_item in p.get("paragraph_details") or []:
                if pd_item.get("coverage_percentage", 100) < 80:
                    para_details.append({
                        "paragraph": pd_item.get("paragraph_name"),
                        "coverage_pct": pd_item.get("coverage_percentage"),
                        "missing": pd_item.get("missing_operations", [])[:5],
                        "warnings": pd_item.get("warnings", [])[:3],
                    })
            entry["paragraphs"] = para_details
        sem_programs.append(entry)

    # Data flow detail
    df_programs = []
    for df in sem_report.get("data_flow") or []:
        if df.get("coverage_pct", 100) < 100:
            df_programs.append({
                "program": df.get("program_name"),
                "complete_paths": df.get("complete_paths"),
                "matched": df.get("matched_in_java"),
                "coverage_pct": df.get("coverage_pct"),
                "unmatched_fields": [
                    u.get("field") for u in (df.get("unmatched_paths") or [])[:8]
                ],
            })

    gates.append({
        "gate": "Semantic Equivalence Validation",
        "status": "pass" if sem_coverage >= 80 else ("warning" if sem_coverage >= 50 else "fail"),
        "detail": f"{sem_report.get('total_matched', 0)}/{sem_report.get('total_statements', 0)} "
                  f"IR statements matched ({sem_coverage:.0f}%)",
        "programs": sem_programs,
        "data_flow": df_programs if df_programs else None,
    })

    # Gate E
    generated_tests = len(test_report.get("generated_tests", []))
    gates.append({
        "gate": "Gate E — Testing",
        "status": "pass" if test_ok else ("fail" if test_ok is False else "skip"),
        "detail": f"{generated_tests} test(s) generated, "
                  f"result={'PASS' if test_ok else 'FAIL' if test_ok is False else 'SKIPPED'}",
    })

    # Architecture lint
    lint = report.get("architecture_lint_messages") or []
    gates.append({
        "gate": "Architecture Lint",
        "status": "pass" if not lint else "warning",
        "detail": f"{len(lint)} violation(s)",
        "items": lint[:10],
    })

    return {
        "title": "Conversion Health Card",
        "overall_status": overall,
        "gates": gates,
        "summary": {
            "programs_converted": len(outcomes),
            "compile_success": compile_ok,
            "semantic_coverage_pct": round(sem_coverage, 1),
            "tests_passed": test_ok,
            "total_llm_calls": total_llm,
            "total_stubs": total_stubs,
        },
    }


def _build_program_b_summary(per_prog: dict) -> list:
    """Per-program Gate B summary with method-level failure reasons."""
    items = []
    for name, data in per_prog.items():
        gb = data.get("gate_b", {})
        stubs = gb.get("stub_count", 0)
        if stubs > 0:
            items.append({
                "program": name,
                "stubs": stubs,
                "stubbed_methods": gb.get("stubbed_methods", []),
                "b2_iterations": gb.get("b2_iterations_used"),
                "b2_errors_fixed": gb.get("b2_errors_fixed"),
                "b2_compile_clean": gb.get("b2_compile_clean"),
            })
        # Also surface B.8 fix details if any
        b8 = gb.get("b8") or {}
        b8_fixes = b8.get("fix_details") or []
        if b8_fixes:
            entry = next((i for i in items if i.get("program") == name), None)
            if entry is None:
                entry = {"program": name, "stubs": 0}
                items.append(entry)
            entry["b8_fixes"] = [
                f"{fd.get('sanitizer')}: {fd.get('lines_delta', 0):+d} lines"
                for fd in b8_fixes
            ]
    return items


def _build_program_compile_summary(programs: dict) -> list:
    """Per-program compilation summary with actual error messages."""
    items = []
    for name, data in programs.items():
        status = data.get("compilation_status", "UNKNOWN")
        if status in ("FAIL", "PENDING") or data.get("phase1_pass") is False:
            errors_list = data.get("errors") or []
            # Extract human-readable error messages (first 5)
            error_messages = []
            for err in errors_list[:5]:
                if isinstance(err, dict):
                    msg = err.get("message") or err.get("error") or ""
                    file_name = err.get("file", "")
                    line = err.get("line", "")
                    if file_name:
                        msg = f"{Path(file_name).name}:{line} — {msg}" if line else f"{Path(file_name).name} — {msg}"
                    error_messages.append(msg)
                elif isinstance(err, str):
                    error_messages.append(err)
            items.append({
                "program": name,
                "status": status,
                "errors": data.get("compilation_errors", 0),
                "healing_attempts": data.get("healing_attempts", 0),
                "phase1_pass": data.get("phase1_pass"),
                "error_messages": error_messages,
            })
    return items


# ── Retry Program Endpoint ─────────────────────────────────────────────


class RetryProgramRequest(BaseModel):
    program_name: str
    wave_plan_path: str
    artifacts_base_dir: str
    output_dir: str
    config_path: Optional[str] = None
    strategy: Optional[str] = None  # full_pipeline|from_gate_b|from_gate_b_enhanced|gate_e_only
    project_id: Optional[str] = None


@app.post("/retry-program")
async def retry_program(request: RetryProgramRequest):
    """
    Retry a single failed program with gate-aware strategy.
    Returns RetryResult with before/after comparison.
    """
    from core.retry_orchestrator import (
        ConcurrencyConflict,
        DiminishingReturnsWarning,
        FrozenMarkerMissing,
        RetryOrchestrator,
    )

    try:
        orchestrator = RetryOrchestrator(
            wave_plan_path=request.wave_plan_path,
            artifacts_base_dir=request.artifacts_base_dir,
            output_dir=request.output_dir,
            config_path=request.config_path,
            project_id=request.project_id,
        )

        result = await asyncio.to_thread(
            orchestrator.execute_retry,
            request.program_name,
            strategy_override=request.strategy,
        )
        return result.to_dict()

    except FrozenMarkerMissing as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ConcurrencyConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except DiminishingReturnsWarning as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except ValueError as exc:
        error_msg = str(exc)
        if "not found in wave plan" in error_msg:
            raise HTTPException(status_code=404, detail=error_msg)
        if "Invalid strategy" in error_msg:
            raise HTTPException(status_code=422, detail=error_msg)
        raise HTTPException(status_code=400, detail=error_msg)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        logger.error("Retry failed for %s: %s", request.program_name, exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc))


# ── Rollback & Snapshot Endpoints ──────────────────────────────────────


class RollbackProgramRequest(BaseModel):
    program_name: str
    snapshot_id: Optional[str] = None
    wave_plan_path: str
    output_dir: str
    project_id: Optional[str] = None


@app.post("/rollback-program")
async def rollback_program(request: RollbackProgramRequest):
    """
    Rollback a program to a previous snapshot version.
    Returns restored snapshot metadata.
    """
    from core.retry_orchestrator import ConcurrencyConflict, RetryOrchestrator
    from core.snapshot_manager import SnapshotManager, SnapshotNotFoundError

    output_dir = Path(request.output_dir)

    # Concurrency guard — reject if program is IN_FLIGHT/IN_PROGRESS (Req 4.5)
    try:
        orchestrator = RetryOrchestrator(
            wave_plan_path=request.wave_plan_path,
            artifacts_base_dir=".",
            output_dir=str(output_dir),
            project_id=request.project_id,
        )
        status = orchestrator._check_program_status(request.program_name)
        if status in ("IN_FLIGHT", "IN_PROGRESS"):
            raise HTTPException(
                status_code=409,
                detail=f"Program {request.program_name} is currently being processed (status: {status})",
            )
    except ValueError:
        pass  # Program not in wave plan — allow rollback anyway
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("Could not check program status for rollback: %s", exc)

    # Restore snapshot
    try:
        mgr = SnapshotManager(output_dir=output_dir)
        manifest = await asyncio.to_thread(
            mgr.restore_snapshot, request.program_name, request.snapshot_id,
        )
    except SnapshotNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    # Update wave plan status to reflect restored snapshot's gate status (Req 3.4)
    try:
        orchestrator = RetryOrchestrator(
            wave_plan_path=request.wave_plan_path,
            artifacts_base_dir=".",
            output_dir=str(output_dir),
            project_id=request.project_id,
        )
        gate_failed = manifest.get("gate_failed")
        new_status = "FAILED" if gate_failed else "CONVERTED"
        error_msg = f"Rolled back — {manifest.get('compilation_error_count', 0)} error(s)" if gate_failed else None
        orchestrator._set_program_status(request.program_name, new_status, error_msg)
    except Exception as exc:
        logger.warning("Could not update wave plan after rollback: %s", exc)

    # Emit SSE event (Req 4.6)
    project_id = request.project_id or "unknown"
    emit_event(project_id, {
        "event_type": "rollback_complete",
        "program": request.program_name,
        "restored_snapshot_id": manifest.get("snapshot_id"),
        "compilation_error_count": manifest.get("compilation_error_count", 0),
        "gate_failed": manifest.get("gate_failed"),
    })

    return {
        "success": True,
        "program_name": request.program_name,
        "restored_snapshot_id": manifest.get("snapshot_id"),
        "compilation_error_count": manifest.get("compilation_error_count", 0),
        "gate_failed": manifest.get("gate_failed"),
    }


@app.get("/snapshots/{program_name}")
async def list_snapshots_endpoint(program_name: str, output_dir: str):
    """List snapshot history for a program (Req 6.1, 6.2, 6.3)."""
    from core.snapshot_manager import SnapshotManager

    mgr = SnapshotManager(output_dir=Path(output_dir))
    snapshots = mgr.list_snapshots(program_name)
    return snapshots


# ── Wave Plan & Batch Conversion Endpoints (Phase 5) ──────────────────

@app.post("/batch/wave/convert")
async def convert_wave(
    wave_plan_path: str = Form(..., description="Path to wave_plan.json from analysis engine"),
    artifacts_base_dir: str = Form(..., description="Base directory with per-program analysis artifacts"),
    wave_id: str = Form(..., description="Wave ID to convert (e.g., wave_1)"),
    output_dir: Optional[str] = Form(None, description="Output directory (default: output/{project}/{run_id}/batch)"),
    project_name: Optional[str] = Form(None, description="Project name (derived from artifacts path if omitted)"),
    run_id: Optional[str] = Form(None, description="Run ID for this conversion (default: YYYYMMDD_HHMMSS)"),
    max_workers: int = Form(4, description="Parallel worker count"),
    dry_run: bool = Form(False, description="If true, list programs without converting"),
):
    """
    Convert all NOT_STARTED programs in a specific wave.
    Reads the wave plan from the analysis engine, converts programs in parallel,
    and updates conversion statuses back to wave_plan.json.

    Output: Java/Maven tree under output/{project_name}/{run_id}/batch/repo
    """
    try:
        from core.wave_plan_consumer import WavePlanConsumer

        logger.info(
            f"[WAVE CONVERT] Received request: wave={wave_id}, "
            f"artifacts={artifacts_base_dir}, dry_run={dry_run}"
        )

        # Quick validation: check paths exist before starting heavy work
        wp_path = Path(wave_plan_path)
        art_path = Path(artifacts_base_dir)
        if not wp_path.exists():
            raise FileNotFoundError(f"Wave plan not found: {wp_path}")
        if not art_path.exists():
            logger.warning(f"[WAVE CONVERT] artifacts_base_dir does not exist: {art_path}")
            # Don't fail yet — the consumer has fallback logic

        out = _resolve_conversion_output_dir(artifacts_base_dir, output_dir, project_name, run_id)
        logger.info(f"[WAVE CONVERT] Output dir: {out}")
        consumer = WavePlanConsumer(
            wave_plan_path=wave_plan_path,
            artifacts_base_dir=artifacts_base_dir,
            output_base_dir=out,
        )
        consumer.load_wave_plan()
        logger.info(f"[WAVE CONVERT] Wave plan loaded, starting conversion for {wave_id}...")

        if dry_run:
            result = consumer.convert_wave(wave_id, max_workers=max_workers, dry_run=True)
        else:
            result = await asyncio.to_thread(
                consumer.convert_wave, wave_id, max_workers=max_workers
            )

        logger.info(f"[WAVE CONVERT] Result for {wave_id}: {result}")
        return result

    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Wave conversion failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/batch/wave/convert-all")
async def convert_all_waves(
    wave_plan_path: str = Form(..., description="Path to wave_plan.json"),
    artifacts_base_dir: str = Form(..., description="Base directory with analysis artifacts"),
    output_dir: Optional[str] = Form(None, description="Output directory (default: output/{project}/{run_id}/batch)"),
    project_name: Optional[str] = Form(None, description="Project name (derived from artifacts path if omitted)"),
    run_id: Optional[str] = Form(None, description="Run ID for this conversion (default: YYYYMMDD_HHMMSS)"),
    max_workers: int = Form(4, description="Parallel worker count"),
    stop_on_wave_failure: bool = Form(True, description="Stop if any wave has failures"),
    strict_compile: bool = Form(
        False,
        description="If true, success=false when maven_compile_ok is false (ISSUE-12)",
    ),
):
    """
    Convert all waves sequentially (wave 1 -> wave 2 -> ...).
    Respects dependency ordering from the wave plan.

    Output: Java/Maven tree under output/{project_name}/{run_id}/batch/repo
    """
    try:
        from core.wave_plan_consumer import WavePlanConsumer

        logger.info(
            f"[CONVERT ALL] Received request: artifacts={artifacts_base_dir}, "
            f"stop_on_failure={stop_on_wave_failure}"
        )

        out = _resolve_conversion_output_dir(artifacts_base_dir, output_dir, project_name, run_id)
        logger.info(f"[CONVERT ALL] Output dir: {out}")
        consumer = WavePlanConsumer(
            wave_plan_path=wave_plan_path,
            artifacts_base_dir=artifacts_base_dir,
            output_base_dir=out,
        )
        consumer.load_wave_plan()
        logger.info("[CONVERT ALL] Wave plan loaded, starting sequential conversion...")

        result = await asyncio.to_thread(
            consumer.convert_all_waves,
            max_workers=max_workers,
            stop_on_wave_failure=stop_on_wave_failure,
            strict_compile=strict_compile,
        )

        logger.info(f"[CONVERT ALL] Result: {result}")
        return result

    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Batch conversion failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/batch/wave/plan")
def get_wave_plan_info(
    wave_plan_path: str,
):
    """
    Read and return wave plan summary (waves, program counts, statuses).
    """
    try:
        from core.wave_plan_consumer import WavePlanConsumer

        consumer = WavePlanConsumer(
            wave_plan_path=wave_plan_path,
            artifacts_base_dir=".",
            output_base_dir=".",
        )
        consumer.load_wave_plan()
        waves = consumer.list_waves()
        return {"success": True, "waves": waves}

    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── Self-Learning System Endpoints ──────────────────────────────────────

@app.get("/learning/status")
async def learning_status():
    """Get self-learning system status and metrics."""
    try:
        from core.self_learning.integration import get_learning_system
        system = get_learning_system()
        return {"success": True, "status": system.get_status()}
    except ImportError:
        return {"success": False, "error": "Self-learning system not available"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/learning/maintenance")
async def learning_maintenance():
    """Run learning system maintenance (prune, decay, snapshot)."""
    try:
        from core.self_learning.integration import get_learning_system
        system = get_learning_system()
        system.run_maintenance()
        return {"success": True, "message": "Maintenance complete"}
    except ImportError:
        return {"success": False, "error": "Self-learning system not available"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/learning/extract-patterns")
async def learning_extract_patterns(min_occurrences: int = 3):
    """Extract new patterns from conversion history."""
    try:
        from core.self_learning.integration import get_learning_system
        system = get_learning_system()
        count = system.extract_patterns_from_history(min_occurrences)
        return {"success": True, "new_patterns": count}
    except ImportError:
        return {"success": False, "error": "Self-learning system not available"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── Dialect Registry Endpoint ───────────────────────────────────────────

@app.get("/dialects")
async def list_dialects():
    """List all registered dialect plugins and their capabilities."""
    try:
        from core.dialect.registry import get_default_registry
        registry = get_default_registry()
        plugins = []
        for p in registry.all_plugins:
            plugins.append({
                "name": p.name,
                "display_name": p.display_name,
                "capabilities": str(p.capabilities),
            })
        return {"success": True, "dialects": plugins}
    except ImportError:
        return {"success": False, "error": "Dialect registry not available"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── Batch Conversion Endpoints ──────────────────────────────────────────
#
# SINGLE-WORKER CONSTRAINT: SSE `_event_queues` and WebSocket `_clients`
# are in-memory Python dicts and are NOT shared across processes.
# The API layer MUST NOT be deployed with more than one Uvicorn worker
# process until these are migrated to a shared external store (e.g. Redis
# pub/sub).  Running multiple workers will cause SSE events and WebSocket
# messages to be lost for clients connected to a different worker than the
# one executing the batch job.
#
# The batch job registry `_batch_jobs` below is also in-memory and subject
# to the same single-worker constraint.
# ─────────────────────────────────────────────────────────────────────────

# In-memory batch job registry (single-worker only — see constraint above)
_batch_jobs: Dict[str, Dict] = {}
# Map of job_id -> BatchConversionOrchestrator for cancel/status
_batch_orchestrators: Dict[str, "BatchConversionOrchestrator"] = {}


class BatchConvertRequest(BaseModel):
    """Request body for starting an async batch conversion job."""
    repo_path: str = Field(..., description="Path to repository containing COBOL files")
    output_dir: Optional[str] = Field(None, description="Output directory (defaults to backend output/batch)")
    max_workers: int = Field(4, ge=1, le=16, description="Parallel worker count (1–16)")


class BatchConvertResponse(BaseModel):
    """Response returned when a batch job is accepted."""
    job_id: str
    status: str


class BatchStatusResponse(BaseModel):
    """Response for batch job status polling."""
    job_id: str
    status: str
    total_programs: int = 0
    completed: int = 0
    successful: int = 0
    failed: int = 0
    skipped: int = 0
    errors: List[str] = []


class BatchCancelResponse(BaseModel):
    """Response for batch job cancellation."""
    job_id: str
    status: str
    message: str


async def _run_batch_job(job_id: str, repo_path: str, output_dir: str, max_workers: int):
    """Background coroutine that drives a batch conversion to completion."""
    from core.batch_conversion_orchestrator import (
        BatchConfig,
        BatchConversionOrchestrator,
    )

    job = _batch_jobs[job_id]
    orchestrator = BatchConversionOrchestrator(
        config=BatchConfig(max_workers=max_workers)
    )
    _batch_orchestrators[job_id] = orchestrator

    job["status"] = "running"
    try:
        result = await orchestrator.convert_repository_async(repo_path, output_dir)
        result_dict = result.to_dict()
        job["status"] = result_dict.get("status", "completed")
        job["result"] = result_dict
    except Exception as exc:
        logger.exception("Batch job %s failed", job_id)
        job["status"] = "failed"
        job["error"] = str(exc)
    finally:
        _batch_orchestrators.pop(job_id, None)


@app.post("/batch/convert", response_model=BatchConvertResponse)
async def batch_convert(request: BatchConvertRequest):
    """
    Start an async batch conversion job.

    Accepts a repository path and optional configuration, creates a background
    task that converts all COBOL programs, and immediately returns a job ID
    that can be used with ``/batch/{id}/status`` and ``/batch/{id}/cancel``.

    **Requirement 11.8**
    """
    repo = Path(request.repo_path)
    if not repo.exists():
        raise HTTPException(status_code=400, detail=f"repo_path does not exist: {request.repo_path}")

    job_id = uuid4().hex
    out = request.output_dir or str(DEFAULT_OUTPUT_DIR / "batch" / job_id[:8])
    _ensure_dir(Path(out))

    _batch_jobs[job_id] = {
        "status": "queued",
        "repo_path": request.repo_path,
        "output_dir": out,
        "error": None,
        "result": None,
    }

    asyncio.create_task(
        _run_batch_job(job_id, request.repo_path, out, request.max_workers)
    )

    logger.info(f"[BATCH] Job {job_id} queued — repo={request.repo_path}, workers={request.max_workers}")
    return BatchConvertResponse(job_id=job_id, status="queued")


@app.get("/batch/{job_id}/status", response_model=BatchStatusResponse)
async def batch_status(job_id: str):
    """
    Poll the status of a batch conversion job.

    Returns current progress including program counts and any errors.

    **Requirement 11.8**
    """
    job = _batch_jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Batch job not found")

    # If the orchestrator is still alive, pull live counters from it
    orchestrator = _batch_orchestrators.get(job_id)
    if orchestrator:
        live = orchestrator.get_status()
        if live:
            return BatchStatusResponse(
                job_id=job_id,
                status=job["status"],
                total_programs=live.get("total_programs", 0),
                completed=live.get("completed", 0),
                successful=live.get("successful", 0),
                failed=live.get("failed", 0),
                skipped=live.get("skipped", 0),
                errors=live.get("errors", []),
            )

    # Orchestrator finished — use stored result
    result = job.get("result") or {}
    return BatchStatusResponse(
        job_id=job_id,
        status=job["status"],
        total_programs=result.get("total_programs", 0),
        completed=result.get("completed", 0),
        successful=result.get("successful", 0),
        failed=result.get("failed", 0),
        skipped=result.get("skipped", 0),
        errors=result.get("errors", []) if isinstance(result.get("errors"), list) else [],
    )


@app.post("/batch/{job_id}/cancel", response_model=BatchCancelResponse)
async def batch_cancel(job_id: str):
    """
    Cancel a running batch conversion job.

    If the job is still running, signals the orchestrator to stop. Already
    completed or failed jobs cannot be cancelled.

    **Requirement 11.9**
    """
    job = _batch_jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Batch job not found")

    if job["status"] not in ("queued", "running"):
        return BatchCancelResponse(
            job_id=job_id,
            status=job["status"],
            message=f"Job already {job['status']} — cannot cancel",
        )

    orchestrator = _batch_orchestrators.get(job_id)
    if orchestrator:
        orchestrator.cancel()

    job["status"] = "cancelled"
    logger.info(f"[BATCH] Job {job_id} cancelled")
    return BatchCancelResponse(
        job_id=job_id,
        status="cancelled",
        message="Batch job cancellation requested",
    )
