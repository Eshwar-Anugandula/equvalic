"""
COBOL Conversion Router - Modular Version

This is the updated version using the new modular architecture.
It uses AnalysisModule for COBOL analysis.
Java generation and testing modules have been moved to a separate repository.
"""
from fastapi import APIRouter, HTTPException, Header
import logging
from pathlib import Path
import sys
import time
import uuid
from typing import Optional, Tuple, Dict, Any

from pydantic import BaseModel

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from modules.analysis import AnalysisModule
# GenerationModule and TestingModule removed - analysis engine only
GenerationModule = None
from modules.ingestion.git_ingestor import GitIngestor
try:
    from modules.testing import TestingModule
except ImportError:
    TestingModule = None
from shared.exceptions import AnalysisError, GenerationError, TestingError
from shared.models import ModuleResult
from shared.utils import get_module_logger, log_module_event

from api.models.schemas import (
    ConversionRequest, ConversionResponse, ConversionStatusResponse,
    ParseRequest, ParseResponse,
    IssuesAnalysisRequest, IssuesAnalysisResponse,
    RefinementRequest, RefinementResponse,
    TestGenerationRequest, TestGenerationResponse,
    PipelineRequest, PipelineResponse, PipelineStatusResponse,
    SyntheticDataRequest, SyntheticDataResponse,
    TestExecutionRequest, TestExecutionResponse,
    CodeSummaryRequest, CodeSummaryResponse,
    OptimizationRequest, OptimizationResponse,
    ChatRequest, ChatResponse,
    ScriptAnalysisResponse, BlockAnalysisResponse, AnalysisRequest,
    GithubConvertRequest, GithubConvertResponse,
    BatchConversionRequest, BatchConversionResponse,
    ProgramStatusUpdate, ProgramWaveMove,
    WaveConversionRequest, ConvertAllWavesRequest,
)
from api.routers.projects import projects_db, scan_existing_projects
from utils.project_logging import log_project_event
from utils.system_logging import log_system_event
from fastapi.responses import HTMLResponse, Response
import json
from datetime import datetime
from utils.system_logging import SystemLogger

logger = SystemLogger("api.routers.cobol_conversion_modular")
module_logger = get_module_logger("api")

# Router identification banner
ROUTER_TAG = "[MODULAR]"
ROUTER_BANNER = f"""
{'*' * 80}
{'*' * 80}
{'**' + ' ' * 76 + '**'}
{'**' + f'{ROUTER_TAG} ENTERPRISE MODULAR ROUTER'.center(76) + '**'}
{'**' + ' ' * 76 + '**'}
{'*' * 80}
{'*' * 80}
"""

def _load_blueprint_from_conversion(conv_dir: Path) -> Tuple[Optional[Dict[str, Any]], Optional[Path]]:
    """
    Search common locations for blueprint.json inside a conversion directory.
    Prefers generation/{id}/blueprint/blueprint.json but checks fallbacks too.
    """
    candidates = [
        conv_dir / "blueprint" / "blueprint.json",
        conv_dir / "java_code" / "blueprint.json",
        conv_dir / "generation" / conv_dir.name / "blueprint" / "blueprint.json",
        conv_dir / "generation" / conv_dir.name / "java_code" / "blueprint.json",
    ]
    for candidate in candidates:
        if candidate.exists():
            try:
                with open(candidate, "r", encoding="utf-8") as f:
                    return json.load(f), candidate
            except Exception as exc:
                logger.warning(f"Failed to load blueprint at {candidate}: {exc}", exc_info=True)
    return None, None

# Create router
# Using /cobol prefix (replaces legacy router)
router = APIRouter(prefix="/cobol", tags=["cobol"])

# In-memory task status storage (for async operations)
cobol_conversion_tasks = {}
cobol_pipeline_tasks = {}


def _ensure_project_in_db(project_id: str) -> None:
    """Ensure *project_id* is present in ``projects_db``.

    The ``GET /projects`` endpoint populates ``projects_db`` via disk scan,
    but standalone pages (project-dna, risk-assessment, conversion-status)
    may be loaded directly without hitting that endpoint first.  This helper
    performs the same scan-and-merge so the project is available.

    Raises ``HTTPException(404)`` if the project cannot be found after scanning.
    """
    from api.routers.projects import projects_db_lock

    if project_id in projects_db:
        return

    logger.info(
        f"Project {project_id} not in projects_db, "
        f"running disk scan fallback..."
    )
    try:
        existing = scan_existing_projects(force_refresh=True)
        with projects_db_lock:
            for pid, pdata in existing.items():
                if pid not in projects_db:
                    projects_db[pid] = pdata
    except Exception as exc:
        logger.warning(f"Disk scan fallback failed: {exc}", exc_info=True)

    # Also check the persistent registry (project_registry.json at workspace root).
    if project_id not in projects_db:
        try:
            import json as _json
            registry_path = Path(__file__).parent.parent.parent.parent.parent / "project_registry.json"
            if registry_path.is_file():
                reg_data = _json.loads(registry_path.read_text(encoding="utf-8"))
                reg = reg_data.get(project_id)
                if reg and reg.get("project_dir"):
                    projects_db[project_id] = {
                        "project_id": project_id,
                        "name": reg.get("name", ""),
                        "project_dir": reg["project_dir"],
                        "status": reg.get("status", "created"),
                        "description": reg.get("description", ""),
                        "created_at": reg.get("created_at", datetime.now()),
                        "has_analysis": reg.get(
                            "analysis", {}
                        ).get("has_wave_plan", False),
                    }
        except Exception:
            pass

    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")


def find_latest_ast_file(project_dir: Path, project_name: str) -> Optional[Path]:
    """
    Find the most recent AST file for a project.
    Checks multiple locations:
    1. Analysis module structure: {project_dir}/analysis/{conversion_id}/ast/{file_name}_ast.json
    2. Conversion_id directories: {project_dir}/{conversion_id}/analysis/{conversion_id}/ast/{project_name}_ast.json
    3. Legacy locations
    """
    # First, check analysis module structure (where parse_cobol_to_ast saves files)
    analysis_dir = project_dir / "analysis"
    if analysis_dir.exists():
        # Get all conversion_id directories in analysis/
        conversion_dirs = sorted(
            [d for d in analysis_dir.iterdir() if d.is_dir()],
            key=lambda x: x.stat().st_mtime if (x / "ast").exists() else 0,
            reverse=True
        )
        
        for conv_dir in conversion_dirs:
            ast_dir = conv_dir / "ast"
            if ast_dir.exists():
                # Look for any AST file in this directory (could be {file_name}_ast.json)
                ast_files = list(ast_dir.glob("*_ast.json"))
                if ast_files:
                    # Return the most recently modified AST file
                    return max(ast_files, key=lambda x: x.stat().st_mtime)
    
    # Check conversion_id directories at project root (sorted by modification time, newest first)
    conversion_dirs = sorted(
        [d for d in project_dir.iterdir() if d.is_dir() and d.name != "analysis"],
        key=lambda x: x.stat().st_mtime,
        reverse=True
    )
    
    for conv_dir in conversion_dirs:
        # Check analysis module output structure
        ast_file = conv_dir / "analysis" / conv_dir.name / "ast" / f"{project_name}_ast.json"
        if ast_file.exists():
            return ast_file
        
        # Check legacy location
        ast_file = conv_dir / f"{project_name}_ast.json"
        if ast_file.exists():
            return ast_file
    
    # Fallback: check root directory
    ast_file = project_dir / f"{project_name}_ast.json"
    return ast_file if ast_file.exists() else None


def find_latest_file(project_dir: Path, project_name: str, suffix: str) -> Optional[Path]:
    """
    Generic function to find the most recent file with given suffix.
    """
    # Check conversion_id directories first
    conversion_dirs = sorted(
        [d for d in project_dir.iterdir() if d.is_dir()],
        key=lambda x: x.stat().st_mtime,
        reverse=True
    )
    
    for conv_dir in conversion_dirs:
        file_path = conv_dir / f"{project_name}{suffix}"
        if file_path.exists():
            return file_path
    
    # Fallback: check root
    file_path = project_dir / f"{project_name}{suffix}"
    return file_path if file_path.exists() else None


def get_source_file_path(project_data: dict, project_dir: Path, project_name: str) -> Path:
    """
    Get the source file path based on upload type.
    For directory uploads, returns the active file path.
    For single file uploads, searches recursively for COBOL files.
    """
    # Check if this is a directory upload with an active file
    active_file_id = project_data.get("active_file_id")
    if active_file_id:
        files_list = project_data.get("files", [])
        for file_info in files_list:
            if file_info.get("file_id") == active_file_id:
                return Path(file_info["full_path"])

    # Default: search for COBOL source file (recursive)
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
        cobol_files.extend(project_dir.glob(f"**/{ext}"))
    if cobol_files:
        source_files = [f for f in cobol_files if "sources" in str(f)]
        return source_files[0] if source_files else cobol_files[0]
    
    return project_dir / f"{project_name}_source.cob"


@router.post("/{project_id}/convert", response_model=ConversionResponse)
async def start_cobol_conversion_modular(
    project_id: str,
    request: ConversionRequest
):
    """
    Start COBOL to Java conversion using modular architecture (synchronous).
    
    This endpoint uses:
    - AnalysisModule: Parse → IR → Summary
    - GenerationModule: Blueprint → Code → Validation → Review
    - TestingModule: Generate → Execute → Validate (optional)
    """
    # If project not in DB, try to scan and reload from disk
    if project_id not in projects_db:
        logger.info(f"Project {project_id} not in DB, scanning disk for existing projects...")
        try:
            existing_projects = scan_existing_projects()
            # Merge scanned projects into DB
            for pid, pdata in existing_projects.items():
                project_dir_path = Path(pdata.get("project_dir", ""))
                existing_by_path = None
                for existing_pid, existing_pdata in projects_db.items():
                    existing_dir = Path(existing_pdata.get("project_dir", ""))
                    if existing_dir == project_dir_path:
                        existing_by_path = existing_pid
                        break
                
                if existing_by_path:
                    projects_db[existing_by_path].update(pdata)
                    projects_db[existing_by_path]["project_id"] = existing_by_path
                else:
                    projects_db[pid] = pdata
            
            # Check again after scan - try exact match first
            if project_id not in projects_db:
                # Try to find by matching project_id in scanned projects
                for pid, pdata in existing_projects.items():
                    if pid == project_id or pdata.get("project_id") == project_id:
                        projects_db[project_id] = pdata
                        projects_db[project_id]["project_id"] = project_id
                        logger.info(f"Found project {project_id} by ID match in scanned projects")
                        break
                
                # If still not found, try to find by project name or directory
                if project_id not in projects_db:
                    # Look for project directories that might match
                    base_dir = Path(__file__).parent.parent.parent
                    output_dir = base_dir / "output"
                    if output_dir.exists():
                        for project_dir in output_dir.iterdir():
                            if project_dir.is_dir():
                                # Check if this directory could be the project
                                # Generate the expected project_id using same logic as scan_existing_projects
                                import uuid as uuid_lib
                                expected_pid = str(uuid_lib.uuid5(uuid_lib.NAMESPACE_DNS, f"{project_dir.name}_{project_dir}"))
                                if expected_pid == project_id:
                                    # Found it! Load into DB
                                    for pid, pdata in existing_projects.items():
                                        if Path(pdata.get("project_dir", "")) == project_dir:
                                            projects_db[project_id] = pdata
                                            projects_db[project_id]["project_id"] = project_id
                                            logger.info(f"Found project {project_id} by directory match")
                                            break
        except Exception as e:
            logger.warning(f"Error scanning projects: {e}", exc_info=True)
        
        # Final check
        if project_id not in projects_db:
            available_projects = list(projects_db.keys())[:10]
            raise HTTPException(
                status_code=404, 
                detail=f"Project {project_id} not found. Please ensure the project exists. Available project IDs: {available_projects}"
            )
    
    try:
        project = projects_db[project_id]
        project_dir = Path(project["project_dir"])
        project_name = project["name"]
        
        # Get source file
        source_file = get_source_file_path(project, project_dir, project_name)
        if not source_file.exists():
            raise HTTPException(status_code=404, detail="Source file not found")
        
        cobol_code = source_file.read_text(encoding="utf-8")
        
        # Generate conversion_id
        conversion_id = f"{project_id}_{uuid.uuid4().hex[:8]}_{int(time.time())}"
        
        # Determine output directory (use project_dir for now, modules will organize)
        output_dir = project_dir
        
        log_project_event(
            project_id=project_id,
            project_name=project_name,
            project_dir=project_dir,
            event_type="CONVERSION_STARTED",
            message="COBOL to Java conversion initiated (modular)",
            metadata={
                "conversion_id": conversion_id,
                "source_file": str(source_file),
                "architecture": "modular"
            },
        )
        log_module_event(
            module_name="api",
            event_type="CONVERSION_STARTED",
            message="Modular conversion endpoint invoked",
            conversion_id=conversion_id,
            metadata={
                "project_id": project_id,
                "project_name": project_name,
                "source_file": str(source_file)
            }
        )
        
        start_time = time.time()
        errors = []
        warnings = []
        
        # Step 1: Analysis Module
        try:
            log_module_event(
                module_name="api",
                event_type="ANALYSIS_STARTED",
                message="Starting analysis module",
                conversion_id=conversion_id
            )
            
            analysis = AnalysisModule()
            analysis_result = analysis.analyze_cobol(
                cobol_code=cobol_code,
                file_name=source_file.name,
                conversion_id=conversion_id,
                output_dir=output_dir,
                project_name=project_name,
                source_file_path=str(source_file)
            )
            
            if not analysis_result.get('success'):
                errors.extend(analysis_result.get('errors', []))
                warnings.extend(analysis_result.get('warnings', []))
                raise AnalysisError(
                    f"Analysis failed: {', '.join(analysis_result.get('errors', []))}",
                    conversion_id=conversion_id
                )
            
            warnings.extend(analysis_result.get('warnings', []))
            log_module_event(
                module_name="api",
                event_type="ANALYSIS_COMPLETED",
                message="Analysis module completed",
                conversion_id=conversion_id,
                metadata={
                    'output_files': analysis_result.get('output_files', {})
                }
            )
            
        except AnalysisError as e:
            logger.error(f"Analysis module error: {e}", exc_info=True)
            errors.append(str(e))
            raise HTTPException(
                status_code=500,
                detail=f"Analysis failed: {str(e)}"
            )
        
        # Step 2: Generation Module
        try:
            log_module_event(
                module_name="api",
                event_type="GENERATION_STARTED",
                message="Starting generation module",
                conversion_id=conversion_id
            )
            
            # Get paths from analysis result with fallbacks
            output_files = analysis_result.get('output_files', {})
            ir_path = Path(output_files.get('ir_path'))
            dep_graph_path = Path(output_files.get('dependency_graph_path'))
            pruned_dep_graph_path = output_files.get('dependency_graph_pruned_path')
            dep_graph_for_generation = dep_graph_path
            if pruned_dep_graph_path:
                pruned_path = Path(pruned_dep_graph_path)
                if pruned_path.exists():
                    dep_graph_for_generation = pruned_path
                    logger.info(f"Using pruned dependency graph for blueprint stage: {pruned_path}")
                else:
                    logger.warning(f"Configured pruned dependency graph not found: {pruned_path}")
            
            # Try multiple keys for program summary path
            program_summary_path = None
            if 'program_summary_path' in output_files:
                program_summary_path = Path(output_files['program_summary_path'])
            elif 'summary_file_path' in output_files:
                program_summary_path = Path(output_files['summary_file_path'])
            elif 'summary_path' in output_files:
                program_summary_path = Path(output_files['summary_path'])
            else:
                # Fallback: construct path from known structure
                # Summary is saved to: {output_dir}/analysis/{conversion_id}/summary/{project_name}_program_summary.json
                summary_dir = output_dir / "analysis" / conversion_id / "summary"
                program_summary_path = summary_dir / f"{project_name}_program_summary.json"
                
                # Log the fallback
                log_system_event(
                    component="api.conversion",
                    event_type="SUMMARY_PATH_FALLBACK",
                    message="Using fallback path for program summary",
                    metadata={
                        "project_id": project_id,
                        "project_name": project_name,
                        "conversion_id": conversion_id,
                        "fallback_path": str(program_summary_path),
                        "output_files_keys": list(output_files.keys())
                    },
                    level=logging.WARNING
                )
            
            # Validate paths exist
            if not ir_path.exists():
                raise GenerationError(
                    f"IR file not found: {ir_path}",
                    conversion_id=conversion_id
                )
            if not dep_graph_path.exists():
                raise GenerationError(
                    f"Dependency graph file not found: {dep_graph_path}",
                    conversion_id=conversion_id
                )
            if not program_summary_path.exists():
                log_system_event(
                    component="api.conversion",
                    event_type="SUMMARY_PATH_NOT_FOUND",
                    message="Program summary file not found, generation will continue without it",
                    metadata={
                        "project_id": project_id,
                        "project_name": project_name,
                        "conversion_id": conversion_id,
                        "summary_path": str(program_summary_path),
                        "output_files_keys": list(output_files.keys())
                    },
                    level=logging.WARNING
                )
                # Set to None if not found - generation module should handle this
                program_summary_path = None
            
            if GenerationModule is None:
                raise GenerationError("Java code generation is not available in the analysis engine.")
            generation = GenerationModule()
            generation_result = generation.generate_java_code(
                ir_path=ir_path,
                dependency_graph_path=dep_graph_for_generation,
                program_summary_path=program_summary_path,
                conversion_id=conversion_id,
                output_dir=output_dir,
                project_name=project_name
            )
            
            if not generation_result.get('success'):
                errors.extend(generation_result.get('errors', []))
                warnings.extend(generation_result.get('warnings', []))
                raise GenerationError(
                    f"Generation failed: {', '.join(generation_result.get('errors', []))}",
                    conversion_id=conversion_id
                )
            
            warnings.extend(generation_result.get('warnings', []))
            log_module_event(
                module_name="api",
                event_type="GENERATION_COMPLETED",
                message="Generation module completed",
                conversion_id=conversion_id,
                metadata={
                    'output_files': generation_result.get('output_files', {})
                }
            )
            
        except GenerationError as e:
            logger.error(f"Generation module error: {e}", exc_info=True)
            errors.append(str(e))
            raise HTTPException(
                status_code=500,
                detail=f"Generation failed: {str(e)}"
            )
        
        # Step 3: Testing Module (optional, if requested)
        testing_result = None
        # Note: generate_tests can be added to ConversionRequest schema if needed
        # For now, testing is optional and can be triggered via /tests/generate endpoint
        try:
            log_module_event(
                module_name="api",
                event_type="TESTING_STARTED",
                message="Starting testing module",
                conversion_id=conversion_id
            )

            testing = TestingModule() if TestingModule else None
            if testing is None:
                logger.info("Testing module not available in analysis engine - skipping")
            else:
                testing_result = testing.generate_and_run_tests(
                java_code_dir=Path(generation_result['output_files']['java_code_dir']),
                ir_path=Path(analysis_result['output_files']['ir_path']),
                conversion_id=conversion_id,
                output_dir=output_dir,
                project_name=project_name,
                cobol_code=cobol_code,
                cobol_code_path=source_file
            )

            if not testing_result.get('success'):
                warnings.extend(testing_result.get('errors', []))
                # Don't fail the conversion if testing fails
            
            # Log Maven test results if available
            if testing_result.get('maven_test_results'):
                maven_results = testing_result['maven_test_results']
                if maven_results['success']:
                    log_module_event(
                        module_name="api",
                        event_type="MAVEN_TESTS_PASSED",
                        message=f"✅ Maven tests PASSED: {maven_results['tests_run']} tests in {maven_results['execution_time']:.2f}s",
                        conversion_id=conversion_id
                    )
                else:
                    log_module_event(
                        module_name="api",
                        event_type="MAVEN_TESTS_FAILED",
                        message=f"❌ Maven tests FAILED: {maven_results['failures']} failures, {maven_results['errors']} errors",
                        conversion_id=conversion_id
                    )

            log_module_event(
                module_name="api",
                event_type="TESTING_COMPLETED",
                message="Testing module completed",
                conversion_id=conversion_id
            )

        except TestingError as e:
            logger.warning(f"Testing module error: {e}", exc_info=True)
            warnings.append(str(e))
            # Don't fail the conversion if testing fails
        
        # Step 4: Maven Validation (Simplified)
        maven_result = None
        try:
            logger.info("")
            logger.info("="*80)
            logger.info("🔍 STEP 4: MAVEN VALIDATION (COMPILE + TEST)")
            logger.info("="*80)
            log_module_event(
                module_name="api",
                event_type="MAVEN_VALIDATION_STARTED",
                message="Starting Maven validation (compile + test)",
                conversion_id=conversion_id
            )
            
            # Import simple Maven validator
            from simple_maven_validator import validate_with_maven
            
            # Get the Java code directory from generation result
            java_code_dir = Path(generation_result['output_files']['java_code_dir'])
            
            if java_code_dir.exists():
                # Run Maven validation (compile + test + spring-boot:run)
                maven_result = validate_with_maven(str(java_code_dir), run_spring_boot=True)
                
                if maven_result["success"]:
                    log_module_event(
                        module_name="api",
                        event_type="MAVEN_VALIDATION_SUCCESS",
                        message="Maven validation passed (compile + test)",
                        conversion_id=conversion_id,
                        metadata={
                            "status": maven_result["status"],
                            "files_processed": maven_result.get("files_processed", 0),
                            "processing_time": maven_result["processing_time"],
                            "compilation_success": maven_result.get("compilation_success", False),
                            "execution_success": maven_result.get("execution_success", False)
                        }
                    )
                else:
                    log_module_event(
                        module_name="api",
                        event_type="MAVEN_VALIDATION_FAILED",
                        message=f"Maven validation failed: {maven_result.get('status', 'unknown')}",
                        conversion_id=conversion_id,
                        metadata={
                            "status": maven_result.get("status", "unknown"),
                            "message": maven_result.get("message", maven_result.get("error", "No error message")),
                            "processing_time": maven_result.get("processing_time", 0)
                        },
                        level=logging.WARNING
                    )
                    warnings.append(f"Maven validation {maven_result.get('status', 'failed')}: {maven_result.get('message', maven_result.get('error', 'Unknown error'))}")
            else:
                warnings.append("Java code directory not found, skipping Maven validation")
                
        except Exception as e:
            logger.warning(f"Maven validation error: {e}", exc_info=True)
            warnings.append(f"Maven validation failed: {str(e)}")
            # Don't fail the conversion if Maven validation fails
        
        processing_time = time.time() - start_time
        
        # Find generated Java files
        java_code_dir = Path(generation_result['output_files']['java_code_dir'])
        java_files = list(java_code_dir.rglob("*.java"))
        
        if not java_files:
            raise HTTPException(
                status_code=500,
                detail="Conversion completed but no Java files found"
            )
        
        log_project_event(
            project_id=project_id,
            project_name=project_name,
            project_dir=project_dir,
            event_type="CONVERSION_COMPLETED",
            message="COBOL to Java conversion completed successfully (modular)",
            metadata={
                "conversion_id": conversion_id,
                "processing_time": round(processing_time, 4),
                "java_files_count": len(java_files),
                "errors_count": len(errors),
                "warnings_count": len(warnings),
                "architecture": "modular"
            },
        )
        log_module_event(
            module_name="api",
            event_type="CONVERSION_COMPLETED",
            message="Modular conversion completed",
            conversion_id=conversion_id,
            metadata={
                "processing_time": round(processing_time, 4),
                "java_files_count": len(java_files)
            }
        )
        
        return ConversionResponse(
            success=True,
            conversion_id=conversion_id,
            project_id=project_id,
            processing_time=processing_time,
            message="COBOL to Java conversion completed successfully (modular architecture)",
            status="completed",
            metadata={
                "architecture": "modular",
                "java_files_count": len(java_files),
                "errors": errors,
                "warnings": warnings,
                "analysis_outputs": analysis_result.get('output_files', {}),
                "generation_outputs": generation_result.get('output_files', {}),
                "testing_outputs": testing_result.get('output_files', {}) if testing_result else None,
                "maven_validation": maven_result
            }
        )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to run modular conversion: {str(e)}", exc_info=True)
        log_module_event(
            module_name="api",
            event_type="CONVERSION_FAILED",
            message="Modular conversion failed",
            conversion_id=conversion_id if 'conversion_id' in locals() else None,
            metadata={"error": str(e)},
            level=logging.ERROR
        )
        raise HTTPException(status_code=500, detail=f"Failed to run conversion: {str(e)}")


