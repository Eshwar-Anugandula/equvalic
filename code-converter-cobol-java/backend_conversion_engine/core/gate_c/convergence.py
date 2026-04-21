"""
Gate C — Multi-Iteration Convergence Strategy & LLM Root Cause Analysis.

Handles:
  - Convergence phase determination (Structural -> Type Alignment -> Cleanup)
  - Phase-specific fix dispatching
  - LLM RCA trigger decisions (with Governor integration)
  - LLM Root Cause Analysis execution
  - Error context collection for LLM prompts

This module orchestrates *when* to apply which category of fix,
and *when* to escalate to LLM-based analysis.
"""

import re
import os
import logging
from pathlib import Path
from typing import Dict, List, Optional, Any, TYPE_CHECKING

try:
    from ...utils.path_utils import fix_long_path, safe_read_text, safe_exists
except (ImportError, ValueError):
    from utils.path_utils import fix_long_path, safe_read_text, safe_exists

if TYPE_CHECKING:
    from .engine import AutomaticTypeConsistencyEngine

logger = logging.getLogger(__name__)


class ConvergenceStrategy:
    """Multi-iteration convergence strategy and LLM RCA for Gate C."""

    # Default convergence phases
    DEFAULT_PHASES = {
        "phase_1": {"iterations": [1, 2], "focus": "Structural Visibility",
                     "description": "fixing imports, packages, and missing classes"},
        "phase_2": {"iterations": [3, 4], "focus": "Type Alignment",
                     "description": "fixing BigDecimal ↔ String and constructor mismatches"},
        "phase_3": {"iterations": [5], "focus": "Final Cleanup",
                     "description": "fixing duplicate variables and unused imports"},
    }

    def __init__(self, engine: "AutomaticTypeConsistencyEngine"):
        """
        Args:
            engine: The parent engine instance (for accessing sub-fixers and state).
        """
        self.engine = engine

    # ------------------------------------------------------------------
    # Phase determination
    # ------------------------------------------------------------------
    def get_convergence_phase(self, iteration: int, errors: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
        """Get the convergence phase for the current iteration.

        Error-family-aware: on iteration 2, if the dominant error family
        is not structural (e.g. CONSTRUCTOR, CONTRACT_MISMATCH, TYPE_DRIFT),
        skip straight to the Type Alignment phase instead of wasting the
        iteration on Structural Visibility fixes that won't help.

        IMPORTANT: Iteration 1 ALWAYS runs Structural Visibility first.
        Missing imports/packages cause cascading "cannot find symbol" errors
        that get classified as CONTRACT_MISMATCH or TYPE_DRIFT.  Skipping
        structural fixes on iteration 1 means those imports never get added,
        and the type alignment phase can't fix what it can't compile.
        """
        phases = getattr(self.engine, "convergence_strategy", self.DEFAULT_PHASES)

        # Iteration 1: ALWAYS run structural fixes first — missing imports
        # cause cascading errors that masquerade as type/contract issues.
        # Only consider phase override on iteration 2.
        if iteration == 2 and errors:
            cluster = self.engine._cluster_errors(errors)
            top_family = cluster.get("top_family", "")
            families = cluster.get("families", {})
            structural_count = families.get("IMPORT_POISON", 0) + families.get("SYNTAX", 0)
            non_structural_count = (
                families.get("CONSTRUCTOR", 0) +
                families.get("CONTRACT_MISMATCH", 0) +
                families.get("TYPE_DRIFT", 0) +
                families.get("ARITHMETIC", 0)
            )
            # If non-structural errors dominate after structural pass, jump to Type Alignment
            if non_structural_count > structural_count:
                logger.info(
                    f"[GATE-C] Phase override on iter 2: top family is {top_family} "
                    f"(non-structural={non_structural_count} > structural={structural_count}), "
                    f"jumping to Type Alignment"
                )
                return phases.get("phase_2", {
                    "focus": "Type Alignment",
                    "description": "fixing BigDecimal ↔ String and constructor mismatches",
                    "iterations": [iteration],
                })

        for phase_info in phases.values():
            if iteration in phase_info["iterations"]:
                return phase_info
        return {"focus": "General Fixes", "description": "applying general compilation fixes", "iterations": [iteration]}


    # ------------------------------------------------------------------
    # Phase-specific fix dispatching
    # ------------------------------------------------------------------
    def apply_convergence_phase_fixes(
        self, project_path: Path, errors: List[Dict[str, Any]],
        iteration: int, phase: Dict[str, Any],
    ) -> List[Dict[str, Any]]:
        """Apply fixes based on the current convergence phase."""
        fixes: List[Dict[str, Any]] = []
        focus = phase["focus"]
        logger.info(f"🎯 Applying {focus} fixes...")

        # Pre-step: Re-run self-contained compatibility fixes (e.g. static domain
        # calls ClassName.setXxx -> fieldName.setXxx) every iteration.  The LLM
        # root-cause-analysis pass can re-introduce these patterns, so a single
        # pre-compilation pass is not enough.
        try:
            compat_fixes = self.engine._compatibility.apply_self_contained_compatibility_fixes(project_path)
            if compat_fixes:
                fixes.extend(compat_fixes)
                logger.info(f"🔧 Compatibility pre-step applied {len(compat_fixes)} fixes")
        except Exception as e:
            logger.warning(f"Compatibility pre-step failed: {e}")

        if focus == "Structural Visibility":
            fixes.extend(self.engine._structural.fix_structural_visibility_issues(project_path, errors))
        elif focus == "Type Alignment":
            fixes.extend(self.engine._type_fixers.fix_type_alignment_issues(project_path, errors))
        elif focus == "Final Cleanup":
            fixes.extend(self.engine._structural.fix_final_cleanup_issues(project_path, errors))
        else:
            fixes.extend(self.engine._type_fixers.fix_type_mismatches_with_enhanced_patterns(project_path, errors))

        # De-duplicate equivalent fixes to avoid noisy loops and inflated counts.
        unique_fixes: List[Dict[str, Any]] = []
        seen = set()
        for fix in fixes:
            key = (
                str(fix.get("file", "")),
                int(fix.get("line", 0) or 0),
                str(fix.get("type", "")),
                str(fix.get("description", "")),
            )
            if key in seen:
                continue
            seen.add(key)
            unique_fixes.append(fix)
        fixes = unique_fixes

        logger.info(f"📊 {focus} phase applied {len(fixes)} fixes")
        return fixes

    # ------------------------------------------------------------------
    # LLM RCA trigger decisions
    # ------------------------------------------------------------------
    def should_trigger_llm_rca(
        self, iteration: int, compilation_result: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Determine if LLM Root Cause Analysis should be triggered."""
        if self.engine.llm_root_cause_analysis_triggered:
            return False

        governor = getattr(self.engine, "llm_governor", None)
        if not governor:
            return self._should_trigger_fallback(iteration)

        try:
            if compilation_result is None:
                return self._should_trigger_fallback(iteration)

            errors = compilation_result.get("errors", [])
            if not errors:
                return False

            llm_triggers = 0
            classifier = self.engine._error_classifier

            for error_line in errors[:5]:
                error_details = classifier.parse_error_for_governor(error_line)
                if not error_details:
                    continue
                should, reason = governor.should_trigger_llm(
                    iteration=iteration,
                    error_message=error_details["message"],
                    error_type=error_details["type"],
                    file_path=error_details["file_path"],
                    line_number=error_details["line_number"],
                )
                if should:
                    llm_triggers += 1
                    logger.info(f"🤖 LLM Governor: Trigger approved — {reason}")

            if llm_triggers > 0:
                logger.info(f"🎯 LLM Governor: Triggering LLM RCA for {llm_triggers}/{len(errors)} errors")
                return True
            return False

        except Exception as e:
            logger.error(f"LLM Governor decision failed: {e}")
            return self._should_trigger_fallback(iteration)

    def _should_trigger_fallback(self, iteration: int) -> bool:
        """Fallback LLM trigger logic when Governor is not available."""
        if iteration < 2:
            return False
        history = self.engine.error_count_history
        if len(history) < 2:
            return False
        current, previous = history[-1], history[-2]
        if current >= previous:
            logger.info(f"🤖 LLM RCA Trigger (Fallback): Error stagnation ({previous} -> {current})")
            return True
        if iteration >= 3 and current > 0:
            logger.info(f"🤖 LLM RCA Trigger (Fallback): Persistent errors after iteration {iteration}")
            return True
        return False

    # ------------------------------------------------------------------
    # LLM Root Cause Analysis execution
    # ------------------------------------------------------------------
    def perform_llm_root_cause_analysis(
        self, project_path: Path, compilation_result: Dict[str, Any],
    ) -> List[Dict[str, Any]]:
        """Perform LLM Root Cause Analysis when convergence stagnates."""
        self.engine.llm_root_cause_analysis_triggered = True

        try:
            logger.info("🤖 Performing Enhanced LLM Root Cause Analysis...")
            try:
                from ..llm_error_resolver_gate_d import LLMErrorResolver
            except ImportError:
                from core.llm_error_resolver_gate_d import LLMErrorResolver

            llm_resolver = LLMErrorResolver(
                enhanced_registry=self.engine.enhanced_registry,
                ir_program=getattr(self.engine, "ir_program", None),
                llm_client=None,
            )

            llm_fixes: List[Dict[str, Any]] = []
            errors = compilation_result.get("errors", [])
            governor = getattr(self.engine, "llm_governor", None)
            iteration_count = len(self.engine.error_count_history)

            for i, error in enumerate(errors[:3]):
                try:
                    error_message = error.get("message", "")
                    error_file = error.get("file", "")
                    # Normalize Maven's /C:/path format on Windows
                    if error_file.startswith('/') and len(error_file) > 2 and error_file[2] == ':':
                        error_file = error_file[1:]
                    # If error file is already an absolute path, use it directly
                    # (avoids C:\project\C:\project\... double-path on Windows)
                    if os.path.isabs(error_file):
                        file_path = error_file
                    else:
                        file_path = str(project_path / error_file)
                    line_number = error.get("line", 0)
                    column_number = error.get("column", 0)
                    full_error_trace = f"[ERROR] {error.get('file', '')}:[{line_number},{column_number}] {error_message}"

                    resolution = llm_resolver.resolve_error_with_llm(
                        error_message=error_message,
                        file_path=file_path,
                        line_number=line_number,
                        column_number=column_number,
                        full_error_trace=full_error_trace,
                        iteration_count=iteration_count,
                    )

                    if resolution.success:
                        llm_fixes.append({
                            "type": "llm_rca_fix",
                            "file": file_path,
                            "line": line_number,
                            "description": f"LLM RCA: {resolution.reasoning}",
                            "suggested_fix": resolution.suggested_fix,
                            "confidence": resolution.confidence_score,
                        })
                        if governor:
                            governor.record_llm_usage(
                                iteration=iteration_count, error_message=error_message,
                                file_path=file_path, line_number=line_number,
                                llm_response=resolution.reasoning,
                                fix_applied=resolution.suggested_fix, success=True,
                            )
                    else:
                        if governor:
                            governor.record_llm_usage(
                                iteration=iteration_count, error_message=error_message,
                                file_path=file_path, line_number=line_number,
                                llm_response=resolution.error_message,
                                fix_applied="", success=False,
                            )
                except Exception as e:
                    logger.error(f"Failed to process error {i+1} with LLM RCA: {e}")

            logger.info(f"🤖 LLM RCA completed: {len(llm_fixes)} fixes suggested")
            return llm_fixes

        except Exception as e:
            logger.error(f"Failed to perform LLM Root Cause Analysis: {e}")
            return []

    # ------------------------------------------------------------------
    # Error context collection for LLM prompts
    # ------------------------------------------------------------------
    def collect_error_context_for_llm(
        self, project_path: Path, errors: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """Collect code context around compilation errors for LLM analysis."""
        contexts: List[Dict[str, Any]] = []
        for error in errors[:5]:
            try:
                error_file = error.get("file", "")
                error_line = error.get("line", 0)
                if error_file and error_line:
                    # Handle absolute paths (avoid double-path on Windows)
                    if os.path.isabs(error_file):
                        fp = Path(error_file)
                    else:
                        fp = project_path / error_file
                    if safe_exists(fp):
                        lines = fix_long_path(fp).read_text(encoding="utf-8").splitlines(keepends=True)
                        start = max(0, error_line - 6)
                        end = min(len(lines), error_line + 5)
                        contexts.append({
                            "file": error_file,
                            "line": error_line,
                            "error_message": error.get("message", ""),
                            "code_context": "".join(lines[start:end]),
                            "context_start_line": start + 1,
                        })
            except Exception as e:
                logger.warning(f"Failed to collect context for error: {e}")
        return contexts

    def generate_result_message(self, success: bool, iterations: int) -> str:
        """Generate a descriptive result message."""
        if success:
            if iterations == 0:
                return "Project compiled successfully without fixes"
            return f"Project compiled successfully after {iterations} iteration(s) of automatic fixes"
        return f"Project still has compilation errors after {iterations} iteration(s) of automatic fixes"
