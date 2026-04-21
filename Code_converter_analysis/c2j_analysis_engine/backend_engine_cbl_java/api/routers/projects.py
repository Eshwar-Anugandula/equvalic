"""
Projects Router - Handle project management and file uploads
"""
from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse
from pathlib import Path
import sys
import uuid
import re
import shutil
import threading
import time
from datetime import datetime
from typing import List, Dict, Any, Optional, Tuple
from utils.system_logging import SystemLogger

logger = SystemLogger("api.routers.projects")

# Import from local modules
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from api.models.schemas import (
    ProjectCreate, ProjectResponse, FileUploadResponse,
    DirectoryUploadResponse, ProjectFileInfo, FileListResponse, FileSelectResponse,
    ProjectFilesSummaryResponse
)
from config.config_loader import get_config, get_file_pattern
from utils.project_logging import log_project_event
from utils.system_logging import log_system_event
from utils.system_logging import SystemLogger

router = APIRouter(prefix="/projects", tags=["projects"])

# In-memory project storage (use database in production)
projects_db: Dict[str, Dict[str, Any]] = {}
projects_db_lock = threading.RLock()

# scan_existing_projects() result cache (avoids full disk walk on every list call)
_scan_cache: Optional[Tuple[float, Dict[str, Dict[str, Any]]]] = None
SCAN_CACHE_TTL_SEC = 30.0


def invalidate_projects_scan_cache() -> None:
    """Call after any project create/update/delete so list view stays fresh."""
    global _scan_cache
    _scan_cache = None


def sanitize_project_name(name: str) -> str:
    """Sanitize project name for use in file paths"""
    # Remove or replace invalid characters
    sanitized = re.sub(r'[<>:"/\\|?*]', '_', name)
    # Replace spaces with underscores
    sanitized = sanitized.replace(' ', '_')
    # Remove leading/trailing dots and spaces
    sanitized = sanitized.strip('. ')
    # Limit length
    sanitized = sanitized[:100]
    # Ensure it's not empty
    if not sanitized:
        sanitized = "project"
    return sanitized


def find_cobol_source_file(project_dir: Path, project_name: str) -> Optional[Path]:
    """
    Find COBOL source file in project directory (recursive search).
    Returns the first COBOL file found, preferring files in sources/ directory.
    """
    # Try standard locations first
    cobol_source = project_dir / f"{project_name}_source.cob"
    if cobol_source.exists():
        return cobol_source

    cobol_source = project_dir / "source.cob"
    if cobol_source.exists():
        return cobol_source

    # Search recursively for COBOL files (all supported extensions)
    cobol_extensions = ["*.cob", "*.cbl", "*.cobol", "*.jcl", "*.cpy", "*.ccp", "*.sqb", "*.pco"]
    cobol_files = []
    for ext in cobol_extensions:
        try:
            cobol_files.extend(project_dir.glob(f"**/{ext}"))
        except (OSError, FileNotFoundError):
            # Windows long path (>260 chars) or broken/missing nested directory — skip
            pass
    if cobol_files:
        # Prefer files in sources/ directory, otherwise take first
        source_files = [f for f in cobol_files if "sources" in str(f)]
        return source_files[0] if source_files else cobol_files[0]

    return None



def get_project_dir(project_id: str, project_name: Optional[str] = None) -> Path:
    """Get project directory path - uses project name (required)"""
    base_dir = Path(__file__).parent.parent.parent
    
    # Project name is required for new strategy
    if not project_name:
        raise ValueError("project_name is required for project directory")
    
    sanitized_name = sanitize_project_name(project_name)
    output_dir = base_dir / "output" / sanitized_name
    
    return output_dir


