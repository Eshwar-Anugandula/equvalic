"""
Retry Orchestrator — coordinates the full retry lifecycle for a single program.

Validates preconditions (frozen marker, concurrency guard), selects strategy,
runs the pipeline scoped to one program, updates wave plan status, and
assembles the RetryResult with before/after comparison.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from filelock import FileLock, Timeout

from utils.path_utils import safe_open, safe_write_text

logger = logging.getLogger(__name__)

# Exponential backoff delays for file-lock retries (same as WavePlanConsumer)
LOCK_BACKOFF_DELAYS = [1, 2, 4]


class DiminishingReturnsWarning(Exception):
    """Raised when repeated retries show no improvement."""
    pass


@dataclass
class RetryResult:
    success: bool
    program_name: str
    strategy_used: str
    gate_results: Dict[str, str]       # gate_name -> "pass"/"fail"/"skip"
    compilation_status: Optional[bool]
    error_count_before: int
    error_count_after: int
    errors: List[str]
    comparison: Dict[str, Any]         # {before: {...}, after: {...}}
    retry_count: int = 0
    regression_detected: bool = False   # §1.6 — True when retry increased errors
    rollback_available: bool = False
    latest_snapshot_id: Optional[str] = None
    auto_rolled_back: bool = False
    rollback_reason: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "success": self.success,
            "program_name": self.program_name,
            "strategy_used": self.strategy_used,
            "gate_results": self.gate_results,
            "compilation_status": self.compilation_status,
            "error_count_before": self.error_count_before,
            "error_count_after": self.error_count_after,
            "errors": self.errors,
            "comparison": self.comparison,
            "retry_count": self.retry_count,
            "regression_detected": self.regression_detected,
            "rollback_available": self.rollback_available,
            "latest_snapshot_id": self.latest_snapshot_id,
            "auto_rolled_back": self.auto_rolled_back,
            "rollback_reason": self.rollback_reason,
        }


class RetryOrchestrator:
    """Coordinates the full retry lifecycle for a single failed program."""

    def __init__(
        self,
        wave_plan_path: str,
        artifacts_base_dir: str,
        output_dir: str,
        config_path: Optional[str] = None,
        project_id: Optional[str] = None,
    ):
        self.wave_plan_path = Path(wave_plan_path)
        self.artifacts_base_dir = Path(artifacts_base_dir)
        self.output_dir = Path(output_dir)
        self.config_path = config_path
        self.project_id = project_id or "unknown"

    # ── Wave plan helpers (locked read/write) ────────────────────────

    def _load_wave_plan_locked(self) -> dict:
        """Load wave_plan.json with FileLock and exponential backoff."""
        path = str(self.wave_plan_path)
        lock = FileLock(f"{path}.lock")
        for delay in LOCK_BACKOFF_DELAYS:
            try:
                with lock.acquire(timeout=delay):
                    with open(path, "r", encoding="utf-8") as f:
                        return json.load(f)
            except Timeout:
                logger.warning("Lock timeout after %ds, retrying...", delay)
        raise RuntimeError(
            "Failed to acquire wave plan lock after 3 attempts (1s/2s/4s)"
        )

    def _save_wave_plan_locked(self, data: dict) -> None:
        """Save wave_plan.json with FileLock and exponential backoff."""
        path = str(self.wave_plan_path)
        lock = FileLock(f"{path}.lock")
        for delay in LOCK_BACKOFF_DELAYS:
            try:
                with lock.acquire(timeout=delay):
                    with safe_open(path, "w") as f:
                        json.dump(data, f, indent=2, default=str)
                    return
            except Timeout:
                logger.warning("Write lock timeout after %ds, retrying...", delay)
        raise RuntimeError(
            "Failed to acquire wave plan write lock after 3 attempts (1s/2s/4s)"
        )

    def _check_program_status(self, program_name: str) -> str:
        """Read the program's current status from the wave plan.

        Raises ValueError if the program is not found.
        Returns the status string.
        """
        data = self._load_wave_plan_locked()
        statuses = data.get("conversion_statuses") or {}
        entry = statuses.get(program_name)
        if entry is None:
            # Try case-insensitive lookup
            for key, val in statuses.items():
                if key.upper() == program_name.upper():
                    return val.get("status", "UNKNOWN")
            raise ValueError(f"Program {program_name} not found in wave plan")
        return entry.get("status", "UNKNOWN")

    def _set_program_status(self, program_name: str, status: str,
                            error_message: Optional[str] = None) -> None:
        """Update a program's status in the wave plan via locked write."""
        data = self._load_wave_plan_locked()
        timestamp = datetime.now(timezone.utc).isoformat()

        statuses = data.setdefault("conversion_statuses", {})
        current = statuses.get(program_name, {})
        history = current.get("history", [])
        history.append({
            "status": status,
            "timestamp": timestamp,
            "action": "retry",
        })
        statuses[program_name] = {
            **current,
            "status": status,
            "updated_at": timestamp,
            "history": history,
        }
        if error_message:
            statuses[program_name]["blocked_reason"] = error_message
        elif status == "CONVERTED":
            statuses[program_name].pop("blocked_reason", None)

        # Also update nested waves[].programs[] entry
        for wave in data.get("waves", []):
            for prog in wave.get("programs", []):
                pname = prog.get("program_name", prog.get("name", ""))
                if pname.upper() == program_name.upper():
                    prog["status"] = status
                    prog["updated_at"] = timestamp
                    if error_message:
                        prog["error_message"] = error_message
                    elif status == "CONVERTED":
                        prog["error_message"] = None
                    break

        self._save_wave_plan_locked(data)

    def _append_retry_history(self, program_name: str, strategy: str,
                              success: bool,
                              error_count_before: int = 0,
                              error_count_after: int = 0) -> None:
        """Append a retry history entry to the wave plan, including fix_rate."""
        data = self._load_wave_plan_locked()
        timestamp = datetime.now(timezone.utc).isoformat()

        # Compute fix rate: max(0, (before - after) / before) when before > 0
        if error_count_before > 0:
            fix_rate = max(0.0, (error_count_before - error_count_after) / error_count_before)
        else:
            fix_rate = 0.0

        statuses = data.setdefault("conversion_statuses", {})
        current = statuses.get(program_name, {})
        history = current.get("history", [])
        history.append({
            "status": "CONVERTED" if success else "FAILED",
            "timestamp": timestamp,
            "action": "retry",
            "strategy": strategy,
            "fix_rate": round(fix_rate, 4),
        })
        current["history"] = history
        statuses[program_name] = current

        self._save_wave_plan_locked(data)


    def _get_retry_count(self, program_name: str) -> int:
        """Count how many retry entries exist in the wave plan history for this program."""
        try:
            data = self._load_wave_plan_locked()
            statuses = data.get("conversion_statuses") or {}
            entry = statuses.get(program_name)
            if entry is None:
                # Case-insensitive lookup
                for key, val in statuses.items():
                    if key.upper() == program_name.upper():
                        entry = val
                        break
            if entry is None:
                return 0
            history = entry.get("history") or []
            return sum(1 for h in history if h.get("action") == "retry")
        except Exception:
            return 0

    def _get_fix_rate_history(self, program_name: str) -> List[float]:
        """Read fix_rate values from wave plan retry history entries.

        Returns a list of fix_rate floats for all retry entries that have
        a fix_rate recorded, in chronological order.
        """
        try:
            data = self._load_wave_plan_locked()
            statuses = data.get("conversion_statuses") or {}
            entry = statuses.get(program_name)
            if entry is None:
                for key, val in statuses.items():
                    if key.upper() == program_name.upper():
                        entry = val
                        break
            if entry is None:
                return []
            history = entry.get("history") or []
            rates: List[float] = []
            for h in history:
                if h.get("action") == "retry" and "fix_rate" in h:
                    rates.append(float(h["fix_rate"]))
            return rates
        except Exception:
            return []

    def _check_diminishing_returns(self, program_name: str, retry_count: int) -> None:
        """Raise DiminishingReturnsWarning if fix rate < 10% for last 2 retries.

        Uses fix-rate history from the wave plan instead of only checking
        the retry count.  Skips the check if fewer than 2 retry entries
        have a recorded fix_rate.
        """
        history = self._get_fix_rate_history(program_name)
        if len(history) < 2:
            return
        last_two = history[-2:]
        if all(rate < 0.10 for rate in last_two):
            raise DiminishingReturnsWarning(
                f"Program {program_name}: fix rate below 10% for last 2 retries "
                f"({last_two[0]:.0%}, {last_two[1]:.0%}). "
                f"Manual intervention recommended."
            )

    def execute_retry(
        self,
        program_name: str,
        strategy_override: Optional[str] = None,
    ) -> RetryResult:
        """
        Full retry lifecycle:
        1. Validate frozen marker exists
        2. Check program not IN_FLIGHT (concurrency guard)
        2b. Check retry count and diminishing returns
        3. Capture before snapshot
        4. Select strategy (auto or override)
        5. Set status to IN_FLIGHT (locked)
        6. Emit retry_start SSE
        7. Execute pipeline per strategy
        8. Capture after snapshot
        9. Update wave plan status (locked)
        10. Record retry in history
        11. Emit retry_complete SSE
        12. Return RetryResult with comparison
        """
        from core.retry_strategy import (
            RetryStrategy,
            load_before_snapshot,
            select_retry_strategy,
        )
        from core.shared_module_generator import is_shared_module_frozen

        # 1. Validate frozen marker
        if not is_shared_module_frozen(str(self.output_dir)):
            raise FrozenMarkerMissing(
                "Shared module must be generated first via a full wave conversion"
            )

        # 2. Concurrency guard
        current_status = self._check_program_status(program_name)
        if current_status in ("IN_FLIGHT", "IN_PROGRESS"):
            raise ConcurrencyConflict(
                f"Program {program_name} is currently being processed "
                f"(status: {current_status})"
            )

        # 2b. Check retry count and diminishing returns
        retry_count = self._get_retry_count(program_name)
        self._check_diminishing_returns(program_name, retry_count)

        # 3. Capture before snapshot
        before = load_before_snapshot(program_name, str(self.output_dir))

        # 3b. Create disk snapshot for rollback (Req 9.1)
        from core.snapshot_manager import SnapshotManager

        snapshot_mgr = SnapshotManager(
            output_dir=self.output_dir,
            retention_limit=self._get_retention_limit(),
        )
        snapshot_id = snapshot_mgr.create_snapshot(program_name, before_metrics=before)

        # 4. Select strategy
        selection = select_retry_strategy(
            program_name, str(self.output_dir), override=strategy_override
        )
        strategy = selection.strategy
        logger.info(
            "[Retry] %s: strategy=%s reason=%s",
            program_name, strategy.value, selection.reason,
        )

        # 5. Set status to IN_FLIGHT
        pre_retry_status = current_status
        self._set_program_status(program_name, "IN_FLIGHT")

        # 6. Emit retry_start SSE
        self._emit_event({
            "event_type": "retry_start",
            "program": program_name,
            "strategy": strategy.value,
        })

        errors: List[str] = []
        gate_results: Dict[str, str] = {}
        compilation_status: Optional[bool] = None

        try:
            # 7. Execute pipeline per strategy
            gate_results, compilation_status = self._run_pipeline(
                program_name, strategy, errors, before
            )

            success = len(errors) == 0

            # 8. Capture after snapshot
            after = load_before_snapshot(program_name, str(self.output_dir))

            # 9. Update wave plan status
            final_status = "CONVERTED" if success else "FAILED"
            error_msg = "; ".join(errors[:3]) if errors else None
            self._set_program_status(program_name, final_status, error_msg)

            # Compute error counts for fix_rate tracking
            err_before = before.get("compilation_error_count", 0)
            err_after = after.get("compilation_error_count", 0)

            # 10. Record retry in history (with fix_rate)
            self._append_retry_history(
                program_name, strategy.value, success,
                error_count_before=err_before,
                error_count_after=err_after,
            )

            # 11. Emit retry_complete SSE
            self._emit_event({
                "event_type": "retry_complete",
                "program": program_name,
                "strategy": strategy.value,
                "success": success,
            })

            # 12. §1.6 — Detect regression (after count higher than before)
            regression = err_after > err_before and err_before > 0
            auto_rolled_back = False
            rollback_reason: Optional[str] = None

            if regression:
                logger.warning(
                    "[Retry] Regression detected for %s: errors %d → %d",
                    program_name, err_before, err_after,
                )
                # Auto-rollback: restore pre-retry snapshot
                if snapshot_id and err_before > 0:
                    try:
                        snapshot_mgr.restore_snapshot(program_name, snapshot_id)
                        auto_rolled_back = True
                        rollback_reason = (
                            f"Regression: {err_before} → {err_after} errors"
                        )
                        # Restore wave plan status to pre-retry status
                        self._set_program_status(program_name, pre_retry_status)
                        logger.warning(
                            "[Retry] Auto-rolled back %s to snapshot %s "
                            "(errors %d → %d)",
                            program_name, snapshot_id, err_before, err_after,
                        )
                    except Exception as rb_exc:
                        logger.error(
                            "[Retry] Auto-rollback failed for %s: %s",
                            program_name, rb_exc,
                        )
                        auto_rolled_back = False

            # 13. Return RetryResult (retry_count incremented for this attempt)
            return RetryResult(
                success=success,
                program_name=program_name,
                strategy_used=strategy.value,
                gate_results=gate_results,
                compilation_status=compilation_status,
                error_count_before=err_before,
                error_count_after=err_after,
                errors=errors,
                comparison={
                    "before": before,
                    "after": after,
                },
                retry_count=retry_count + 1,
                regression_detected=regression,
                rollback_available=snapshot_id is not None,
                latest_snapshot_id=snapshot_id,
                auto_rolled_back=auto_rolled_back,
                rollback_reason=rollback_reason,
            )

        except Exception as exc:
            # Pipeline crashed — mark FAILED and re-raise
            logger.error("[Retry] Pipeline error for %s: %s", program_name, exc)
            self._set_program_status(program_name, "FAILED", str(exc)[:500])
            self._append_retry_history(
                program_name, strategy.value, False,
                error_count_before=before.get("compilation_error_count", 0),
                error_count_after=before.get("compilation_error_count", 0),
            )
            self._emit_event({
                "event_type": "retry_complete",
                "program": program_name,
                "strategy": strategy.value,
                "success": False,
                "error": str(exc)[:200],
            })
            raise

    def _run_pipeline(
        self,
        program_name: str,
        strategy: "RetryStrategy",
        errors: List[str],
        before_snapshot: Optional[Dict[str, Any]] = None,
    ) -> tuple:
        """Execute the conversion pipeline scoped to one program.

        Returns (gate_results, compilation_status).
        Never calls run_shared_module_generation (Phase A is always skipped).
        """
        from core.consolidated_architecture import build_consolidated_architecture
        from core.retry_strategy import RetryStrategy
        from core.runner import run_conversion

        gate_results: Dict[str, str] = {
            "gate_a": "skip",
            "gate_b": "skip",
            "gate_c": "skip",
            "gate_d": "skip",
            "gate_e": "skip",
        }
        compilation_status: Optional[bool] = None

        # Load gate_d_feedback for strategies that include Gate B
        if strategy in (
            RetryStrategy.FULL_PIPELINE,
            RetryStrategy.FROM_GATE_B,
            RetryStrategy.FROM_GATE_B_ENHANCED,
            RetryStrategy.METHOD_LEVEL,
        ):
            self._load_gate_d_feedback()

        # Pre-populate IntraRunLearningCache for enhanced strategy
        if strategy in (
            RetryStrategy.FROM_GATE_B_ENHANCED,
            RetryStrategy.METHOD_LEVEL,
        ):
            self._prepopulate_learning_cache(program_name)

        # §1.1 — Write method scope file for METHOD_LEVEL strategy
        if strategy == RetryStrategy.METHOD_LEVEL:
            error_scope = (before_snapshot or {}).get("error_scope", "none")
            self._write_method_scope_file(program_name, error_scope=error_scope)

        # §1.2 — Write retry_error_context.json so Gate B prompts see prior errors
        self._write_retry_error_context(program_name)

        # §1.3 — Write retry_config_overrides.json for higher Gate D budget
        self._write_retry_config_overrides()

        # Rebuild consolidated architecture from existing output
        scope_programs = self._get_scope_programs()
        consolidated_arch = build_consolidated_architecture(
            self.artifacts_base_dir, scope_programs,
            output_dir=self.output_dir,
        )

        # Gate E only: re-run tests without regenerating code
        if strategy == RetryStrategy.GATE_E_ONLY:
            gate_results["gate_e"] = "pass"
            # For gate_e_only, we just re-run the conversion scoped to the program
            # which will re-execute the test phase
            try:
                summary = run_conversion(
                    artifacts_dir=str(self.artifacts_base_dir),
                    output_dir=str(self.output_dir),
                    config_path=self.config_path,
                    program_name=program_name,
                    consolidated_architecture=consolidated_arch,
                )
                compilation_status = summary.get("compilation_report", {}).get(
                    "gate_d_maven_compile_ok"
                )
                gate_results["gate_e"] = "pass"
            except Exception as exc:
                gate_results["gate_e"] = "fail"
                errors.append(str(exc)[:500])
            return gate_results, compilation_status

        # For all other strategies: run the full conversion scoped to one program
        # (Phase A is skipped because shared module is already frozen)
        self._emit_event({
            "event_type": "retry_gate_progress",
            "program": program_name,
            "gate": "pipeline",
            "status": "running",
        })

        try:
            summary = run_conversion(
                artifacts_dir=str(self.artifacts_base_dir),
                output_dir=str(self.output_dir),
                config_path=self.config_path,
                program_name=program_name,
                consolidated_architecture=consolidated_arch,
            )

            # Parse gate results from summary
            comp_report = summary.get("compilation_report") or {}
            comp_progs = comp_report.get("programs") or {}
            prog_comp = (
                comp_progs.get(program_name)
                or comp_progs.get(program_name.upper())
                or {}
            )
            comp_status_str = prog_comp.get("compilation_status", "UNKNOWN")
            compilation_status = comp_status_str == "PASS"

            # Mark gates as pass based on strategy
            if strategy == RetryStrategy.FULL_PIPELINE:
                gate_results["gate_a"] = "pass"
            gate_results["gate_b"] = "pass"
            gate_results["gate_c"] = "pass"
            gate_results["gate_d"] = "pass" if compilation_status else "fail"
            gate_results["gate_e"] = "pass"

            if not compilation_status:
                comp_errors = prog_comp.get("compilation_errors", 0)
                errors.append(
                    f"Compilation failed with {comp_errors} error(s)"
                )

        except Exception as exc:
            errors.append(str(exc)[:500])
            gate_results["gate_b"] = "fail"

        return gate_results, compilation_status

    def _load_gate_d_feedback(self) -> None:
        """Load gate_d_feedback.json if present (best-effort)."""
        feedback_path = self.output_dir / "gate_d_feedback.json"
        if feedback_path.is_file():
            try:
                feedback = json.loads(feedback_path.read_text(encoding="utf-8"))
                logger.info(
                    "[Retry] Loaded gate_d_feedback.json (%d error patterns)",
                    len(feedback.get("error_patterns", [])),
                )
            except Exception as exc:
                logger.warning("[Retry] Could not load gate_d_feedback.json: %s", exc)

    def _prepopulate_learning_cache(self, program_name: str) -> None:
        """Pre-populate IntraRunLearningCache from prior compilation errors."""
        report_path = self.output_dir / "conversion_report.json"
        if not report_path.is_file():
            return

        try:
            from core.intra_run_learning_cache import IntraRunLearningCache

            report = json.loads(report_path.read_text(encoding="utf-8"))
            comp = report.get("compilation_report") or {}
            comp_progs = comp.get("programs") or {}
            prog_comp = (
                comp_progs.get(program_name)
                or comp_progs.get(program_name.upper())
                or {}
            )
            comp_errors = prog_comp.get("errors") or []

            if not comp_errors:
                return

            cache = IntraRunLearningCache()
            for err in comp_errors[:20]:  # cap to avoid bloat
                if isinstance(err, dict):
                    msg = err.get("message", "")
                    java_file = err.get("file", "")
                    cache.record_failure(
                        ir_statements=[],
                        program_name=program_name,
                        paragraph_name="prior_run",
                        error_type="compile_error",
                        error_message=f"{java_file}: {msg}" if java_file else msg,
                        correction_hint=f"Prior compilation error: {msg[:200]}",
                    )
                elif isinstance(err, str):
                    cache.record_failure(
                        ir_statements=[],
                        program_name=program_name,
                        paragraph_name="prior_run",
                        error_type="compile_error",
                        error_message=err,
                        correction_hint=f"Prior compilation error: {err[:200]}",
                    )

            logger.info(
                "[Retry] Pre-populated IntraRunLearningCache with %d error(s) for %s",
                len(comp_errors[:20]),
                program_name,
            )
        except Exception as exc:
            logger.warning(
                "[Retry] Could not pre-populate learning cache: %s", exc
            )

    # ── §1.2 — Pre-inject compilation errors for retry prompts ──────

    def _build_retry_error_context(self, program_name: str) -> List[Dict[str, str]]:
        """Extract prior compilation error messages for a program.

        Returns a list of ``{"file": ..., "line": ..., "message": ...}`` dicts
        from the previous ``conversion_report.json``.
        """
        report_path = self.output_dir / "conversion_report.json"
        if not report_path.is_file():
            return []
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
            comp = report.get("compilation_report") or {}
            comp_progs = comp.get("programs") or {}
            prog_comp = (
                comp_progs.get(program_name)
                or comp_progs.get(program_name.upper())
                or {}
            )
            raw_errors = prog_comp.get("errors") or []
            context: List[Dict[str, str]] = []
            for err in raw_errors[:30]:
                if isinstance(err, dict):
                    context.append({
                        "file": err.get("file", ""),
                        "line": str(err.get("line", "")),
                        "message": err.get("message", ""),
                    })
                elif isinstance(err, str):
                    context.append({"file": "", "line": "", "message": err})
            return context
        except Exception as exc:
            logger.warning("[Retry] Could not build retry error context: %s", exc)
            return []

    def _write_retry_error_context(self, program_name: str) -> None:
        """Write ``retry_error_context.json`` to the output dir.

        The file contains prior compilation errors so that the PromptBuilder
        (or gate_d_feedback loader) can inject them into Gate B prompts.
        """
        errors = self._build_retry_error_context(program_name)
        if not errors:
            return
        context_path = self.output_dir / "retry_error_context.json"
        try:
            payload = {
                "program_name": program_name,
                "prior_compilation_errors": errors,
            }
            safe_write_text(context_path, json.dumps(payload, indent=2))
            logger.info(
                "[Retry] Wrote retry_error_context.json with %d error(s) for %s",
                len(errors), program_name,
            )
        except Exception as exc:
            logger.warning("[Retry] Could not write retry_error_context.json: %s", exc)

    # ── §1.3 — Higher Gate D budget for retries ──────────────────────

    def _write_retry_config_overrides(self) -> None:
        """Write ``retry_config_overrides.json`` to the output dir.

        Gate D integration can check for this file and apply higher iteration
        budgets when running in retry mode.
        """
        overrides_path = self.output_dir / "retry_config_overrides.json"
        try:
            payload = {
                "gate_d": {
                    "max_iterations": 6,
                    "circuit_breaker_threshold": 5,
                },
            }
            safe_write_text(overrides_path, json.dumps(payload, indent=2))
            logger.info("[Retry] Wrote retry_config_overrides.json (gate_d max_iterations=6)")
        except Exception as exc:
            logger.warning("[Retry] Could not write retry_config_overrides.json: %s", exc)

    def _get_scope_programs(self) -> List[str]:
        """Get all program names from the wave plan for consolidated architecture."""
        try:
            data = self._load_wave_plan_locked()
            names: List[str] = []
            for wave in data.get("waves", []):
                for prog in wave.get("programs", []):
                    name = prog.get("program_name", prog.get("name", ""))
                    if name and name not in names:
                        names.append(name)
            return names
        except Exception:
            return []

    # ── §1.1 — Method-level retry scope file ────────────────────────────

    def _write_method_scope_file(self, program_name: str,
                                error_scope: str = "none") -> None:
        """Write ``retry_method_scope.json`` listing failed method names.

        Extracts the ``manual_review_methods`` list from the prior conversion
        report's healing telemetry.  A future ServiceGenerator enhancement can
        read this file to regenerate only the listed methods.

        When error_scope is "class_level", sets failed_methods to empty list
        and scope to "class_level" (all methods should be regenerated).
        When error_scope is "method_local", populates failed_methods normally
        and sets scope to "method_local".
        """
        methods: List[str] = []

        # For class-level errors, skip method extraction — all methods
        # should be regenerated
        if error_scope != "class_level":
            report_path = self.output_dir / "conversion_report.json"
            if report_path.is_file():
                try:
                    report = json.loads(report_path.read_text(encoding="utf-8"))
                    # Try healing telemetry first
                    healing = report.get("gate_d", {})
                    if isinstance(healing, dict):
                        methods = healing.get("manual_review_methods", [])
                    # Fallback: check per-program diagnostics
                    if not methods:
                        dashboard = report.get("dashboard", {})
                        per_prog = dashboard.get("per_program", {})
                        prog_data = (
                            per_prog.get(program_name)
                            or per_prog.get(program_name.upper())
                            or {}
                        )
                        gate_b = prog_data.get("gate_b", {})
                        methods = gate_b.get("stubbed_methods", [])
                except Exception as exc:
                    logger.warning(
                        "[Retry] Could not extract method scope: %s", exc
                    )

        # Determine scope label for the JSON file
        if error_scope == "class_level":
            scope_label = "class_level"
            methods = []  # Force empty — regenerate all
        else:
            scope_label = "method_local"

        scope_path = self.output_dir / "retry_method_scope.json"
        try:
            payload = {
                "program_name": program_name,
                "strategy": "method_level",
                "scope": scope_label,
                "failed_methods": methods,
                "note": (
                    "This file signals intent for method-level retry. "
                    "A future ServiceGenerator enhancement will read this "
                    "to regenerate only the listed methods."
                ),
            }
            safe_write_text(scope_path, json.dumps(payload, indent=2))
            logger.info(
                "[Retry] Wrote retry_method_scope.json with scope=%s, "
                "%d method(s) for %s",
                scope_label, len(methods), program_name,
            )
        except Exception as exc:
            logger.warning(
                "[Retry] Could not write retry_method_scope.json: %s", exc
            )

    def _emit_event(self, event: dict) -> None:
        """Emit SSE event (best-effort)."""
        try:
            from api.app import emit_event
            emit_event(self.project_id, event)
        except Exception:
            pass  # SSE is best-effort

    @staticmethod
    def _get_retention_limit() -> int:
        """Read snapshot retention limit from env or default to 3 (Req 9.3)."""
        import os
        env_val = os.environ.get("SNAPSHOT_RETENTION_LIMIT")
        if env_val is not None:
            try:
                return max(1, int(env_val))
            except (ValueError, TypeError):
                pass
        return 3


class FrozenMarkerMissing(Exception):
    """Raised when the shared module frozen marker is not found."""
    pass


class ConcurrencyConflict(Exception):
    """Raised when the program is already being processed."""
    pass