# ============================================================================
# Batch Conversion Endpoint
# ============================================================================

@router.post("/{project_id}/convert-batch", response_model=BatchConversionResponse)
async def start_batch_conversion(
    project_id: str,
    request: BatchConversionRequest
):
    """
    Convert entire COBOL repository to Java (multi-file batch conversion).
    
    This endpoint uses the BatchModule to:
    1. Discover and classify files (programs, copybooks, JCL)
    2. Parse all files in parallel (AST + IR generation)
    3. Resolve cross-file dependencies
    4. Resolve copybook references
    5. Generate enhanced summaries with cross-file context
    6. Merge blueprints into unified design
    7. Generate cross-module Java code
    8. Create multi-module Maven project
    
    Returns a multi-module Maven project with proper dependencies.
    """
    try:
        from modules.batch import BatchModule
        from api.models.schemas import BatchConversionResponse
        
        # Print router identification banner
        print(ROUTER_BANNER)
        logger.info(f"{ROUTER_TAG} Starting batch conversion for project: {project_id}")
        
        # Check if project exists
        if project_id not in projects_db:
            raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
        
        project = projects_db[project_id]
        project_dir = Path(project["project_dir"])
        project_name = project["name"]
        
        log_project_event(
            project_id=project_id,
            project_name=project_name,
            project_dir=project_dir,
            event_type="batch_conversion_started",
            message=f"Starting batch conversion for project {project_name}",
            metadata={
                "parallel_processing": request.parallel_processing,
                "max_workers": request.max_workers
            }
        )
        
        # Find sources directory
        sources_dir = project_dir / "sources"
        if not sources_dir.exists():
            raise HTTPException(
                status_code=400,
                detail=f"Sources directory not found. Please upload COBOL files first."
            )
        
        # Initialize batch module
        batch_module = BatchModule()
        
        # Run batch conversion (analysis only)
        start_time = time.time()
        result = batch_module.analyze_repository(
            source_dir=sources_dir,
            project_name=project_name,
            output_dir=project_dir,
            options={
                'parallel_processing': request.parallel_processing,
                'max_workers': request.max_workers
            }
        )
        
        processing_time = time.time() - start_time
        
        if result['success']:
            # Update project status
            projects_db[project_id]["status"] = "batch_converted"
            projects_db[project_id]["has_converted_code"] = False  # No code generated, only analysis
            projects_db[project_id]["batch_conversion"] = {
                "files_processed": result['files_processed'],
                "modules_identified": result.get('modules_identified', 0),  # Changed from modules_generated
                "output_artifacts": result.get('output_artifacts', {}),  # JSON artifacts
                "conversion_order": result['conversion_order'],
                "completed_at": datetime.now().isoformat()
            }
            
            log_project_event(
                project_id=project_id,
                project_name=project_name,
                project_dir=project_dir,
                event_type="batch_analysis_completed",  # Changed from batch_conversion_completed
                message=f"{ROUTER_TAG} Batch analysis completed for project {project_name}",
                metadata={
                    "files_processed": result['files_processed'],
                    "copybooks_processed": result.get('copybooks_processed', 0),
                    "modules_identified": result.get('modules_identified', 0),
                    "processing_time": processing_time
                }
            )
            
            logger.info(f"{ROUTER_TAG} ✅ Batch analysis completed successfully")
            logger.info(f"{ROUTER_TAG}    Files: {result['files_processed']}, Modules: {result.get('modules_identified', 0)}, Time: {processing_time:.1f}s")
            
            # Generate conversion status report
            try:
                from services.conversion_status_service import ConversionStatusService
                status_service = ConversionStatusService()
                status_service.get_conversion_status(project_id, project_dir, save_to_disk=True)
                logger.info(f"{ROUTER_TAG} ✅ Conversion status report generated")
            except Exception as status_error:
                logger.warning(f"{ROUTER_TAG} Could not generate conversion status report: {status_error}")

            # ISSUE-10: auto-generate wave plan so GET /wave-plan is ready without a second POST
            try:
                from services.wave_planner_service import WavePlannerService
                wp_result = WavePlannerService().generate_wave_plan(project_id, project_dir)
                if wp_result.get("success"):
                    logger.info(f"{ROUTER_TAG} ✅ Wave plan auto-generated after analysis")
                else:
                    logger.warning(
                        f"{ROUTER_TAG} Wave plan auto-generation skipped: {wp_result.get('error', '')}"
                    )
            except Exception as wp_err:
                logger.warning(f"{ROUTER_TAG} Wave plan auto-generation failed: {wp_err}")
            
            # Return analysis results (no Maven build)
            return BatchConversionResponse(
                success=True,
                project_name=project_name,
                files_processed=result['files_processed'],
                modules_generated=result.get('modules_identified', 0),  # Use modules_identified for backward compat
                output_path=result.get('output_artifacts', {}).get('analysis_dir', ''),  # Analysis dir instead of Maven project
                conversion_order=result['conversion_order'],
                processing_time=processing_time,
                maven_build=None,  # No Maven build in analysis-only mode
                errors=[],
                warnings=[]
            )
        else:
            error_msg = result.get('error', 'Unknown error')
            error_type = result.get('error_type', 'Unknown')
            errors_list = result.get('errors', [])
            
            logger.error(f"{ROUTER_TAG} ❌ Batch conversion failed for {project_name}")
            logger.error(f"{ROUTER_TAG}    Error message: {error_msg}")
            logger.error(f"{ROUTER_TAG}    Error type: {error_type}")
            logger.error(f"{ROUTER_TAG}    Errors list: {errors_list}")
            logger.error(f"{ROUTER_TAG}    Full result keys: {list(result.keys())}")
            logger.error(f"{ROUTER_TAG}    Full result: {json.dumps(result, indent=2, default=str)}")
            
            log_project_event(
                project_id=project_id,
                project_name=project_name,
                project_dir=project_dir,
                event_type="batch_conversion_failed",
                message=f"Batch conversion failed for project {project_name}",
                metadata={
                    "error": error_msg,
                    "error_type": error_type,
                    "errors": errors_list[:5] if errors_list else []  # First 5 errors
                }
            )
            
            # Build detailed error message
            if errors_list:
                detailed_error = f"{error_msg}. Errors: {'; '.join(errors_list[:3])}"
            else:
                detailed_error = error_msg
            
            raise HTTPException(
                status_code=500,
                detail=f"Batch conversion failed: {detailed_error}"
            )
            
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Batch conversion error: {e}", exc_info=True)
        if project_id in projects_db:
            project = projects_db[project_id]
            log_project_event(
                project_id=project_id,
                project_name=project.get("name", "unknown"),
                project_dir=Path(project["project_dir"]),
                event_type="batch_conversion_error",
                message=f"Batch conversion error: {str(e)}",
                metadata={"error": str(e)}
            )
        raise HTTPException(status_code=500, detail=f"Failed to run batch conversion: {str(e)}")


# ============================================================================
# Parse and AST Endpoints
# ============================================================================

@router.post("/{project_id}/parse", response_model=ParseResponse)
async def parse_cobol_modular(
    project_id: str,
    request: ParseRequest
):
    """Parse COBOL code to AST using AnalysisModule"""
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")
    
    try:
        project = projects_db[project_id]
        project_dir = Path(project["project_dir"])
        project_name = project["name"]
        
        source_file = get_source_file_path(project, project_dir, project_name)
        if not source_file.exists():
            raise HTTPException(status_code=404, detail="Source file not found")
        
        cobol_code = source_file.read_text(encoding="utf-8")
        conversion_id = f"{project_id}_{uuid.uuid4().hex[:8]}_{int(time.time())}"
        
        start_time = time.time()
        analysis = AnalysisModule()
        
        result = analysis.parse_cobol_to_ast(
            cobol_code=cobol_code,
            file_name=source_file.name,
            conversion_id=conversion_id,
            output_dir=project_dir
        )
        
        processing_time = time.time() - start_time
        
        if result.get('success'):
            return ParseResponse(
                success=True,
                conversion_id=conversion_id,
                ast_json_path=result.get('ast_path'),
                processing_time=processing_time,
                message="COBOL parsed successfully"
            )
        else:
            raise HTTPException(status_code=500, detail=result.get('error', 'Parse failed'))
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Parse error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Parse failed: {str(e)}")


@router.get("/{project_id}/ast")
async def get_cobol_ast(project_id: str):
    """Get AST JSON for a project"""
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")
    
    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])
    project_name = project["name"]
    
    ast_file = find_latest_ast_file(project_dir, project_name)
    if not ast_file or not ast_file.exists():
        raise HTTPException(status_code=404, detail="AST file not found")
    
    try:
        with open(ast_file, 'r', encoding='utf-8') as f:
            ast_data = json.load(f)
        return ast_data
    except Exception as e:
        logger.error(f"Error reading AST: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to read AST: {str(e)}")