def create_project_directory(project_name: str, project_id: str) -> Path:
    """Create project directory structure using project name"""
    project_dir = get_project_dir(project_id, project_name)
    
    # Handle name conflicts - if directory exists and has different project_id, append UUID
    if project_dir.exists():
        # Check if this directory belongs to a different project
        existing_project = None
        with projects_db_lock:
            _db = dict(projects_db)
        for pid, pdata in _db.items():
            if Path(pdata["project_dir"]) == project_dir:
                existing_project = pdata
                break
        
        # If directory exists for a different project, append UUID to make it unique
        if existing_project and existing_project.get("project_id") != project_id:
            sanitized_name = sanitize_project_name(project_name)
            project_dir = project_dir.parent / f"{sanitized_name}_{project_id[:8]}"
    
    project_dir.mkdir(parents=True, exist_ok=True)
    return project_dir


def scan_existing_projects(force_refresh: bool = False) -> Dict[str, Dict[str, Any]]:
    """Scan output directory for existing projects and load them (name-based only).

    Results are cached for ``SCAN_CACHE_TTL_SEC`` to avoid rescanning on every
    ``list_projects`` call. Use ``force_refresh=True`` after disk mutations.
    """
    global _scan_cache
    now = time.monotonic()
    if not force_refresh and _scan_cache is not None:
        ts, cached = _scan_cache
        if now - ts < SCAN_CACHE_TTL_SEC:
            return dict(cached)

    base_dir = Path(__file__).parent.parent.parent
    output_dir = base_dir / "output"
    
    if not output_dir.exists():
        logger.info(f"Output directory does not exist: {output_dir}")
        return {}
    
    existing_projects = {}
    logger.info(f"Scanning output directory: {output_dir}")
    
    # Scan all directories in output folder
    for project_dir in output_dir.iterdir():
        try:
            if not project_dir.is_dir():
                continue
            
            # Skip special directories (sample projects)
            if project_dir.name in ["basic", "calculator"]:
                logger.debug(f"Skipping special directory: {project_dir.name}")
                continue
            
            # Skip UUID-based directories (old format - no longer supported)
            try:
                uuid.UUID(project_dir.name)
                logger.debug(f"Skipping UUID directory: {project_dir.name}")
                continue  # Skip UUID directories
            except ValueError:
                pass  # Not a UUID, continue processing
            
            # Use directory name as project name (name-based format)
            project_name = project_dir.name
            
            # Look for source files to verify and extract actual project name
            # Search for source files with all supported extensions
            cobol_extensions = ["*_source.cob", "*_source.cbl", "*_source.cobol", "*_source.jcl", "*_source.cpy", "*_source.ccp", "*_source.sqb", "*_source.pco"]
            source_files = []
            for ext in cobol_extensions:
                try:
                    source_files.extend(project_dir.glob(f"**/{ext}"))
                except (OSError, FileNotFoundError):
                    # Windows long path (>260 chars) or broken symlink — skip gracefully
                    pass
            if not source_files:
                # Also search for any COBOL files with all supported extensions
                cobol_extensions = ["*.cob", "*.cbl", "*.cobol", "*.jcl", "*.cpy", "*.ccp", "*.sqb", "*.pco"]
                for ext in cobol_extensions:
                    try:
                        source_files.extend(project_dir.glob(f"**/{ext}"))
                    except (OSError, FileNotFoundError):
                        pass
            if source_files:
                # Extract project name from source file (more accurate)
                source_file = source_files[0]
                extracted_name = source_file.stem.replace("_source", "")
                # Use extracted name if it matches directory name pattern
                if extracted_name and extracted_name != project_dir.name:
                    project_name = extracted_name
                    logger.debug(f"Extracted project name '{project_name}' from source file in {project_dir.name}")
            
            # Generate a project_id for this project
            # Use deterministic UUID based on directory path for consistency
            project_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{project_name}_{project_dir}"))
            
            # Check if project already exists in DB (by project_dir path)
            existing_by_path = None
            for pid, pdata in projects_db.items():
                if Path(pdata.get("project_dir", "")) == project_dir:
                    existing_by_path = pid
                    break
            
            # If project exists by path, use that ID, otherwise use generated ID
            if existing_by_path:
                project_id = existing_by_path
                # Update existing project with latest file status
                project_data = projects_db[project_id].copy()
                logger.debug(f"Found existing project in DB: {project_name} ({project_id})")
            else:
                # Create new project record from directory
                try:
                    created_at = datetime.fromtimestamp(project_dir.stat().st_mtime)
                except:
                    created_at = datetime.now()
                
                project_data = {
                    "project_id": project_id,
                    "name": project_name,
                    "description": f"Auto-discovered project from directory: {project_dir.name}",
                    "created_at": created_at,
                    "status": "created",
                    "project_dir": str(project_dir),
                    "has_source_file": False,
                    "has_converted_code": False,
                    "has_refined_code": False,
                    "has_analysis": False
                }
                logger.debug(f"Created new project record: {project_name} ({project_id})")
            
            # Check for files (always update file status)
            source_file = find_cobol_source_file(project_dir, project_name)
            project_data["has_source_file"] = source_file is not None
            
            converted_file = project_dir / f"{project_name}_converted.java"
            project_data["has_converted_code"] = converted_file.exists()
            
            refined_file = project_dir / "refinement" / f"{project_name}_refined.java"
            project_data["has_refined_code"] = refined_file.exists()
            
            ast_file = project_dir / f"{project_name}{get_file_pattern('ast_json_suffix')}"
            project_data["has_analysis"] = ast_file.exists()
            
            # Also check for batch analysis artifacts (folder-based analysis)
            batch_analysis_dir = project_dir / "analysis" / "analysis"
            has_batch_analysis = (
                batch_analysis_dir.exists() 
                and any(batch_analysis_dir.glob("batch_*"))
            )
            if has_batch_analysis:
                project_data["has_analysis"] = True
            
            # Update status based on files
            if has_batch_analysis:
                project_data["status"] = "batch_converted"
            elif project_data["has_source_file"] or project_data["has_converted_code"]:
                if project_data["has_converted_code"]:
                    project_data["status"] = "converted"
                elif project_data["has_source_file"]:
                    project_data["status"] = "file_uploaded"
            
            existing_projects[project_id] = project_data
            logger.debug(f"Added project to scan results: {project_name} ({project_id})")
            
        except Exception as e:
            logger.error(f"Error scanning project directory {project_dir}: {e}", exc_info=True)
            continue
    
    logger.info(f"Scanned {len(existing_projects)} project(s) from output directory")
    _scan_cache = (time.monotonic(), existing_projects)
    return dict(existing_projects)


