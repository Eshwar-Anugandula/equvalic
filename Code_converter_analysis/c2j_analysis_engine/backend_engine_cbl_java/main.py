"""
Main FastAPI Application for COBOL to Java Conversion
Serves the frontend and provides API endpoints
"""
from fastapi import FastAPI, Request, HTTPException
import asyncio
import json
import logging
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path
import sys
from contextlib import asynccontextmanager

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

# The backend has its own shared/ package (exceptions, models, interfaces).
# The workspace-level shared/ package (platform_config, file_lock, etc.) is
# installed via `pip install -e ./shared` but gets shadowed by the local one.
# Fix: import workspace shared modules via importlib using the known path.
import importlib.util as _ilu
_ws_shared = Path(__file__).parent.parent.parent.parent / "shared"

def _import_ws_shared(module_name: str):
    """Import a module from the workspace-level shared/ package."""
    spec = _ilu.spec_from_file_location(
        f"shared.{module_name}",
        _ws_shared / f"{module_name}.py",
    )
    mod = _ilu.module_from_spec(spec)
    sys.modules[f"shared.{module_name}"] = mod
    spec.loader.exec_module(mod)
    return mod

# Pre-load workspace shared modules so they're available everywhere
_import_ws_shared("platform_config")
_import_ws_shared("file_lock")
_import_ws_shared("path_resolver")
_import_ws_shared("artifact_validator")
_import_ws_shared("wave_plan_contract")
_import_ws_shared("layout_contract")
_import_ws_shared("sql_table_inference")

# Import routers
from api.routers import projects, auth
from api.routers.projects import (
    scan_existing_projects,
    projects_db,
    projects_db_lock,
)
from api.routers.auth import is_valid_session

# Import modular router (replaces legacy router)
try:
    from api.routers import cobol_conversion_modular
    MODULAR_ROUTER_AVAILABLE = True
except ImportError as e:
    MODULAR_ROUTER_AVAILABLE = False
    # Logger not yet defined, use print for now
    print(f"Warning: Modular router not available - conversion endpoints will not work! Error: {e}")

# Import Docker health check
from utils.docker_check import get_docker_health_status
from utils.system_logging import get_system_logger, log_system_event
from utils.llm_info_display import print_llm_info_box, get_llm_info_string

# Import enhanced logging
from utils.logging_config import setup_application_logging
from utils.clean_console_output import setup_clean_console, get_console_logger
from utils.enhanced_logging import get_enhanced_logger
from utils.system_logging import SystemLogger

# Import shared platform config
from shared.platform_config import PlatformConfig

# Setup simplified logging - SINGLE LOG FILE
setup_application_logging(
    log_level="INFO",
    enable_console=False,  # No console spam
    enable_file=True,      # Single file: logs/conversion.log
    clean_console=True     # Clean console output
)

logger = SystemLogger("main")
system_logger = get_system_logger()
console = setup_clean_console()  # Clean console logger
enhanced_logger = get_enhanced_logger("main_application")
console = setup_clean_console()  # Clean console logger