@router.get("/{project_id}/ast/html", response_class=HTMLResponse)
async def get_cobol_ast_html(project_id: str):
    """Get AST HTML visualization"""
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")
    
    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])
    project_name = project["name"]
    
    ast_file = find_latest_ast_file(project_dir, project_name)
    if not ast_file or not ast_file.exists():
        raise HTTPException(status_code=404, detail="AST file not found")
    
    # Return simple HTML visualization (can be enhanced later)
    with open(ast_file, 'r', encoding='utf-8') as f:
        ast_data = json.load(f)
    
    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <title>AST Visualization - {project_name}</title>
        <style>
            body {{ font-family: monospace; padding: 20px; }}
            pre {{ background: #f5f5f5; padding: 10px; border-radius: 5px; }}
        </style>
    </head>
    <body>
        <h1>AST Visualization - {project_name}</h1>
        <pre>{json.dumps(ast_data, indent=2)}</pre>
    </body>
    </html>
    """
    return HTMLResponse(content=html_content)


# ============================================================================
# Conversion Status Endpoints
# ============================================================================

@router.get("/{project_id}/convert/status/{task_id}", response_model=ConversionStatusResponse)
async def get_conversion_status(project_id: str, task_id: str):
    """Get conversion task status"""
    if task_id not in cobol_conversion_tasks:
        raise HTTPException(status_code=404, detail="Task not found")
    
    task = cobol_conversion_tasks[task_id]
    if task.get("project_id") != project_id:
        raise HTTPException(status_code=403, detail="Task does not belong to this project")
    
    return ConversionStatusResponse(
        task_id=task["task_id"],
        conversion_id=task.get("conversion_id"),
        status=task["status"],
        progress=task.get("progress", 0.0),
        current_step=task.get("current_step"),
        error=task.get("error"),
        processing_time=task.get("processing_time"),
        output_path=task.get("output_path")
    )


@router.get("/{project_id}/convert/status", response_model=ConversionStatusResponse)
async def get_latest_conversion_status(project_id: str):
    """Get status of latest conversion for project"""
    # Find latest task for this project
    project_tasks = [
        task for task in cobol_conversion_tasks.values()
        if task.get("project_id") == project_id
    ]
    
    if not project_tasks:
        raise HTTPException(status_code=404, detail="No conversions found for this project")
    
    latest_task = max(project_tasks, key=lambda t: t.get("created_at", ""))
    return ConversionStatusResponse(
        task_id=latest_task["task_id"],
        conversion_id=latest_task.get("conversion_id"),
        status=latest_task["status"],
        progress=latest_task.get("progress", 0.0),
        current_step=latest_task.get("current_step"),
        error=latest_task.get("error"),
        processing_time=latest_task.get("processing_time"),
        output_path=latest_task.get("output_path")
    )


@router.get("/{project_id}/conversion-status")
async def get_conversion_status(project_id: str):
    """Get conversion status for dashboard"""
    from services.conversion_status_service import ConversionStatusService
    
    _ensure_project_in_db(project_id)
    
    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])
    
    # Use service to get status
    service = ConversionStatusService()
    status = service.get_conversion_status(project_id, project_dir)

    # Re-merge Gate D artifacts (compilation_errors.json) even when conversion_status.json
    # is served from the 5-minute cache; otherwise the UI can show Success while modules failed compile.
    pointer_file = project_dir / "analysis" / "conversion_output_pointer.json"
    if pointer_file.is_file():
        try:
            import json as _json
            ptr = _json.loads(pointer_file.read_text(encoding="utf-8"))
            conv_out = Path(ptr.get("output_dir", ""))
            if conv_out.is_dir():
                status = service.enrich_with_conversion_health_card(project_dir, conv_out)
        except Exception:
            pass

    if not status.get("success"):
        raise HTTPException(status_code=404, detail=status.get("error", "Status not available"))

    return status


@router.get("/{project_id}/conversion-artifacts")
async def get_conversion_artifacts(project_id: str):
    """Return all conversion JSON artifacts for the detailed status tabs.

    Searches the project's conversion_output tree for:
      - conversion_report.json
      - gate_d_feedback.json
      - planning/planning_phase.json
      - semantic_equivalence_report.json
      - testing_report.json
    Returns each as a key in the response (null when not found).
    """
    import json as _json

    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")

    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])

    def _safe_load(path: Path):
        if path.is_file():
            try:
                return _json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return None

    # ── Build candidate base directories to search ──────────────────
    candidate_bases = [
        project_dir / "conversion_output",
        project_dir,
    ]

    # Check for a saved pointer from the last convert-all run
    pointer_file = project_dir / "analysis" / "conversion_output_pointer.json"
    if pointer_file.is_file():
        try:
            pointer = _json.loads(pointer_file.read_text(encoding="utf-8"))
            saved_dir = Path(pointer.get("output_dir", ""))
            if saved_dir.is_dir():
                candidate_bases.insert(0, saved_dir)
                # Also check parent (batch dir -> repo is one level down)
                if saved_dir.name != "repo":
                    candidate_bases.insert(1, saved_dir / "repo")
        except Exception:
            pass

    # Also check the conversion engine's default output directory
    # Pattern: code-converter-cobol-java/backend_conversion_engine/output/{project_name}/
    # __file__ is in api/routers/, go up to backend_engine_cbl_java root
    analysis_engine_root = Path(__file__).resolve().parent.parent.parent
    analysis_engine_output = analysis_engine_root / "output"
    # Also check the sibling conversion engine output
    workspace_root = analysis_engine_root.parent.parent.parent  # up to workspace root
    conv_engine_output = workspace_root / "code-converter-cobol-java" / "backend_conversion_engine" / "output"

    project_name = project_dir.name
    for engine_output in [analysis_engine_output, conv_engine_output]:
        if engine_output.is_dir():
            proj_output = engine_output / project_name
            if proj_output.is_dir():
                candidate_bases.insert(0, proj_output)

    # ── Walk candidates to find conversion_report.json ──────────────
    conversion_report = None
    gate_d_feedback = None
    planning_phase = None
    semantic_equivalence = None
    testing_report = None
    found_repo = None

    for candidate_base in candidate_bases:
        if not candidate_base.is_dir():
            continue
        dirs_to_check = [candidate_base] + sorted(
            [d for d in candidate_base.iterdir() if d.is_dir()], reverse=True
        )[:5]
        for sub in dirs_to_check:
            if not sub.is_dir():
                continue
            for repo_candidate in [sub, sub / "batch" / "repo", sub / "repo"]:
                cr = repo_candidate / "conversion_report.json"
                if cr.is_file():
                    found_repo = repo_candidate
                    break
            if found_repo:
                break
        if found_repo:
            break

    if found_repo:
        conversion_report = _safe_load(found_repo / "conversion_report.json")
        gate_d_feedback = _safe_load(found_repo / "gate_d_feedback.json")
        planning_phase = _safe_load(found_repo / "planning" / "planning_phase.json")
        semantic_equivalence = _safe_load(found_repo / "semantic_equivalence_report.json")
        testing_report = _safe_load(found_repo / "testing_report.json")

    return {
        "success": True,
        "project_id": project_id,
        "conversion_report": conversion_report,
        "gate_d_feedback": gate_d_feedback,
        "planning_phase": planning_phase,
        "semantic_equivalence": semantic_equivalence,
        "testing_report": testing_report,
    }


@router.get("/{project_id}/project-dna")
async def get_project_dna(project_id: str):
    """Get Project DNA dashboard data (executive summary)"""
    from services.project_dna_service import ProjectDnaService
    
    _ensure_project_in_db(project_id)
    
    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])
    raw_project_name = project.get("name") or project_dir.name
    
    # Use service to generate DNA (pass raw name so display name is normalized)
    service = ProjectDnaService()
    dna_data = service.generate_project_dna(project_id, project_dir, raw_project_name=raw_project_name)
    
    if not dna_data.get("success"):
        raise HTTPException(status_code=404, detail=dna_data.get("error", "DNA data not available"))
    
    return dna_data


@router.get("/{project_id}/risk-assessment")
async def get_risk_assessment(project_id: str):
    """Get Risk Assessment dashboard data."""
    from services.risk_assessment_service import RiskAssessmentService

    _ensure_project_in_db(project_id)

    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])
    raw_project_name = project.get("name") or project_dir.name

    service = RiskAssessmentService()
    result = service.generate_risk_assessment(
        project_id, project_dir, raw_project_name=raw_project_name
    )

    if not result.get("success"):
        raise HTTPException(
            status_code=404,
            detail=result.get("error", "Risk assessment data not available"),
        )

    return result


@router.get("/{project_id}/risk-assessment/validation-framework")
async def get_validation_framework(project_id: str):
    """Get Equivalic Validation Framework data: current weights, A/B test variants, and per-program score components."""
    from core.equivalic_complexity_score import WEIGHTS, NORMALIZATION_REFERENCE
    from core.equivalic_validation_framework import EquivicValidationFramework
    from services.risk_assessment_service import RiskAssessmentService

    _ensure_project_in_db(project_id)

    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])
    raw_project_name = project.get("name") or project_dir.name

    framework = EquivicValidationFramework()
    variants = framework.setup_ab_test_variants()

    # Get per-program score components from the risk assessment service
    service = RiskAssessmentService()
    service.dna_service._current_project_dir = project_dir
    classification_report = service.dna_service._load_classification_report(project_dir)
    programs = service.dna_service._extract_programs_from_classification(
        classification_report, project_dir
    )

    score_breakdown = []
    for prog in (programs or []):
        equivalic = prog.get("complexity_metrics", {}).get("equivalic", {})
        components = equivalic.get("score_components", {})
        score_breakdown.append({
            "program_name": prog.get("program_name"),
            "equivalic_score": equivalic.get("equivalic_score"),
            "tshirt_size": equivalic.get("tshirt_size"),
            "cics_db2_hybrid": equivalic.get("cics_db2_hybrid", False),
            "hybrid_multiplier": equivalic.get("hybrid_multiplier", 1.0),
            "cyclomatic_normalized": components.get("cyclomatic_normalized"),
            "halstead_normalized": components.get("halstead_normalized"),
            "heuristic_normalized": components.get("heuristic_normalized"),
            "anti_pattern_penalty": components.get("anti_pattern_penalty"),
            "maintainability_index": components.get("maintainability_index"),
        })

    return {
        "success": True,
        "current_weights": WEIGHTS,
        "normalization_reference": NORMALIZATION_REFERENCE,
        "ab_test_variants": variants,
        "score_breakdown": score_breakdown,
    }


@router.get("/{project_id}/converted")
async def get_converted_code(project_id: str):
    """Get converted Java code"""
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")
    
    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])
    project_name = project["name"]
    
    # Find latest Java files in generation module output
    # Try multiple possible locations for backward compatibility
    conversion_dirs = sorted(
        [d for d in project_dir.iterdir() if d.is_dir()],
        key=lambda x: x.stat().st_mtime,
        reverse=True
    )
    
    for conv_dir in conversion_dirs:
        # Try modular architecture path first: {project_dir}/{conversion_id}/generation/{conversion_id}/java_code/src/main/java
        java_dir = conv_dir / "generation" / conv_dir.name / "java_code" / "src" / "main" / "java"
        if java_dir.exists():
            java_files = list(java_dir.rglob("*.java"))
            if java_files:
                # Return first Java file content
                with open(java_files[0], 'r', encoding='utf-8') as f:
                    return {"code": f.read(), "file": str(java_files[0])}
        
        # Try alternative path: {project_dir}/{conversion_id}/generation/java_code/src/main/java
        java_dir_alt = conv_dir / "generation" / "java_code" / "src" / "main" / "java"
        if java_dir_alt.exists():
            java_files = list(java_dir_alt.rglob("*.java"))
            if java_files:
                with open(java_files[0], 'r', encoding='utf-8') as f:
                    return {"code": f.read(), "file": str(java_files[0])}
        
        # Try legacy path: {project_dir}/{conversion_id}/src/main/java
        java_dir_legacy = conv_dir / "src" / "main" / "java"
        if java_dir_legacy.exists():
            java_files = list(java_dir_legacy.rglob("*.java"))
            if java_files:
                with open(java_files[0], 'r', encoding='utf-8') as f:
                    return {"code": f.read(), "file": str(java_files[0])}
        
        # Try any .java files in conversion directory
        java_files_any = list(conv_dir.rglob("*.java"))
        if java_files_any:
            with open(java_files_any[0], 'r', encoding='utf-8') as f:
                return {"code": f.read(), "file": str(java_files_any[0])}
    
    raise HTTPException(status_code=404, detail="Converted code not found")


@router.get("/{project_id}/converted/all")
async def get_all_converted_code(project_id: str):
    """Get all converted Java files stitched together for display"""
    if project_id not in projects_db:
        logger.error(f"Project {project_id} not found in projects_db")
        raise HTTPException(status_code=404, detail="Project not found")
    
    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])
    project_name = project["name"]
    
    logger.info(f"Getting all converted code for project {project_id} (dir: {project_dir})")
    
    # Find latest Java files in generation module output
    generation_dir = project_dir / "generation"
    java_files = []
    
    if generation_dir.exists():
        # Find latest conversion_id directory inside generation
        conversion_dirs = sorted(
            [d for d in generation_dir.iterdir() if d.is_dir()],
            key=lambda x: x.stat().st_mtime,
            reverse=True
        )
        
        logger.info(f"Found {len(conversion_dirs)} conversion directories in generation/")
        
        for conv_dir in conversion_dirs:
            # Try modular architecture path: generation/{conversion_id}/java_code/src/main/java
            java_dir = conv_dir / "java_code" / "src" / "main" / "java"
            if java_dir.exists():
                java_files = list(java_dir.rglob("*.java"))
                if java_files:
                    logger.info(f"Found {len(java_files)} Java files in {java_dir}")
                    break
            
            # Try alternative path: generation/{conversion_id}/generation/{conversion_id}/java_code/src/main/java
            java_dir_alt = conv_dir / "generation" / conv_dir.name / "java_code" / "src" / "main" / "java"
            if java_dir_alt.exists():
                java_files = list(java_dir_alt.rglob("*.java"))
                if java_files:
                    logger.info(f"Found {len(java_files)} Java files in {java_dir_alt}")
                    break
    
    # Fallback: try legacy structure
    if not java_files:
        logger.info("No Java files found in generation/, trying legacy structure")
        conversion_dirs = sorted(
            [d for d in project_dir.iterdir() if d.is_dir()],
            key=lambda x: x.stat().st_mtime,
            reverse=True
        )
        
        for conv_dir in conversion_dirs:
            # Try legacy path: {project_dir}/{conversion_id}/src/main/java
            java_dir_legacy = conv_dir / "src" / "main" / "java"
            if java_dir_legacy.exists():
                java_files = list(java_dir_legacy.rglob("*.java"))
                if java_files:
                    logger.info(f"Found {len(java_files)} Java files in legacy path {java_dir_legacy}")
                    break
            
            # Try any .java files in conversion directory
            if not java_files:
                java_files = list(conv_dir.rglob("*.java"))
                if java_files:
                    logger.info(f"Found {len(java_files)} Java files in {conv_dir}")
                    break
    
    if not java_files:
        logger.error(f"No Java files found for project {project_id} in {project_dir}")
        raise HTTPException(status_code=404, detail="Converted code not found")
    
    # Sort files by path for consistent ordering (package structure)
    java_files.sort(key=lambda x: str(x))
    
    # Stitch all files together with separators
    stitched_code_parts = []
    for java_file in java_files:
        try:
            with open(java_file, 'r', encoding='utf-8') as f:
                file_content = f.read()
                # Add file header comment
                # Get relative path from project_dir for cleaner display
                try:
                    relative_path = str(java_file.relative_to(project_dir))
                except ValueError:
                    relative_path = str(java_file)
                stitched_code_parts.append(f"\n// ========================================\n")
                stitched_code_parts.append(f"// File: {relative_path}\n")
                stitched_code_parts.append(f"// ========================================\n\n")
                stitched_code_parts.append(file_content)
                stitched_code_parts.append("\n")
        except Exception as e:
            logger.warning(f"Error reading file {java_file}: {e}")
            continue
    
    stitched_code = "".join(stitched_code_parts)
    
    return {
        "code": stitched_code,
        "file_count": len(java_files),
        "files": [str(f) for f in java_files]
    }


# ============================================================================
# Issues Analysis Endpoints
# ============================================================================

@router.post("/{project_id}/issues/analyze", response_model=IssuesAnalysisResponse)
async def analyze_issues(project_id: str, request: IssuesAnalysisRequest):
    """Analyze issues in converted code"""
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")
    
    try:
        from services.cobol_issues_analysis_service import CobolIssuesAnalysisService
        
        project = projects_db[project_id]
        project_dir = Path(project["project_dir"])
        project_name = project["name"]
        
        # Find converted Java code - try multiple path structures (same logic as get_converted_code)
        conversion_dirs = sorted(
            [d for d in project_dir.iterdir() if d.is_dir()],
            key=lambda x: x.stat().st_mtime,
            reverse=True
        )
        
        java_code = ""
        java_file_path = None
        
        for conv_dir in conversion_dirs:
            # Try modular architecture path: {project_dir}/{conversion_id}/generation/{conversion_id}/java_code/src/main/java
            java_dir = conv_dir / "generation" / conv_dir.name / "java_code" / "src" / "main" / "java"
            if java_dir.exists():
                java_files = list(java_dir.rglob("*.java"))
                if java_files:
                    java_file_path = java_files[0]
                    java_code = java_file_path.read_text(encoding="utf-8")
                    break
            
            # Try alternative path: {project_dir}/{conversion_id}/generation/java_code/src/main/java
            java_dir_alt = conv_dir / "generation" / "java_code" / "src" / "main" / "java"
            if java_dir_alt.exists():
                java_files = list(java_dir_alt.rglob("*.java"))
                if java_files:
                    java_file_path = java_files[0]
                    java_code = java_file_path.read_text(encoding="utf-8")
                    break
            
            # Try legacy path: {project_dir}/{conversion_id}/src/main/java
            java_dir_legacy = conv_dir / "src" / "main" / "java"
            if java_dir_legacy.exists():
                java_files = list(java_dir_legacy.rglob("*.java"))
                if java_files:
                    java_file_path = java_files[0]
                    java_code = java_file_path.read_text(encoding="utf-8")
                    break
            
            # Try any .java files in conversion directory
            java_files_any = list(conv_dir.rglob("*.java"))
            if java_files_any:
                java_file_path = java_files_any[0]
                java_code = java_file_path.read_text(encoding="utf-8")
                break
        
        if not java_code:
            log_system_event(
                component="api.issues",
                event_type="ISSUES_ANALYSIS_FAILED",
                message="Converted Java code not found",
                metadata={
                    "project_id": project_id,
                    "project_name": project_name,
                    "project_dir": str(project_dir),
                    "conversion_dirs_checked": [str(d) for d in conversion_dirs]
                }
            )
            raise HTTPException(status_code=404, detail="Converted Java code not found. Please ensure conversion has completed successfully.")
        
        log_system_event(
            component="api.issues",
            event_type="ISSUES_ANALYSIS_STARTED",
            message="Starting issues analysis",
            metadata={
                "project_id": project_id,
                "project_name": project_name,
                "java_file": str(java_file_path) if java_file_path else None,
                "java_code_size": len(java_code)
            }
        )
        
        start_time = time.time()
        service = CobolIssuesAnalysisService()
        result = service.analyze(
            java_code=java_code,
            project_dir=str(project_dir),
            project_name=project_name
        )
        
        processing_time = time.time() - start_time
        
        # Extract analysis from result (service returns {"analysis": {...}, ...})
        analysis = result.get("analysis", {})
        issues = analysis.get("issues", [])
        summary = analysis.get("summary", {})
        
        issues_found = len(issues)
        error_count = sum(1 for i in issues if i.get("severity") == "critical")
        warning_count = sum(1 for i in issues if i.get("severity") == "major")
        info_count = sum(1 for i in issues if i.get("severity") == "info")
        
        log_system_event(
            component="api.issues",
            event_type="ISSUES_ANALYSIS_COMPLETED",
            message="Issues analysis completed successfully",
            metadata={
                "project_id": project_id,
                "project_name": project_name,
                "issues_found": issues_found,
                "error_count": error_count,
                "warning_count": warning_count,
                "info_count": info_count,
                "processing_time": processing_time
            }
        )
        
        return IssuesAnalysisResponse(
            success=True,
            issues_found=issues_found,
            error_count=error_count,
            warning_count=warning_count,
            info_count=info_count,
            issues=issues,
            summary=summary,
            processing_time=processing_time
        )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Issues analysis error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Issues analysis failed: {str(e)}")


@router.get("/{project_id}/issues/analysis")
async def get_issues_analysis(project_id: str):
    """Get issues analysis results"""
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")
    
    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])
    project_name = project["name"]
    
    # Find issues analysis file
    issues_file = find_latest_file(project_dir, project_name, "_issues_analysis.json")
    if not issues_file or not issues_file.exists():
        raise HTTPException(status_code=404, detail="Issues analysis not found")
    
    try:
        with open(issues_file, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"Error reading issues analysis: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to read issues analysis: {str(e)}")


# ============================================================================
# Refinement Endpoints
# ============================================================================

@router.post("/{project_id}/refine/sync", response_model=RefinementResponse)
async def refine_code_sync(project_id: str, request: RefinementRequest):
    """Refine converted Java code"""
    raise HTTPException(status_code=501, detail="Code refinement is not available in the analysis engine. Use the Java generation repo.")


@router.get("/{project_id}/refine/status")
async def get_refinement_status(project_id: str):
    """Get refinement status"""
    # Similar to conversion status, can be implemented if needed
    return {"status": "not_implemented", "message": "Refinement status tracking not yet implemented"}


@router.get("/{project_id}/refine/code")
async def get_refined_code(project_id: str):
    """Get refined Java code (legacy single file format)"""
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")
    
    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])
    project_name = project["name"]
    
    # Find refined code
    refined_file = find_latest_file(project_dir, project_name, "_refined.java")
    if not refined_file or not refined_file.exists():
        raise HTTPException(status_code=404, detail="Refined code not found")
    
    try:
        with open(refined_file, 'r', encoding='utf-8') as f:
            return {"code": f.read(), "file": str(refined_file)}
    except Exception as e:
        logger.error(f"Error reading refined code: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to read refined code: {str(e)}")


@router.get("/{project_id}/refine/all")
async def get_all_refined_code(project_id: str):
    """Get all refined Java files stitched together for display (from refinement folder)"""
    if project_id not in projects_db:
        logger.error(f"Project {project_id} not found in projects_db")
        raise HTTPException(status_code=404, detail="Project not found")
    
    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])
    project_name = project["name"]
    
    logger.info(f"Getting all refined code for project {project_id} (dir: {project_dir})")
    
    # Find Java files in refinement folder (Maven structure)
    refinement_dir = project_dir / "refinement"
    java_files = []
    
    if refinement_dir.exists():
        # Preferred structure: refinement/java_code/src/main/java
        java_dir = refinement_dir / "java_code" / "src" / "main" / "java"
        if java_dir.exists():
            java_files = list(java_dir.rglob("*.java"))
            if java_files:
                logger.info(f"Found {len(java_files)} refined Java files in {java_dir}")
        # Fallback to older refinement/src/main/java layout
        if not java_files:
            legacy_java_dir = refinement_dir / "src" / "main" / "java"
            if legacy_java_dir.exists():
                java_files = list(legacy_java_dir.rglob("*.java"))
                if java_files:
                    logger.info(f"Found {len(java_files)} refined Java files in legacy path {legacy_java_dir}")
    
    # Fallback: try legacy single file format
    if not java_files:
        logger.info("No Java files found in refinement/java_code/src/main/java, trying legacy single-file format")
        refined_file = find_latest_file(project_dir, project_name, "_refined.java")
        if refined_file and refined_file.exists():
            java_files = [refined_file]
            logger.info(f"Found legacy refined file: {refined_file}")
    
    if not java_files:
        logger.error(f"No refined Java files found for project {project_id} in {project_dir}/refinement")
        raise HTTPException(status_code=404, detail="Refined code not found")
    
    # Sort files by path for consistent ordering (package structure)
    java_files.sort(key=lambda x: str(x))
    
    # Stitch all files together with separators
    stitched_code_parts = []
    file_paths = []
    for java_file in java_files:
        try:
            with open(java_file, 'r', encoding='utf-8') as f:
                file_content = f.read()
                # Add file header comment
                # Get relative path from project_dir for cleaner display
                try:
                    relative_path = str(java_file.relative_to(project_dir))
                except ValueError:
                    relative_path = str(java_file)
                stitched_code_parts.append(f"\n// ========================================\n")
                stitched_code_parts.append(f"// File: {relative_path}\n")
                stitched_code_parts.append(f"// ========================================\n\n")
                stitched_code_parts.append(file_content)
                stitched_code_parts.append("\n")
                file_paths.append(relative_path)
        except Exception as e:
            logger.warning(f"Error reading file {java_file}: {e}")
            continue
    
    stitched_code = "".join(stitched_code_parts)
    
    return {
        "code": stitched_code,
        "file_count": len(file_paths),
        "files": file_paths
    }


# ============================================================================
# Test Generation Endpoints
# ============================================================================

@router.post("/{project_id}/tests/generate", response_model=TestGenerationResponse)
async def generate_tests(project_id: str, request: TestGenerationRequest):
    """Generate unit tests using TestingModule"""
    if TestingModule is None:
        raise HTTPException(status_code=501, detail="Test generation is not available in the analysis engine.")
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")
    
    try:
        project = projects_db[project_id]
        project_dir = Path(project["project_dir"])
        project_name = project["name"]
        
        # Find latest conversion outputs
        conversion_dirs = sorted(
            [d for d in project_dir.iterdir() if d.is_dir()],
            key=lambda x: x.stat().st_mtime,
            reverse=True
        )
        
        if not conversion_dirs:
            raise HTTPException(status_code=404, detail="No conversion found. Please convert first.")
        
        latest_conv = conversion_dirs[0]
        java_code_dir = latest_conv / "generation" / latest_conv.name / "java_code" / "src" / "main" / "java"
        ir_path = latest_conv / "analysis" / latest_conv.name / "ir" / "IR.json"
        
        if not java_code_dir.exists():
            raise HTTPException(status_code=404, detail="Java code not found")
        if not ir_path.exists():
            raise HTTPException(status_code=404, detail="IR file not found")
        
        source_file = get_source_file_path(project, project_dir, project_name)
        conversion_id = latest_conv.name
        
        start_time = time.time()
        testing = TestingModule()
        result = testing.generate_and_run_tests(
            java_code_dir=java_code_dir,
            ir_path=ir_path,
            conversion_id=conversion_id,
            output_dir=project_dir,
            project_name=project_name,
            cobol_code=source_file.read_text(encoding="utf-8") if source_file.exists() else "",
            cobol_code_path=source_file
        )
        
        processing_time = time.time() - start_time
        
        if result.get('success'):
            test_files = result.get('test_files', [])
            return TestGenerationResponse(
                success=True,
                test_notebook_path=test_files[0] if test_files else None,
                test_count=len(test_files),
                processing_time=processing_time
            )
        else:
            raise HTTPException(status_code=500, detail=result.get('error', 'Test generation failed'))
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Test generation error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Test generation failed: {str(e)}")


@router.get("/{project_id}/tests/status")
async def get_test_generation_status(project_id: str):
    """Get test generation status"""
    return {"status": "not_implemented", "message": "Test generation status tracking not yet implemented"}


@router.get("/{project_id}/tests/files")
async def get_test_files(project_id: str):
    """Get generated test files"""
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")
    
    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])
    
    # Find test files in testing module output
    conversion_dirs = sorted(
        [d for d in project_dir.iterdir() if d.is_dir()],
        key=lambda x: x.stat().st_mtime,
        reverse=True
    )
    
    for conv_dir in conversion_dirs:
        test_dir = conv_dir / "testing" / conv_dir.name / "tests"
        if test_dir.exists():
            test_files = list(test_dir.rglob("*Test.java")) + list(test_dir.rglob("*.cob"))
            if test_files:
                return {
                    "test_files": [str(f) for f in test_files],
                    "count": len(test_files)
                }
    
    raise HTTPException(status_code=404, detail="Test files not found")


# ============================================================================
# Analysis Endpoints
# ============================================================================

@router.post("/{project_id}/analyze/script", response_model=ScriptAnalysisResponse)
async def analyze_script(project_id: str, request: AnalysisRequest):
    """Analyze COBOL script"""
    if project_id not in projects_db:
        log_system_event(
            component="api.analysis",
            event_type="SCRIPT_ANALYSIS_FAILED",
            message="Project not found",
            metadata={"project_id": project_id, "error": "Project not found in database"},
            level=logging.WARNING
        )
        raise HTTPException(status_code=404, detail="Project not found")
    
    try:
        from services.cobol_script_analysis_service import CobolScriptAnalysisService
        from helpers.extract_top_level_blocks_cobol import extract_top_level_blocks_cobol
        
        project = projects_db[project_id]
        project_dir = Path(project["project_dir"])
        project_name = project["name"]
        
        # Log request
        log_system_event(
            component="api.analysis",
            event_type="SCRIPT_ANALYSIS_REQUESTED",
            message="Script analysis request received",
            metadata={
                "project_id": project_id,
                "project_name": project_name,
            }
        )
        
        # Find AST file with detailed logging
        ast_file = find_latest_ast_file(project_dir, project_name)
        
        # Log search attempt
        conversion_dirs = sorted(
            [d for d in project_dir.iterdir() if d.is_dir()],
            key=lambda x: x.stat().st_mtime,
            reverse=True
        )
        
        searched_paths = []
        for conv_dir in conversion_dirs:
            # Check analysis module output
            ast_path1 = conv_dir / "analysis" / conv_dir.name / "ast" / f"{project_name}_ast.json"
            searched_paths.append(str(ast_path1))
            
            # Check legacy location
            ast_path2 = conv_dir / f"{project_name}_ast.json"
            searched_paths.append(str(ast_path2))
        
        # Check root directory
        ast_path_root = project_dir / f"{project_name}_ast.json"
        searched_paths.append(str(ast_path_root))
        
        if not ast_file or not ast_file.exists():
            log_system_event(
                component="api.analysis",
                event_type="SCRIPT_ANALYSIS_FAILED",
                message="AST file not found",
                metadata={
                    "project_id": project_id,
                    "project_name": project_name,
                    "project_dir": str(project_dir),
                    "conversion_dirs_count": len(conversion_dirs),
                    "conversion_dirs": [str(d.name) for d in conversion_dirs[:5]],
                    "searched_paths": searched_paths,
                    "error": "AST file not found. Please parse first."
                },
                level=logging.WARNING
            )
            raise HTTPException(status_code=404, detail="AST file not found. Please parse first.")
        
        log_system_event(
            component="api.analysis",
            event_type="SCRIPT_ANALYSIS_AST_FOUND",
            message="AST file found, starting analysis",
            metadata={
                "project_id": project_id,
                "project_name": project_name,
                "ast_file": str(ast_file),
            }
        )
        
        with open(ast_file, 'r', encoding='utf-8') as f:
            ast = json.load(f)
        
        start_time = time.time()
        blocks = extract_top_level_blocks_cobol(ast)
        service = CobolScriptAnalysisService()
        result = service.analyze_script(blocks)
        
        processing_time = time.time() - start_time
        
        # Convert dependencies from dict to list format for schema compatibility
        dependencies_dict = result.get("dependencies", {})
        dependencies_list = []
        
        # Handle dependencies dict structure: {'program_calls': [...], 'copy_dependencies': [...], 'file_dependencies': [...]}
        if isinstance(dependencies_dict, dict):
            # Flatten all dependency types into a single list
            for dep_type, dep_list in dependencies_dict.items():
                if isinstance(dep_list, list):
                    for dep in dep_list:
                        if isinstance(dep, dict):
                            # Add type to each dependency entry
                            dep_entry = dep.copy()
                            dep_entry['dependency_type'] = dep_type
                            dependencies_list.append(dep_entry)
                        else:
                            dependencies_list.append({'dependency_type': dep_type, 'value': dep})
        elif isinstance(dependencies_dict, list):
            # Already a list, use as-is
            dependencies_list = dependencies_dict
        else:
            # Fallback: empty list
            dependencies_list = []
        
        # Save analysis result
        conversion_dirs = sorted(
            [d for d in project_dir.iterdir() if d.is_dir()],
            key=lambda x: x.stat().st_mtime,
            reverse=True
        )
        
        if conversion_dirs:
            latest_conv = conversion_dirs[0]
            analysis_file = latest_conv / f"{project_name}_script_analysis.json"
            analysis_file.parent.mkdir(parents=True, exist_ok=True)
            with open(analysis_file, 'w', encoding='utf-8') as f:
                json.dump({
                    "success": True,
                    "statistics": result.get("statistics", {}),
                    "metadata": result.get("metadata", {}),
                    "dependencies": dependencies_list,
                    "processing_time": processing_time
                }, f, indent=2)
            
            log_system_event(
                component="api.analysis",
                event_type="SCRIPT_ANALYSIS_SUCCESS",
                message="Script analysis completed successfully",
                metadata={
                    "project_id": project_id,
                    "project_name": project_name,
                    "analysis_file": str(analysis_file),
                    "processing_time": round(processing_time, 2),
                    "blocks_count": len(blocks) if blocks else 0,
                    "dependencies_count": len(dependencies_list)
                }
            )
        else:
            # Fallback: save to project root
            analysis_file = project_dir / f"{project_name}_script_analysis.json"
            with open(analysis_file, 'w', encoding='utf-8') as f:
                json.dump({
                    "success": True,
                    "statistics": result.get("statistics", {}),
                    "metadata": result.get("metadata", {}),
                    "dependencies": dependencies_list,
                    "processing_time": processing_time
                }, f, indent=2)
        
        return ScriptAnalysisResponse(
            success=True,
            statistics=result.get("statistics", {}),
            metadata=result.get("metadata", {}),
            dependencies=dependencies_list,
            processing_time=processing_time
        )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Script analysis error: {e}", exc_info=True)
        log_system_event(
            component="api.analysis",
            event_type="SCRIPT_ANALYSIS_ERROR",
            message=f"Unexpected error during script analysis: {str(e)}",
            metadata={
                "project_id": project_id,
                "error": str(e),
                "error_type": type(e).__name__
            },
            level=logging.ERROR
        )
        raise HTTPException(status_code=500, detail=f"Script analysis failed: {str(e)}")


@router.get("/{project_id}/analysis/script")
async def get_script_analysis(project_id: str):
    """Get script analysis results"""
    if project_id not in projects_db:
        log_system_event(
            component="api.analysis",
            event_type="SCRIPT_ANALYSIS_GET_FAILED",
            message="Project not found",
            metadata={"project_id": project_id, "error": "Project not found in database"},
            level=logging.WARNING
        )
        raise HTTPException(status_code=404, detail="Project not found")
    
    try:
        project = projects_db[project_id]
        project_dir = Path(project["project_dir"])
        project_name = project["name"]
        
        # Log request
        log_system_event(
            component="api.analysis",
            event_type="SCRIPT_ANALYSIS_GET_REQUESTED",
            message="Get script analysis request received",
            metadata={
                "project_id": project_id,
                "project_name": project_name,
            }
        )
        
        # Find analysis file with comprehensive search
        searched_paths = []
        analysis_file = None
        
        # 1. Check conversion directories (where POST endpoint saves it)
        conversion_dirs = sorted(
            [d for d in project_dir.iterdir() if d.is_dir()],
            key=lambda x: x.stat().st_mtime,
            reverse=True
        )
        
        for conv_dir in conversion_dirs:
            analysis_path = conv_dir / f"{project_name}_script_analysis.json"
            searched_paths.append(str(analysis_path))
            if analysis_path.exists():
                analysis_file = analysis_path
                break
        
        # 2. Check root directory
        if not analysis_file:
            analysis_path_root = project_dir / f"{project_name}_script_analysis.json"
            searched_paths.append(str(analysis_path_root))
            if analysis_path_root.exists():
                analysis_file = analysis_path_root
        
        # 3. Recursive search for script_analysis.json files (fallback)
        if not analysis_file:
            for pattern in ["**/*script_analysis.json", "**/script_analysis.json"]:
                matches = list(project_dir.glob(pattern))
                if matches:
                    # Sort by modification time, most recent first
                    matches.sort(key=lambda x: x.stat().st_mtime, reverse=True)
                    analysis_file = matches[0]
                    searched_paths.append(f"Recursive search found: {str(analysis_file)}")
                    break
        
        if not analysis_file or not analysis_file.exists():
            log_system_event(
                component="api.analysis",
                event_type="SCRIPT_ANALYSIS_GET_FAILED",
                message="Script analysis file not found",
                metadata={
                    "project_id": project_id,
                    "project_name": project_name,
                    "project_dir": str(project_dir),
                    "conversion_dirs_count": len(conversion_dirs),
                    "conversion_dirs": [str(d.name) for d in conversion_dirs[:5]],
                    "searched_paths": searched_paths,
                    "error": "Script analysis not found",
                    "suggestion": "Please run POST /api/v1/cobol/{project_id}/analyze/script first to generate the analysis"
                },
                level=logging.WARNING
            )
            raise HTTPException(
                status_code=404, 
                detail=f"Script analysis not found. Please run the analysis endpoint first: POST /api/v1/cobol/{project_id}/analyze/script"
            )
        
        log_system_event(
            component="api.analysis",
            event_type="SCRIPT_ANALYSIS_GET_SUCCESS",
            message="Script analysis file found and loaded",
            metadata={
                "project_id": project_id,
                "project_name": project_name,
                "analysis_file": str(analysis_file),
            }
        )
        
        with open(analysis_file, 'r', encoding='utf-8') as f:
            return json.load(f)
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error reading script analysis: {e}", exc_info=True)
        log_system_event(
            component="api.analysis",
            event_type="SCRIPT_ANALYSIS_GET_ERROR",
            message=f"Unexpected error reading script analysis: {str(e)}",
            metadata={
                "project_id": project_id,
                "error": str(e),
                "error_type": type(e).__name__
            },
            level=logging.ERROR
        )
        raise HTTPException(status_code=500, detail=f"Failed to read script analysis: {str(e)}")


@router.get("/{project_id}/analysis/statistics")
async def get_analysis_statistics(project_id: str):
    """Get analysis statistics"""
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")
    
    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])
    project_name = project["name"]
    
    # Try to get statistics from various analysis files
    stats = {}
    
    # From script analysis
    script_file = find_latest_file(project_dir, project_name, "_script_analysis.json")
    if script_file and script_file.exists():
        with open(script_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
            stats["script"] = data.get("statistics", {})
    
    # From IR
    conversion_dirs = sorted(
        [d for d in project_dir.iterdir() if d.is_dir()],
        key=lambda x: x.stat().st_mtime,
        reverse=True
    )
    for conv_dir in conversion_dirs:
        ir_file = conv_dir / "analysis" / conv_dir.name / "ir" / "IR.json"
        if ir_file.exists():
            with open(ir_file, 'r', encoding='utf-8') as f:
                ir_data = json.load(f)
                stats["ir"] = {
                    "records_count": len(ir_data.get("data_model", {}).get("records", [])),
                    "paragraphs_count": len(ir_data.get("control_flow", {}).get("paragraphs", []))
                }
            break
    
    return stats if stats else {"message": "No statistics available"}


# ============================================================================
# Code Wiki Endpoints (Analysis Dashboard)
# ============================================================================

@router.get("/{project_id}/wiki/dashboard")
async def get_wiki_dashboard(project_id: str):
    """Get Code Wiki dashboard data - executive summary and asset breakdown"""
    _ensure_project_in_db(project_id)
    
    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])
    
    try:
        # Count files in sources directory
        sources_dir = project_dir / "sources"
        total_assets = 0
        asset_breakdown = []
        
        if sources_dir.exists():
            cobol_files = list(sources_dir.rglob("*.cob")) + list(sources_dir.rglob("*.cbl")) + list(sources_dir.rglob("*.cobol"))
            copybook_files = list(sources_dir.rglob("*.cpy")) + list(sources_dir.rglob("*.copy"))
            jcl_files = list(sources_dir.rglob("*.jcl"))
            
            cobol_count = len(cobol_files)
            copybook_count = len(copybook_files)
            jcl_count = len(jcl_files)
            total_assets = cobol_count + copybook_count + jcl_count
            
            if total_assets > 0:
                asset_breakdown = [
                    {
                        "type": "COBOL Programs (.cbl)",
                        "count": cobol_count,
                        "percentage": round((cobol_count / total_assets) * 100) if total_assets > 0 else 0
                    },
                    {
                        "type": "Copybooks (.cpy)",
                        "count": copybook_count,
                        "percentage": round((copybook_count / total_assets) * 100) if total_assets > 0 else 0
                    },
                    {
                        "type": "JCL / Jobs (.jcl)",
                        "count": jcl_count,
                        "percentage": round((jcl_count / total_assets) * 100) if total_assets > 0 else 0
                    }
                ]
        
        # Calculate total lines of code
        total_loc = 0
        if sources_dir.exists():
            for file_path in sources_dir.rglob("*"):
                if file_path.is_file() and file_path.suffix.lower() in ['.cob', '.cbl', '.cobol', '.cpy', '.copy']:
                    try:
                        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                            total_loc += len(f.readlines())
                    except:
                        pass
        
        # Format LOC
        if total_loc >= 1000000:
            loc_display = f"{total_loc / 1000000:.1f} Million"
        elif total_loc >= 1000:
            loc_display = f"{total_loc / 1000:.1f} Thousand"
        else:
            loc_display = str(total_loc)

        # Load "Understanding Your Code" artifacts from analysis/unified/
        understanding = _load_wiki_understanding_artifacts(project_dir)
        # Dependency health for Risk tab (unused programs, missing references, health score/badge)
        dependency_health = _compute_dependency_health(project_dir)
        # One-page Project DNA / Executive summary
        project_dna = _compute_project_dna(project_dir)

        return {
            "total_assets": total_assets,
            "total_loc": loc_display,
            "total_loc_raw": total_loc,
            "asset_breakdown": asset_breakdown,
            "understanding": understanding,
            "dependency_health": dependency_health,
            "project_dna": project_dna,
        }
        
    except Exception as e:
        logger.error(f"Error getting dashboard data: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error getting dashboard data: {str(e)}")


def _load_wiki_understanding_artifacts(project_dir: Path) -> dict:
    """Load batch_schedule, bms_maps, cics_resources, db2_ddl, programs_by_category from analysis/unified/."""
    unified_dir = project_dir / "analysis" / "unified"
    out = {
        "batch_schedule": None,
        "bms_maps": None,
        "cics_resources": None,
        "db2_ddl": None,
        "programs_by_category": None,
    }
    if not unified_dir.exists():
        return out
    try:
        for name, filename in [
            ("batch_schedule", "batch_schedule.json"),
            ("bms_maps", "bms_maps.json"),
            ("cics_resources", "cics_resources.json"),
            ("db2_ddl", "db2_ddl.json"),
        ]:
            p = unified_dir / filename
            if p.exists():
                with open(p, "r", encoding="utf-8") as f:
                    out[name] = json.load(f)
        repo_summary_path = unified_dir / "repo_summary.json"
        if repo_summary_path.exists():
            with open(repo_summary_path, "r", encoding="utf-8") as f:
                repo = json.load(f)
            if "programs_by_category" in repo:
                out["programs_by_category"] = repo["programs_by_category"]
    except Exception as e:
        logger.warning(f"Could not load some understanding artifacts: {e}")
    return out


def _compute_dependency_health(project_dir: Path) -> dict:
    """
    Compute dependency health for Risk tab: unused COBOL programs,
    missing references, health score/badge, and evidence per finding.
    """
    out = {
        "unused_programs": [],
        "missing_references": [],
        "health_score": 100,
        "health_badge": "good",
        "health_label": "Good",
    }
    dep_graph_path = project_dir / "analysis" / "project_dependency_graph.json"
    if not dep_graph_path.exists():
        dep_graph_path = project_dir / "analysis" / "analysis" / "project_dependency_graph.json"
    if not dep_graph_path.exists():
        return out
    try:
        with open(dep_graph_path, "r", encoding="utf-8") as f:
            graph = json.load(f)
        nodes = graph.get("nodes", [])
        edges = graph.get("edges", [])

        cobol_programs = {
            n["id"] for n in nodes
            if (n.get("type") or "").lower() in ("program", "cobol")
        }
        call_targets = {
            e["to"] for e in edges
            if (e.get("type") or "").upper() == "CALL"
        }
        jcl_entry_points = {
            e["to"] for e in edges
            if (e.get("type") or "").upper() == "ORCHESTRATES"
        }
        cics_programs = set()
        cics_path = project_dir / "analysis" / "unified" / "cics_resources.json"
        if cics_path.exists():
            with open(cics_path, "r", encoding="utf-8") as f:
                cics = json.load(f)
            for p in cics.get("programs", []):
                if p.get("name"):
                    cics_programs.add(p["name"])
            for t in cics.get("transactions", []):
                if t.get("program"):
                    cics_programs.add(t["program"])

        used = call_targets | jcl_entry_points | cics_programs
        unused_set = cobol_programs - used
        unused = sorted(unused_set)
        missing = [
            {"caller": e["from"], "callee": e["to"]}
            for e in edges
            if (e.get("type") or "").upper() == "CALL" and e["to"] not in cobol_programs
        ]

        # Evidence per unused program
        out["unused_programs"] = [
            {
                "program": p,
                "evidence": {
                    "called_by": [],
                    "in_jcl": p in jcl_entry_points,
                    "in_cics": p in cics_programs,
                },
            }
            for p in unused
        ]
        # Evidence per missing ref
        out["missing_references"] = [
            {
                "caller": m["caller"],
                "callee": m["callee"],
                "evidence": {
                    "caller_in_project": m["caller"] in cobol_programs,
                    "callee_not_in_project": True,
                    "note": "Likely system/runtime routine" if (m["callee"].startswith("CEE") or m["callee"].startswith("ILBO") or m["callee"].startswith("DFH")) else "",
                },
            }
            for m in missing
        ]

        # Health score: 100 - (unused * 2) - (missing * 15), clamp 0-100
        score = max(0, min(100, 100 - len(unused) * 2 - len(missing) * 15))
        out["health_score"] = score
        if len(missing) > 0:
            out["health_badge"] = "action"
            out["health_label"] = "Action needed"
        elif len(unused) > 10:
            out["health_badge"] = "attention"
            out["health_label"] = "Attention"
        else:
            out["health_badge"] = "good"
            out["health_label"] = "Good"
    except Exception as e:
        logger.warning(f"Could not compute dependency health: {e}")
    return out


def _compute_project_dna(project_dir: Path) -> dict:
    """
    One-page Project DNA / Executive summary: entry points, batch flow,
    risk snapshot, top copybooks, top tables, system personality.
    """
    out = {
        "entry_points": {"jcl": [], "cics": [], "total": 0},
        "batch_flow": {"source": None, "sequence": [], "source_file": None},
        "risk_snapshot": {"unused_count": 0, "missing_count": 0, "health_badge": "good", "health_label": "Good"},
        "top_copybooks": [],
        "top_called_programs": [],
        "top_tables": [],
        "system_personality": "Unknown",
    }
    try:
        health = _compute_dependency_health(project_dir)
        up = health.get("unused_programs") or []
        out["risk_snapshot"] = {
            "unused_count": len(up),
            "missing_count": len(health.get("missing_references") or []),
            "health_badge": health.get("health_badge", "good"),
            "health_label": health.get("health_label", "Good"),
        }

        dep_graph_path = project_dir / "analysis" / "project_dependency_graph.json"
        if not dep_graph_path.exists():
            dep_graph_path = project_dir / "analysis" / "analysis" / "project_dependency_graph.json"
        if dep_graph_path.exists():
            with open(dep_graph_path, "r", encoding="utf-8") as f:
                graph = json.load(f)
            nodes = graph.get("nodes", [])
            edges = graph.get("edges", [])
            jcl_ids = {n["id"] for n in nodes if (n.get("type") or "").lower() in ("jcl", "job")}
            out["entry_points"]["jcl"] = sorted(jcl_ids)
            # CICS from unified
            cics_path = project_dir / "analysis" / "unified" / "cics_resources.json"
            if cics_path.exists():
                with open(cics_path, "r", encoding="utf-8") as f:
                    cics = json.load(f)
                tx_list = cics.get("transactions", [])
                out["entry_points"]["cics"] = [t.get("name") for t in tx_list if t.get("name")]
            out["entry_points"]["total"] = len(out["entry_points"]["jcl"]) + len(out["entry_points"]["cics"])

            # Top copybooks by consumer count
            copybook_nodes = [n for n in nodes if (n.get("type") or "").lower() in ("copybook", "copy")]
            with_consumers = [(n, len(n.get("consumers") or [])) for n in copybook_nodes]
            with_consumers.sort(key=lambda x: -x[1])
            out["top_copybooks"] = [
                {"name": n["id"], "consumer_count": c, "consumers": n.get("consumers") or []}
                for n, c in with_consumers[:5]
            ]

            # Most called programs (program-level "consumption"): rank by caller count
            cobol_ids = {n["id"] for n in nodes if (n.get("type") or "").lower() in ("program", "cobol")}
            callers_by_program = {}
            for e in edges:
                typ = (e.get("type") or "").upper()
                to_id = e.get("to")
                from_id = e.get("from")
                if to_id not in cobol_ids:
                    continue
                if typ == "CALL":
                    callers_by_program.setdefault(to_id, []).append(("CALL", from_id))
                elif typ == "ORCHESTRATES":
                    callers_by_program.setdefault(to_id, []).append(("JCL", from_id))
            top_called = sorted(
                [{"name": pid, "caller_count": len(callers), "callers": callers}
                 for pid, callers in callers_by_program.items() if callers],
                key=lambda x: -x["caller_count"],
            )[:10]
            out["top_called_programs"] = top_called

        # Batch flow from unified
        batch_path = project_dir / "analysis" / "unified" / "batch_schedule.json"
        if batch_path.exists():
            with open(batch_path, "r", encoding="utf-8") as f:
                batch = json.load(f)
            out["batch_flow"] = {
                "source": batch.get("source"),
                "sequence": batch.get("sequence") or [],
                "source_file": batch.get("source_file"),
            }

        # Top DB2 tables (by column count or first 5)
        unified_dir = project_dir / "analysis" / "unified"
        ddl_path = unified_dir / "db2_ddl.json"
        if ddl_path.exists():
            with open(ddl_path, "r", encoding="utf-8") as f:
                ddl = json.load(f)
            tables = ddl.get("tables") or []
            out["top_tables"] = [
                {"name": t.get("name"), "columns": len(t.get("columns") or [])}
                for t in tables[:5]
            ]

        # System personality
        jcl_count = len(out["entry_points"]["jcl"])
        cics_count = len(out["entry_points"]["cics"])
        if cics_count > 0 and jcl_count > 0:
            out["system_personality"] = "Mixed"
        elif cics_count > 0:
            out["system_personality"] = "CICS-heavy"
        elif jcl_count > 0:
            out["system_personality"] = "Batch-heavy"
        else:
            out["system_personality"] = "Library / mixed"
    except Exception as e:
        logger.warning(f"Could not compute project DNA: {e}")
    return out


@router.get("/{project_id}/wiki/architecture")
async def get_wiki_architecture(project_id: str):
    """Get architecture map data - dependency graph"""
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")
    
    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])
    
    try:
        # Load project dependency graph
        dep_graph_path = project_dir / "analysis" / "project_dependency_graph.json"
        
        if not dep_graph_path.exists():
            # Try alternative location
            dep_graph_path = project_dir / "analysis" / "analysis" / "project_dependency_graph.json"
        
        if not dep_graph_path.exists():
            return {
                "nodes": [],
                "edges": [],
                "entry_points": [],
                "business_logic": []
            }
        
        with open(dep_graph_path, 'r', encoding='utf-8') as f:
            graph = json.load(f)
        
        nodes = graph.get('nodes', [])
        raw_edges = graph.get('edges', [])
        
        # Build set of node IDs so we only return edges where BOTH endpoints exist in the graph.
        # Many edges (CALL to CEE3ABD, MQOPEN, etc.) reference external/runtime nodes not in nodes,
        # so the frontend cannot draw them. Filtering ensures the graph shows real connections.
        node_ids = {n.get('id') or n.get('name') for n in nodes if (n.get('id') or n.get('name'))}
        edges = [
            e for e in raw_edges
            if (e.get('from') or e.get('source')) in node_ids
            and (e.get('to') or e.get('target')) in node_ids
        ]
        
        # Separate entry points (JCL) from business logic (COBOL)
        entry_points = []
        business_logic = []
        
        for node in nodes:
            node_type = node.get('type', '').lower()
            node_name = node.get('id', node.get('name', ''))
            
            if 'jcl' in node_type or 'job' in node_type:
                entry_points.append({
                    "name": node_name,
                    "type": "JCL",
                    "metadata": node.get('metadata', {})
                })
            else:
                # Find what this node calls
                calls = [e.get('to') for e in edges if e.get('from') == node_name]
                business_logic.append({
                    "name": node_name,
                    "type": "COBOL",
                    "calls": calls,
                    "metadata": node.get('metadata', {})
                })
        
        return {
            "nodes": nodes,
            "edges": edges,
            "entry_points": entry_points,
            "business_logic": business_logic
        }
        
    except Exception as e:
        logger.error(f"Error getting architecture map: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error getting architecture map: {str(e)}")


@router.get("/{project_id}/wiki/file/{file_name}")
async def get_wiki_file_detail(project_id: str, file_name: str):
    """Get file detail - AI summary, dependencies, insights"""
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")
    
    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])
    project_name = project["name"]
    
    try:
        # Extract program name from file_name (remove extension)
        program_name = Path(file_name).stem.upper()
        
        # Find program summary
        analysis_dir = project_dir / "analysis" / "analysis"
        program_dir = None
        
        # Look for batch_{program_name} directory
        for batch_dir in analysis_dir.glob("batch_*"):
            if batch_dir.name.replace("batch_", "").upper() == program_name:
                program_dir = batch_dir
                break
        
        if not program_dir or not program_dir.exists():
            raise HTTPException(status_code=404, detail=f"Analysis not found for {file_name}")
        
        # Load program summary (pipeline saves as {project_name}_program_summary.json; API also checks {program_name}_program_summary.json)
        summary_dir = program_dir / "summary"
        summary_path = summary_dir / f"{program_name}_program_summary.json"
        if not summary_path.exists():
            summary_path = summary_dir / f"{project_name}_program_summary.json"
        summary_data = {}
        
        if summary_path.exists():
            with open(summary_path, 'r', encoding='utf-8') as f:
                summary_data = json.load(f)
        
        # Load IR for LOC and metadata
        ir_path = program_dir / "ir" / "IR.json"
        loc = 0
        ir_data = None
        if ir_path.exists():
            try:
                with open(ir_path, 'r', encoding='utf-8') as f:
                    ir_data = json.load(f)
                    # Estimate LOC from IR structure
                    paragraphs = ir_data.get('control_flow', {}).get('paragraphs', [])
                    loc = sum(len(p.get('statements', [])) for p in paragraphs) * 10  # Rough estimate
            except:
                pass
        
        # Load full dependency graph (from summary folder - more comprehensive)
        dep_graph_path = program_dir / "summary" / "dependency_graph.json"
        if not dep_graph_path.exists():
            dep_graph_path = program_dir / "ir" / "dependency_graph.json"
        
        dependency_graph = {}
        dependencies = []
        if dep_graph_path.exists():
            try:
                with open(dep_graph_path, 'r', encoding='utf-8') as f:
                    dependency_graph = json.load(f)
                    # Extract simple dependencies list
                    calls = dependency_graph.get('calls', {}).get(program_name, [])
                    copybooks = dependency_graph.get('copybook_dependencies', {}).get(program_name, [])
                    dependencies = list(set(calls + copybooks))
            except Exception as e:
                logger.error(f"Error loading dependency graph: {e}")
        
        # Generate insights (placeholder - would come from analysis)
        insights = []
        if summary_data.get('complexity', {}).get('level') == 'High':
            insights.append({
                "type": "risk",
                "icon": "🔍",
                "text": f"High complexity detected - {summary_data.get('complexity', {}).get('factors', [])}"
            })
        
        # Add summary insights from dependency graph
        summary_insights = dependency_graph.get('summary_insights', {}).get(program_name, {})
        if summary_insights:
            for logic in summary_insights.get('key_business_logic', []):
                insights.append({
                    "type": "info",
                    "icon": "💡",
                    "text": logic
                })
        
        return {
            "file_name": file_name,
            "program_name": program_name,
            "summary": {
                "description": summary_data.get('purpose', 'No description available'),
                "overview": summary_data.get('overview', ''),
                "type": "COBOL",
                "loc": loc
            },
            "dependencies": dependencies,
            "dependency_graph": dependency_graph,  # Full dependency graph for tree view
            "ir": ir_data,  # IR data with paragraph statements
            "insights": insights,
            "full_summary": summary_data
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting file detail: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error getting file detail: {str(e)}")


@router.get("/{project_id}/wiki/download")
async def download_wiki_artifacts(project_id: str):
    """Download all analysis artifacts as ZIP"""
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")
    
    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])
    project_name = project["name"]
    
    try:
        import zipfile
        import tempfile
        import io
        
        # Create temporary ZIP file
        zip_buffer = io.BytesIO()
        
        with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
            analysis_dir = project_dir / "analysis"
            
            if analysis_dir.exists():
                # Add all analysis files
                for file_path in analysis_dir.rglob("*"):
                    if file_path.is_file():
                        # Get relative path from analysis_dir
                        arcname = file_path.relative_to(analysis_dir)
                        zip_file.write(file_path, arcname)
        
        zip_buffer.seek(0)
        
        return Response(
            content=zip_buffer.getvalue(),
            media_type="application/zip",
            headers={
                "Content-Disposition": f"attachment; filename={project_name}_code_wiki_artifacts.zip"
            }
        )
        
    except Exception as e:
        logger.error(f"Error creating ZIP: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error creating ZIP: {str(e)}")


@router.post("/{project_id}/analyze/blocks", response_model=BlockAnalysisResponse)
async def analyze_blocks(project_id: str, request: AnalysisRequest):
    """Analyze COBOL blocks"""
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")
    
    try:
        from services.cobol_block_analysis_service import CobolBlockAnalysisService
        from helpers.extract_top_level_blocks_cobol import extract_top_level_blocks_cobol
        
        project = projects_db[project_id]
        project_dir = Path(project["project_dir"])
        project_name = project["name"]
        
        ast_file = find_latest_ast_file(project_dir, project_name)
        if not ast_file or not ast_file.exists():
            raise HTTPException(status_code=404, detail="AST file not found. Please parse first.")
        
        with open(ast_file, 'r', encoding='utf-8') as f:
            ast = json.load(f)
        
        start_time = time.time()
        blocks = extract_top_level_blocks_cobol(ast)
        service = CobolBlockAnalysisService()
        result = service.analyze_conversion_blocks(blocks, project_name)
        
        processing_time = time.time() - start_time
        
        return BlockAnalysisResponse(
            success=True,
            blocks=result.get("blocks", []),
            summaries=result.get("summaries", {}),
            processing_time=processing_time
        )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Block analysis error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Block analysis failed: {str(e)}")


# ============================================================================
# Summary Endpoints
# ============================================================================

@router.post("/{project_id}/summary/generate", response_model=CodeSummaryResponse)
async def generate_summary(project_id: str, request: CodeSummaryRequest):
    """Generate program summary using AnalysisModule (if IR exists) or CobolSummaryService (fallback)"""
    if project_id not in projects_db:
        log_system_event(
            component="api.summary",
            event_type="SUMMARY_GENERATE_FAILED",
            message="Project not found",
            metadata={"project_id": project_id, "error": "Project not found in database"},
            level=logging.WARNING
        )
        raise HTTPException(status_code=404, detail="Project not found")
    
    try:
        project = projects_db[project_id]
        project_dir = Path(project["project_dir"])
        project_name = project["name"]
        
        # Log request
        log_system_event(
            component="api.summary",
            event_type="SUMMARY_GENERATE_REQUESTED",
            message="Generate summary request received",
            metadata={
                "project_id": project_id,
                "project_name": project_name,
            }
        )
        
        # Get source file
        source_file = get_source_file_path(project, project_dir, project_name)
        if not source_file.exists():
            log_system_event(
                component="api.summary",
                event_type="SUMMARY_GENERATE_FAILED",
                message="COBOL source file not found",
                metadata={
                    "project_id": project_id,
                    "project_name": project_name,
                    "source_file_path": str(source_file),
                    "error": "COBOL source file not found"
                },
                level=logging.WARNING
            )
            raise HTTPException(status_code=404, detail="COBOL source file not found")
        
        cobol_code = source_file.read_text(encoding="utf-8")
        
        # Find latest IR and dependency graph
        conversion_dirs = sorted(
            [d for d in project_dir.iterdir() if d.is_dir()],
            key=lambda x: x.stat().st_mtime,
            reverse=True
        )
        
        latest_conv = conversion_dirs[0] if conversion_dirs else None
        ir_path = None
        dep_graph_path = None
        
        if latest_conv:
            ir_path = latest_conv / "analysis" / latest_conv.name / "ir" / "IR.json"
            dep_graph_path = latest_conv / "analysis" / latest_conv.name / "ir" / "dependency_graph.json"
        
        # Try full analysis with IR if available
        if ir_path and ir_path.exists() and dep_graph_path and dep_graph_path.exists():
            log_system_event(
                component="api.summary",
                event_type="SUMMARY_GENERATE_WITH_IR",
                message="Generating summary using IR files (full analysis)",
                metadata={
                    "project_id": project_id,
                    "project_name": project_name,
                    "ir_path": str(ir_path),
                    "dep_graph_path": str(dep_graph_path),
                    "conversion_id": latest_conv.name
                }
            )
            
            start_time = time.time()
            analysis = AnalysisModule()
            result = analysis.summarize_program(
                ir_path=ir_path,
                dependency_graph_path=dep_graph_path,
                cobol_code=cobol_code,
                conversion_id=latest_conv.name,
                output_dir=project_dir,
                project_name=project_name
            )
            
            processing_time = time.time() - start_time
            
            if result.get('success'):
                summary_path = result.get('output_files', {}).get('program_summary_path')
                if summary_path and Path(summary_path).exists():
                    with open(summary_path, 'r', encoding='utf-8') as f:
                        summary_data = json.load(f)
                    
                    log_system_event(
                        component="api.summary",
                        event_type="SUMMARY_GENERATE_SUCCESS",
                        message="Summary generated successfully using IR",
                        metadata={
                            "project_id": project_id,
                            "project_name": project_name,
                            "summary_path": str(summary_path),
                            "processing_time": round(processing_time, 2)
                        }
                    )
                    
                    return CodeSummaryResponse(
                        success=True,
                        purpose=summary_data.get("purpose", ""),
                        key_components=summary_data.get("key_components", []),
                        complexity=summary_data.get("complexity", "unknown"),
                        line_count=summary_data.get("line_count", 0),
                        function_count=summary_data.get("function_count", 0),
                        processing_time=processing_time
                    )
            
            raise HTTPException(status_code=500, detail=result.get('error', 'Summary generation failed'))
        
        # Fallback: Use CobolSummaryService (works with just COBOL code, no IR needed)
        log_system_event(
            component="api.summary",
            event_type="SUMMARY_GENERATE_FALLBACK",
            message="IR files not found, using fallback summary service (COBOL code only)",
            metadata={
                "project_id": project_id,
                "project_name": project_name,
                "ir_path": str(ir_path) if ir_path else "none",
                "reason": "IR files not found, using lightweight summary service"
            },
            level=logging.INFO
        )
        
        from services.cobol_summary_service import CobolSummaryService
        
        start_time = time.time()
        summary_service = CobolSummaryService()
        result = summary_service.generate_summary(
            cobol_code=cobol_code,
            project_dir=str(project_dir),
            project_name=project_name
        )
        processing_time = time.time() - start_time
        
        if result.get('success'):
            log_system_event(
                component="api.summary",
                event_type="SUMMARY_GENERATE_SUCCESS",
                message="Summary generated successfully using fallback service",
                metadata={
                    "project_id": project_id,
                    "project_name": project_name,
                    "method": "CobolSummaryService",
                    "processing_time": round(processing_time, 2)
                }
            )
            
            return CodeSummaryResponse(
                success=True,
                purpose=result.get("purpose", ""),
                key_components=result.get("key_components", []),
                complexity=result.get("complexity", "unknown"),
                line_count=result.get("line_count", 0),
                function_count=result.get("function_count", 0),
                processing_time=processing_time
            )
        
        raise HTTPException(status_code=500, detail="Summary generation failed")
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Summary generation error: {e}", exc_info=True)
        log_system_event(
            component="api.summary",
            event_type="SUMMARY_GENERATE_ERROR",
            message=f"Unexpected error generating summary: {str(e)}",
            metadata={
                "project_id": project_id,
                "error": str(e),
                "error_type": type(e).__name__
            },
            level=logging.ERROR
        )
        raise HTTPException(status_code=500, detail=f"Summary generation failed: {str(e)}")


@router.get("/{project_id}/summary", response_model=CodeSummaryResponse)
async def get_summary(project_id: str):
    """Get program summary"""
    try:
        # Log request
        log_system_event(
            component="api.summary",
            event_type="SUMMARY_GET_REQUESTED",
            message="Get summary request received",
            metadata={
                "project_id": project_id,
            }
        )
        
        if project_id not in projects_db:
            log_system_event(
                component="api.summary",
                event_type="SUMMARY_GET_FAILED",
                message="Project not found",
                metadata={
                    "project_id": project_id,
                    "error": "Project not found in database"
                },
                level=logging.WARNING
            )
            raise HTTPException(status_code=404, detail="Project not found")
        
        project = projects_db[project_id]
        project_dir = Path(project["project_dir"])
        project_name = project["name"]
        
        # Find latest summary - look in analysis directory
        analysis_dir = project_dir / "analysis"
        
        # Log search attempt
        log_system_event(
            component="api.summary",
            event_type="SUMMARY_SEARCH_STARTED",
            message="Searching for summary files",
            metadata={
                "project_id": project_id,
                "project_name": project_name,
                "project_dir": str(project_dir),
                "analysis_dir": str(analysis_dir),
                "analysis_dir_exists": analysis_dir.exists()
            }
        )
        
        searched_paths = []
        
        # First, check if analysis directory exists
        if analysis_dir.exists():
            # Find conversion subdirectories in analysis folder
            conversion_dirs = sorted(
                [d for d in analysis_dir.iterdir() if d.is_dir() and not d.name.endswith('.json')],
                key=lambda x: x.stat().st_mtime,
                reverse=True
            )
            
            for conv_dir in conversion_dirs:
                # Look for program_summary.json in summary subdirectory
                summary_file = conv_dir / "summary" / f"{project_name}_program_summary.json"
                searched_paths.append(str(summary_file))
                
                if summary_file.exists():
                    log_system_event(
                        component="api.summary",
                        event_type="SUMMARY_FOUND",
                        message="Summary file found and loaded",
                        metadata={
                            "project_id": project_id,
                            "project_name": project_name,
                            "summary_path": str(summary_file),
                            "conversion_dir": str(conv_dir.name)
                        }
                    )
                    
                    with open(summary_file, 'r', encoding='utf-8') as f:
                        summary_data = json.load(f)
                    
                    # Handle complexity field - can be string or dict
                    complexity_value = summary_data.get("complexity", "unknown")
                    if isinstance(complexity_value, dict):
                        # Extract level from dict if it's a dict
                        complexity_str = complexity_value.get("level", "unknown")
                    else:
                        complexity_str = str(complexity_value)
                    
                    return CodeSummaryResponse(
                        success=True,
                        purpose=summary_data.get("purpose", ""),
                        key_components=summary_data.get("key_components", []),
                        complexity=complexity_str,
                        line_count=summary_data.get("line_count", 0),
                        function_count=summary_data.get("function_count", 0),
                        processing_time=0.0
                    )
        
        # Log failure with all searched paths
        log_system_event(
            component="api.summary",
            event_type="SUMMARY_GET_FAILED",
            message="Summary file not found",
            metadata={
                "project_id": project_id,
                "project_name": project_name,
                "project_dir": str(project_dir),
                "searched_paths": searched_paths,
                "error": "Summary file not found in any conversion directory"
            },
            level=logging.WARNING
        )
        
        raise HTTPException(status_code=404, detail="Summary not found")
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Get summary error: {e}", exc_info=True)
        log_system_event(
            component="api.summary",
            event_type="SUMMARY_GET_ERROR",
            message=f"Unexpected error getting summary: {str(e)}",
            metadata={
                "project_id": project_id,
                "error": str(e),
                "error_type": type(e).__name__
            },
            level=logging.ERROR
        )
        raise HTTPException(status_code=500, detail=f"Failed to get summary: {str(e)}")


@router.get("/{project_id}/ir")
async def get_ir(project_id: str):
    """Get Intermediate Representation (IR) JSON"""
    try:
        if project_id not in projects_db:
            raise HTTPException(status_code=404, detail="Project not found")
        
        project = projects_db[project_id]
        project_dir = Path(project["project_dir"])
        
        # Look in analysis directory for conversion subdirectories
        analysis_dir = project_dir / "analysis"
        if not analysis_dir.exists():
            raise HTTPException(status_code=404, detail="Analysis directory not found")
        
        # Find latest conversion directory
        conversion_dirs = sorted(
            [d for d in analysis_dir.iterdir() if d.is_dir() and not d.name.endswith('_summary.json')],
            key=lambda x: x.stat().st_mtime,
            reverse=True
        )
        
        for conv_dir in conversion_dirs:
            ir_file = conv_dir / "ir" / "IR.json"
            if ir_file.exists():
                with open(ir_file, 'r', encoding='utf-8') as f:
                    ir_data = json.load(f)
                return {"success": True, "ir": ir_data}
        
        raise HTTPException(status_code=404, detail="IR file not found")
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Get IR error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to get IR: {str(e)}")


@router.get("/{project_id}/blueprint")
async def get_blueprint(project_id: str):
    """Get Java Blueprint JSON"""
    try:
        if project_id not in projects_db:
            raise HTTPException(status_code=404, detail="Project not found")
        
        project = projects_db[project_id]
        project_dir = Path(project["project_dir"])
        
        # Look in analysis directory for conversion subdirectories
        analysis_dir = project_dir / "analysis"
        if not analysis_dir.exists():
            raise HTTPException(status_code=404, detail="Analysis directory not found")
        
        # Find latest conversion directory
        conversion_dirs = sorted(
            [d for d in analysis_dir.iterdir() if d.is_dir() and not d.name.endswith('_summary.json')],
            key=lambda x: x.stat().st_mtime,
            reverse=True
        )
        
        for conv_dir in conversion_dirs:
            # Try both locations: analysis/summary and generation/blueprint
            blueprint_file = conv_dir / "summary" / "blueprint.json"
            if blueprint_file.exists():
                with open(blueprint_file, 'r', encoding='utf-8') as f:
                    blueprint_data = json.load(f)
                return {"success": True, "blueprint": blueprint_data}
        
        # Also check generation directory
        generation_dir = project_dir / "generation"
        if generation_dir.exists():
            conversion_dirs = sorted(
                [d for d in generation_dir.iterdir() if d.is_dir()],
                key=lambda x: x.stat().st_mtime,
                reverse=True
            )
            for conv_dir in conversion_dirs:
                blueprint_file = conv_dir / "blueprint" / "blueprint.json"
                if blueprint_file.exists():
                    with open(blueprint_file, 'r', encoding='utf-8') as f:
                        blueprint_data = json.load(f)
                    return {"success": True, "blueprint": blueprint_data}
        
        raise HTTPException(status_code=404, detail="Blueprint file not found")
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Get blueprint error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to get blueprint: {str(e)}")


@router.get("/{project_id}/target-preview")
async def get_target_preview(project_id: str):
    """Get deterministic Target Architecture Preview JSON (endpoints + folder structure)."""
    try:
        if project_id not in projects_db:
            raise HTTPException(status_code=404, detail="Project not found")

        project = projects_db[project_id]
        project_dir = Path(project["project_dir"])

        preview_path = project_dir / "analysis" / "unified" / "target_preview.json"
        if not preview_path.exists():
            raise HTTPException(status_code=404, detail="Target preview not found")

        with open(preview_path, "r", encoding="utf-8") as f:
            preview_data = json.load(f)

        return {"success": True, "target_preview": preview_data}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Get target preview error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to get target preview: {str(e)}")


# ============================================================================
# Additional Endpoints (Simplified implementations)
# ============================================================================

@router.post("/{project_id}/synthetic-data/generate", response_model=SyntheticDataResponse)
async def generate_synthetic_data(project_id: str, request: SyntheticDataRequest):
    """Generate synthetic test data"""
    # Implementation can be added later
    raise HTTPException(status_code=501, detail="Synthetic data generation not yet implemented in modular router")


@router.get("/{project_id}/synthetic-data")
async def get_synthetic_data(project_id: str):
    """Get synthetic test data"""
    raise HTTPException(status_code=501, detail="Synthetic data retrieval not yet implemented in modular router")


@router.post("/{project_id}/test-execution/run", response_model=TestExecutionResponse)
async def run_test_execution(project_id: str, request: TestExecutionRequest):
    """Run test execution using TestingModule"""
    if TestingModule is None:
        raise HTTPException(status_code=501, detail="Test execution is not available in the analysis engine.")
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")
    
    try:
        project = projects_db[project_id]
        project_dir = Path(project["project_dir"])
        project_name = project["name"]
        
        # Find latest conversion and tests
        conversion_dirs = sorted(
            [d for d in project_dir.iterdir() if d.is_dir()],
            key=lambda x: x.stat().st_mtime,
            reverse=True
        )
        
        if not conversion_dirs:
            raise HTTPException(status_code=404, detail="No conversion found")
        
        latest_conv = conversion_dirs[0]
        java_code_dir = latest_conv / "generation" / latest_conv.name / "java_code" / "src" / "main" / "java"
        test_dir = latest_conv / "testing" / latest_conv.name / "tests"
        
        if not java_code_dir.exists():
            raise HTTPException(status_code=404, detail="Java code not found")
        if not test_dir.exists():
            raise HTTPException(status_code=404, detail="Test files not found. Please generate tests first.")
        
        # Use TestingModule for execution
        conversion_id = latest_conv.name
        testing = TestingModule()
        result = testing.generate_and_run_tests(
            java_code_dir=java_code_dir,
            ir_path=latest_conv / "analysis" / conversion_id / "ir" / "IR.json",
            conversion_id=conversion_id,
            output_dir=project_dir,
            project_name=project_name,
            cobol_code="",
            cobol_code_path=None
        )
        
        if result.get('success'):
            test_results = result.get('test_results', {})
            return TestExecutionResponse(
                success=True,
                comparison_results=test_results.get("comparison", {}),
                total_tests=test_results.get("total", 0),
                passed_tests=test_results.get("passed", 0),
                failed_tests=test_results.get("failed", 0),
                match_percentage=test_results.get("match_percentage", 0.0),
                processing_time=result.get('processing_time', 0.0)
            )
        else:
            raise HTTPException(status_code=500, detail=result.get('error', 'Test execution failed'))
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Test execution error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Test execution failed: {str(e)}")


@router.get("/{project_id}/test-execution/status")
async def get_test_execution_status(project_id: str):
    """Get test execution status"""
    return {"status": "not_implemented", "message": "Test execution status tracking not yet implemented"}


@router.post("/{project_id}/optimize", response_model=OptimizationResponse)
async def optimize_code(project_id: str, request: OptimizationRequest):
    """Optimize converted code"""
    raise HTTPException(status_code=501, detail="Code optimization is not available in the analysis engine. Use the Java generation repo.")


@router.get("/{project_id}/optimize/code")
async def get_optimized_code(project_id: str):
    """Get optimized code"""
    raise HTTPException(status_code=501, detail="Code optimization is not available in the analysis engine.")


@router.get("/{project_id}/optimize/status")
async def get_optimization_status(project_id: str):
    """Get optimization status"""
    return {"status": "not_implemented", "message": "Optimization status tracking not yet implemented"}


@router.post("/{project_id}/chat", response_model=ChatResponse)
async def chat_with_code_assistant(project_id: str, request: ChatRequest):
    """Chat-based code modification"""
    # Implementation can be added later
    raise HTTPException(status_code=501, detail="Chat endpoint not yet implemented in modular router")


@router.post("/{project_id}/pipeline/run/sync", response_model=PipelineResponse)
async def run_pipeline_sync(project_id: str, request: PipelineRequest):
    """Run complete pipeline"""
    # This is essentially the same as /convert but with additional steps
    # For now, redirect to convert endpoint
    convert_request = ConversionRequest(
        visualize_ast=request.analyze_issues,  # Reuse field
        debug_structure=False
    )
    
    # Call convert endpoint logic
    result = await start_cobol_conversion_modular(project_id, convert_request)
    
    task_id = str(uuid.uuid4())
    return PipelineResponse(
        success=result.success,
        conversion_id=result.conversion_id,
        project_id=project_id,
        task_id=task_id,
        status=result.status,
        message=result.message
    )


@router.get("/{project_id}/pipeline/status", response_model=PipelineStatusResponse)
async def get_pipeline_status(project_id: str):
    """Get pipeline status"""
    # Find latest pipeline task
    project_tasks = [
        task for task in cobol_pipeline_tasks.values()
        if task.get("project_id") == project_id
    ]
    
    if not project_tasks:
        raise HTTPException(status_code=404, detail="No pipeline tasks found")
    
    latest_task = max(project_tasks, key=lambda t: t.get("created_at", ""))
    return PipelineStatusResponse(
        status=latest_task.get("status", "pending"),
        progress=latest_task.get("progress", 0.0),
        current_step=latest_task.get("current_step"),
        completed_steps=latest_task.get("completed_steps", []),
        results=latest_task.get("results", {}),
        started_at=latest_task.get("started_at"),
        completed_at=latest_task.get("completed_at")
    )


# ============================================================================
# GitHub Repo Conversion Endpoint
# ============================================================================

@router.post("/github/convert", response_model=GithubConvertResponse)
async def convert_github_repo(request: GithubConvertRequest):
    """
    Clone a public GitHub repo/branch, find COBOL files, and run conversion per file.
    Downloads into output/{repo_name}/ and uses repo_name as the project folder.
    """
    try:
        base_dir = Path(__file__).parent.parent.parent
        workspace_root = base_dir / "output"
        ingestor = GitIngestor(workspace_root)

        repo_root, workdir = ingestor.clone_repo(
            repo_url=request.repo_url,
            branch=request.branch,
            project_name=request.project_name,
            subdir=request.subdir,
        )

        repo_name = request.project_name or ingestor._derive_project_name(request.repo_url)
        extensions = {".cob", ".cbl", ".cobol", ".jcl", ".cpy", ".ccp", ".sqb", ".pco"}
        cobol_files = [p for p in workdir.rglob("*") if p.is_file() and p.suffix.lower() in extensions]

        if not cobol_files:
            raise HTTPException(status_code=404, detail="No COBOL files found in the repository/branch")

        results = []
        for cob_file in cobol_files:
            project_id = f"{repo_name}-{uuid.uuid4().hex[:6]}"
            file_id = uuid.uuid4().hex
            file_info = {
                "file_id": file_id,
                "filename": cob_file.name,
                "relative_path": str(cob_file.relative_to(repo_root)),
                "full_path": str(cob_file),
                "file_size": cob_file.stat().st_size,
                "uploaded_at": datetime.now(),
                "is_active": True,
            }

            project_data = {
                "project_id": project_id,
                "name": repo_name,
                "description": f"Imported from {request.repo_url} ({request.branch})",
                "created_at": datetime.now(),
                "status": "created",
                "project_dir": str(repo_root),
                "has_source_file": True,
                "has_converted_code": False,
                "has_refined_code": False,
                "has_analysis": False,
                "files": [file_info],
                "active_file_id": file_id,
            }
            projects_db[project_id] = project_data

            try:
                conv_resp = await start_cobol_conversion_modular(project_id, ConversionRequest())
                results.append({
                    "file": str(cob_file),
                    "project_id": project_id,
                    "conversion_id": conv_resp.conversion_id,
                    "output_path": conv_resp.output_path,
                    "success": True,
                })
            except Exception as exc:
                logger.error(f"Conversion failed for {cob_file}: {exc}", exc_info=True)
                results.append({
                    "file": str(cob_file),
                    "project_id": project_id,
                    "success": False,
                    "error": str(exc),
                })

        return GithubConvertResponse(
            repo_root=str(repo_root),
            workdir=str(workdir),
            total_cobol_files=len(cobol_files),
            results=results,
            idioms_path=None
        )

    except HTTPException:
        raise
    except Exception as exc:
        logger.error(f"GitHub conversion failed: {exc}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"GitHub conversion failed: {exc}")



# ============================================================================
# JCL Endpoints - Phase 4: Dashboard Visualization
# ============================================================================

@router.get("/{project_id}/jcl/{jcl_name}/metadata")
async def get_jcl_metadata(project_id: str, jcl_name: str):
    """
    Get JCL metadata for dashboard visualization.
    
    Returns the jcl_metadata.json file created during batch analysis.
    """
    try:
        # Get project data (use project_dir like wiki dashboard and other endpoints)
        if project_id not in projects_db:
            raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
        
        project_data = projects_db[project_id]
        project_dir = Path(project_data.get("project_dir", ""))
        if not project_dir.exists():
            raise HTTPException(status_code=404, detail=f"Project directory not found: {project_dir}")
        
        # Batch analysis writes to project_dir/analysis/analysis/batch_{jcl_name}/jcl_metadata.json
        jcl_name_clean = jcl_name.replace(".jcl", "").strip()
        
        possible_paths = [
            project_dir / "analysis" / "analysis" / f"batch_{jcl_name_clean}" / "jcl_metadata.json",
            project_dir / "analysis" / "analysis" / f"batch_{jcl_name}" / "jcl_metadata.json",
        ]
        
        metadata_path = None
        for path in possible_paths:
            if path.exists():
                metadata_path = path
                break
        
        if not metadata_path:
            logger.warning(f"JCL metadata not found for {jcl_name} in project {project_id}")
            logger.warning(f"Searched paths: {[str(p) for p in possible_paths]}")
            raise HTTPException(
                status_code=404,
                detail=f"JCL metadata not found for {jcl_name}. Has batch analysis been run?",
            )
        
        # Read and return metadata
        with open(metadata_path, 'r') as f:
            metadata = json.load(f)
        
        logger.info(f"Loaded JCL metadata for {jcl_name}: {metadata_path}")
        return metadata
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error loading JCL metadata for {jcl_name}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error loading JCL metadata: {str(e)}")


@router.get("/{project_id}/jcl/{jcl_name}/source")
async def get_jcl_source(project_id: str, jcl_name: str):
    """
    Get raw JCL source code for display.
    
    Returns the original JCL file content.
    """
    try:
        if project_id not in projects_db:
            raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
        
        project_data = projects_db[project_id]
        project_dir = Path(project_data.get("project_dir", ""))
        if not project_dir.exists():
            raise HTTPException(status_code=404, detail=f"Project directory not found: {project_dir}")
        
        sources_dir = project_dir / "sources"
        jcl_name_clean = jcl_name.replace(".jcl", "").strip()
        
        # Search recursively for the JCL file
        jcl_files = list(sources_dir.rglob(f"{jcl_name_clean}.jcl")) if sources_dir.exists() else []
        if not jcl_files and jcl_name != jcl_name_clean:
            jcl_files = list(sources_dir.rglob(f"{jcl_name}.jcl"))
        if not jcl_files:
            logger.warning(f"JCL source not found for {jcl_name} in project {project_id}")
            logger.warning(f"Searched in: {sources_dir}")
            raise HTTPException(
                status_code=404, 
                detail=f"JCL source file not found for {jcl_name}"
            )
        
        # Use the first match
        source_path = jcl_files[0]
        
        # Read and return source code
        source_code = source_path.read_text(encoding='utf-8', errors='ignore')
        
        logger.info(f"Loaded JCL source for {jcl_name}: {source_path}")
        return Response(content=source_code, media_type="text/plain")
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error loading JCL source for {jcl_name}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error loading JCL source: {str(e)}")


# ── Wave Plan Endpoints (Req 8) ───────────────────────────────────────────────

@router.post("/{project_id}/wave-plan/generate")
async def generate_wave_plan(project_id: str, x_session_id: str = Header(None)):
    """Trigger wave plan computation from dependency graph + Equivalic scores."""
    from services.wave_planner_service import WavePlannerService

    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")

    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])

    result = WavePlannerService().generate_wave_plan(project_id, project_dir)

    if not result.get("success"):
        error = result.get("error", "Failed to generate wave plan")
        if "dependency graph" in error.lower() or "not found" in error.lower():
            raise HTTPException(
                status_code=404,
                detail="Dependency graph not found. Run analysis pipeline first.",
            )
        raise HTTPException(status_code=500, detail=error)

    return result


@router.get("/{project_id}/wave-plan")
async def get_wave_plan(project_id: str, x_session_id: str = Header(None)):
    """Return the computed wave plan with all waves, programs, bridges."""
    from services.wave_planner_service import WavePlannerService

    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")

    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])

    plan = WavePlannerService()._load_wave_plan(project_dir)
    if plan is None:
        # ISSUE-10: avoid 404 when clients poll before explicit generation; analysis
        # may also auto-generate the plan — surface a structured pending state.
        return {
            "success": True,
            "status": "pending",
            "wave_plan": None,
            "message": (
                "Wave plan not generated yet. It is created automatically after batch "
                "analysis completes, or call POST .../wave-plan/generate."
            ),
        }

    return {"success": True, "status": "ready", "wave_plan": plan}


@router.put("/{project_id}/wave-plan/programs/{program_name}/status")
async def update_program_status(
    project_id: str,
    program_name: str,
    request: ProgramStatusUpdate,
    x_session_id: str = Header(None),
):
    """Update a program's conversion status."""
    from services.wave_planner_service import WavePlannerService

    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")

    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])

    result = WavePlannerService().update_program_status(
        project_dir, program_name, request.status, request.blocked_reason
    )

    if not result.get("success"):
        error = result.get("error", "")
        if "Invalid status" in error:
            raise HTTPException(
                status_code=422,
                detail="Invalid status. Must be one of: NOT_STARTED, IN_FLIGHT, CONVERTED, BLOCKED, DEFERRED",
            )
        if "blocked_reason is required" in error:
            raise HTTPException(
                status_code=422,
                detail="blocked_reason is required when status is BLOCKED",
            )
        if "not found in wave plan" in error:
            raise HTTPException(
                status_code=404,
                detail=f"Program {program_name} not found in wave plan",
            )
        if "Wave plan not found" in error or "not generated" in error.lower():
            raise HTTPException(
                status_code=404,
                detail="Wave plan not generated. Use POST /wave-plan/generate first.",
            )
        if "lock" in error.lower() or "acquire" in error.lower():
            raise HTTPException(
                status_code=503,
                detail="Service temporarily unavailable. Try again in a few seconds.",
            )
        raise HTTPException(status_code=500, detail=error)

    return result