@router.post("", response_model=ProjectResponse)
async def create_project(project: ProjectCreate):
    """Create a new project - uses project name for directory"""
    try:
        # Generate project ID
        project_id = str(uuid.uuid4())
        
        # Create project directory using project name
        project_dir = create_project_directory(project.name, project_id)
        
        # Create project record
        project_data = {
            "project_id": project_id,
            "name": project.name,
            "description": project.description or "",
            "created_at": datetime.now(),
            "status": "created",
            "project_dir": str(project_dir),
            "has_source_file": False,
            "has_converted_code": False,
            "has_refined_code": False,
            "has_analysis": False
        }
        
        with projects_db_lock:
            projects_db[project_id] = project_data
        invalidate_projects_scan_cache()

        log_project_event(
            project_id=project_id,
            project_name=project.name,
            project_dir=project_dir,
            event_type="PROJECT_CREATED",
            message="Project created successfully",
            metadata={
                "description": project.description or "",
                "project_dir": str(project_dir),
            },
        )
        log_system_event(
            component="api.projects",
            event_type="PROJECT_CREATED",
            message="Project created via API",
            metadata={
                "project_id": project_id,
                "project_name": project.name,
                "project_dir": str(project_dir),
            },
        )
        
        return ProjectResponse(**project_data)
    
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to create project: {str(e)}")


