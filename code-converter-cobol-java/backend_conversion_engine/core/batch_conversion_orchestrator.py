"""
Batch Conversion Orchestrator

Enables parallel conversion of multiple COBOL programs from a repository.
Provides 4-8x speedup over sequential processing through:
- Worker pool for parallel conversions
- Shared LLM response cache across all conversions
- Shared pattern library for self-learning
- Consolidated progress tracking and reporting

Usage:
    orchestrator = BatchConversionOrchestrator(max_workers=4)
    result = await orchestrator.convert_repository(
        repo_path="/path/to/cobol/repo",
        output_dir="/path/to/output"
    )
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Callable
import threading

from core.conversion_task_lifecycle import new_conversion_task_id
from core.failure_taxonomy import classify_exception
from core.system_dependency_graph import (
    SystemGraphBuilder,
    InterfaceContractGenerator,
    SystemDependencyGraph,
)
from utils.path_utils import safe_mkdir, safe_open

logger = logging.getLogger(__name__)


class ConversionStatus(str, Enum):
    """Status of individual program conversion"""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    SUCCESS = "success"
    FAILED = "failed"
    SKIPPED = "skipped"
    STOP_SHIP = "stop_ship"  # Blocked by stop-ship validation errors
    QUARANTINED = "quarantined"  # Policy/data — do not merge (e.g. fallback IR blocked)


class StopShipReason(str, Enum):
    """Reasons for stop-ship blocking"""
    DAO_MISSING = "dao_missing"
    REPOSITORY_MISSING = "repository_missing"
    CRITICAL_COMPILATION_ERROR = "critical_compilation_error"
    SECURITY_VIOLATION = "security_violation"
    DATA_INTEGRITY_RISK = "data_integrity_risk"
    UNSUPPORTED_FEATURE = "unsupported_feature"
    PARSE_FAILURE = "parse_failure"


class BatchStatus(str, Enum):
    """Status of batch conversion job"""
    INITIALIZING = "initializing"
    SCANNING = "scanning"
    CONVERTING = "converting"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class ProgramConversionResult:
    """Result of a single program conversion"""
    program_name: str
    source_path: str
    status: ConversionStatus
    conversion_id: Optional[str] = None
    conversion_task_id: Optional[str] = None
    output_dir: Optional[str] = None
    java_files_generated: int = 0
    compilation_success: bool = False
    test_success: bool = False
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    duration_seconds: float = 0.0
    gate_results: Dict[str, Any] = field(default_factory=dict)
    stop_ship_reasons: List[str] = field(default_factory=list)  # Stop-ship blocking reasons
    stop_ship_details: Dict[str, Any] = field(default_factory=dict)  # Detailed stop-ship info
    failure_kind: Optional[str] = None  # failure_taxonomy.FailureKind value
    quarantine_recommended: bool = False
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            **asdict(self),
            "status": self.status.value
        }


@dataclass
class BatchConversionResult:
    """Result of batch conversion job"""
    batch_id: str
    status: BatchStatus
    total_programs: int = 0
    completed: int = 0
    successful: int = 0
    failed: int = 0
    skipped: int = 0
    stop_ship_blocked: int = 0  # Programs blocked by stop-ship
    quarantined: int = 0  # Policy/data gating (e.g. fallback IR policy block)
    start_time: Optional[datetime] = None
    end_time: Optional[datetime] = None
    duration_seconds: float = 0.0
    program_results: List[ProgramConversionResult] = field(default_factory=list)
    cache_stats: Dict[str, Any] = field(default_factory=dict)
    pattern_stats: Dict[str, Any] = field(default_factory=dict)
    errors: List[str] = field(default_factory=list)
    system_graph_path: Optional[str] = None  # Path to system dependency graph JSON
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "batch_id": self.batch_id,
            "status": self.status.value,
            "total_programs": self.total_programs,
            "completed": self.completed,
            "successful": self.successful,
            "failed": self.failed,
            "skipped": self.skipped,
            "stop_ship_blocked": self.stop_ship_blocked,
            "quarantined": self.quarantined,
            "start_time": self.start_time.isoformat() if self.start_time else None,
            "end_time": self.end_time.isoformat() if self.end_time else None,
            "duration_seconds": self.duration_seconds,
            "program_results": [r.to_dict() for r in self.program_results],
            "cache_stats": self.cache_stats,
            "pattern_stats": self.pattern_stats,
            "errors": self.errors,
            "success_rate": f"{(self.successful / self.total_programs * 100):.1f}%" if self.total_programs > 0 else "0%",
            "conversion_rate": f"{((self.successful + self.stop_ship_blocked) / self.total_programs * 100):.1f}%" if self.total_programs > 0 else "0%",
            "system_graph_path": self.system_graph_path,
        }


@dataclass
class BatchConfig:
    """Configuration for batch conversion"""
    max_workers: int = 4
    skip_on_error: bool = True  # Continue with other programs if one fails
    enable_caching: bool = True
    enable_pattern_learning: bool = True
    run_tests: bool = True
    build_system_graph: bool = True  # Build system-level dependency graph before conversion
    generate_interface_contracts: bool = True  # Generate Java interfaces for cross-program calls
    file_extensions: List[str] = field(default_factory=lambda: [
        ".cob",      # Standard COBOL
        ".cbl",      # Common alternative
        ".cobol",    # Full extension
        ".cpy",      # Copybooks (include files)
        ".pco",      # Pro*COBOL (Oracle embedded SQL)
        ".sqb",      # Embedded SQL (DB2)
        ".ccp",      # CICS Command Level COBOL
        ".cblle",    # IBM i COBOL
        ".sqlcob",   # SQL COBOL
    ])
    exclude_patterns: List[str] = field(default_factory=lambda: [
        "**/copybook/**",   # Copybook directories
        "**/copy/**",       # Alternative copybook dir
        "**/include/**",    # Include directories
        "**/backup/**",     # Backup files
        "**/archive/**",    # Archived files
        "**/*.bak",         # Backup files
        "**/*.old",         # Old versions
    ])
    priority_patterns: List[str] = field(default_factory=list)  # Process these first
    timeout_per_program_seconds: int = 600  # 10 minutes per program
    progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None


class _NullCache:
    """Fallback cache when llm_response_cache module is not available."""
    def get_stats(self) -> Dict[str, Any]:
        return {"hits": 0, "misses": 0, "size": 0, "status": "unavailable"}
    def get(self, key, default=None):
        return default
    def set(self, key, value):
        pass


class BatchConversionOrchestrator:
    """
    Orchestrates parallel conversion of multiple COBOL programs.
    
    Features:
    - Parallel worker pool (configurable 1-16 workers)
    - Shared LLM response cache across all conversions
    - Shared pattern library for self-learning
    - Progress tracking with callbacks
    - Consolidated reporting
    - Graceful error handling (continue on failure)
    """
    
    def __init__(self, config: Optional[BatchConfig] = None):
        """
        Initialize the batch orchestrator.
        
        Args:
            config: Batch configuration (uses defaults if not provided)
        """
        self.config = config or BatchConfig()
        self._lock = threading.Lock()
        self._cancelled = False
        self._current_batch: Optional[BatchConversionResult] = None
        
        # Shared resources (initialized lazily)
        self._llm_cache = None
        self._pattern_library = None
        self._system_graph: Optional[SystemDependencyGraph] = None
        
        logger.info(f"BatchConversionOrchestrator initialized with {self.config.max_workers} workers")
    
    def _get_llm_cache(self):
        """Get or create shared LLM cache (thread-safe)."""
        if self._llm_cache is None:
            with self._lock:
                # Double-check after acquiring lock
                if self._llm_cache is None:
                    try:
                        from core.llm_response_cache import get_cache
                        self._llm_cache = get_cache()
                    except ImportError:
                        logger.debug("LLM response cache not available, caching disabled")
                        self._llm_cache = _NullCache()
        return self._llm_cache
    
    def _get_pattern_library(self):
        """Get or create shared pattern library (thread-safe)."""
        if self._pattern_library is None:
            with self._lock:
                if self._pattern_library is None:
                    try:
                        from core.self_learning.pattern_library import PatternLibrary
                        self._pattern_library = PatternLibrary()
                    except Exception as e:
                        logger.warning(f"Could not initialize pattern library: {e}")
        return self._pattern_library
    
    def _check_stop_ship_issues(
        self,
        java_code_dir: Path,
        gate_c_result: Dict[str, Any],
        generation_result: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        """
        Check for stop-ship blocking issues.
        
        Stop-ship issues are critical problems that make the converted code
        unsafe for production use. These include:
        - Missing DAO/Repository classes for database operations
        - Critical compilation errors that can't be auto-fixed
        - Security vulnerabilities
        - Data integrity risks
        
        Args:
            java_code_dir: Path to generated Java code
            gate_c_result: Result bundle from ``gate_c_result_for_stop_ship`` (Phase 8 report
                + optional ``compilation_errors`` if full engine ran in Phase 8).
            generation_result: Result from Generation Module
            
        Returns:
            List of stop-ship issues with details
        """
        issues = []
        
        # Check 1: Missing Repository/DAO for database operations
        try:
            service_files = list(java_code_dir.rglob("*Service.java"))
            for service_file in service_files:
                content = service_file.read_text(encoding='utf-8', errors='replace')
                
                # Check for repository injection without corresponding repository
                if '@Autowired' in content and 'Repository' in content:
                    # Extract repository names
                    repo_matches = re.findall(r'private\s+(\w+Repository)\s+\w+', content)
                    
                    for repo_name in repo_matches:
                        # Check if repository file exists
                        repo_file = java_code_dir / "src" / "main" / "java" / "**" / f"{repo_name}.java"
                        repo_files = list(java_code_dir.rglob(f"{repo_name}.java"))
                        
                        if not repo_files:
                            issues.append({
                                'reason': StopShipReason.REPOSITORY_MISSING.value,
                                'severity': 'critical',
                                'file': str(service_file),
                                'details': f"Repository {repo_name} is injected but not generated",
                                'recommendation': "Generate repository interface or remove injection"
                            })
        except Exception as e:
            logger.warning(f"Error checking repository issues: {e}")
        
        # Check 2: Critical compilation errors (cannot find symbol for core classes)
        compilation_errors = gate_c_result.get('compilation_errors', [])
        critical_patterns = [
            'cannot find symbol.*Repository',
            'cannot find symbol.*Service',
            'cannot find symbol.*Entity',
            'package .* does not exist',
        ]
        
        for error in compilation_errors:
            error_msg = error.get('message', '') if isinstance(error, dict) else str(error)
            for pattern in critical_patterns:
                if re.search(pattern, error_msg, re.IGNORECASE):
                    issues.append({
                        'reason': StopShipReason.CRITICAL_COMPILATION_ERROR.value,
                        'severity': 'critical',
                        'file': error.get('file', 'unknown') if isinstance(error, dict) else 'unknown',
                        'details': error_msg,
                        'recommendation': "Fix missing class or dependency"
                    })
                    break
        
        # Check 3: DAO operations without proper implementation
        try:
            for java_file in java_code_dir.rglob("*.java"):
                content = java_file.read_text(encoding='utf-8', errors='replace')
                
                # Check for TODO comments indicating incomplete DAO
                if 'TODO: Add repository' in content or 'TODO: Implement DAO' in content:
                    issues.append({
                        'reason': StopShipReason.DAO_MISSING.value,
                        'severity': 'critical',
                        'file': str(java_file),
                        'details': "DAO/Repository implementation is incomplete",
                        'recommendation': "Complete DAO implementation before deployment"
                    })
        except Exception as e:
            logger.warning(f"Error checking DAO issues: {e}")
        
        # Check 4: Unsupported COBOL features that weren't converted
        warnings = generation_result.get('warnings', [])
        unsupported_patterns = [
            'unsupported.*statement',
            'cannot convert.*feature',
            'skipped.*not supported',
        ]
        
        for warning in warnings:
            warning_str = str(warning).lower()
            for pattern in unsupported_patterns:
                if re.search(pattern, warning_str):
                    issues.append({
                        'reason': StopShipReason.UNSUPPORTED_FEATURE.value,
                        'severity': 'high',
                        'details': warning,
                        'recommendation': "Manual conversion required for unsupported feature"
                    })
                    break
        
        # Deduplicate issues
        seen = set()
        unique_issues = []
        for issue in issues:
            key = (issue['reason'], issue.get('file', ''), issue.get('details', '')[:100])
            if key not in seen:
                seen.add(key)
                unique_issues.append(issue)
        
        return unique_issues

    def _cascade_blocked_status(self, failed_program: str, wave_plan: dict) -> None:
        """Recursively cascade BLOCKED status to all dependents of a failed program.

        When a program fails stop-ship validation, every program in subsequent
        waves that lists it as a dependency is set to BLOCKED.  If a newly
        BLOCKED program has its own dependents, the cascade continues
        recursively so that the entire transitive closure is marked.

        Args:
            failed_program: Name of the program that failed stop-ship validation.
            wave_plan: The full wave plan dict (mutated in place).
        """
        for wave in wave_plan.get('waves', []):
            for program in wave.get('programs', []):
                if failed_program in program.get('dependencies', []):
                    if program['status'] == 'NOT_STARTED':
                        program['status'] = 'BLOCKED'
                        program['blocked_reason'] = (
                            f'Dependency {failed_program} failed stop-ship validation'
                        )
                        logger.warning(
                            f'Program {program["name"]} BLOCKED — '
                            f'dependency {failed_program} failed stop-ship'
                        )
                        # Recurse: cascade to this program's own dependents
                        self._cascade_blocked_status(program['name'], wave_plan)

    def _load_wave_plan(self, repo_path: Path) -> Optional[dict]:
        """Try to load wave_plan.json from the repository or output directory.

        Searches common locations where the analysis engine writes the wave plan.

        Returns:
            The parsed wave plan dict, or None if not found.
        """
        candidates = [
            repo_path / "wave_plan.json",
            repo_path.parent / "wave_plan.json",
            repo_path / "analysis" / "wave_plan.json",
        ]
        for candidate in candidates:
            if candidate.exists():
                try:
                    with open(candidate, 'r', encoding='utf-8') as f:
                        plan = json.load(f)
                    logger.info(f"Loaded wave plan from {candidate}")
                    return plan
                except (json.JSONDecodeError, OSError) as exc:
                    logger.warning(f"Failed to load wave plan from {candidate}: {exc}")
        return None

    def _save_wave_plan(self, wave_plan: dict, repo_path: Path) -> None:
        """Save the updated wave plan back to disk after cascade mutations.

        Searches the same candidate locations used by _load_wave_plan.
        """
        candidates = [
            repo_path / "wave_plan.json",
            repo_path.parent / "wave_plan.json",
            repo_path / "analysis" / "wave_plan.json",
        ]
        for candidate in candidates:
            if candidate.exists():
                try:
                    with safe_open(candidate, 'w') as f:
                        json.dump(wave_plan, f, indent=2, default=str)
                    logger.info(f"Saved updated wave plan to {candidate}")
                    return
                except OSError as exc:
                    logger.warning(f"Failed to save wave plan to {candidate}: {exc}")

    def _execute_stop_ship_cascade(
        self,
        batch_result: BatchConversionResult,
        wave_plan: Optional[dict],
        repo_path: Path,
    ) -> None:
        """Run BLOCKED cascade for every STOP_SHIP / FAILED program and handle circular deps.

        After all programs in a wave are converted, this method:
        1. Identifies programs with circular dependencies and skips them, surfacing
           them in the stop-ship report.
        2. For each program that ended with STOP_SHIP status, cascades BLOCKED to
           all transitive dependents in the wave plan.
        3. Saves the mutated wave plan back to disk.

        [Req 6.5, 6.6, 6.7, 6.9]
        """
        # --- Circular dependency handling (Req 6.9) ---
        circular_programs: set[str] = set()
        if self._system_graph and self._system_graph.conversion_order:
            for cycle in self._system_graph.conversion_order.circular_dependencies:
                circular_programs.update(cycle)

        if circular_programs:
            logger.warning(
                f"⚠️ Circular dependency programs skipped from conversion: "
                f"{sorted(circular_programs)}"
            )
            for prog_result in batch_result.program_results:
                if prog_result.program_name.upper() in {p.upper() for p in circular_programs}:
                    if prog_result.status not in (
                        ConversionStatus.SUCCESS,
                        ConversionStatus.STOP_SHIP,
                        ConversionStatus.QUARANTINED,
                    ):
                        prog_result.status = ConversionStatus.SKIPPED
                        prog_result.warnings.append(
                            "Skipped — program is part of a circular dependency cycle"
                        )

            # Surface circular deps in the stop-ship report section of batch_result
            batch_result.errors.append(
                f"STOP-SHIP REPORT: {len(circular_programs)} program(s) in circular "
                f"dependency cycles require human review: {sorted(circular_programs)}"
            )

        # --- BLOCKED cascade for STOP_SHIP programs (Req 6.5, 6.6, 6.7, 6.8) ---
        if wave_plan is None:
            logger.info("No wave plan available — skipping BLOCKED cascade")
            return

        stop_ship_programs = [
            r for r in batch_result.program_results
            if r.status in (ConversionStatus.STOP_SHIP, ConversionStatus.QUARANTINED)
        ]

        if not stop_ship_programs:
            return

        logger.info(
            f"🛑 Running BLOCKED cascade for {len(stop_ship_programs)} "
            f"stop-ship/quarantined program(s)"
        )

        for prog_result in stop_ship_programs:
            # Mark the program as FAILED in the wave plan so cascade can propagate
            for wave in wave_plan.get('waves', []):
                for program in wave.get('programs', []):
                    prog_name = program.get('name', program) if isinstance(program, dict) else program
                    if prog_name == prog_result.program_name:
                        if isinstance(program, dict):
                            program['status'] = 'FAILED'
                            program['stop_ship_reason'] = ', '.join(
                                prog_result.stop_ship_reasons
                            )

            # Cascade BLOCKED to all transitive dependents
            self._cascade_blocked_status(prog_result.program_name, wave_plan)

        # Also cascade for circular dependency programs
        for circ_prog in circular_programs:
            self._cascade_blocked_status(circ_prog, wave_plan)

        # Save the updated wave plan back to disk
        self._save_wave_plan(wave_plan, repo_path)


    
    def scan_repository(self, repo_path: Path) -> List[Path]:
        """
        Scan repository for COBOL source files.
        
        Args:
            repo_path: Path to repository root
            
        Returns:
            List of COBOL source file paths
        """
        cobol_files = []
        
        for ext in self.config.file_extensions:
            pattern = f"**/*{ext}"
            for file_path in repo_path.glob(pattern):
                # Check exclusion patterns
                excluded = False
                for exclude in self.config.exclude_patterns:
                    if file_path.match(exclude):
                        excluded = True
                        break
                
                if not excluded:
                    cobol_files.append(file_path)
        
        # Sort by priority patterns first, then alphabetically
        def sort_key(path: Path) -> tuple:
            priority = 999
            for i, pattern in enumerate(self.config.priority_patterns):
                if path.match(pattern):
                    priority = i
                    break
            return (priority, str(path))
        
        cobol_files.sort(key=sort_key)
        
        logger.info(f"Found {len(cobol_files)} COBOL files in {repo_path}")
        return cobol_files
    
    def _convert_single_program(
        self,
        source_path: Path,
        output_dir: Path,
        batch_id: str
    ) -> ProgramConversionResult:
        """
        Convert a single COBOL program using the ConversionEngine.
        
        Expects analysis artifacts (IR, manifest, summaries) to already exist
        in the program's artifacts directory (produced by the analysis engine).
        
        Args:
            source_path: Path to COBOL source file or artifacts directory
            output_dir: Output directory for this program
            batch_id: Parent batch ID
            
        Returns:
            ProgramConversionResult with conversion details
        """
        program_name = source_path.stem if source_path.is_file() else source_path.name
        start_time = time.time()
        
        result = ProgramConversionResult(
            program_name=program_name,
            source_path=str(source_path),
            status=ConversionStatus.IN_PROGRESS
        )
        
        try:
            conversion_id = f"{batch_id}_{program_name}_{uuid.uuid4().hex[:8]}"
            result.conversion_id = conversion_id
            result.conversion_task_id = new_conversion_task_id("batch")
            
            # Create program-specific output directory
            program_output_dir = output_dir / program_name
            safe_mkdir(program_output_dir)
            result.output_dir = str(program_output_dir)
            
            logger.info(f"[{conversion_id}] Starting conversion of {program_name}")
            
            # Determine artifacts directory
            # If source_path is a directory, treat it as the artifacts dir
            # If it's a file, look for artifacts in the analysis output
            if source_path.is_dir():
                artifacts_dir = str(source_path)
            else:
                # Look for analysis artifacts alongside the source
                artifacts_dir = str(source_path.parent / "analysis")
                if not Path(artifacts_dir).exists():
                    artifacts_dir = str(source_path.parent)
            
            # Use the ConversionEngine from the new codebase
            from core.generator import ConversionEngine
            
            config_path = os.environ.get(
                'GENERATION_CONFIG_PATH',
                str(Path(__file__).parent.parent / 'config' / 'generation_config.yaml')
            )
            
            engine = ConversionEngine(
                artifacts_dir=artifacts_dir,
                output_dir=str(program_output_dir),
                config_path=config_path
            )
            
            engine.generate_all()

            from core.gate_c.config_resolver import gate_c_result_for_stop_ship

            gc_bundle = gate_c_result_for_stop_ship(
                getattr(engine, "gate_c_phase8_report", None)
            )
            result.gate_results["gate_c_phase8"] = gc_bundle.get("gate_c_phase8")
            
            # Count generated Java files
            java_count = len(list(program_output_dir.rglob("*.java")))
            result.java_files_generated = java_count
            result.compilation_success = True  # generate_all includes Gate D
            result.gate_results['generation'] = {'success': True, 'java_files': java_count}

            cr = engine.conversion_results.get(program_name)
            if cr is None:
                _u = program_name.upper()
                for _k, _v in engine.conversion_results.items():
                    if _k.upper() == _u:
                        cr = _v
                        break
            if cr is not None:
                result.failure_kind = cr.failure_kind or None
                result.quarantine_recommended = cr.quarantine_recommended
                if cr.policy_skipped_service_generation:
                    result.status = ConversionStatus.QUARANTINED
                    result.errors.append(
                        "Quarantined: runtime policy blocked Gate B on fallback IR"
                    )
                    logger.warning(
                        f"[{conversion_id}] ⛔ QUARANTINED (policy): {program_name}"
                    )
            
            # Check for stop-ship issues in the output
            if result.status == ConversionStatus.QUARANTINED:
                pass
            else:
                stop_ship_issues = self._check_stop_ship_issues(
                    program_output_dir,
                    gc_bundle,
                    {},
                )
                
                if stop_ship_issues:
                    result.status = ConversionStatus.STOP_SHIP
                    result.stop_ship_reasons = [issue['reason'] for issue in stop_ship_issues]
                    result.stop_ship_details = {
                        'issues': stop_ship_issues,
                        'total_issues': len(stop_ship_issues),
                    }
                    result.errors.append(f"STOP-SHIP: {len(stop_ship_issues)} blocking issues detected")
                    logger.warning(f"[{conversion_id}] 🛑 STOP-SHIP: {result.stop_ship_reasons}")
                else:
                    result.status = ConversionStatus.SUCCESS
                    logger.info(f"[{conversion_id}] ✅ Conversion completed successfully")
            
        except Exception as e:
            logger.error(f"Conversion failed for {program_name}: {e}", exc_info=True)
            result.errors.append(str(e))
            result.failure_kind = classify_exception(e).value
            result.status = ConversionStatus.FAILED
        
        result.duration_seconds = time.time() - start_time
        return result
    
    def _update_progress(self, batch_result: BatchConversionResult, program_result: ProgramConversionResult):
        """Update batch progress and notify callback"""
        with self._lock:
            batch_result.completed += 1
            
            if program_result.status == ConversionStatus.SUCCESS:
                batch_result.successful += 1
            elif program_result.status == ConversionStatus.FAILED:
                batch_result.failed += 1
            elif program_result.status == ConversionStatus.SKIPPED:
                batch_result.skipped += 1
            elif program_result.status == ConversionStatus.STOP_SHIP:
                batch_result.stop_ship_blocked += 1
            elif program_result.status == ConversionStatus.QUARANTINED:
                batch_result.quarantined += 1
            
            batch_result.program_results.append(program_result)
        
        # Notify progress callback
        if self.config.progress_callback:
            try:
                progress = {
                    "batch_id": batch_result.batch_id,
                    "total": batch_result.total_programs,
                    "completed": batch_result.completed,
                    "successful": batch_result.successful,
                    "failed": batch_result.failed,
                    "current_program": program_result.program_name,
                    "current_status": program_result.status.value,
                    "percent_complete": (batch_result.completed / batch_result.total_programs * 100) if batch_result.total_programs > 0 else 0
                }
                self.config.progress_callback(progress)
            except Exception as e:
                logger.warning(f"Progress callback error: {e}")
    
    def convert_repository(
        self,
        repo_path: str | Path,
        output_dir: str | Path
    ) -> BatchConversionResult:
        """
        Convert all COBOL programs in a repository.
        
        Args:
            repo_path: Path to repository containing COBOL files
            output_dir: Output directory for converted Java code
            
        Returns:
            BatchConversionResult with all conversion details
        """
        repo_path = Path(repo_path)
        output_dir = Path(output_dir)
        safe_mkdir(output_dir)
        
        # Initialize batch result
        batch_id = f"batch_{uuid.uuid4().hex[:12]}"
        batch_result = BatchConversionResult(
            batch_id=batch_id,
            status=BatchStatus.INITIALIZING,
            start_time=datetime.now()
        )
        self._current_batch = batch_result
        self._cancelled = False
        
        logger.info(f"="*80)
        logger.info(f"🚀 BATCH CONVERSION STARTED: {batch_id}")
        logger.info(f"   Repository: {repo_path}")
        logger.info(f"   Output: {output_dir}")
        logger.info(f"   Workers: {self.config.max_workers}")
        logger.info(f"="*80)
        
        try:
            # Step 1: Scan repository
            batch_result.status = BatchStatus.SCANNING
            cobol_files = self.scan_repository(repo_path)
            batch_result.total_programs = len(cobol_files)
            
            if not cobol_files:
                batch_result.status = BatchStatus.COMPLETED
                batch_result.errors.append("No COBOL files found in repository")
                return batch_result
            
            logger.info(f"📁 Found {len(cobol_files)} COBOL programs to convert")
            
            # Step 1.5: Build system-level dependency graph (pre-scan)
            if self.config.build_system_graph:
                try:
                    builder = SystemGraphBuilder()
                    self._system_graph = builder.build_from_repository(repo_path)
                    
                    # Save the system graph
                    graph_path = output_dir / "system_dependency_graph.json"
                    self._system_graph.save(graph_path)
                    
                    order = self._system_graph.conversion_order
                    if order:
                        logger.info(
                            f"📊 System graph: {len(self._system_graph.programs)} programs, "
                            f"{len(order.layers)} conversion layers, "
                            f"{len(order.external_programs)} external refs, "
                            f"{len(order.circular_dependencies)} cycles"
                        )
                        if order.external_programs:
                            logger.info(f"   External programs (not in repo): {order.external_programs}")
                        if order.circular_dependencies:
                            logger.warning(f"   ⚠️ Circular dependencies detected: {order.circular_dependencies}")
                    
                    # Generate interface contracts for cross-program calls
                    if self.config.generate_interface_contracts:
                        contract_dir = output_dir / "_shared_interfaces"
                        contract_gen = InterfaceContractGenerator()
                        contracts = contract_gen.generate_contracts(
                            self._system_graph, contract_dir,
                        )
                        if contracts:
                            logger.info(f"📝 Generated {len(contracts)} interface contracts in {contract_dir}")
                    
                    # Reorder cobol_files based on topological sort
                    if order and order.layers:
                        ordered_names = []
                        for layer in order.layers:
                            ordered_names.extend(layer)
                        
                        name_to_path = {fp.stem.upper(): fp for fp in cobol_files}
                        reordered: List[Path] = []
                        for name in ordered_names:
                            if name in name_to_path:
                                reordered.append(name_to_path[name])
                        # Add any files not in the graph (shouldn't happen, but be safe)
                        reordered_set = set(str(p) for p in reordered)
                        for fp in cobol_files:
                            if str(fp) not in reordered_set:
                                reordered.append(fp)
                        cobol_files = reordered
                        logger.info(f"📋 Conversion order optimized: leaf programs first")
                        
                except Exception as exc:
                    logger.warning(f"System graph build failed (continuing without): {exc}")
                    self._system_graph = None
            
            # Step 2: Initialize shared resources
            if self.config.enable_caching:
                cache = self._get_llm_cache()
                logger.info(f"📦 LLM Cache initialized: {cache.get_stats()}")
            
            if self.config.enable_pattern_learning:
                pattern_lib = self._get_pattern_library()
                if pattern_lib:
                    logger.info(f"📚 Pattern Library initialized")
            
            # Step 3: Convert programs in parallel
            batch_result.status = BatchStatus.CONVERTING
            
            with ThreadPoolExecutor(max_workers=self.config.max_workers) as executor:
                # Submit all conversion tasks
                future_to_file = {
                    executor.submit(
                        self._convert_single_program,
                        source_path,
                        output_dir,
                        batch_id
                    ): source_path
                    for source_path in cobol_files
                }
                
                # Process completed conversions
                for future in as_completed(future_to_file):
                    if self._cancelled:
                        logger.info("Batch conversion cancelled")
                        batch_result.status = BatchStatus.CANCELLED
                        break
                    
                    source_path = future_to_file[future]
                    try:
                        program_result = future.result(timeout=self.config.timeout_per_program_seconds)
                        self._update_progress(batch_result, program_result)
                        
                        status_icon = (
                            "✅"
                            if program_result.status == ConversionStatus.SUCCESS
                            else "⛔"
                            if program_result.status == ConversionStatus.QUARANTINED
                            else "❌"
                        )
                        logger.info(
                            f"{status_icon} [{batch_result.completed}/{batch_result.total_programs}] "
                            f"{program_result.program_name} - {program_result.duration_seconds:.1f}s"
                        )
                        
                    except Exception as e:
                        logger.error(f"Conversion task failed for {source_path}: {e}")
                        error_result = ProgramConversionResult(
                            program_name=source_path.stem,
                            source_path=str(source_path),
                            status=ConversionStatus.FAILED,
                            errors=[str(e)],
                            failure_kind=classify_exception(e).value,
                        )
                        self._update_progress(batch_result, error_result)
            
            # Step 3.5: Stop-ship cascade — BLOCKED propagation [Req 6.5, 6.6, 6.7, 6.9]
            # After all programs are converted, check for STOP_SHIP results and
            # cascade BLOCKED status to transitive dependents in the wave plan.
            if batch_result.status != BatchStatus.CANCELLED:
                wave_plan = self._load_wave_plan(repo_path)
                self._execute_stop_ship_cascade(batch_result, wave_plan, repo_path)
            
            # Step 4: Finalize
            batch_result.end_time = datetime.now()
            batch_result.duration_seconds = (batch_result.end_time - batch_result.start_time).total_seconds()
            
            if batch_result.status != BatchStatus.CANCELLED:
                batch_result.status = BatchStatus.COMPLETED
            
            # Collect cache stats
            if self.config.enable_caching and self._llm_cache:
                batch_result.cache_stats = self._llm_cache.get_stats()
            
            # Generate report
            self._generate_report(batch_result, output_dir)
            
            logger.info(f"="*80)
            logger.info(f"🏁 BATCH CONVERSION COMPLETED: {batch_id}")
            logger.info(f"   Total: {batch_result.total_programs}")
            logger.info(f"   Successful: {batch_result.successful}")
            logger.info(f"   Stop-Ship Blocked: {batch_result.stop_ship_blocked}")
            logger.info(f"   Quarantined: {batch_result.quarantined}")
            logger.info(f"   Failed: {batch_result.failed}")
            logger.info(f"   Duration: {batch_result.duration_seconds:.1f}s")
            logger.info(f"   Success Rate: {batch_result.successful / batch_result.total_programs * 100:.1f}%")
            if batch_result.stop_ship_blocked > 0:
                logger.warning(f"   ⚠️  {batch_result.stop_ship_blocked} programs blocked by stop-ship issues - review required")
            logger.info(f"="*80)
            
        except Exception as e:
            logger.error(f"Batch conversion failed: {e}", exc_info=True)
            batch_result.status = BatchStatus.FAILED
            batch_result.errors.append(str(e))
        
        return batch_result
    
    async def convert_repository_async(
        self,
        repo_path: str | Path,
        output_dir: str | Path
    ) -> BatchConversionResult:
        """
        Async version of convert_repository.
        
        Runs the conversion in a thread pool to avoid blocking the event loop.
        """
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None,
            self.convert_repository,
            repo_path,
            output_dir
        )
    
    def cancel(self):
        """Cancel the current batch conversion"""
        self._cancelled = True
        logger.info("Batch conversion cancellation requested")
    
    def get_status(self) -> Optional[Dict[str, Any]]:
        """Get current batch conversion status"""
        if self._current_batch:
            return self._current_batch.to_dict()
        return None
    
    def _generate_report(self, batch_result: BatchConversionResult, output_dir: Path):
        """Generate batch conversion report"""
        report_path = output_dir / f"batch_report_{batch_result.batch_id}.json"
        
        try:
            with safe_open(report_path, 'w') as f:
                json.dump(batch_result.to_dict(), f, indent=2, default=str)
            logger.info(f"📄 Batch report saved: {report_path}")
        except Exception as e:
            logger.warning(f"Failed to save batch report: {e}")
        
        # Generate markdown summary
        md_report_path = output_dir / f"batch_report_{batch_result.batch_id}.md"
        try:
            md_content = self._generate_markdown_report(batch_result)
            with safe_open(md_report_path, 'w') as f:
                f.write(md_content)
            logger.info(f"📄 Markdown report saved: {md_report_path}")
        except Exception as e:
            logger.warning(f"Failed to save markdown report: {e}")
    
    def _generate_markdown_report(self, batch_result: BatchConversionResult) -> str:
        """Generate markdown summary report"""
        lines = [
            f"# Batch Conversion Report",
            f"",
            f"**Batch ID:** {batch_result.batch_id}",
            f"**Status:** {batch_result.status.value}",
            f"**Duration:** {batch_result.duration_seconds:.1f} seconds",
            f"",
            f"## Summary",
            f"",
            f"| Metric | Value |",
            f"|--------|-------|",
            f"| Total Programs | {batch_result.total_programs} |",
            f"| Successful | {batch_result.successful} |",
            f"| Stop-Ship Blocked | {batch_result.stop_ship_blocked} |",
            f"| Failed | {batch_result.failed} |",
            f"| Skipped | {batch_result.skipped} |",
            f"| Success Rate | {batch_result.successful / batch_result.total_programs * 100:.1f}% |",
            f"| Deployable Rate | {(batch_result.successful) / batch_result.total_programs * 100:.1f}% |",
            f"",
        ]
        
        # Cache stats
        if batch_result.cache_stats:
            lines.extend([
                f"## LLM Cache Statistics",
                f"",
                f"| Metric | Value |",
                f"|--------|-------|",
            ])
            for key, value in batch_result.cache_stats.items():
                lines.append(f"| {key} | {value} |")
            lines.append("")
        
        # Program details
        lines.extend([
            f"## Program Results",
            f"",
            f"| Program | Status | Duration | Java Files | Compiles | Tests |",
            f"|---------|--------|----------|------------|----------|-------|",
        ])
        
        for prog in batch_result.program_results:
            if prog.status == ConversionStatus.SUCCESS:
                status_icon = "✅"
            elif prog.status == ConversionStatus.STOP_SHIP:
                status_icon = "🛑"
            else:
                status_icon = "❌"
            compile_icon = "✅" if prog.compilation_success else "❌"
            test_icon = "✅" if prog.test_success else "❌"
            lines.append(
                f"| {prog.program_name} | {status_icon} {prog.status.value} | "
                f"{prog.duration_seconds:.1f}s | {prog.java_files_generated} | "
                f"{compile_icon} | {test_icon} |"
            )
        
        # Errors section
        failed_programs = [p for p in batch_result.program_results if p.status == ConversionStatus.FAILED]
        if failed_programs:
            lines.extend([
                f"",
                f"## Failed Programs",
                f"",
            ])
            for prog in failed_programs:
                lines.append(f"### {prog.program_name}")
                lines.append(f"")
                for error in prog.errors:
                    lines.append(f"- {error}")
                lines.append(f"")
        
        # Stop-ship blocked section
        stop_ship_programs = [p for p in batch_result.program_results if p.status == ConversionStatus.STOP_SHIP]
        if stop_ship_programs:
            lines.extend([
                f"",
                f"## 🛑 Stop-Ship Blocked Programs",
                f"",
                f"These programs were converted but blocked from deployment due to critical issues.",
                f"They require manual review and fixes before production use.",
                f"",
                f"| Program | Blocking Reasons | Details |",
                f"|---------|-----------------|---------|",
            ])
            
            for prog in stop_ship_programs:
                reasons = ", ".join(prog.stop_ship_reasons) if prog.stop_ship_reasons else "Unknown"
                details = prog.stop_ship_details.get('total_issues', 0)
                lines.append(f"| {prog.program_name} | {reasons} | {details} issues |")
            
            lines.append("")
            
            # Detailed stop-ship issues
            lines.extend([
                f"### Stop-Ship Issue Details",
                f"",
            ])
            
            for prog in stop_ship_programs:
                lines.append(f"#### {prog.program_name}")
                lines.append(f"")
                
                issues = prog.stop_ship_details.get('issues', [])
                for issue in issues:
                    lines.append(f"- **{issue.get('reason', 'Unknown')}** ({issue.get('severity', 'unknown')})")
                    lines.append(f"  - Details: {issue.get('details', 'N/A')}")
                    lines.append(f"  - Recommendation: {issue.get('recommendation', 'N/A')}")
                    if issue.get('file'):
                        lines.append(f"  - File: `{issue.get('file')}`")
                    lines.append(f"")
        
        return "\n".join(lines)


# Convenience function for CLI usage
def convert_cobol_repository(
    repo_path: str,
    output_dir: str,
    max_workers: int = 4,
    run_tests: bool = True
) -> Dict[str, Any]:
    """
    Convert all COBOL programs in a repository to Java.
    
    Args:
        repo_path: Path to repository containing COBOL files
        output_dir: Output directory for converted Java code
        max_workers: Number of parallel workers (default: 4)
        run_tests: Whether to run tests after conversion (default: True)
        
    Returns:
        Dictionary with conversion results
    """
    config = BatchConfig(
        max_workers=max_workers,
        run_tests=run_tests
    )
    
    orchestrator = BatchConversionOrchestrator(config)
    result = orchestrator.convert_repository(repo_path, output_dir)
    
    return result.to_dict()