@router.put("/{project_id}/wave-plan/programs/{program_name}/wave")
async def move_program_wave(
    project_id: str,
    program_name: str,
    request: ProgramWaveMove,
    x_session_id: str = Header(None),
):
    """Move a program to a different wave."""
    from services.wave_planner_service import WavePlannerService

    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")

    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])

    result = WavePlannerService().move_program_to_wave(
        project_dir, program_name, request.target_wave_id
    )

    if not result.get("success"):
        error = result.get("error", "")
        if "not found in wave plan" in error:
            raise HTTPException(
                status_code=404,
                detail=f"Program {program_name} not found in wave plan",
            )
        if "Wave plan not found" in error:
            raise HTTPException(
                status_code=404,
                detail="Wave plan not generated. Use POST /wave-plan/generate first.",
            )
        if "Cannot move" in error or "depends on" in error or "later wave" in error or "constraint" in error.lower():
            raise HTTPException(status_code=409, detail=error)
        if "lock" in error.lower() or "acquire" in error.lower():
            raise HTTPException(
                status_code=503,
                detail="Service temporarily unavailable. Try again in a few seconds.",
            )
        raise HTTPException(status_code=500, detail=error)

    return result


@router.get("/{project_id}/wave-plan/dashboard")
async def get_wave_plan_dashboard(project_id: str, x_session_id: str = Header(None)):
    """Return executive dashboard metrics."""
    from services.wave_planner_service import WavePlannerService

    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")

    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])

    result = WavePlannerService().get_dashboard_metrics(project_dir)

    if not result.get("success"):
        error = result.get("error", "")
        if "not found" in error.lower() or "not generated" in error.lower():
            raise HTTPException(
                status_code=404,
                detail="Wave plan not generated. Use POST /wave-plan/generate first.",
            )
        if "corrupt" in error.lower() or "json" in error.lower():
            raise HTTPException(
                status_code=500,
                detail="Wave plan data corrupted. Regenerate with POST /wave-plan/generate.",
            )
        raise HTTPException(status_code=500, detail=error)

    return result