@router.get("", response_model=List[ProjectResponse])
async def list_projects():
    """List all projects - includes projects from disk"""
    try:
        # First, scan for existing projects on disk and add them to DB
        logger.info("Scanning for existing projects on disk...")
        existing_projects = scan_existing_projects()
        logger.info(f"Found {len(existing_projects)} existing projects on disk")
        
        # Merge scanned projects into DB
        with projects_db_lock:
            for project_id, project_data in existing_projects.items():
                # Check if project already exists by path (to avoid duplicates)
                project_dir = Path(project_data["project_dir"])
                existing_by_path = None
                for pid, pdata in projects_db.items():
                    if Path(pdata["project_dir"]) == project_dir:
                        existing_by_path = pid
                        break
                
                if existing_by_path:
                    # Update existing project with latest data
                    projects_db[existing_by_path].update(project_data)
                    projects_db[existing_by_path]["project_id"] = existing_by_path  # Keep original ID
                    logger.info(f"Updated existing project: {project_data['name']} ({existing_by_path})")
                else:
                    # Add new project to DB
                    projects_db[project_id] = project_data
                    logger.info(f"Added project to DB: {project_data['name']} ({project_id})")
            
            logger.info(f"Total projects in DB: {len(projects_db)}")
            db_snapshot = list(projects_db.items())
        
        # Now list all projects from DB
        projects = []
        for project_id, project_data in db_snapshot:
            try:
                # Check if project directory exists
                project_dir = Path(project_data.get("project_dir", ""))
                if not project_dir.exists():
                    logger.warning(f"Project directory does not exist: {project_dir}, skipping project {project_id}")
                    continue
                
                project_name = project_data.get("name", project_dir.name)
                
                # Check for source file
                source_file = find_cobol_source_file(project_dir, project_name)
                project_data["has_source_file"] = source_file is not None
                
                # Check for converted code
                converted_file = project_dir / f"{project_name}_converted.java"
                project_data["has_converted_code"] = converted_file.exists()
                
                # Check for refined code
                refined_file = project_dir / "refinement" / f"{project_name}_refined.java"
                project_data["has_refined_code"] = refined_file.exists()
                
                # Check for analysis
                ast_file = project_dir / f"{project_name}{get_file_pattern('ast_json_suffix')}"
                project_data["has_analysis"] = ast_file.exists()
                
                # Also check for batch analysis artifacts
                batch_analysis_dir = project_dir / "analysis" / "analysis"
                has_batch_analysis = (
                    batch_analysis_dir.exists() 
                    and any(batch_analysis_dir.glob("batch_*"))
                )
                if has_batch_analysis:
                    project_data["has_analysis"] = True
                
                # Update status based on files
                if has_batch_analysis:
                    project_data["status"] = "batch_converted"
                elif project_data["has_converted_code"]:
                    project_data["status"] = "converted"
                elif project_data["has_source_file"]:
                    project_data["status"] = "file_uploaded"
                elif not project_data.get("status"):
                    project_data["status"] = "created"
                
                # Ensure created_at is a datetime object
                created_at = project_data.get("created_at")
                if isinstance(created_at, str):
                    try:
                        project_data["created_at"] = datetime.fromisoformat(created_at.replace('Z', '+00:00'))
                    except:
                        # Try to get from directory mtime
                        if project_dir.exists():
                            project_data["created_at"] = datetime.fromtimestamp(project_dir.stat().st_mtime)
                        else:
                            project_data["created_at"] = datetime.now()
                elif not isinstance(created_at, datetime):
                    # Try to get from directory mtime
                    if project_dir.exists():
                        project_data["created_at"] = datetime.fromtimestamp(project_dir.stat().st_mtime)
                    else:
                        project_data["created_at"] = datetime.now()
                
                # Ensure all required fields are present
                project_data["project_id"] = project_id
                project_data["name"] = project_name
                project_data["description"] = project_data.get("description", "")
                
                # Create ProjectResponse
                project_response = ProjectResponse(**project_data)
                projects.append(project_response)
                
            except Exception as e:
                logger.error(f"Failed to process project {project_id}: {e}", exc_info=True)
                logger.error(f"Project data: {project_data}")
                # Skip invalid projects but continue processing others
                continue
        
        # Sort by created_at (newest first)
        projects.sort(key=lambda p: p.created_at if p.created_at else datetime.min, reverse=True)
        
        logger.info(f"Returning {len(projects)} project(s) to frontend")
        return projects
    
    except Exception as e:
        logger.error(f"Failed to list projects: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to list projects: {str(e)}")


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(project_id: str):
    """Get project details"""
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")
    
    try:
        project_data = projects_db[project_id]
        project_dir = Path(project_data["project_dir"])
        project_name = project_data["name"]
        
        # Check if files exist
        source_file = find_cobol_source_file(project_dir, project_name)
        project_data["has_source_file"] = source_file is not None
        
        converted_file = project_dir / f"{project_name}_converted.java"
        project_data["has_converted_code"] = converted_file.exists()
        
        refined_file = project_dir / "refinement" / f"{project_name}_refined.java"
        project_data["has_refined_code"] = refined_file.exists()
        
        ast_file = project_dir / f"{project_name}{get_file_pattern('ast_json_suffix')}"
        project_data["has_analysis"] = ast_file.exists()
        
        # Also check for batch analysis artifacts
        batch_analysis_dir = project_dir / "analysis" / "analysis"
        if batch_analysis_dir.exists() and any(batch_analysis_dir.glob("batch_*")):
            project_data["has_analysis"] = True
            if project_data.get("status") not in ("batch_converted", "converted"):
                project_data["status"] = "batch_converted"
        
        return ProjectResponse(**project_data)
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get project: {str(e)}")


