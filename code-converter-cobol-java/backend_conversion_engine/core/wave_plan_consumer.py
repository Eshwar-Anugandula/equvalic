"""
Wave Plan Consumer — Bridge between Analysis Engine's Wave Planner and Conversion Engine.

Reads wave_plan.json produced by the analysis engine's WavePlannerService,
extracts programs for a given wave, feeds them to the BatchConversionOrchestrator,
and updates conversion statuses back to wave_plan.json after each program completes.

Flow:
    Analysis Engine (wave_planner_service.py)
      -> generates wave_plan.json with ordered waves + program statuses

    Conversion Engine (this module)
      -> reads wave_plan.json
      -> extracts programs for wave N (status=NOT_STARTED)
      -> batch_conversion_orchestrator converts them in parallel
      -> updates conversion_status to CONVERTED/FAILED in wave_plan.json
      -> analysis engine dashboard reflects progress in real-time
"""

from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from filelock import FileLock, Timeout

from utils.path_utils import safe_mkdir, safe_open
from shared.path_resolver import PathResolver
from shared.platform_config import PlatformConfig
from api.app import emit_event
from core.consistency_agent import ConsistencyAgent
from core.consolidated_architecture import build_consolidated_architecture
from core.runtime_policy import RuntimePolicy, load_runtime_policy

logger = logging.getLogger(__name__)

# Module-level config from PlatformConfig
_cfg = PlatformConfig.load()
_MAX_RETRIES = _cfg.get("retry.max_attempts", 2)
_BASE_DELAY = _cfg.get("retry.base_delay_seconds", 1.0)

# Exponential backoff delays for file-lock retries — HLD v7.0 spec [Req 6.3, 6.4]
LOCK_BACKOFF_DELAYS = [1, 2, 4]  # seconds

# Legacy: when wave_plan lacks ``requires_ir`` / ``conversion_mode`` (older analysis output).
WAVE_SKIP_EXECUTION_ENVS = frozenset({"UTILITY", "JCL", "COPYBOOK"})

# conversion_mode values that never use standalone batch_<NAME>/IR wave conversion
_SKIP_CONVERSION_MODES = frozenset({"utility", "jcl_dialect", "copybook_inline"})


def _skip_standalone_cobol_ir_wave(meta: Dict[str, Any]) -> bool:
    """
    True if this wave plan entry must not be sent through PathResolver + run_conversion
    as a COBOL program (see architecture/conversion-engine-hld.md §5–6).
    """
    if meta.get("requires_ir") is False:
        return True
    mode = (meta.get("conversion_mode") or "").strip().lower()
    if mode in _SKIP_CONVERSION_MODES:
        return True
    env = (meta.get("execution_env") or "").upper()
    return env in WAVE_SKIP_EXECUTION_ENVS


def _program_names_through_wave(wave_plan: dict, through_wave_id: str) -> List[str]:
    """Extract program names from waves 1 through through_wave_id (inclusive)."""
    names: List[str] = []
    for wave in wave_plan.get("waves", []):
        wid = wave.get("wave_id", "")
        for prog in wave.get("programs", []):
            n = prog.get("program_name", prog.get("name", ""))
            if n and n not in names:
                names.append(n)
        if wid == through_wave_id:
            break
    return names