# ── Conversion Engine Integration Endpoints ────────────────────────────────────

@router.get("/{project_id}/wave-plan/conversion-engine/health")
async def conversion_engine_health(project_id: str, x_session_id: str = Header(None)):
    """Check connectivity to the conversion engine."""
    from services.conversion_engine_client import ConversionEngineClient

    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")

    client = ConversionEngineClient()
    result = await client.health_check()
    return {"success": True, **result}


@router.get("/{project_id}/conversion-health-card")
async def get_conversion_health_card(project_id: str, x_session_id: str = Header(None)):
    """
    Conversion Health Card — developer-facing diagnostics summary.

    Reads conversion_report.json, semantic_equivalence_report.json, and
    testing_report.json from the project's conversion output and returns
    a structured health card with per-gate status and actionable insights.

    Falls back to reading from the local output directory if the conversion
    engine proxy is not available.
    """
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")

    project_data = projects_db[project_id]
    project_dir = Path(project_data.get("project_dir", ""))

    # Try to find conversion output directory
    import json as _json

    def _load_json(path: Path) -> dict:
        if path.is_file():
            try:
                return _json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {}

    # Search for conversion_report.json in output tree
    report = {}
    sem_report = {}
    test_report = {}

    # Check common output locations
    # __file__ is in api/routers/, go up to backend_engine_cbl_java root
    _analysis_root = Path(__file__).resolve().parent.parent.parent
    _analysis_output = _analysis_root / "output"
    _workspace_root = _analysis_root.parent.parent.parent
    _conv_engine_output = _workspace_root / "code-converter-cobol-java" / "backend_conversion_engine" / "output"

    _candidate_bases = [
        project_dir,
        project_dir / "conversion_output",
    ]
    # Add conversion engine output dir for this project
    for _eng_out in [_analysis_output, _conv_engine_output]:
        _proj_out = _eng_out / project_dir.name
        if _proj_out.is_dir():
            _candidate_bases.append(_proj_out)
    # Check pointer file
    _pointer = project_dir / "analysis" / "conversion_output_pointer.json"
    if _pointer.is_file():
        try:
            _ptr_data = _json.loads(_pointer.read_text(encoding="utf-8"))
            _ptr_dir = Path(_ptr_data.get("output_dir", ""))
            if _ptr_dir.is_dir():
                _candidate_bases.insert(0, _ptr_dir)
                if _ptr_dir.name != "repo":
                    _candidate_bases.insert(1, _ptr_dir / "repo")
        except Exception:
            pass

    for candidate_base in _candidate_bases:
        if not candidate_base.is_dir():
            continue
        # Walk one level of subdirs (run_id dirs)
        for sub in [candidate_base] + sorted(candidate_base.iterdir() if candidate_base.is_dir() else [], reverse=True)[:3]:
            if not sub.is_dir():
                continue
            # Check for repo dir (batch/repo or direct)
            for repo_candidate in [sub, sub / "batch" / "repo", sub / "repo"]:
                cr = repo_candidate / "conversion_report.json"
                if cr.is_file() and not report:
                    report = _load_json(cr)
                    sem_report = _load_json(repo_candidate / "semantic_equivalence_report.json")
                    test_report = _load_json(repo_candidate / "testing_report.json")
                    break
            if report:
                break
        if report:
            break

    if not report:
        raise HTTPException(
            status_code=404,
            detail="No conversion_report.json found — run conversion first",
        )

    # Build the health card (same logic as conversion engine endpoint)
    card = _build_conversion_health_card(report, sem_report, test_report)
    return {"success": True, "health_card": card}