@router.get("/{project_id}/status")
async def get_project_status(project_id: str):
    """Get project status"""
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")
    
    try:
        project_data = projects_db[project_id]
        project_dir = Path(project_data["project_dir"])
        project_name = project_data["name"]
        
        # Check file statuses
        source_file = find_cobol_source_file(project_dir, project_name)
        converted_file = project_dir / f"{project_name}_converted.java"
        refined_file = project_dir / "refinement" / f"{project_name}_refined.java"
        ast_file = project_dir / f"{project_name}{get_file_pattern('ast_json_suffix')}"
        
        # Check for batch analysis artifacts
        batch_analysis_dir = Path(project_data["project_dir"]) / "analysis" / "analysis"
        has_batch_analysis = (
            batch_analysis_dir.exists() 
            and any(batch_analysis_dir.glob("batch_*"))
        )
        
        has_analysis = ast_file.exists() or has_batch_analysis
        
        # Determine effective status
        status = project_data["status"]
        if has_batch_analysis and status not in ("batch_converted",):
            status = "batch_converted"
        
        return {
            "project_id": project_id,
            "status": status,
            "has_source_file": source_file.exists() if source_file else False,
            "has_converted_code": converted_file.exists(),
            "has_refined_code": refined_file.exists(),
            "has_analysis": has_analysis,
            "has_batch_analysis": has_batch_analysis,
            "source_file_path": str(source_file) if source_file and source_file.exists() else None,
            "converted_file_path": str(converted_file) if converted_file.exists() else None,
            "refined_file_path": str(refined_file) if refined_file.exists() else None,
            "ast_file_path": str(ast_file) if ast_file.exists() else None
        }
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get project status: {str(e)}")