class WavePlanConsumer:
    """
    Consumes a wave plan from the analysis engine and drives batch conversion.

    The wave plan JSON is the single source of truth for:
    - Which programs exist and their dependency ordering (waves)
    - Current conversion status of each program
    - Effort/cost estimates per wave
    - Strangler fig bridge requirements
    """

    def __init__(self, wave_plan_path: str, artifacts_base_dir: str,
                 output_base_dir: str, config_path: Optional[str] = None,
                 project_id: Optional[str] = None):
        """
        Args:
            wave_plan_path: Path to wave_plan.json from analysis engine
            artifacts_base_dir: Base directory containing per-program analysis artifacts
            output_base_dir: Base directory for generated Java output
            config_path: Path to generation_config.yaml (optional)
            project_id: Project identifier for SSE event emission
        """
        self.wave_plan_path = Path(wave_plan_path)
        self.artifacts_base_dir = Path(artifacts_base_dir)
        self.output_base_dir = Path(output_base_dir)
        self.config_path = config_path
        self.project_id = project_id or "unknown"
        self._wave_plan: Optional[Dict[str, Any]] = None
        self._wave_plan_lock = threading.Lock()  # guards all in-memory mutations
        self._sequence_counter: int = 0  # monotonic sequence for status updates

        # Validate artifacts_base_dir contains the expected unified/ directory.
        # If the caller passed analysis/analysis/ instead of analysis/, fix it
        # once here rather than on every retry attempt.
        resolved_base = self.artifacts_base_dir
        unified_dir = resolved_base / "unified"
        if not unified_dir.is_dir():
            parent = resolved_base.parent
            if (parent / "unified").is_dir():
                logger.warning(
                    f"artifacts_base_dir '{resolved_base}' lacks unified/ — "
                    f"corrected to parent '{parent}'"
                )
                self.artifacts_base_dir = parent
            else:
                logger.warning(
                    f"unified/ directory not found under '{resolved_base}' or "
                    f"its parent '{parent}'. Conversion will fail unless the "
                    f"directory is created before convert_wave() is called."
                )

    def _discovery_settings(self) -> Dict[str, Any]:
        """Load dependency_discovery block from generation_config.yaml (optional)."""
        defaults: Dict[str, Any] = {"enabled": True, "analysis_engine_base_url": ""}
        if not self.config_path:
            return defaults
        try:
            import yaml
            with open(self.config_path, encoding="utf-8") as f:
                cfg = yaml.safe_load(f) or {}
            gen = cfg.get("generation") or {}
            return {**defaults, **(gen.get("dependency_discovery") or {})}
        except Exception as e:
            logger.warning("dependency_discovery: could not load config: %s", e)
            return defaults

    def _runtime_policy(self) -> RuntimePolicy:
        """Policy snapshot for HTTP discovery and other gated behavior."""
        if not self.config_path:
            return load_runtime_policy({})
        try:
            import yaml
            with open(self.config_path, encoding="utf-8") as f:
                cfg = yaml.safe_load(f) or {}
            return load_runtime_policy(cfg)
        except Exception as e:
            logger.warning("runtime_policy: could not load config: %s", e)
            return load_runtime_policy({})

    def _load_wave_plan_locked(self, path: str) -> dict:
        """Load wave_plan.json with FileLock coordination and exponential backoff.

        Uses the same lock file ({path}.lock) as _save_wave_plan_locked to ensure
        mutual exclusion between Analysis Engine and Conversion Engine workers.
        [Req 6.3, 6.4, 16.8]
        """
        lock = FileLock(f'{path}.lock')
        for delay in LOCK_BACKOFF_DELAYS:
            try:
                with lock.acquire(timeout=delay):
                    with open(path, 'r', encoding='utf-8') as f:
                        return json.load(f)
            except Timeout:
                logger.warning(f'Lock timeout after {delay}s, retrying...')
        raise RuntimeError(
            'wave_plan.json lock failed after 3 attempts (1s/2s/4s). '
            'Check for stale locks or abnormally slow concurrent processes.'
        )

    def _save_wave_plan_locked(self, path: str, data: dict) -> None:
        """Save wave_plan.json with FileLock coordination and exponential backoff.

        Uses the same lock file ({path}.lock) as _load_wave_plan_locked to ensure
        mutual exclusion between Analysis Engine and Conversion Engine workers.
        [Req 6.3, 6.4, 16.8]
        """
        lock = FileLock(f'{path}.lock')
        for delay in LOCK_BACKOFF_DELAYS:
            try:
                with lock.acquire(timeout=delay):
                    with safe_open(path, 'w') as f:
                        json.dump(data, f, indent=2, default=str)
                    return
            except Timeout:
                logger.warning(f'Write lock timeout after {delay}s, retrying...')
        raise RuntimeError(
            'Failed to acquire wave_plan.json write lock after 3 attempts (1s/2s/4s). '
            'Check for stale locks or abnormally slow concurrent processes.'
        )

    def load_wave_plan(self) -> Dict[str, Any]:
        """Load and validate the wave plan JSON."""
        if not self.wave_plan_path.exists():
            raise FileNotFoundError(f"Wave plan not found: {self.wave_plan_path}")

        self._wave_plan = self._load_wave_plan_locked(str(self.wave_plan_path))

        metadata = self._wave_plan.get('metadata', {})
        waves = self._wave_plan.get('waves', [])
        statuses = self._wave_plan.get('conversion_statuses', {})

        logger.info(
            f"Loaded wave plan: {metadata.get('total_programs', '?')} programs, "
            f"{len(waves)} waves, project={metadata.get('project_id', '?')}"
        )
        return self._wave_plan

    def get_wave_programs(self, wave_id: str,
                          status_filter: Optional[str] = "NOT_STARTED") -> List[Dict[str, Any]]:
        """
        Get programs for a specific wave, optionally filtered by conversion status.

        Args:
            wave_id: Wave identifier (e.g., "wave_1", "wave_2")
            status_filter: Only return programs with this status (None = all)

        Returns:
            List of program dicts with name, metrics, and status
        """
        if not self._wave_plan:
            self.load_wave_plan()

        statuses = self._wave_plan.get('conversion_statuses', {})

        for wave in self._wave_plan.get('waves', []):
            if wave.get('wave_id') == wave_id:
                programs = []
                for prog in wave.get('programs', []):
                    prog_name = prog.get('name', prog) if isinstance(prog, dict) else prog
                    prog_status = statuses.get(prog_name, {}).get('status', 'NOT_STARTED')

                    if status_filter and prog_status != status_filter:
                        continue

                    programs.append({
                        'name': prog_name,
                        'status': prog_status,
                        'metrics': prog if isinstance(prog, dict) else {},
                    })
                return programs

        raise ValueError(f"Wave '{wave_id}' not found in wave plan")

    def list_waves(self) -> List[Dict[str, Any]]:
        """List all waves with summary info."""
        if not self._wave_plan:
            self.load_wave_plan()

        result = []
        statuses = self._wave_plan.get('conversion_statuses', {})

        for wave in self._wave_plan.get('waves', []):
            wave_id = wave.get('wave_id', '')
            programs = wave.get('programs', [])
            prog_names = [
                p.get('name', p) if isinstance(p, dict) else p
                for p in programs
            ]

            status_counts = {}
            for name in prog_names:
                s = statuses.get(name, {}).get('status', 'NOT_STARTED')
                status_counts[s] = status_counts.get(s, 0) + 1

            result.append({
                'wave_id': wave_id,
                'program_count': len(prog_names),
                'status_counts': status_counts,
                'metrics': wave.get('metrics', {}),
            })
        return result

    def convert_wave(self, wave_id: str, max_workers: int = 4,
                     dry_run: bool = False,
                     from_convert_all: bool = False) -> Dict[str, Any]:
        """
        Convert all NOT_STARTED programs in a wave.

        Each program's pre-analyzed artifacts directory is fed to the
        ConversionEngine (via run_conversion) directly.  Programs within
        a wave are converted in parallel using a thread pool.

        Emits SSE events for program_start, program_complete, and wave_summary.

        Args:
            wave_id: Wave to convert
            max_workers: Parallel worker count
            dry_run: If True, list programs without converting

        Returns:
            Conversion result summary
        """
        programs = self.get_wave_programs(wave_id, status_filter="NOT_STARTED")

        if not programs:
            logger.info(f"No NOT_STARTED programs in {wave_id}")
            return {
                'success': True,
                'wave_id': wave_id,
                'programs_converted': 0,
                'message': 'No programs to convert (all already processed)',
            }

        prog_names = [p['name'] for p in programs]
        logger.info(f"Wave {wave_id}: {len(prog_names)} programs to convert: {prog_names}")
        logger.info(
            f"Artifacts base dir: {self.artifacts_base_dir} "
            f"(exists={self.artifacts_base_dir.exists()}, "
            f"is_dir={self.artifacts_base_dir.is_dir() if self.artifacts_base_dir.exists() else 'N/A'})"
        )

        if dry_run:
            return {
                'success': True,
                'wave_id': wave_id,
                'dry_run': True,
                'programs': prog_names,
                'count': len(prog_names),
            }

        # Build a lookup of program metadata from the wave plan to identify
        # copybooks, JCL, and other non-convertible program types.
        program_meta: Dict[str, Dict[str, Any]] = {}
        for wave in self._wave_plan.get('waves', []):
            for prog in wave.get('programs', []):
                if isinstance(prog, dict):
                    pname = prog.get('program_name') or prog.get('name', '')
                    if pname:
                        program_meta[pname] = prog

        # Skip types without a standalone COBOL IR wave path (UTILITY, JCL job nodes,
        # COPYBOOK-only graph nodes). JCL Spring Batch output is wired via dialect
        # inside COBOL IR or a future dedicated wave — not via batch_<STEP>/IR.json.
        # Copybook data is inlined into dependent programs during analysis.
        # See architecture/conversion-engine-hld.md §4–6.

        # Mark programs as IN_FLIGHT (only convertible ones)
        skipped_names: List[str] = []
        convertible_names: List[str] = []
        for name in prog_names:
            meta = program_meta.get(name, {})
            env = meta.get('execution_env', '').upper()
            if _skip_standalone_cobol_ir_wave(meta):
                logger.info(
                    f"Skipping {name} (execution_env={env}, requires_ir={meta.get('requires_ir')}, "
                    f"conversion_mode={meta.get('conversion_mode')!r} — no standalone COBOL IR wave)"
                )
                self._update_status(
                    name,
                    'SKIPPED',
                    f"No standalone COBOL IR wave path (execution_env={env}, "
                    f"conversion_mode={meta.get('conversion_mode')!r}); "
                    f"see conversion-engine-hld.md §4–6.",
                )
                skipped_names.append(name)
            else:
                convertible_names.append(name)
                self._update_status(name, 'IN_FLIGHT')

        # Resolve artifact directories for convertible programs using PathResolver
        program_artifacts: Dict[str, str] = {}  # name -> artifacts_dir
        disc_cfg = self._discovery_settings()
        graph_pool: Optional[Dict[str, Any]] = None
        if disc_cfg.get("enabled", True):
            from core.dependency_discovery import (
                fetch_dependency_graph_http,
                load_local_dependency_graph,
                resolve_missing_batch_program,
            )

            graph_pool = load_local_dependency_graph(self.artifacts_base_dir)
            base_url = (disc_cfg.get("analysis_engine_base_url") or "").strip()
            _pol = self._runtime_policy()
            _allow_http, http_reason = _pol.allows_http_dependency_graph()
            if not graph_pool and base_url and _allow_http:
                graph_pool = fetch_dependency_graph_http(base_url, self.project_id)
            elif not graph_pool and base_url and not _allow_http:
                logger.info(
                    "Skipping Analysis Engine dependency-graph HTTP fetch: %s",
                    http_reason,
                )

        for name in convertible_names:
            try:
                program_dir = PathResolver.resolve_program_dir(self.artifacts_base_dir, name)
                if program_dir.exists():
                    program_artifacts[name] = str(program_dir)
                else:
                    tried_path = str(program_dir)
                    logger.error(
                        f"Artifacts directory does not exist for {name}: {tried_path}"
                    )
                    if disc_cfg.get("enabled", True):
                        dr = resolve_missing_batch_program(
                            self.artifacts_base_dir, name, graph_pool
                        )
                        if dr.resolved and dr.alternate_batch_dir is not None:
                            program_artifacts[name] = str(dr.alternate_batch_dir)
                            logger.info(
                                f"Dependency discovery resolved {name}: {dr.message}"
                            )
                            continue
                        msg = (
                            f"PathResolver resolved to non-existent directory: {tried_path}. "
                            f"{dr.message}"
                        )
                        if dr.suggestion:
                            msg += f" Suggestion: {dr.suggestion}"
                        if dr.related_programs:
                            msg += (
                                f" Related programs (graph): "
                                f"{', '.join(dr.related_programs)}."
                            )
                        self._update_status(name, "NEEDS_ANALYSIS", msg)
                    else:
                        self._update_status(
                            name,
                            "BLOCKED",
                            f"PathResolver resolved to non-existent directory: {tried_path}",
                        )
            except Exception as e:
                logger.error(
                    f"PathResolver failed for {name}: {e}. "
                    f"artifacts_base_dir={self.artifacts_base_dir}"
                )
                self._update_status(
                    name, 'BLOCKED',
                    f"PathResolver error: {e} (base={self.artifacts_base_dir})"
                )

        if not program_artifacts:
            self._save_wave_plan()
            if skipped_names and not convertible_names:
                return {
                    'success': True,
                    'wave_id': wave_id,
                    'programs_converted': 0,
                    'programs_skipped': len(skipped_names),
                    'skipped_programs': skipped_names,
                    'message': (
                        f'All {len(skipped_names)} programs in this wave are utility/JCL/copybook types '
                        f'with no standalone COBOL IR conversion path and were skipped.'
                    ),
                }
            return {
                'success': False,
                'wave_id': wave_id,
                'programs_skipped': len(skipped_names),
                'error': 'No valid artifact directories found for any convertible program',
            }

        # Output directory: single repo at output_base_dir/repo (wave-level)
        wave_output = Path(self.output_base_dir) / "repo"
        # Scope: programs from waves 1..current when from convert_all; else this wave only.
        # Exclude types without per-program IR modules (see WAVE_SKIP_EXECUTION_ENVS).
        if from_convert_all:
            all_through = _program_names_through_wave(
                self._wave_plan, wave_id
            )
            base_scope = all_through
        else:
            base_scope = prog_names
        scope_programs = [
            p for p in base_scope
            if not _skip_standalone_cobol_ir_wave(program_meta.get(p, {}))
        ]
        consolidated_arch = build_consolidated_architecture(
            self.artifacts_base_dir, scope_programs,
            output_dir=wave_output,
        )

        safe_mkdir(wave_output)

        # ── Phase A: Shared module generation (once per wave) ──
        # Generate shared-module with ALL convertible programs' IRs loaded.
        # This ensures ProgramContext DTOs, entities, and repositories are
        # created for ALL programs before any per-program run starts.
        from core.shared_module_generator import (
            run_shared_module_generation,
            is_shared_module_frozen,
        )
        if not is_shared_module_frozen(str(wave_output)):
            logger.info(
                "[Phase A] Generating shared module for %d programs: %s",
                len(scope_programs), scope_programs,
            )
            shared_manifest = run_shared_module_generation(
                artifacts_dir=str(self.artifacts_base_dir),
                output_dir=str(wave_output),
                config_path=self.config_path,
                all_program_names=scope_programs,
                consolidated_architecture=consolidated_arch,
            )
            if shared_manifest.get("error"):
                logger.error("[Phase A] Shared module generation failed: %s", shared_manifest["error"])
                for pname in prog_names:
                    self._update_status(pname, 'FAILED', f"Phase A (shared module) failed: {shared_manifest['error'][:200]}")
                return {
                    'success': False,
                    'wave_id': wave_id,
                    'programs_converted': 0,
                    'programs_failed': len(prog_names),
                    'programs_skipped': len(skipped_names),
                    'total_duration_seconds': 0,
                    'output_dir': str(wave_output),
                    'maven_compile_ok': None,
                    'phase_a_error': shared_manifest["error"],
                }
            else:
                logger.info(
                    "[Phase A] Shared module complete: %d files, %d contexts",
                    shared_manifest.get("files_written", 0),
                    len(shared_manifest.get("context_classes", [])),
                )
        else:
            logger.info("[Phase A] Shared module already frozen, skipping")

        # ── Phase B: Per-program conversion ──
        start_time = time.time()
        converted = 0
        failed = 0
        converted_names: List[str] = []
        mvn_ok_flags: List[bool] = []

        def _convert_one(name: str, art_dir: str) -> Dict[str, Any]:
            """Convert a single program using the ConversionEngine with retry."""
            emit_event(self.project_id, {
                "event_type": "program_start",
                "program": name,
                "wave_id": wave_id,
                "status": "IN_PROGRESS",
            })
            prog_start = time.monotonic()

            result = self._convert_program_with_retry(
                name, wave_id, art_dir, wave_output,
                consolidated_architecture=consolidated_arch,
            )

            duration = round(time.monotonic() - prog_start, 2)
            emit_event(self.project_id, {
                "event_type": "program_complete",
                "program": name,
                "wave_id": wave_id,
                "status": result["status"],
                "duration_seconds": duration,
                "error": result.get("error"),
            })
            return result

        # Sequential conversion to avoid concurrent writes to same repo
        for name, art_dir in program_artifacts.items():
            result = _convert_one(name, art_dir)
            if result['status'] == 'converted':
                mc = (result.get('summary') or {}).get('maven_compile_ok')
                if mc is not None:
                    mvn_ok_flags.append(bool(mc))
                # Install the converted module to local ~/.m2 so downstream
                # waves can resolve it as a JAR dependency.
                install_ok, install_reason = self._install_module_to_local_m2(
                    wave_output, result['name']
                )
                self._record_module_install_status(
                    result['name'], install_ok, install_reason
                )
                if result.get('summary') is not None:
                    result['summary']['module_install_ok'] = install_ok
                    result['summary']['module_install_reason'] = install_reason
                if not install_ok:
                    failure_reason = (
                        f"Module install failed for {result['name']}: {install_reason}"
                    )
                    self._update_status(result['name'], 'FAILED', failure_reason)
                    result['status'] = 'failed'
                    result['error'] = failure_reason
                    mvn_ok_flags.append(False)
                    failed += 1
                    logger.error(f"[WaveRunner] {result['name']} failed: {failure_reason}")
                    continue
                converted += 1
                converted_names.append(result['name'])
                logger.info(f"✅ {result['name']} converted")
            else:
                mc = (result.get('summary') or {}).get('maven_compile_ok')
                if mc is False:
                    mvn_ok_flags.append(False)
                failed += 1
                logger.error(f"❌ {result['name']} failed: {result.get('error', '')[:200]}")

        # --- Post-wave: Consistency Agent ---
        try:
            consistency_cfg = {}
            if self.config_path:
                import yaml
                with open(self.config_path, 'r', encoding='utf-8') as f:
                    gen_config = yaml.safe_load(f) or {}
                consistency_cfg = gen_config.get('generation', {}).get('consistency_agent', {})

            if consistency_cfg.get('enabled', False) and converted > 0:
                wave_programs = [{'name': name} for name in converted_names]
                compile_fn = None
                agent = ConsistencyAgent(
                    config=consistency_cfg,
                    wave_plan=self._wave_plan,
                    llm_client=None,  # structural scans only; LLM patches disabled
                    compile_fn=compile_fn,
                )
                if agent.llm_client is None:
                    logger.info("ConsistencyAgent running without LLM client — "
                                "structural scans enabled, LLM-based patches disabled")
                report = agent.scan_wave(wave_programs, str(wave_output))
                findings_count = len(report.findings) if report.findings else 0
                patches_count = report.patches_applied if hasattr(report, 'patches_applied') else 0
                logger.info(
                    f"ConsistencyAgent wave {wave_id}: "
                    f"{findings_count} finding(s), {patches_count} patch(es) applied"
                )
        except Exception:
            logger.warning(
                f"ConsistencyAgent failed for wave {wave_id}, continuing without consistency scan",
                exc_info=True,
            )

        # Save updated wave plan
        self._save_wave_plan()

        duration = time.time() - start_time

        # Emit wave_summary SSE event
        emit_event(self.project_id, {
            "event_type": "wave_summary",
            "wave_id": wave_id,
            "total": len(prog_names),
            "converted": converted,
            "failed": failed,
            "skipped": len(skipped_names),
        })

        wave_maven_ok: Optional[bool]
        if converted == 0:
            wave_maven_ok = None
        elif not mvn_ok_flags:
            wave_maven_ok = None
        else:
            wave_maven_ok = all(mvn_ok_flags)

        summary = {
            'success': failed == 0,
            'wave_id': wave_id,
            'programs_converted': converted,
            'programs_failed': failed,
            'programs_skipped': len(skipped_names),
            'total_duration_seconds': round(duration, 2),
            'output_dir': str(wave_output),
            'maven_compile_ok': wave_maven_ok,
        }
        if skipped_names:
            summary['skipped_programs'] = skipped_names
        logger.info(f"Wave {wave_id} complete: {converted} converted, {failed} failed, {len(skipped_names)} skipped")
        return summary

    def convert_all_waves(self, max_workers: int = 4,
                          stop_on_wave_failure: bool = True,
                          strict_compile: bool = False) -> Dict[str, Any]:
        """
        Convert all waves sequentially (wave 1 -> wave 2 -> ...).

        Args:
            max_workers: Parallel workers per wave
            stop_on_wave_failure: Stop if any wave has failures
            strict_compile: When True, ``success`` is False if any wave reports
                ``maven_compile_ok`` is False (ISSUE-12).

        Returns:
            Overall conversion summary
        """
        waves = self.list_waves()
        results = []
        total_converted = 0
        total_failed = 0
        total_skipped = 0
        maven_flags: List[bool] = []

        for wave_info in waves:
            wave_id = wave_info['wave_id']
            not_started = wave_info['status_counts'].get('NOT_STARTED', 0)

            if not_started == 0:
                logger.info(f"Skipping {wave_id} (no NOT_STARTED programs)")
                continue

            logger.info(f"Starting {wave_id} ({not_started} programs)...")
            wave_result = self.convert_wave(
                wave_id,
                max_workers=max_workers,
                from_convert_all=True,
            )
            results.append(wave_result)

            total_converted += wave_result.get('programs_converted', 0)
            total_failed += wave_result.get('programs_failed', 0)
            total_skipped += wave_result.get('programs_skipped', 0)
            if wave_result.get('programs_converted', 0) > 0:
                mc = wave_result.get('maven_compile_ok')
                if mc is not None:
                    maven_flags.append(bool(mc))

            if stop_on_wave_failure and wave_result.get('programs_failed', 0) > 0:
                logger.warning(f"Stopping after {wave_id} due to failures")
                break

        overall_maven: Optional[bool] = None
        if maven_flags:
            overall_maven = all(maven_flags)

        job_ok = total_failed == 0
        if strict_compile and overall_maven is False:
            job_ok = False

        return {
            'success': job_ok,
            'waves_processed': len(results),
            'total_converted': total_converted,
            'total_failed': total_failed,
            'total_skipped': total_skipped,
            'maven_compile_ok': overall_maven,
            'strict_compile': strict_compile,
            'wave_results': results,
        }

    @staticmethod
    def _get_summary_failure_reason(
        program_name: str,
        summary: Optional[Dict[str, Any]],
    ) -> Optional[str]:
        """Return a failure reason for advisory pipeline failures surfaced in the summary."""
        if not summary:
            return None

        if summary.get('maven_compile_ok') is False:
            return f"Gate D Maven compile failed for {program_name}"

        compilation_report = summary.get('compilation_report') or {}
        phase2 = compilation_report.get('phase2') or {}
        if phase2.get('enabled') and phase2.get('success') is False:
            return f"Repository-level compilation failed for {program_name}"

        per_program = (compilation_report.get('programs') or {}).get(program_name) or {}
        if per_program.get('compilation_status') == 'FAIL':
            return f"Compilation report failed for {program_name}"

        test_result = summary.get('test_result') or {}
        if test_result.get('success') is False:
            return (
                f"Gate E tests failed for {program_name} "
                f"(return_code={test_result.get('return_code')})"
            )

        return None

    def _convert_program_with_retry(
        self,
        program_name: str,
        wave_id: str,
        art_dir: str,
        wave_output: Path,
        consolidated_architecture: Optional[Dict[str, Any]] = None,
    ) -> dict:
        """Retry loop with exponential backoff. [Req 5]"""
        from core.runner import run_conversion

        # Consolidated: output to repo root; else per-program subdir
        if consolidated_architecture:
            prog_output = wave_output
        else:
            prog_output = wave_output / program_name
        safe_mkdir(prog_output)

        # Validate artifacts structure once before retries (structural problems
        # never resolve themselves, so burning retry budget on them is wasteful).
        project_analysis_dir = self.artifacts_base_dir
        unified_dir = project_analysis_dir / "unified"
        manifest_file = unified_dir / "enriched_manifest.json"

        if not unified_dir.is_dir():
            error_msg = (
                f"unified/ directory not found at {project_analysis_dir}. "
                f"Contents: {[d.name for d in project_analysis_dir.iterdir()] if project_analysis_dir.exists() else 'DIR NOT FOUND'}"
            )
            self._update_status(program_name, 'FAILED', error_msg)
            return {'name': program_name, 'status': 'failed', 'error': error_msg}

        if not manifest_file.exists():
            error_msg = (
                f"enriched_manifest.json not found in {unified_dir}. "
                f"Contents: {[f.name for f in unified_dir.iterdir()] if unified_dir.exists() else 'DIR NOT FOUND'}"
            )
            self._update_status(program_name, 'FAILED', error_msg)
            return {'name': program_name, 'status': 'failed', 'error': error_msg}

        last_error = None
        for attempt in range(_MAX_RETRIES + 1):
            try:
                logger.info(
                    f"Converting {program_name} (attempt {attempt + 1}/{_MAX_RETRIES + 1}): "
                    f"artifacts_dir={project_analysis_dir}, output={prog_output}"
                )
                summary = run_conversion(
                    artifacts_dir=str(project_analysis_dir),
                    output_dir=str(prog_output),
                    config_path=self.config_path,
                    program_name=program_name,
                    consolidated_architecture=consolidated_architecture,
                )
                self._merge_compilation_status(program_name, summary.get("compilation_report"))
                failure_reason = self._get_summary_failure_reason(program_name, summary)
                if failure_reason:
                    self._update_status(program_name, 'FAILED', failure_reason)
                    return {
                        'name': program_name,
                        'status': 'failed',
                        'error': failure_reason,
                        'summary': summary,
                    }

                self._update_status(program_name, 'CONVERTED')
                return {'name': program_name, 'status': 'converted', 'summary': summary}
            except Exception as e:
                last_error = e
                logger.warning(
                    f"Conversion attempt {attempt + 1}/{_MAX_RETRIES + 1} "
                    f"failed for {program_name} in {wave_id}: {e}"
                )
                if attempt < _MAX_RETRIES:
                    delay = _BASE_DELAY * (2 ** attempt)
                    time.sleep(delay)

        error_msg = str(last_error)[:500] if last_error else 'Unknown error'
        self._update_status(program_name, 'FAILED', error_msg)
        return {'name': program_name, 'status': 'failed', 'error': error_msg}

    def _update_status(self, program_name: str, status: str,
                       blocked_reason: Optional[str] = None):
        """Update a program's conversion status in the in-memory wave plan.

        Thread-safe: all mutations are guarded by ``_wave_plan_lock``.
        The on-disk wave plan is persisted once at the end of ``convert_wave``
        via ``_save_wave_plan()``, eliminating the previous dual-write
        split-brain between in-memory and on-disk state.  [Req 9, F-08]
        """
        with self._wave_plan_lock:
            if not self._wave_plan:
                return

            timestamp = datetime.now(timezone.utc).isoformat()
            reason = (
                blocked_reason
                if status in ('BLOCKED', 'SKIPPED', 'NEEDS_ANALYSIS')
                else None
            )

            # ── 1. Update conversion_statuses dict (flat lookup) ──
            statuses = self._wave_plan.setdefault('conversion_statuses', {})
            current = statuses.get(program_name, {})
            history = current.get('history', [])
            history.append({
                'status': status,
                'timestamp': timestamp,
                'action': 'wave_plan_consumer',
            })
            statuses[program_name] = {
                'status': status,
                'updated_at': timestamp,
                'blocked_reason': reason,
                'history': history,
            }

            # ── 2. Update the nested waves[].programs[] entry ──
            self._sequence_counter += 1

            for wave in self._wave_plan.get('waves', []):
                for prog in wave.get('programs', []):
                    prog_name = prog.get('program_name', prog.get('name', ''))
                    if prog_name == program_name:
                        prog['status'] = status
                        prog['updated_at'] = timestamp
                        prog['sequence'] = self._sequence_counter
                        if blocked_reason:
                            prog['error_message'] = blocked_reason
                        if status == 'CONVERTED':
                            prog['error_message'] = None
                        return  # found — done

    def _merge_compilation_status(
        self,
        program_name: str,
        compilation_report: Optional[Dict[str, Any]],
    ) -> None:
        """Persist per-program phase1/phase2 compilation fields into the wave plan."""
        if not compilation_report:
            return
        per_program = (compilation_report.get("programs") or {}).get(program_name)
        if not per_program:
            return

        keys = (
            "compilation_status",
            "compilation_errors",
            "healing_attempts",
            "phase1_pass",
            "phase2_pass",
            "errors",
            "module_install_ok",
            "module_install_reason",
        )
        with self._wave_plan_lock:
            if not self._wave_plan:
                return

            statuses = self._wave_plan.setdefault("conversion_statuses", {})
            current = statuses.get(program_name, {})
            for key in keys:
                if key in per_program:
                    current[key] = per_program.get(key)
            statuses[program_name] = current

            for wave in self._wave_plan.get("waves", []):
                for prog in wave.get("programs", []):
                    prog_name = prog.get("program_name", prog.get("name", ""))
                    if prog_name != program_name:
                        continue
                    for key in keys:
                        if key in per_program:
                            prog[key] = per_program.get(key)
                    return

    def _record_module_install_status(
        self,
        program_name: str,
        install_ok: bool,
        install_reason: str,
    ) -> None:
        """Persist downstream module-install status for wave-to-wave diagnostics."""
        self._merge_compilation_status(
            program_name,
            {
                "programs": {
                    program_name: {
                        "module_install_ok": install_ok,
                        "module_install_reason": install_reason,
                    }
                }
            },
        )

    def _save_wave_plan(self):
        """Save the updated wave plan back to disk using locked file operation. [Req 4, 6.3]"""
        if not self._wave_plan:
            return

        try:
            self._save_wave_plan_locked(str(self.wave_plan_path), self._wave_plan)
            logger.info(f"Wave plan saved to {self.wave_plan_path}")
        except RuntimeError as e:
            logger.error(f"Failed to save wave plan (lock contention): {e}")
        except Exception as e:
            logger.error(f"Failed to save wave plan: {e}")

    @staticmethod
    def _install_module_to_local_m2(repo_root: Path, program_name: str) -> tuple[bool, str]:
        """Install a converted module to local ``~/.m2`` so downstream waves can resolve it.

        Runs ``mvn install -pl {program}-module -am -DskipTests`` from the
        reactor root.  The ``-am`` flag ensures upstream dependencies
        (shared-module, prior program modules) are also installed.
        """
        import subprocess as _sp
        from core.docker_maven import resolve_maven_command

        module_name = f"{program_name}-module"
        module_pom = repo_root / module_name / "pom.xml"
        if not module_pom.is_file():
            reason = "missing_module_pom"
            logger.warning(
                "[WaveRunner] Skipping mvn install for %s — no pom.xml",
                module_name,
            )
            return False, reason

        mvn_exe = resolve_maven_command()
        if not mvn_exe:
            reason = "maven_executable_not_found"
            logger.warning(
                "[WaveRunner] Maven executable not found — cannot install %s. "
                "Downstream waves may fail to resolve this module as a dependency.",
                module_name,
            )
            return False, reason

        cmd = [
            mvn_exe, "install",
            "-pl", module_name,
            "-am",
            "-DskipTests",
            "-q",
            "--no-transfer-progress",
        ]
        try:
            result = _sp.run(
                cmd,
                cwd=str(repo_root),
                capture_output=True,
                text=True,
                timeout=300,
            )
            if result.returncode != 0:
                reason = f"maven_install_failed_exit_{result.returncode}"
                logger.error(
                    "[WaveRunner] mvn install FAILED for %s (exit %d):\n"
                    "STDOUT: %s\nSTDERR: %s",
                    module_name,
                    result.returncode,
                    (result.stdout or "")[-500:],
                    (result.stderr or "")[-500:],
                )
                return False, reason
            logger.info("[WaveRunner] ✅ Installed %s to local m2", module_name)
            return True, "installed_to_local_m2"
        except _sp.TimeoutExpired:
            logger.warning("[WaveRunner] mvn install timed out for %s", module_name)
            return False, "maven_install_timeout"
        except Exception as exc:
            logger.warning("[WaveRunner] mvn install failed for %s: %s", module_name, exc)
            return False, "maven_install_exception"

    def reset_failed_with_cascade(self) -> dict:
        """Reset FAILED programs to PENDING + cascade BLOCKED dependents. [F-06]

        Cascade scope: a BLOCKED program is reset to PENDING only if every
        unresolved dependency was itself reset in *this* call (i.e. was FAILED
        and is now PENDING). This is a single-pass operation — it does NOT
        transitively cascade through multiple levels of BLOCKED programs.
        To cascade deeper, call this method repeatedly until the returned
        ``reset`` set is empty.
        """
        data = self._load_wave_plan_locked(str(self.wave_plan_path))

        # Collect dependency graph
        dep_graph = data.get("dependency_graph", {})  # program -> [dependencies]
        reset_programs = set()

        # Pass 1: reset FAILED -> PENDING
        for wave in data.get("waves", []):
            for prog in wave.get("programs", []):
                if prog.get("status") == "FAILED":
                    prog["status"] = "PENDING"
                    prog["error_message"] = None
                    prog_name = prog.get("program_name", prog.get("name", ""))
                    reset_programs.add(prog_name)

        # Also reset in conversion_statuses if present
        for prog_name in reset_programs:
            conv_statuses = data.get("conversion_statuses", {})
            if prog_name in conv_statuses:
                conv_statuses[prog_name]["status"] = "PENDING"
                conv_statuses[prog_name]["blocked_reason"] = None

        # Pass 2: cascade BLOCKED whose *every* unresolved dependency was
        # a program we just reset (i.e. it was FAILED). Only programs in
        # reset_programs qualify — this bounds the cascade to one level.
        cascaded = set()
        if dep_graph:
            for wave in data.get("waves", []):
                for prog in wave.get("programs", []):
                    if prog.get("status") == "BLOCKED":
                        prog_name = prog.get("program_name", prog.get("name", ""))
                        deps = dep_graph.get(prog_name, [])
                        unresolved = [
                            d for d in deps
                            if self._get_program_status(data, d) not in ("CONVERTED", "PENDING")
                        ]
                        if all(d in reset_programs for d in unresolved):
                            prog["status"] = "PENDING"
                            cascaded.add(prog_name)
        else:
            logger.warning("Dependency graph missing from wave plan — skipping BLOCKED cascade.")

        self._save_wave_plan_locked(str(self.wave_plan_path), data)

        # Resync in-memory state from what was just saved to disk.
        # Without this, the next _save_wave_plan() call in convert_wave
        # would overwrite the reset with stale in-memory state.
        with self._wave_plan_lock:
            self._wave_plan = data

        return {"reset": list(reset_programs), "cascaded": list(cascaded)}

    @staticmethod
    def _get_program_status(data: dict, program_name: str) -> str:
        """Get the status of a program from wave plan data."""
        for wave in data.get("waves", []):
            for prog in wave.get("programs", []):
                prog_name = prog.get("program_name", prog.get("name", ""))
                if prog_name == program_name:
                    return prog.get("status", "UNKNOWN")
        return "UNKNOWN"