def _build_conversion_health_card(report: dict, sem_report: dict, test_report: dict) -> dict:
    """Build a Conversion Health Card from raw report data."""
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

    gates = []

    # Gate 0
    ir_keys = report.get("ir_program_keys") or []
    gates.append({"gate": "Gate 0 — IR Validation", "status": "pass" if ir_keys else "skip",
                   "detail": f"{len(ir_keys)} program(s) validated"})

    # Gate A + Maven
    maven_val = report.get("maven_module_validation") or {}
    gates.append({"gate": "Gate A — Code Generation", "status": "pass" if not maven_val.get("errors") else "warning",
                   "detail": f"{len(maven_val.get('errors', []))} POM error(s), {len(maven_val.get('fixes_applied', []))} auto-fix(es)",
                   "items": (maven_val.get("errors", []) + maven_val.get("warnings", []))[:10]})

    # Gate B
    dashboard = report.get("dashboard") or {}
    per_prog = dashboard.get("per_program") or {}
    total_stubs = sum(p.get("gate_b", {}).get("stub_count", 0) for p in per_prog.values())
    total_llm = sum(p.get("llm_calls", 0) for p in per_prog.values())
    stub_programs = [
        {"program": n, "stubs": p.get("gate_b", {}).get("stub_count", 0),
         "stubbed_methods": p.get("gate_b", {}).get("stubbed_methods", [])}
        for n, p in per_prog.items() if p.get("gate_b", {}).get("stub_count", 0) > 0
    ]
    gates.append({"gate": "Gate B — LLM Service Generation", "status": "pass" if total_stubs == 0 else "warning",
                   "detail": f"{total_llm} LLM call(s), {total_stubs} stubbed method(s)", "programs": stub_programs})

    # Gate C
    gate_c = report.get("gate_c_phase8_report") or {}
    gates.append({"gate": "Gate C — Type Consistency", "status": "pass" if gate_c.get("phase8_ran") else "skip",
                   "detail": f"iterations={gate_c.get('iterations', 0)}, fixes={gate_c.get('fixes_applied', 0)}"})

    # Gate D
    comp = report.get("compilation_report") or {}
    gates.append({"gate": "Gate D — Compilation + Healing", "status": "pass" if compile_ok else "fail",
                   "detail": f"compile={'OK' if compile_ok else 'FAILED'}"})

    # Semantic
    gates.append({"gate": "Semantic Equivalence", "status": "pass" if sem_coverage >= 80 else "warning" if sem_coverage >= 50 else "fail",
                   "detail": f"{sem_report.get('total_matched', 0)}/{sem_report.get('total_statements', 0)} matched ({sem_coverage:.0f}%)",
                   "data_flow": sem_report.get("data_flow")})

    # Gate E
    gen_tests = len(test_report.get("generated_tests", []))
    gates.append({"gate": "Gate E — Testing", "status": "pass" if test_ok else "fail" if test_ok is False else "skip",
                   "detail": f"{gen_tests} test(s), result={'PASS' if test_ok else 'FAIL' if test_ok is False else 'SKIPPED'}"})

    # Lint
    lint = report.get("architecture_lint_messages") or []
    gates.append({"gate": "Architecture Lint", "status": "pass" if not lint else "warning",
                   "detail": f"{len(lint)} violation(s)", "items": lint[:10]})

    return {
        "title": "Conversion Health Card",
        "overall_status": overall,
        "gates": gates,
        "summary": {
            "programs_converted": len(report.get("program_outcomes") or {}),
            "compile_success": compile_ok,
            "semantic_coverage_pct": round(sem_coverage, 1),
            "tests_passed": test_ok,
            "total_llm_calls": total_llm,
            "total_stubs": total_stubs,
        },
    }