@router.post("/{project_id}/files/upload", response_model=FileUploadResponse)
async def upload_file(
    project_id: str,
    file: UploadFile = File(...)
):
    """Upload a COBOL file to a project"""
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")
    
    # Validate file extension
    allowed_extensions = {".cob", ".cbl", ".cobol", ".jcl", ".cpy", ".ccp", ".sqb", ".pco", ".sh"}
    file_ext = Path(file.filename).suffix.lower()
    if file_ext not in allowed_extensions:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid file type. Allowed extensions: {', '.join(allowed_extensions)}"
        )
    
    try:
        project_data = projects_db[project_id]
        project_dir = Path(project_data["project_dir"])
        project_name = project_data["name"]
        
        log_project_event(
            project_id=project_id,
            project_name=project_name,
            project_dir=project_dir,
            event_type="FILE_UPLOAD_RECEIVED",
            message="Received COBOL file upload request",
            metadata={
                "filename": file.filename,
                "content_type": file.content_type,
            },
        )
        log_system_event(
            component="api.projects",
            event_type="FILE_UPLOAD_RECEIVED",
            message="COBOL file upload received",
            metadata={
                "project_id": project_id,
                "project_name": project_name,
                "filename": file.filename,
                "content_type": file.content_type,
            },
        )

        # Ensure project directory exists
        project_dir.mkdir(parents=True, exist_ok=True)
        
        # Save file as {project_name}_source.cob
        source_file = project_dir / f"{project_name}_source.cob"
        
        # Read file content
        content = await file.read()
        
        # Write to file
        source_file.write_bytes(content)
        
        # Update project status
        project_data["has_source_file"] = True
        project_data["status"] = "file_uploaded"
        
        # Generate file ID
        file_id = str(uuid.uuid4())

        log_project_event(
            project_id=project_id,
            project_name=project_name,
            project_dir=project_dir,
            event_type="FILE_UPLOAD_COMPLETED",
            message="COBOL source file uploaded",
            metadata={
                "filename": source_file.name,
                "file_size": len(content),
                "status": project_data["status"],
            },
        )
        log_system_event(
            component="api.projects",
            event_type="FILE_UPLOAD_COMPLETED",
            message="COBOL file uploaded successfully",
            metadata={
                "project_id": project_id,
                "filename": source_file.name,
                "file_size": len(content),
            },
        )
        
        return FileUploadResponse(
            file_id=file_id,
            filename=source_file.name,
            file_size=len(content),
            uploaded_at=datetime.now(),
            project_id=project_id
        )
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to upload file: {str(e)}")