# Get paths
BASE_DIR = Path(__file__).parent
FRONTEND_DIR = BASE_DIR.parent / "Frontend2"  # Changed to Frontend2
OUTPUT_DIR = BASE_DIR / "output"  # Output directory for projects


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan context manager for startup and shutdown events"""
    # Startup
    console.header("COBOL TO JAVA CONVERSION API")
    
    # Display LLM information
    from config.config_loader import get_config
    llm_provider = get_config('llm.provider', 'openai')
    # For OpenAI provider, always use gpt-5.2-2025-12-11 (hardcoded in client)
    if llm_provider == 'openai':
        llm_model = 'gpt-5.2-2025-12-11'
    else:
        llm_model = get_config('llm.models.openai.model_name', 'gpt-4o')
    llm_endpoint = get_config('llm.models.openai.base_url', 'https://api.openai.com/v1')
    
    console.llm_info_box(llm_provider, llm_model, llm_endpoint)
    
    enhanced_logger.info(
        "🚀 Application startup initiated",
        component="api.server",
        event_type="SERVER_START"
    )
    
    log_system_event(
        component="api.server",
        event_type="SERVER_START",
        message="FastAPI application startup initiated",
        metadata={
            "frontend_dir": str(FRONTEND_DIR),
            "llm_config": get_llm_info_string()
        },
    )
    
    # Check Docker status (blocking Docker API — do not stall event loop)
    try:
        docker_status = await asyncio.to_thread(get_docker_health_status)
        if docker_status.get("healthy", False):
            console.success("Docker is ready for COBOL parsing")
            log_system_event(
                component="infrastructure.docker",
                event_type="DOCKER_HEALTHY",
                message="Docker health check succeeded",
                metadata=docker_status,
            )
        else:
            console.warning("Docker is not ready. COBOL parsing may fail.")
            console.info(f"Docker status: {docker_status}")
            log_system_event(
                component="infrastructure.docker",
                event_type="DOCKER_UNHEALTHY",
                message="Docker health check reported unhealthy status",
                metadata=docker_status,
                level=logging.WARNING,
            )
    except Exception as e:
        console.warning(f"Could not check Docker status: {e}")
        log_system_event(
            component="infrastructure.docker",
            event_type="DOCKER_CHECK_FAILED",
            message="Docker health check raised exception",
            metadata={"error": str(e)},
            level=logging.WARNING,
        )
    
    # Scan for existing projects on startup
    try:
        console.info("Scanning for existing projects...")
        existing_projects = scan_existing_projects(force_refresh=True)
        # Merge into projects_db
        with projects_db_lock:
            for project_id, project_data in existing_projects.items():
                project_dir_path = Path(project_data.get("project_dir", ""))
                existing_by_path = None
                for existing_pid, existing_pdata in projects_db.items():
                    existing_dir = Path(existing_pdata.get("project_dir", ""))
                    if existing_dir == project_dir_path:
                        existing_by_path = existing_pid
                        break
                
                if existing_by_path:
                    projects_db[existing_by_path].update(project_data)
                    projects_db[existing_by_path]["project_id"] = existing_by_path
                else:
                    projects_db[project_id] = project_data
        console.success(f"Loaded {len(existing_projects)} existing projects")
    except Exception as e:
        console.warning(f"Error scanning projects: {e}")
    
    console.info(f"Frontend directory: {FRONTEND_DIR}")
    console.info("API documentation: http://localhost:8000/api/docs")
    
    # Auto-start the conversion engine (non-blocking)
    # IMPORTANT: Uvicorn does not accept HTTP connections until this lifespan startup
    # phase completes. Awaiting conv_manager.start() here can block for minutes if the
    # conversion engine on :8001 is slow or unresponsive (each poll can wait for httpx
    # timeouts). Run it in the background so http://localhost:8000 is reachable immediately.
    from config.config_loader import get_config as _get_cfg
    auto_start = _get_cfg("conversion_engine.auto_start", True)
    conv_manager = None
    if auto_start:
        from services.conversion_engine_manager import get_conversion_engine_manager
        conv_manager = get_conversion_engine_manager()

        async def _conversion_engine_startup_bg() -> None:
            try:
                started = await conv_manager.start()
                if started:
                    console.success(
                        "Conversion engine is running on port " + str(conv_manager.port)
                    )
                else:
                    console.warning(
                        "Conversion engine could not be started automatically. "
                        "Check logs for details. Wave conversion will not work."
                    )
            except Exception as e:
                console.warning(f"Conversion engine auto-start failed: {e}")
                import traceback
                traceback.print_exc()

        asyncio.create_task(_conversion_engine_startup_bg())
        console.info(
            "Conversion engine starting in background — API is available at "
            "http://127.0.0.1:8000 while the engine on :8001 comes up."
        )
    else:
        console.info("Conversion engine auto-start disabled (config: conversion_engine.auto_start=false)")
    
    # Load PlatformConfig and store in app.state
    platform_config = PlatformConfig.load()
    app.state.platform_config = platform_config

    # Validate platform config against schema at startup [Req 10.5]
    try:
        from shared.artifact_validator import ArtifactValidator
        _schemas_dir = Path(__file__).parent.parent.parent.parent / "shared" / "schemas"
        _startup_validator = ArtifactValidator(_schemas_dir)
        config_path = Path("platform_config.json")
        if config_path.exists():
            _cfg_errors = _startup_validator.validate_file(str(config_path), "platform_config")
            if _cfg_errors:
                for err in _cfg_errors:
                    console.warning(f"Config validation: {err}")
            else:
                console.info("Platform config validated successfully")
        else:
            console.info("No platform_config.json found, using defaults")
    except Exception as e:
        console.warning(f"Config schema validation skipped: {e}")

    # Start health check loop for the conversion engine
    health_task = None
    if auto_start:
        health_interval = platform_config.get(
            "conversion_engine.health_check_interval_seconds", 30
        )
        health_task = asyncio.create_task(
            conv_manager.start_health_loop(interval=health_interval)
        )

    # Periodic cleanup of stale in-memory analysis jobs (optimization #12)
    from api.services.job_manager import job_manager as _job_manager

    async def _job_cleanup_loop() -> None:
        while True:
            await asyncio.sleep(3600)
            try:
                _job_manager.cleanup_old_jobs(max_age_hours=24)
            except Exception as exc:
                logger.warning("job cleanup failed: %s", exc)

    job_cleanup_task = asyncio.create_task(_job_cleanup_loop())

    console.success("Application started successfully!")
    
    log_system_event(
        component="api.server",
        event_type="SERVER_READY",
        message="FastAPI application started successfully",
        metadata={"docs_url": "/api/docs"},
    )
    
    yield
    
    # Shutdown
    console.info("Shutting down application...")

    try:
        job_cleanup_task.cancel()
        await job_cleanup_task
    except asyncio.CancelledError:
        pass
    
    # Cancel the health check loop if it was started
    if health_task is not None:
        health_task.cancel()
        try:
            await health_task
        except asyncio.CancelledError:
            pass
    
    # Stop the conversion engine if we started it
    try:
        from services.conversion_engine_manager import get_conversion_engine_manager
        conv_manager = get_conversion_engine_manager()
        conv_manager.stop()
    except Exception as e:
        console.warning(f"Error stopping conversion engine: {e}")

    try:
        from services.conversion_engine_client import close_shared_httpx_client

        await close_shared_httpx_client()
    except Exception as e:
        console.warning(f"Error closing conversion engine HTTP client: {e}")
    
    log_system_event(
        component="api.server",
        event_type="SERVER_STOP",
        message="FastAPI application shutdown initiated",
    )


# Initialize FastAPI app with lifespan
app = FastAPI(
    title="COBOL to Java Conversion API",
    description="API for converting COBOL programs to Java code",
    version="1.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    lifespan=lifespan
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # In production, specify actual origins
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)


# Session auth: require valid X-Session-ID for /api/v1/* except login and health
@app.middleware("http")
async def require_session_middleware(request, call_next):
    path = request.scope.get("path", "")
    if not path.startswith("/api/v1"):
        return await call_next(request)
    # Allow CORS preflight (OPTIONS) so browsers can send X-Session-ID on actual request
    if request.method == "OPTIONS":
        return await call_next(request)
    if path == "/api/v1/auth/login" and request.method == "POST":
        return await call_next(request)
    if path == "/api/v1/health" or path == "/api/v1/health/docker":
        return await call_next(request)
    session_id = (request.headers.get("X-Session-ID") or "").strip()
    if not session_id:
        session_id = (request.cookies.get("shiftscripts_session_id") or "").strip()
    if not session_id or not is_valid_session(session_id):
        return JSONResponse(status_code=401, content={"detail": "Not logged in or session expired"})
    return await call_next(request)

# Mount static files (CSS, JS, images, etc.)
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")
    app.mount("/lib", StaticFiles(directory=str(FRONTEND_DIR / "lib") if (FRONTEND_DIR / "lib").exists() else str(FRONTEND_DIR)), name="lib")
    app.mount("/components", StaticFiles(directory=str(FRONTEND_DIR / "components") if (FRONTEND_DIR / "components").exists() else str(FRONTEND_DIR)), name="components")
    logger.info(f"Frontend static files mounted from: {FRONTEND_DIR}")
else:
    logger.warning(f"Frontend directory not found at: {FRONTEND_DIR}")

# Include routers
app.include_router(auth.router, prefix="/api/v1")
app.include_router(projects.router, prefix="/api/v1")

# Include async analysis jobs router
from api.routers import analysis_jobs
app.include_router(analysis_jobs.router, prefix="/api/v1")

# Include modular router (production-ready enterprise conversion)
if MODULAR_ROUTER_AVAILABLE:
    app.include_router(cobol_conversion_modular.router, prefix="/api/v1")
    print("\n" + "*" * 80)
    print("*" * 80)
    print("**" + " " * 76 + "**")
    print("**" + "[MODULAR] ENTERPRISE ROUTER LOADED".center(76) + "**")
    print("**" + " " * 76 + "**")
    print("*" * 80)
    print("*" * 80 + "\n")
    logger.info("✅ [MODULAR] Enterprise COBOL conversion router ready")
else:
    logger.warning("⚠️ Modular router not available - conversion endpoints disabled")

# Health check endpoints
@app.get("/health")
async def health_check():
    """Basic health check"""
    return {
        "status": "healthy",
        "service": "COBOL to Java Conversion API"
    }


@app.get("/api/v1/health")
async def api_health_check():
    """API health check"""
    return {
        "status": "healthy",
        "api_version": "v1",
        "service": "COBOL to Java Conversion API"
    }


@app.get("/health/docker")
async def docker_health_check():
    """Docker health check - verifies Docker and COBOL parser image"""
    try:
        docker_status = get_docker_health_status()
        status_code = 200 if docker_status.get("healthy", False) else 503
        return JSONResponse(
            status_code=status_code,
            content=docker_status
        )
    except Exception as e:
        logger.error(f"Error checking Docker health: {e}")
        return JSONResponse(
            status_code=503,
            content={
                "healthy": False,
                "error": str(e)
            }
        )


@app.get("/api/v1/health/docker")
async def api_docker_health_check():
    """API Docker health check endpoint"""
    return await docker_health_check()


# Output folder management (list and delete) - requires session
def _output_safe_path(relative_path: str) -> Path:
    """Resolve relative_path under OUTPUT_DIR; raise 400 if outside."""
    base = OUTPUT_DIR.resolve()
    path = (OUTPUT_DIR / relative_path).resolve()
    if not str(path).startswith(str(base)):
        raise HTTPException(status_code=400, detail="Invalid path")
    return path


def _build_output_list_payload() -> dict:
    """Synchronous directory walk — run via asyncio.to_thread from output_list."""
    if not OUTPUT_DIR.exists():
        return {"path": str(OUTPUT_DIR), "items": []}
    items = []
    for p in sorted(OUTPUT_DIR.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
        try:
            if p.is_dir():
                size = sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
                items.append({"name": p.name, "is_dir": True, "size": size})
            else:
                items.append({"name": p.name, "is_dir": False, "size": p.stat().st_size})
        except OSError:
            items.append({"name": p.name, "is_dir": p.is_dir(), "size": 0})
    return {"path": str(OUTPUT_DIR), "items": items}


@app.get("/api/v1/output/list")
async def output_list():
    """List contents of the output folder (project dirs and files)."""
    return await asyncio.to_thread(_build_output_list_payload)


@app.delete("/api/v1/output/items/{item_path:path}")
async def output_delete_item(item_path: str):
    """Delete a file or folder under the output directory."""
    if not item_path or ".." in item_path:
        raise HTTPException(status_code=400, detail="Invalid path")
    target = _output_safe_path(item_path)
    if not target.exists():
        raise HTTPException(status_code=404, detail="Not found")
    import shutil
    try:
        if target.is_dir():
            shutil.rmtree(target)
        else:
            target.unlink()
        return {"message": "Deleted", "path": item_path}
    except OSError as e:
        logger.warning(f"Output delete failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# Serve frontend HTML files
@app.get("/")
async def serve_index():
    """Serve frontend index.html"""
    index_file = FRONTEND_DIR / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    else:
        raise HTTPException(status_code=404, detail="Frontend not found")


@app.get("/Login.html")
async def serve_login():
    """Serve Login.html"""
    login_file = FRONTEND_DIR / "Login.html"
    if login_file.exists():
        return FileResponse(str(login_file))
    else:
        raise HTTPException(status_code=404, detail="Login page not found")


@app.get("/Register.html")
async def serve_register():
    """Serve Register.html"""
    register_file = FRONTEND_DIR / "Register.html"
    if register_file.exists():
        return FileResponse(str(register_file))
    else:
        raise HTTPException(status_code=404, detail="Register page not found")


@app.get("/output")
async def serve_output():
    """Serve output folder management page."""
    output_file = FRONTEND_DIR / "output.html"
    if output_file.exists():
        return FileResponse(str(output_file))
    raise HTTPException(status_code=404, detail="Output page not found")


# Error handlers
@app.exception_handler(404)
async def not_found_handler(request: Request, exc: HTTPException):
    """Handle 404 errors"""
    # If it's an API request, return JSON
    if request.url.path.startswith("/api/"):
        # Preserve the original error detail if it exists (for better debugging)
        detail = exc.detail if hasattr(exc, 'detail') and exc.detail else "API endpoint not found"
        
        # Log API 404 errors
        logger.warning(f"API 404 error: {request.url.path} - {detail}")
        log_system_event(
            component="api.server",
            event_type="API_404_ERROR",
            message=f"API endpoint not found: {request.url.path}",
            metadata={
                "path": request.url.path,
                "method": request.method,
                "detail": detail,
                "query_params": str(request.query_params) if request.query_params else None
            },
            level=logging.WARNING
        )
        
        return JSONResponse(
            status_code=404,
            content={"detail": detail}
        )
    # Otherwise, try to serve index.html for SPA routing
    index_file = FRONTEND_DIR / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    return JSONResponse(
        status_code=404,
        content={"detail": "Not found"}
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    """Handle HTTP exceptions (all status codes)"""
    # Only log if it's an API request and not already logged by specific handlers
    if request.url.path.startswith("/api/") and exc.status_code != 404:
        logger.warning(f"API HTTP {exc.status_code} error: {request.url.path} - {exc.detail}")
        log_system_event(
            component="api.server",
            event_type=f"API_HTTP_{exc.status_code}_ERROR",
            message=f"API HTTP {exc.status_code} error: {request.url.path}",
            metadata={
                "path": request.url.path,
                "method": request.method,
                "status_code": exc.status_code,
                "detail": exc.detail if hasattr(exc, 'detail') else str(exc),
                "query_params": str(request.query_params) if request.query_params else None
            },
            level=logging.WARNING if exc.status_code < 500 else logging.ERROR
        )
    
    # Return appropriate response
    detail = exc.detail if hasattr(exc, 'detail') and exc.detail else f"HTTP {exc.status_code} error"
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": detail}
    )


@app.exception_handler(500)
async def internal_error_handler(request: Request, exc: Exception):
    """Handle 500 errors"""
    logger.error(f"Internal server error: {exc}", exc_info=True)
    log_system_event(
        component="api.server",
        event_type="API_500_ERROR",
        message=f"Internal server error: {str(exc)}",
        metadata={
            "path": request.url.path if hasattr(request, 'url') else "unknown",
            "method": request.method if hasattr(request, 'method') else "unknown",
            "error": str(exc),
            "error_type": type(exc).__name__
        },
        level=logging.ERROR
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error", "error": str(exc)}
    )


# ============================================================================
# PROJECT OVERVIEW ENDPOINT
# ============================================================================

@app.get("/api/v1/cobol/{project_id}/overview")
async def get_project_overview(project_id: str):
    """
    Get comprehensive project overview with classification, SQL analysis, and recommendations
    
    Returns:
        - Project statistics (total programs, SQL count, etc.)
        - Classification breakdown (execution environment, data access, etc.)
        - SQL analysis (commands, tables, patterns)
        - Table usage (which programs access which tables)
        - Data flow insights (transaction patterns, cursor usage)
        - Recommendations for migration
    """
    try:
        from services.project_overview_service import ProjectOverviewService
        
        logger.info(f"Getting project overview for: {project_id}")
        
        # Try to resolve UUID to project name using projects_db
        project_name = project_id
        if project_id in projects_db:
            # UUID found in database - get the actual project directory name
            project_data = projects_db[project_id]
            project_dir = Path(project_data.get("project_dir", ""))
            if project_dir.exists():
                project_name = project_dir.name
                logger.info(f"Resolved UUID {project_id} to project name: {project_name}")
        
        service = ProjectOverviewService(OUTPUT_DIR)
        result = service.get_project_overview(project_name)
        
        logger.info(f"Project overview generated successfully for: {project_id}")
        
        return {"success": True, "data": result}
        
    except FileNotFoundError as e:
        logger.error(f"Project not found: {project_id} - {e}")
        raise HTTPException(status_code=404, detail=f"Project not found: {str(e)}")
        
    except Exception as e:
        logger.error(f"Error getting project overview for {project_id}: {e}", exc_info=True)
        return JSONResponse(
            status_code=500,
            content={"success": False, "error": str(e)}
        )


@app.get("/api/v1/cobol/{project_id}/dependency-graph")
async def get_dependency_graph(project_id: str):
    """
    Return project_dependency_graph.json for Conversion Engine discovery.

    Used when the conversion engine needs the graph remotely (artifacts not
    co-located). Same content as analysis/analysis/project_dependency_graph.json.
    """
    try:
        project_name = project_id
        if project_id in projects_db:
            project_data = projects_db[project_id]
            project_dir = Path(project_data.get("project_dir", ""))
            if project_dir.exists():
                project_name = project_dir.name

        project_base = None
        candidate = OUTPUT_DIR / project_name
        if candidate.exists():
            project_base = candidate
        else:
            prefix = project_id.split("-")[0] if project_id else ""
            for d in OUTPUT_DIR.iterdir():
                if d.is_dir() and (
                    project_name in d.name or (prefix and prefix in d.name)
                ):
                    project_base = d
                    break

        if not project_base:
            raise HTTPException(
                status_code=404, detail=f"Project not found: {project_id}"
            )

        for rel in (
            ("analysis", "analysis", "project_dependency_graph.json"),
            ("analysis", "project_dependency_graph.json"),
        ):
            path = project_base.joinpath(*rel)
            if path.is_file():
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                return data

        raise HTTPException(
            status_code=404,
            detail="project_dependency_graph.json not found for this project",
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(
            f"Error reading dependency graph for {project_id}: {e}", exc_info=True
        )
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# REPO SUMMARY ENDPOINT (on-demand / lazy generation)
# ============================================================================

@app.get("/api/v1/cobol/{project_id}/repo-summary")
async def get_repo_summary(project_id: str):
    """
    Get or generate the repo-level LLM summary on demand.
    
    If the summary was already generated (by the background thread or a previous
    call), it is returned immediately from disk.  Otherwise it is generated now
    (single-pass or map-reduce depending on token count).
    """
    try:
        # Resolve project directory
        project_name = project_id
        if project_id in projects_db:
            project_data = projects_db[project_id]
            project_dir = Path(project_data.get("project_dir", ""))
            if project_dir.exists():
                project_name = project_dir.name

        # Locate output directory for this project
        project_base = None
        candidate = OUTPUT_DIR / project_name
        if candidate.exists():
            project_base = candidate
        else:
            for d in OUTPUT_DIR.iterdir():
                if d.is_dir() and (project_name in d.name or project_id.split('-')[0] in d.name):
                    project_base = d
                    break

        if not project_base:
            raise HTTPException(status_code=404, detail=f"Project not found: {project_id}")

        repo_summary_path = project_base / "analysis" / "unified" / "repo_summary.json"

        # Generate on-demand if not yet available
        if not repo_summary_path.exists():
            logger.info(f"Repo summary not on disk — generating on-demand for {project_name}")
            from modules.batch.services.repo_summary_generator import generate_repo_summary

            await asyncio.to_thread(generate_repo_summary, project_base, project_name)

        if repo_summary_path.exists():
            import json as _json
            with open(repo_summary_path, "r", encoding="utf-8") as f:
                data = _json.load(f)
            return {"success": True, "data": data}
        else:
            return {"success": True, "data": {"repo_summary": None, "error": "No program summaries available"}}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting repo summary for {project_id}: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"success": False, "error": str(e)})




if __name__ == "__main__":
    import os
    import uvicorn

    # Bind host: override with ANALYSIS_ENGINE_BIND_HOST if set.
    # On Windows, binding only to IPv6 "::" often breaks http://localhost:8000 when the
    # stack resolves "localhost" to 127.0.0.1. Use 0.0.0.0 so IPv4 localhost works reliably.
    _bind_host = (os.environ.get("ANALYSIS_ENGINE_BIND_HOST") or "").strip()
    if not _bind_host:
        _bind_host = "0.0.0.0" if sys.platform == "win32" else "::"

    uvicorn.run(
        "main:app",
        host=_bind_host,
        port=8000,
        reload=False,  # Disable auto-reload to prevent multiple restarts
        log_level="info"
    )