@router.post("/{project_id}/wave-plan/convert")
async def convert_wave(
    project_id: str,
    request: WaveConversionRequest,
    x_session_id: str = Header(None),
):
    """
    Trigger conversion of a specific wave by sending the wave plan and
    artifact paths to the conversion engine.
    """
    from services.conversion_engine_client import ConversionEngineClient
    from shared.path_resolver import PathResolver

    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")

    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])

    wave_plan_path = PathResolver.resolve_wave_plan_path(project_dir)
    artifacts_base_dir = PathResolver.resolve_artifacts_dir(project_dir)

    if not wave_plan_path.exists():
        raise HTTPException(
            status_code=404,
            detail="Wave plan not found. Generate a wave plan first.",
        )
    if not artifacts_base_dir.exists():
        raise HTTPException(
            status_code=404,
            detail="Analysis artifacts directory not found. Run analysis pipeline first.",
        )

    client = ConversionEngineClient()
    result = await client.convert_wave(
        wave_plan_path=str(wave_plan_path),
        artifacts_base_dir=str(artifacts_base_dir),
        wave_id=request.wave_id,
        output_dir=request.output_dir,
        max_workers=request.max_workers,
        dry_run=request.dry_run,
    )

    if not result.get("success"):
        error = result.get("error", "Conversion failed")
        if "Cannot reach" in error:
            raise HTTPException(
                status_code=502,
                detail=f"Conversion engine unreachable at {client.base_url}. "
                       f"Ensure the conversion engine is running.",
            )
        # Return business-level failures as 200 so the frontend can display them

    return result