@router.post("/{project_id}/files/upload-directory", response_model=DirectoryUploadResponse)
async def upload_directory(
    project_id: str,
    files: List[UploadFile] = File(...),
    paths: List[str] = Form(...)
):
    """Upload multiple files from a directory to a project. All extensions accepted; files are identified by extension for analysis."""
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")

    if len(files) != len(paths):
        raise HTTPException(status_code=400, detail="Files and paths length mismatch")

    # Accept all file extensions; identification/analysis is done by extension dynamically
    # (e.g. .cbl, .jcl, .cpy, .txt, .db — no hardcoded whitelist so new types can be added without code change)

    try:
        project_data = projects_db[project_id]
        project_dir = Path(project_data["project_dir"])
        project_name = project_data["name"]

        log_project_event(
            project_id=project_id,
            project_name=project_name,
            project_dir=project_dir,
            event_type="DIRECTORY_UPLOAD_RECEIVED",
            message=f"Received directory upload request with {len(files)} files",
            metadata={"file_count": len(files)},
        )

        # Ensure project directory exists
        project_dir.mkdir(parents=True, exist_ok=True)

        # Create sources subdirectory for multiple files
        sources_dir = project_dir / "sources"
        sources_dir.mkdir(parents=True, exist_ok=True)

        # Initialize files list in project data if not exists
        if "files" not in project_data:
            project_data["files"] = []

        uploaded_files = []

        # Process each file
        for file, relative_path in zip(files, paths):
            # Read file content
            content = await file.read()

            # Create full path preserving directory structure
            file_path = sources_dir / relative_path
            
            # Windows long-path fix: use \\?\ prefix for paths approaching
            # MAX_PATH (260).  Threshold lowered to 200 to cover edge cases
            # where os.mkdir appends trailing separators internally.
            _parent = file_path.parent
            if sys.platform == "win32" and len(str(_parent)) > 200:
                _parent = Path("\\\\?\\" + str(_parent.resolve()))
            _parent.mkdir(parents=True, exist_ok=True)

            # Write file (use extended-length path on Windows if needed)
            _write_path = file_path
            if sys.platform == "win32" and len(str(file_path)) > 200:
                _write_path = Path("\\\\?\\" + str(file_path.resolve()))
            _write_path.write_bytes(content)

            # Generate file ID
            file_id = str(uuid.uuid4())

            # Create file info
            file_info = {
                "file_id": file_id,
                "filename": file.filename,
                "relative_path": relative_path,
                "file_size": len(content),
                "uploaded_at": datetime.now(),
                "is_active": False,
                "full_path": str(file_path)
            }

            # Add to project files list
            project_data["files"].append(file_info)

            # Add to response
            uploaded_files.append(ProjectFileInfo(
                file_id=file_id,
                filename=file.filename,
                relative_path=relative_path,
                file_size=len(content),
                uploaded_at=datetime.now(),
                is_active=False
            ))

            log_project_event(
                project_id=project_id,
                project_name=project_name,
                project_dir=project_dir,
                event_type="FILE_UPLOADED_TO_DIRECTORY",
                message=f"Uploaded file: {relative_path}",
                metadata={
                    "file_id": file_id,
                    "filename": file.filename,
                    "file_size": len(content)
                },
            )

        # Update project status
        project_data["has_source_file"] = True
        project_data["status"] = "directory_uploaded"
        project_data["upload_type"] = "directory"

        log_project_event(
            project_id=project_id,
            project_name=project_name,
            project_dir=project_dir,
            event_type="DIRECTORY_UPLOAD_COMPLETED",
            message=f"Directory upload completed: {len(uploaded_files)} files",
            metadata={
                "total_files": len(uploaded_files),
                "status": project_data["status"]
            },
        )

        return DirectoryUploadResponse(
            files=uploaded_files,
            total_files=len(uploaded_files),
            project_id=project_id,
            upload_type="directory"
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Directory upload failed: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to upload directory: {str(e)}")


@router.get("/{project_id}/files/summary", response_model=ProjectFilesSummaryResponse)
async def get_project_files_summary(project_id: str):
    """
    Return file breakdown by extension for this project (what we have).
    Single source of truth: computed from uploaded files; no hardcoded extension list.
    """
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")

    try:
        project_data = projects_db[project_id]
        project_dir = Path(project_data["project_dir"])
        by_extension: Dict[str, int] = {}

        # Prefer stored file list from directory upload (has filename for each)
        if project_data.get("files"):
            for file_info in project_data["files"]:
                name = file_info.get("filename") or file_info.get("relative_path", "")
                ext = (Path(name).suffix or ".(no ext)").lower()
                by_extension[ext] = by_extension.get(ext, 0) + 1
        else:
            if project_dir.exists():
                for file_path in project_dir.rglob("*"):
                    if file_path.is_file():
                        ext = (file_path.suffix or ".(no ext)").lower()
                        by_extension[ext] = by_extension.get(ext, 0) + 1

        total = sum(by_extension.values())
        return ProjectFilesSummaryResponse(total=total, by_extension=by_extension)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get project files summary: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{project_id}/files")
async def list_files(project_id: str):
    """List files in a project"""
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")
    
    try:
        project_data = projects_db[project_id]
        project_dir = Path(project_data["project_dir"])
        
        files = []
        if project_dir.exists():
            # List all files in project directory
            for file_path in project_dir.rglob("*"):
                if file_path.is_file():
                    files.append({
                        "file_id": str(uuid.uuid4()),  # Generate a file ID
                        "name": file_path.name,
                        "path": str(file_path.relative_to(project_dir)),
                        "size": file_path.stat().st_size,
                        "type": file_path.suffix
                    })
        
        return {
            "project_id": project_id,
            "files": files,
            "count": len(files)
        }
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to list files: {str(e)}")


@router.get("/{project_id}/files/{file_id}")
async def get_file(project_id: str, file_id: str):
    """Get file information by file ID or name"""
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")
    
    try:
        project_data = projects_db[project_id]
        project_dir = Path(project_data["project_dir"])
        
        # Search for file by name (file_id might be a filename)
        file_path = None
        if project_dir.exists():
            # Try to find file by name
            for f in project_dir.rglob("*"):
                if f.is_file() and (f.name == file_id or str(f.relative_to(project_dir)) == file_id):
                    file_path = f
                    break
        
        if not file_path or not file_path.exists():
            raise HTTPException(status_code=404, detail="File not found")
        
        return {
            "file_id": file_id,
            "name": file_path.name,
            "path": str(file_path.relative_to(project_dir)),
            "size": file_path.stat().st_size,
            "type": file_path.suffix,
            "full_path": str(file_path)
        }
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get file: {str(e)}")


@router.get("/{project_id}/files/{file_id}/download")
async def download_file(project_id: str, file_id: str):
    """Download a file from a project"""
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")
    
    try:
        project_data = projects_db[project_id]
        project_dir = Path(project_data["project_dir"])
        
        # Search for file by name (file_id might be a filename)
        file_path = None
        if project_dir.exists():
            # Try to find file by name
            for f in project_dir.rglob("*"):
                if f.is_file() and (f.name == file_id or str(f.relative_to(project_dir)) == file_id):
                    file_path = f
                    break
        
        if not file_path or not file_path.exists():
            raise HTTPException(status_code=404, detail="File not found")
        
        return FileResponse(
            path=str(file_path),
            filename=file_path.name,
            media_type='application/octet-stream'
        )
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to download file: {str(e)}")


@router.get("/{project_id}/files/list", response_model=FileListResponse)
async def list_project_files(project_id: str):
    """List all COBOL files in a project (from directory upload)"""
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")

    try:
        project_data = projects_db[project_id]

        # Get files list from project data
        files_list = project_data.get("files", [])
        active_file_id = project_data.get("active_file_id", None)

        # Convert to ProjectFileInfo models
        file_infos = [
            ProjectFileInfo(
                file_id=f["file_id"],
                filename=f["filename"],
                relative_path=f["relative_path"],
                file_size=f["file_size"],
                uploaded_at=f["uploaded_at"],
                is_active=f.get("is_active", False)
            )
            for f in files_list
        ]

        return FileListResponse(
            files=file_infos,
            total_files=len(file_infos),
            active_file_id=active_file_id
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to list project files: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to list files: {str(e)}")


@router.post("/{project_id}/files/{file_id}/select", response_model=FileSelectResponse)
async def select_project_file(project_id: str, file_id: str):
    """Select a specific file from the project for processing"""
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")

    try:
        project_data = projects_db[project_id]
        files_list = project_data.get("files", [])

        # Find the file by ID
        selected_file = None
        for f in files_list:
            if f["file_id"] == file_id:
                selected_file = f
                # Mark this file as active
                f["is_active"] = True
            else:
                # Mark others as inactive
                f["is_active"] = False

        if not selected_file:
            raise HTTPException(status_code=404, detail="File not found in project")

        # Update active file ID
        project_data["active_file_id"] = file_id

        # Read file content
        file_path = Path(selected_file["full_path"])
        if not file_path.exists():
            raise HTTPException(status_code=404, detail="File not found on disk")

        content = file_path.read_text(encoding='utf-8')

        # Update project status
        project_data["status"] = "file_selected"

        log_project_event(
            project_id=project_id,
            project_name=project_data["name"],
            project_dir=Path(project_data["project_dir"]),
            event_type="FILE_SELECTED",
            message=f"File selected for processing: {selected_file['relative_path']}",
            metadata={
                "file_id": file_id,
                "filename": selected_file["filename"],
                "relative_path": selected_file["relative_path"]
            },
        )

        return FileSelectResponse(
            file_id=file_id,
            filename=selected_file["filename"],
            relative_path=selected_file["relative_path"],
            content=content,
            file_size=selected_file["file_size"],
            project_id=project_id
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to select file: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to select file: {str(e)}")


@router.delete("/{project_id}")
async def delete_project(project_id: str):
    """Delete a project"""
    with projects_db_lock:
        if project_id not in projects_db:
            raise HTTPException(status_code=404, detail="Project not found")
        project_data = projects_db[project_id]
        project_dir = Path(project_data["project_dir"])
        del projects_db[project_id]
    invalidate_projects_scan_cache()

    log_project_event(
        project_id=project_id,
        project_name=project_data["name"],
        project_dir=project_dir,
        event_type="PROJECT_DELETED",
        message="Project deleted from in-memory registry",
        metadata={"project_dir": str(project_dir)},
    )
    log_system_event(
        component="api.projects",
        event_type="PROJECT_DELETED",
        message="Project deleted via API",
        metadata={
            "project_id": project_id,
            "project_dir": str(project_dir),
        },
    )

    return {
        "success": True,
        "message": f"Project {project_id} deleted",
        "project_id": project_id
    }