@router.post("/{project_id}/wave-plan/convert-all")
async def convert_all_waves(
    project_id: str,
    request: ConvertAllWavesRequest,
    x_session_id: str = Header(None),
):
    """
    Trigger sequential conversion of all waves by sending the wave plan
    and artifact paths to the conversion engine.
    """
    from services.conversion_engine_client import ConversionEngineClient
    from shared.path_resolver import PathResolver

    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")

    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])

    wave_plan_path = PathResolver.resolve_wave_plan_path(project_dir)
    artifacts_base_dir = PathResolver.resolve_artifacts_dir(project_dir)

    if not wave_plan_path.exists():
        raise HTTPException(
            status_code=404,
            detail="Wave plan not found. Generate a wave plan first.",
        )
    if not artifacts_base_dir.exists():
        raise HTTPException(
            status_code=404,
            detail="Analysis artifacts directory not found. Run analysis pipeline first.",
        )

    client = ConversionEngineClient()
    result = await client.convert_all_waves(
        wave_plan_path=str(wave_plan_path),
        artifacts_base_dir=str(artifacts_base_dir),
        output_dir=request.output_dir,
        max_workers=request.max_workers,
        stop_on_wave_failure=request.stop_on_wave_failure,
    )

    if not result.get("success"):
        error = result.get("error", "Conversion failed")
        if "Cannot reach" in error:
            raise HTTPException(
                status_code=502,
                detail=f"Conversion engine unreachable at {client.base_url}. "
                       f"Ensure the conversion engine is running.",
            )
        # Return business-level failures as 200 so the frontend can display them

    # Enrich conversion_status.json with health card data from conversion output
    try:
        from services.conversion_status_service import ConversionStatusService
        # output_dir may be at top level or inside wave_results[*].output_dir
        conv_output_str = result.get("output_dir", "")
        if not conv_output_str:
            for wr in result.get("wave_results") or []:
                if wr.get("output_dir"):
                    conv_output_str = wr["output_dir"]
                    break
        conv_output = Path(conv_output_str) if conv_output_str else None
        if conv_output and conv_output.is_dir():
            svc = ConversionStatusService()
            svc.enrich_with_conversion_health_card(project_dir, conv_output)
            logger.info(f"Enriched conversion_status.json with health card for {project_id}")
            # Persist the conversion output path so /conversion-artifacts can find it later
            try:
                import json as _json
                pointer_file = project_dir / "analysis" / "conversion_output_pointer.json"
                pointer_file.parent.mkdir(parents=True, exist_ok=True)
                pointer_file.write_text(_json.dumps({
                    "output_dir": str(conv_output),
                    "project_id": project_id,
                }), encoding="utf-8")
            except Exception:
                pass
    except Exception as enrich_err:
        logger.warning(f"Could not enrich conversion status with health card: {enrich_err}")

    return result


# ── Retry Program Proxy Endpoint ───────────────────────────────────────

class RetryProgramProxyRequest(BaseModel):
    program_name: str
    strategy: Optional[str] = None


@router.post("/{project_id}/retry-program")
async def retry_program_proxy(
    project_id: str,
    request: RetryProgramProxyRequest,
    x_session_id: str = Header(None),
):
    """
    Resolve project paths, forward to conversion engine,
    re-enrich conversion_status.json, return result.
    """
    from services.conversion_engine_client import ConversionEngineClient
    from shared.path_resolver import PathResolver

    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")

    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])

    wave_plan_path = PathResolver.resolve_wave_plan_path(project_dir)
    artifacts_base_dir = PathResolver.resolve_artifacts_dir(project_dir)

    if not wave_plan_path.exists():
        raise HTTPException(
            status_code=404,
            detail="Wave plan not found. Generate a wave plan first.",
        )

    # Resolve output_dir from conversion_output_pointer.json
    output_dir = None
    pointer_file = project_dir / "analysis" / "conversion_output_pointer.json"
    if pointer_file.is_file():
        try:
            import json as _json
            ptr_data = _json.loads(pointer_file.read_text(encoding="utf-8"))
            ptr_dir = Path(ptr_data.get("output_dir", ""))
            if ptr_dir.is_dir():
                output_dir = str(ptr_dir)
        except Exception:
            pass

    if not output_dir:
        raise HTTPException(
            status_code=404,
            detail="Conversion output directory not found. Run a full conversion first.",
        )

    client = ConversionEngineClient()
    result = await client.retry_program(
        program_name=request.program_name,
        wave_plan_path=str(wave_plan_path),
        artifacts_base_dir=str(artifacts_base_dir),
        output_dir=output_dir,
        strategy=request.strategy,
        project_id=project_id,
    )

    if not result.get("success"):
        error = result.get("error", "Retry failed")
        status_code = result.get("status_code")
        if "Cannot reach" in error:
            raise HTTPException(
                status_code=502,
                detail=f"Conversion engine is not available at {client.base_url}",
            )
        if status_code == 404:
            raise HTTPException(status_code=404, detail=result.get("detail", error))
        if status_code == 409:
            raise HTTPException(status_code=409, detail=result.get("detail", error))
        if status_code == 422:
            raise HTTPException(status_code=422, detail=result.get("detail", error))
        # Return business-level failures as 200 so the frontend can display them

    # Re-enrich conversion_status.json with updated health card
    diagnostics_updated = False
    try:
        from services.conversion_status_service import ConversionStatusService
        conv_output = Path(output_dir)
        if conv_output.is_dir():
            svc = ConversionStatusService()
            svc.enrich_with_conversion_health_card(project_dir, conv_output)
            diagnostics_updated = True
            logger.info(f"Re-enriched conversion_status.json after retry for {project_id}")
    except Exception as enrich_err:
        logger.warning(f"Could not re-enrich after retry: {enrich_err}")

    result["diagnostics_updated"] = diagnostics_updated
    return result


# ── Rollback & Snapshot Proxy Endpoints ────────────────────────────────


class RollbackProgramProxyRequest(BaseModel):
    program_name: str
    snapshot_id: Optional[str] = None


@router.post("/{project_id}/rollback-program")
async def rollback_program_proxy(
    project_id: str,
    request: RollbackProgramProxyRequest,
    x_session_id: str = Header(None),
):
    """
    Resolve project paths, forward rollback to conversion engine,
    re-enrich conversion_status.json, return result.
    """
    from services.conversion_engine_client import ConversionEngineClient
    from shared.path_resolver import PathResolver

    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")

    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])

    wave_plan_path = PathResolver.resolve_wave_plan_path(project_dir)
    if not wave_plan_path.exists():
        raise HTTPException(
            status_code=404,
            detail="Wave plan not found. Generate a wave plan first.",
        )

    # Resolve output_dir from conversion_output_pointer.json
    output_dir = None
    pointer_file = project_dir / "analysis" / "conversion_output_pointer.json"
    if pointer_file.is_file():
        try:
            import json as _json
            ptr_data = _json.loads(pointer_file.read_text(encoding="utf-8"))
            ptr_dir = Path(ptr_data.get("output_dir", ""))
            if ptr_dir.is_dir():
                output_dir = str(ptr_dir)
        except Exception:
            pass

    if not output_dir:
        raise HTTPException(
            status_code=404,
            detail="Conversion output directory not found. Run a full conversion first.",
        )

    client = ConversionEngineClient()
    result = await client.rollback_program(
        program_name=request.program_name,
        wave_plan_path=str(wave_plan_path),
        output_dir=output_dir,
        snapshot_id=request.snapshot_id,
        project_id=project_id,
    )

    if not result.get("success"):
        error = result.get("error", "Rollback failed")
        status_code = result.get("status_code")
        if "Cannot reach" in error:
            raise HTTPException(
                status_code=502,
                detail=f"Conversion engine is not available at {client.base_url}",
            )
        if status_code == 404:
            raise HTTPException(status_code=404, detail=result.get("detail", error))
        if status_code == 409:
            raise HTTPException(status_code=409, detail=result.get("detail", error))

    # Re-enrich conversion_status.json with updated health card (Req 5.4)
    diagnostics_updated = False
    try:
        from services.conversion_status_service import ConversionStatusService
        conv_output = Path(output_dir)
        if conv_output.is_dir():
            svc = ConversionStatusService()
            svc.enrich_with_conversion_health_card(project_dir, conv_output)
            diagnostics_updated = True
            logger.info(f"Re-enriched conversion_status.json after rollback for {project_id}")
    except Exception as enrich_err:
        logger.warning(f"Could not re-enrich after rollback: {enrich_err}")

    result["diagnostics_updated"] = diagnostics_updated
    return result


@router.get("/{project_id}/snapshots/{program_name}")
async def list_snapshots_proxy(
    project_id: str,
    program_name: str,
    x_session_id: str = Header(None),
):
    """
    Proxy snapshot listing to the conversion engine (Req 6.4).
    """
    from services.conversion_engine_client import ConversionEngineClient

    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")

    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])

    # Resolve output_dir from conversion_output_pointer.json
    output_dir = None
    pointer_file = project_dir / "analysis" / "conversion_output_pointer.json"
    if pointer_file.is_file():
        try:
            import json as _json
            ptr_data = _json.loads(pointer_file.read_text(encoding="utf-8"))
            ptr_dir = Path(ptr_data.get("output_dir", ""))
            if ptr_dir.is_dir():
                output_dir = str(ptr_dir)
        except Exception:
            pass

    if not output_dir:
        raise HTTPException(
            status_code=404,
            detail="Conversion output directory not found. Run a full conversion first.",
        )

    client = ConversionEngineClient()
    result = await client.list_snapshots(
        program_name=program_name,
        output_dir=output_dir,
    )

    if not result.get("success"):
        error = result.get("error", "Snapshot listing failed")
        if "Cannot reach" in error:
            raise HTTPException(
                status_code=502,
                detail=f"Conversion engine is not available at {client.base_url}",
            )
        raise HTTPException(status_code=500, detail=error)

    return result.get("snapshots", [])


@router.get("/{project_id}/wave-plan/conversion-jobs/{job_id}")
async def get_conversion_job_status(
    project_id: str,
    job_id: str,
    x_session_id: str = Header(None),
):
    """Poll the conversion engine for a specific job's status."""
    from services.conversion_engine_client import ConversionEngineClient

    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")

    client = ConversionEngineClient()
    result = await client.get_job_status(job_id)

    if not result.get("success"):
        error = result.get("error", "")
        if "not found" in error.lower():
            raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
        if "Cannot reach" in error:
            raise HTTPException(status_code=502, detail=error)
        raise HTTPException(status_code=500, detail=error)

    return result


@router.get("/{project_id}/wave-plan/conversion-jobs")
async def list_conversion_jobs(
    project_id: str,
    x_session_id: str = Header(None),
):
    """List all conversion jobs from the conversion engine."""
    from services.conversion_engine_client import ConversionEngineClient

    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")

    client = ConversionEngineClient()
    return await client.list_jobs()


# ============================================================================
# Phase 5 — New API Endpoints (Tasks 5.1–5.3)
# ============================================================================

from fastapi import WebSocket
from fastapi.responses import JSONResponse


@router.post("/{project_id}/pipeline/run")
async def start_pipeline_async(project_id: str):
    """Start the full analysis-to-conversion pipeline asynchronously.

    Returns HTTP 409 if a pipeline is already running for this project.
    """
    from services.pipeline_manager import (
        PipelineManager,
        PipelineAlreadyRunningError,
        _active_pipelines,
    )

    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")

    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])

    try:
        mgr = PipelineManager.start_pipeline(project_id, project_dir, {})
    except PipelineAlreadyRunningError:
        raise HTTPException(
            status_code=409,
            detail=f"Pipeline already running for project {project_id}",
        )

    import asyncio
    asyncio.create_task(mgr.run({}))

    state = mgr.get_state()
    return JSONResponse(
        status_code=202,
        content={
            "success": True,
            "project_id": project_id,
            "status": state.status.value,
            "message": "Pipeline started",
        },
    )


@router.get("/{project_id}/pipeline/state")
async def get_pipeline_state(project_id: str):
    """Get the current pipeline state from PipelineManager.

    Falls back to legacy cobol_pipeline_tasks if no active pipeline.
    """
    from services.pipeline_manager import _active_pipelines

    if project_id in _active_pipelines:
        state = _active_pipelines[project_id].get_state()
        return {
            "project_id": state.project_id,
            "status": state.status.value,
            "current_step": state.current_step,
            "started_at": state.started_at.isoformat() if state.started_at else None,
            "completed_at": state.completed_at.isoformat() if state.completed_at else None,
            "error_step": state.error_step,
            "error_details": state.error_details,
            "progress": state.progress,
        }

    # Fallback to legacy task storage
    project_tasks = [
        task for task in cobol_pipeline_tasks.values()
        if task.get("project_id") == project_id
    ]
    if not project_tasks:
        raise HTTPException(status_code=404, detail="No pipeline tasks found")

    latest_task = max(project_tasks, key=lambda t: t.get("created_at", ""))
    return {
        "project_id": project_id,
        "status": latest_task.get("status", "pending"),
        "current_step": latest_task.get("current_step"),
        "started_at": latest_task.get("started_at"),
        "completed_at": latest_task.get("completed_at"),
        "error_step": None,
        "error_details": None,
        "progress": latest_task.get("progress", 0.0),
    }


@router.post("/{project_id}/wave-plan/retry-failed")
async def retry_failed_programs(
    project_id: str,
    x_session_id: str = Header(None),
):
    """Reset FAILED programs to PENDING and cascade BLOCKED dependents.

    Then re-submits conversion via ConversionEngineClient.
    """
    from services.conversion_engine_client import ConversionEngineClient

    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")

    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])
    wave_plan_path = project_dir / "analysis" / "wave_plan.json"

    if not wave_plan_path.exists():
        raise HTTPException(status_code=404, detail="Wave plan not found")

    # Load wave plan to create consumer
    with open(wave_plan_path, "r") as f:
        wave_plan = json.load(f)

    # Use the conversion engine's WavePlanConsumer for reset
    # We need to import it from the conversion engine side
    from shared.path_resolver import PathResolver
    artifacts_dir = str(PathResolver.resolve_artifacts_dir(project_dir))
    output_dir = str(project_dir / "conversion_output")

    # Import WavePlanConsumer — it lives in the conversion engine
    # but reset_failed_with_cascade operates on the local wave_plan.json
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent.parent.parent
                                / "code-converter-cobol-java" / "backend_conversion_engine"))
        from core.wave_plan_consumer import WavePlanConsumer
    except ImportError:
        raise HTTPException(
            status_code=500,
            detail="WavePlanConsumer not available — conversion engine module not found",
        )

    consumer = WavePlanConsumer(
        wave_plan_path=str(wave_plan_path),
        artifacts_base_dir=artifacts_dir,
        output_base_dir=output_dir,
        project_id=project_id,
    )
    reset_result = consumer.reset_failed_with_cascade()

    # Re-submit conversion
    client = ConversionEngineClient()
    convert_result = await client.convert_all_waves(
        wave_plan_path=str(wave_plan_path),
        artifacts_base_dir=artifacts_dir,
        output_dir=output_dir,
        project_id=project_id,
    )

    return {
        "success": True,
        "reset_programs": reset_result.get("reset", []),
        "conversion_triggered": convert_result.get("success", False),
    }


@router.get("/health")
async def platform_health():
    """Aggregated health check for both engines."""
    from services.health_aggregator import HealthAggregator
    from dataclasses import asdict

    aggregator = HealthAggregator()
    result = await aggregator.check()
    return asdict(result)


@router.websocket("/{project_id}/pipeline/progress")
async def pipeline_progress_ws(websocket: WebSocket, project_id: str):
    """WebSocket endpoint for real-time pipeline progress events."""
    from services.progress_hub import progress_hub

    await progress_hub.connect(project_id, websocket)
    try:
        while True:
            # Keep connection alive; client sends pings
            await websocket.receive_text()
    except Exception:
        pass
    finally:
        progress_hub.disconnect(project_id, websocket)


@router.get("/{project_id}/wave-plan/dashboard/enhanced")
async def get_wave_plan_dashboard_enhanced(
    project_id: str,
    x_session_id: str = Header(None),
):
    """Enhanced dashboard with pipeline metrics and detailed status counts."""
    from services.wave_planner_service import WavePlannerService
    from services.pipeline_manager import _active_pipelines
    from shared.file_lock import locked_file_operation

    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")

    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])

    # Base dashboard metrics
    result = WavePlannerService().get_dashboard_metrics(project_dir)

    if not result.get("success"):
        error = result.get("error", "")
        if "not found" in error.lower() or "not generated" in error.lower():
            raise HTTPException(status_code=404, detail="Wave plan not generated.")
        raise HTTPException(status_code=500, detail=error)

    # Add in_progress_count and pending_count per wave
    wave_plan_path = project_dir / "analysis" / "wave_plan.json"
    if wave_plan_path.exists():
        try:
            with locked_file_operation(wave_plan_path, mode="r") as fh:
                data = json.load(fh)
            for wave_metric in result.get("waves", []):
                wave_id = wave_metric.get("wave_id")
                for wave in data.get("waves", []):
                    if wave.get("wave_id") == wave_id:
                        programs = wave.get("programs", [])
                        statuses = [p.get("status", "") for p in programs]
                        wave_metric["in_progress_count"] = sum(
                            1 for s in statuses if s in ("IN_FLIGHT", "IN_PROGRESS")
                        )
                        wave_metric["pending_count"] = sum(
                            1 for s in statuses if s in ("PENDING", "NOT_STARTED")
                        )
        except Exception as e:
            logger.warning(f"Failed to enrich dashboard: {e}")

    # Add pipeline info if active
    if project_id in _active_pipelines:
        state = _active_pipelines[project_id].get_state()
        result["pipeline"] = {
            "pipeline_step": state.current_step,
            "status": state.status.value,
            "elapsed_time": (
                (datetime.now(state.started_at.tzinfo) - state.started_at).total_seconds()
                if state.started_at else 0
            ),
        }

    return result
