"""
Gate C — Main Orchestrator (AutomaticTypeConsistencyEngine).

This is the thin orchestrator that delegates to focused sub-modules:
  - error_classifier  -> Maven compilation, error parsing, classification
  - type_fixers        -> BigDecimal↔String, PIC X, registry-based fixes
  - structural_fixers  -> Missing imports/packages/classes, DAO stubs
  - cics_fixers        -> CICS-specific repository error fixes
  - convergence        -> Multi-iteration convergence strategy & LLM RCA
  - compatibility_fixers -> Spring, EBCDIC, toString, defensive programming
  - _method_library    -> Remaining fix methods (accessed via __getattr__)

The engine class uses __getattr__ to lazily delegate to _method_library
for methods that haven't been fully extracted into sub-modules yet.
The convergence module routes phase dispatch directly through sub-modules.
"""

import re
import logging
import subprocess
import os
import sys
import json
import hashlib
import tempfile
import shutil
from pathlib import Path
from typing import Dict, List, Tuple, Optional, Any

try:
    from ..enhanced_variable_registry import EnhancedVariableRegistry, FieldTypeMapping, CobolTypeInfo
    from ...utils.path_utils import fix_long_path, safe_read_text, safe_write_text, safe_exists, safe_mkdir
except (ImportError, ValueError):
    from core.enhanced_variable_registry import EnhancedVariableRegistry, FieldTypeMapping, CobolTypeInfo
    from utils.path_utils import fix_long_path, safe_read_text, safe_write_text, safe_exists, safe_mkdir

# Sub-modules
from .error_classifier import ErrorClassifier
from .convergence import ConvergenceStrategy
from .compatibility_fixers import CompatibilityFixers
from .cics_fixers import CicsFixers
from .type_fixers import TypeFixers
from .structural_fixers import StructuralFixers

logger = logging.getLogger(__name__)

# Import Gate D LLM Governor
try:
    from ..gate_d_llm_governor import GateDLLMGovernor
except ImportError:
    GateDLLMGovernor = None

# ---------------------------------------------------------------------------
# Legacy path helpers (used by remaining methods on the mixin)
# These are module-level aliases so the mixin code can call them unchanged.
# ---------------------------------------------------------------------------
_fix_long_path = fix_long_path
_safe_read_text = safe_read_text
_safe_write_text = safe_write_text
_safe_exists = safe_exists


# ======================================================================
# Module-level utility functions (re-exported for backward compatibility)
# ======================================================================

def find_balanced_parentheses(text: str, start_pos: int) -> Optional[Tuple[int, int]]:
    """Find the balanced closing parenthesis for an opening parenthesis."""
    if start_pos >= len(text) or text[start_pos] != '(':
        return None
    paren_count = 1
    pos = start_pos + 1
    while pos < len(text) and paren_count > 0:
        if text[pos] == '(':
            paren_count += 1
        elif text[pos] == ')':
            paren_count -= 1
        pos += 1
    return (start_pos, pos - 1) if paren_count == 0 else None


def extract_method_call_robust(text: str, method_pattern: str) -> Optional[Dict[str, Any]]:
    """Robustly extract method call components handling nested parentheses."""
    match = re.search(rf'({method_pattern})\s*\(', text)
    if not match:
        return None
    method_name = match.group(1)
    paren_start = match.end() - 1
    balanced = find_balanced_parentheses(text, paren_start)
    if not balanced:
        return None
    start_pos, end_pos = balanced
    return {
        'prefix': text[:match.start()],
        'method': method_name,
        'arguments': text[start_pos + 1:end_pos],
        'suffix': text[end_pos + 1:],
        'full_match': text[match.start():end_pos + 1],
        'paren_start': start_pos,
        'paren_end': end_pos,
    }


def split_arguments_robust(args_text: str) -> List[str]:
    """Split method arguments by comma, respecting nested parentheses."""
    if not args_text.strip():
        return []
    arguments = []
    current_arg = ""
    paren_depth = 0
    for char in args_text:
        if char == '(':
            paren_depth += 1
            current_arg += char
        elif char == ')':
            paren_depth -= 1
            current_arg += char
        elif char == ',' and paren_depth == 0:
            arguments.append(current_arg.strip())
            current_arg = ""
        else:
            current_arg += char
    if current_arg.strip():
        arguments.append(current_arg.strip())
    return arguments


def extract_balanced_argument(line: str, start_index: int) -> str:
    """Extract a method argument handling nested parentheses."""
    balance = 1
    current_idx = start_index
    argument = []
    while current_idx < len(line) and balance > 0:
        char = line[current_idx]
        if char == '(':
            balance += 1
        elif char == ')':
            balance -= 1
        if balance > 0:
            argument.append(char)
        current_idx += 1
    return "".join(argument)


# ======================================================================
# Import the original class to use as a mixin for all remaining methods.
# We import it lazily to avoid circular imports.
# ======================================================================

def _get_original_class():
    """Lazy import of the method library class for method inheritance."""
    from ._method_library import _OriginalMethodsMixin
    return _OriginalMethodsMixin


# ======================================================================
# Main Engine Class
# ======================================================================

class AutomaticTypeConsistencyEngine:
    """
    Automatically detects and fixes type consistency issues in generated Java code.

    Overrides __init__ and ensure_compilation_success to wire in sub-module
    delegation.  All remaining ~4000 lines of individual fix methods are
    inherited from _OriginalMethodsMixin (the original monolith class,
    renamed to serve as a mixin).
    """

    def __init__(
        self,
        enhanced_registry: Optional[EnhancedVariableRegistry] = None,
        *,
        max_fix_iterations: Optional[int] = None,
        maven_preference: Optional[str] = None,
        llm_governor_persistence_file: Optional[str] = None,
    ):
        self.enhanced_registry = enhanced_registry
        self.fixes_applied: List[Dict[str, Any]] = []
        self.validation_errors: List[Dict[str, Any]] = []
        self.compilation_attempts = 0
        self.max_fix_iterations = (
            max(1, int(max_fix_iterations)) if max_fix_iterations is not None else 5
        )
        self.ir_program = None
        self.ir_type_truth: Dict[str, str] = {}

        # Convergence phases
        self.convergence_strategy = {
            "phase_1": {"iterations": [1, 2], "focus": "Structural Visibility",
                        "description": "fixing imports, packages, and missing classes"},
            "phase_2": {"iterations": [3, 4], "focus": "Type Alignment",
                        "description": "fixing BigDecimal ↔ String and constructor mismatches"},
            "phase_3": {"iterations": [5], "focus": "Final Cleanup",
                        "description": "fixing duplicate variables and unused imports"},
        }
        self.error_count_history: List[int] = []
        self.llm_root_cause_analysis_triggered = False

        # Error patterns
        self.error_patterns = {
            "bigdecimal_to_integer": r"incompatible types: java\.math\.BigDecimal cannot be converted to java\.lang\.Integer",
            "bigdecimal_to_string": r"incompatible types: java\.math\.BigDecimal cannot be converted to java\.lang\.String",
            "string_to_bigdecimal": r"incompatible types: java\.lang\.String cannot be converted to java\.math\.BigDecimal",
            "string_to_integer": r"incompatible types: java\.lang\.String cannot be converted to java\.lang\.Integer",
            "integer_to_string": r"incompatible types: java\.lang\.Integer cannot be converted to java\.lang\.String",
            "int_to_string": r"incompatible types: int cannot be converted to java\.lang\.String",
            "missing_class": r"cannot find symbol.*class\s+(\w+)",
            "missing_method": r"cannot find symbol.*method\s+(\w+)",
            "missing_variable": r"cannot find symbol.*variable\s+(\w+)",
            "missing_package": r"package\s+([\w.]+)\s+does not exist",
            "method_not_applicable": r"method\s+(\w+)\s+cannot be applied",
            "no_suitable_method": r"no suitable method found for\s+(\w+)",
            "valueof_integer_issue": r"no suitable method found for valueOf\(.*Integer.*\)",
            "constructor_mismatch": r"constructor\s+(\w+)\s+in\s+class\s+.*\s+cannot be applied to given types",
            "missing_constructor_args": r"actual and formal argument lists differ in length",
            "pic_x_violation": r"incompatible types:.*cannot be converted to java\.lang\.String",
            "cics_string_to_long": r"incompatible types: java\.lang\.String cannot be converted to java\.lang\.Long",
            "cics_static_method_call": r"non-static method.*cannot be referenced from a static context",
            "cics_missing_type_declaration": r"cannot find symbol.*symbol:\s+variable\s+(\w+).*location:\s+class\s+.*Service",
            "cics_repository_class_name": r"cannot find symbol.*symbol:\s+variable\s+(\w+Repository)",
            "cics_missing_finder_method": r"cannot find symbol.*symbol:\s+method\s+(find\w+)\(",
            "cics_incompatible_entity_to_string": r"incompatible types:.*(?:domain|model|entity)\.\w+\s+cannot be converted to java\.lang\.String",
            "cics_save_type_mismatch": r"method save in interface.*CrudRepository.*cannot be applied to given types",
            "unclosed_comment": r"unclosed comment",
            "reached_end_of_file": r"reached end of file while parsing",
            "implicitly_declared_classes": r"implicitly declared classes are not supported",
            "compact_source_file": r"compact source file should not have package declaration",
            "final_field_reassignment": r"cannot assign a value to final variable",
        }

        # PIC X rule
        self.pic_x_to_string_rule = {
            "enforce": True,
            "description": "Strictly map all COBOL PIC X and PIC A types to java.lang.String",
        }

        # Gate D LLM Governor
        try:
            self.llm_governor = GateDLLMGovernor(
                max_iterations=self.max_fix_iterations,
                max_llm_attempts_per_error=2,
                persistence_file=(
                    llm_governor_persistence_file
                    or "gate_d_llm_usage_data.json"
                ),
            ) if GateDLLMGovernor else None
        except Exception:
            self.llm_governor = None

        # ---- Sub-module instances ----
        self._error_classifier = ErrorClassifier(
            self.error_patterns,
            maven_preference=maven_preference,
        )
        self._convergence = ConvergenceStrategy(self)
        self._compatibility = CompatibilityFixers()
        self._cics = CicsFixers(self._find_file_in_project)
        self._type_fixers = TypeFixers(self)
        self._structural = StructuralFixers(self)

    def _error_signature(self, error: Dict[str, Any]) -> str:
        """Stable signature for an error location+shape."""
        message = str(error.get("message", "")).strip()
        # keep first 120 chars to avoid giant signatures but preserve identity
        message_key = re.sub(r"\s+", " ", message)[:120]
        return f"{error.get('type','unknown')}|{error.get('file','')}|{error.get('line',0)}|{message_key}"

    def _error_fingerprint(self, errors: List[Dict[str, Any]]) -> str:
        """Hash of the full current error set."""
        sigs = sorted(self._error_signature(e) for e in (errors or []))
        payload = "\n".join(sigs)
        return hashlib.sha1(payload.encode("utf-8")).hexdigest()

    def _fix_fingerprint(self, fixes: List[Dict[str, Any]]) -> str:
        """Hash of fixes applied in an iteration."""
        parts: List[str] = []
        for fix in fixes or []:
            if isinstance(fix, dict):
                parts.append(
                    f"{fix.get('type','unknown')}|{fix.get('file','')}|"
                    f"{fix.get('line',0)}|{fix.get('description','')}"
                )
            else:
                parts.append(str(fix))
        payload = "\n".join(sorted(parts))
        return hashlib.sha1(payload.encode("utf-8")).hexdigest() if payload else "none"

    # ==================================================================
    # Snapshot / rollback helpers (for regression protection)
    # ==================================================================
    @staticmethod
    def _snapshot_java_files(project_path: Path) -> Dict[str, str]:
        """Capture the content of every .java file in the project.

        Returns a dict mapping absolute path -> file text.
        This is an in-memory snapshot so we can roll back on regression
        without expensive file-system copies.
        """
        snapshot: Dict[str, str] = {}
        src_dir = project_path / "src"
        search_root = src_dir if src_dir.is_dir() else project_path
        for java_file in search_root.rglob("*.java"):
            try:
                snapshot[str(java_file)] = java_file.read_text(encoding="utf-8")
            except Exception:
                pass  # skip unreadable files
        return snapshot

    @staticmethod
    def _restore_java_files(snapshot: Dict[str, str]) -> int:
        """Overwrite .java files from a previous snapshot.

        Returns the number of files restored.
        """
        restored = 0
        for path_str, content in snapshot.items():
            try:
                safe_write_text(Path(path_str), content)
                restored += 1
            except Exception:
                pass
        return restored

    # ==================================================================
    # Per-iteration error family classification (inline, no Maven needed)
    # ==================================================================
    @staticmethod
    def _classify_error_family(message: str) -> str:
        """Classify a single error message into a root-cause family.

        Mirrors ``simple_maven_validator._classify_error`` but works on
        already-parsed error dicts so it can run inside the convergence
        loop without re-parsing Maven output.

        Families:
          CONTRACT_MISMATCH  – method/field/variable not found on a type
          IMPORT_POISON      – missing class/package import
          TYPE_DRIFT         – incompatible types
          ARITHMETIC         – CobolMath arity, int/BigDecimal confusion
          STUB_COLLISION     – duplicate class/method
          ANNOTATION         – annotation-related errors
          CONSTRUCTOR        – constructor argument mismatch
          SYNTAX             – parse-level issues
          OTHER              – anything else
        """
        msg = message.lower()

        # CONSTRUCTOR (checked early — before generic "cannot be applied")
        if "constructor" in msg and ("cannot be applied" in msg or "argument lists differ" in msg):
            return "CONSTRUCTOR"

        # ARITHMETIC (checked early — before generic "cannot be applied")
        if "cobolmath" in msg:
            return "ARITHMETIC"

        # CONTRACT_MISMATCH
        if "cannot find symbol" in msg and ("method " in msg or "variable " in msg):
            return "CONTRACT_MISMATCH"
        if "cannot be applied to given types" in msg:
            return "CONTRACT_MISMATCH"

        # IMPORT_POISON
        if "cannot find symbol" in msg and "class " in msg:
            return "IMPORT_POISON"
        if "package" in msg and "does not exist" in msg:
            return "IMPORT_POISON"

        # TYPE_DRIFT
        if "incompatible types" in msg or "cannot be converted" in msg or "cannot convert" in msg:
            return "TYPE_DRIFT"
        if "possible lossy conversion" in msg:
            return "TYPE_DRIFT"

        # ANNOTATION
        if "annotation" in msg or "@override" in msg or "@autowired" in msg:
            return "ANNOTATION"
        if "method does not override" in msg or "does not override" in msg:
            return "ANNOTATION"

        # STUB_COLLISION
        if "is already defined" in msg or "duplicate" in msg:
            return "STUB_COLLISION"

        # SYNTAX
        if any(tok in msg for tok in [
            "';' expected", "illegal start", "reached end of file",
            "unclosed", "expected", "not a statement",
            "implicitly declared classes", "compact source file",
            "cannot assign a value to final variable",
        ]):
            return "SYNTAX"

        return "OTHER"

    def _cluster_errors(self, errors: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Cluster a list of parsed error dicts by root-cause family."""
        families: Dict[str, int] = {}
        samples: Dict[str, List[str]] = {}
        for err in errors:
            msg = str(err.get("message", ""))
            fam = self._classify_error_family(msg)
            families[fam] = families.get(fam, 0) + 1
            if fam not in samples:
                samples[fam] = []
            if len(samples[fam]) < 3:
                samples[fam].append(msg[:200])
        total = sum(families.values())
        top_family = max(families, key=families.get) if families else "NONE"
        return {
            "total_errors": total,
            "families": families,
            "top_family": top_family,
            "sample_errors": samples,
        }

    # ==================================================================
    # Main entry point
    # ==================================================================
    def ensure_compilation_success(
        self,
        java_project_path: str,
        ir_program=None,
        *,
        ir_type_truth: Optional[Dict[str, str]] = None,
        ir_files: Optional[Dict[str, dict]] = None,
        apply_ir_truth_entity_fix: bool = True,
        run_cross_service_audit: bool = True,
    ) -> Dict[str, Any]:
        """
        Ensure that the Java project compiles successfully by automatically fixing issues.
        Main entry point — guarantees compilation success through the convergence loop.

        ``ir_files`` (all programs) is merged into PIC-derived ``ir_type_truth`` so Gate C
        can prefer IR field types over drifted entity/service types (Phase 8).
        """
        project_path = Path(java_project_path)
        logger.info(f"[GATE-C] Ensuring compilation success: {project_path}")
        self.ir_program = ir_program
        self.ir_type_truth = {}
        truth_entity_fixes: List[Dict[str, Any]] = []
        try:
            from .ir_java_type_truth import merge_java_field_truth_for_all_programs, resolve_type_conflict
            if ir_type_truth:
                self.ir_type_truth.update(ir_type_truth)
            if ir_files:
                merged = merge_java_field_truth_for_all_programs(ir_files)
                for k, v in merged.items():
                    if k not in self.ir_type_truth:
                        self.ir_type_truth[k] = v
                    else:
                        self.ir_type_truth[k] = resolve_type_conflict(self.ir_type_truth[k], v)
            if self.ir_type_truth:
                logger.info(
                    "[GATE-C] IR java field truth entries: %d",
                    len(self.ir_type_truth),
                )
        except Exception as exc:
            logger.warning("[GATE-C] Could not merge IR java field truth: %s", exc)

        # Step 1: Build enhanced registry from IR if needed
        if ir_program and not self.enhanced_registry:
            try:
                from ..enhanced_variable_registry import build_enhanced_variable_registry
            except ImportError:
                from core.enhanced_variable_registry import build_enhanced_variable_registry
            self.enhanced_registry = build_enhanced_variable_registry(ir_program)
            logger.info("[GATE-C] Built Enhanced Variable Registry from IR program")

        # Step 2: PIC X enforcement
        pic_x_fixes = self._type_fixers.enforce_pic_x_to_string_rule_with_registry(project_path)

        # Step 3: Registry-based type fixes
        registry_fixes = self._type_fixers.apply_registry_based_type_fixes(project_path)

        # Step 3.1: Self-contained compatibility fixes
        compatibility_fixes = self._compatibility.apply_self_contained_compatibility_fixes(project_path)

        # Step 4: EBCDIC & defensive programming
        ebcdic_fixes = self._compatibility.apply_ebcdic_and_defensive_fixes(project_path)

        # Step 5: toString methods
        tostring_fixes = self._compatibility.add_missing_tostring_methods(project_path)

        # Step 6: Structural issues
        structural_fixes = self._structural.fix_structural_issues(project_path)

        # Step 6.05: IR PIC-derived types — align entity fields before first compile
        if apply_ir_truth_entity_fix and self.ir_type_truth:
            try:
                from .ir_truth_entity_fixer import apply_ir_truth_to_entity_fields
                truth_entity_fixes = apply_ir_truth_to_entity_fields(
                    project_path, self.ir_type_truth,
                )
                if truth_entity_fixes:
                    logger.info(
                        "[GATE-C] IR truth entity field alignments: %d",
                        len(truth_entity_fixes),
                    )
            except Exception as exc:
                logger.warning("[GATE-C] IR truth entity fixer skipped: %s", exc)

        # Step 6.1: Logger class name mismatches
        logger_fix_count = self._structural.fix_logger_class_name_mismatches(project_path)
        if logger_fix_count > 0:
            logger.info(f"[GATE-C] Fixed {logger_fix_count} logger class name mismatch(es)")

        # Step 6.5: Pre-loop BigDecimal sanitizer — catch double-wrapping
        # introduced by the template generator or LLM BEFORE the convergence
        # loop so the initial compilation starts from a cleaner baseline.
        pre_bd_count = self._sanitize_redundant_bigdecimal(project_path)
        if pre_bd_count > 0:
            logger.info(f"[GATE-C] Pre-loop BigDecimal sanitizer: {pre_bd_count} unwraps")

        # Step 6.6: Pre-loop unclosed block comment fix — the LLM sometimes
        # truncates Javadoc comments (missing ``*/``), causing cascading
        # "unclosed comment", "reached end of file", "implicitly declared
        # classes" errors.  Fix all Java files before the first compilation.
        comment_fix_count = self._close_unclosed_comments_all_files(project_path)
        if comment_fix_count > 0:
            logger.info(f"[GATE-C] Pre-loop unclosed comment fix: {comment_fix_count} file(s) repaired")

        # Step 7: Initial compilation (use fast javac if available)
        compilation_result = self._error_classifier.compile_fast(project_path)

        # Step 8: Multi-Iteration Convergence
        iteration = 0
        previous_error_count = len(compilation_result.get("errors", []))
        stagnation_iterations = 0
        self.error_count_history = [previous_error_count]
        error_fingerprint_history: List[str] = [self._error_fingerprint(compilation_result.get("errors", []))]
        fix_fingerprint_history: List[str] = []
        oscillation_events: List[Dict[str, Any]] = []
        oscillation_iterations = 0

        # -- Rollback-on-regression bookkeeping --
        best_error_count = previous_error_count
        best_snapshot: Optional[Dict[str, str]] = self._snapshot_java_files(project_path)
        rollback_performed = False

        # -- Per-iteration telemetry --
        iteration_telemetry: List[Dict[str, Any]] = []
        # Record initial state
        initial_cluster = self._cluster_errors(compilation_result.get("errors", []))
        iteration_telemetry.append({
            "iteration": 0,
            "label": "initial",
            "error_count": previous_error_count,
            "error_families": initial_cluster["families"],
            "top_family": initial_cluster["top_family"],
            "delta": 0,
            "fixes_applied": 0,
        })

        logger.info(
            f"[GATE-C] Starting convergence with {previous_error_count} initial errors "
            f"(top family: {initial_cluster['top_family']})"
        )

        while iteration < self.max_fix_iterations and not compilation_result["success"]:
            iteration += 1
            phase = self._convergence.get_convergence_phase(iteration, compilation_result.get("errors", []))
            logger.info(f"[GATE-C] Iteration {iteration}/{self.max_fix_iterations} -- {phase['focus']}")

            fixes_in_iter = self._convergence.apply_convergence_phase_fixes(
                project_path, compilation_result["errors"], iteration, phase)

            if not fixes_in_iter:
                if self._convergence.should_trigger_llm_rca(iteration, compilation_result):
                    llm_fixes = self._convergence.perform_llm_root_cause_analysis(project_path, compilation_result)
                    if llm_fixes:
                        fixes_in_iter.extend(llm_fixes)
                if not fixes_in_iter:
                    logger.warning(f"[GATE-C] No fixes in iteration {iteration}, stopping")
                    break

            self.fixes_applied.extend(fixes_in_iter)
            logger.info(f"[GATE-C] Applied {len(fixes_in_iter)} fixes in iteration {iteration}")
            current_fix_fp = self._fix_fingerprint(fixes_in_iter)
            fix_fingerprint_history.append(current_fix_fp)

            if self.enhanced_registry:
                self.enhanced_registry.record_compilation_feedback(
                    compilation_result.get("errors", []),
                    f"Convergence iteration {iteration} -- {phase['focus']}")

            # Use fast javac for intermediate iterations, Maven for final
            is_last_iteration = (iteration >= self.max_fix_iterations)
            if is_last_iteration:
                compilation_result = self._error_classifier.compile_full(project_path)
            else:
                compilation_result = self._error_classifier.compile_fast(project_path)
            current_error_count = len(compilation_result.get("errors", []))
            self.error_count_history.append(current_error_count)
            current_error_fp = self._error_fingerprint(compilation_result.get("errors", []))
            error_fingerprint_history.append(current_error_fp)

            # -- Per-iteration telemetry --
            iter_cluster = self._cluster_errors(compilation_result.get("errors", []))
            delta = previous_error_count - current_error_count
            iteration_telemetry.append({
                "iteration": iteration,
                "label": phase["focus"],
                "error_count": current_error_count,
                "error_families": iter_cluster["families"],
                "top_family": iter_cluster["top_family"],
                "delta": delta,
                "fixes_applied": len(fixes_in_iter),
                "error_fingerprint": current_error_fp[:12],
                "fix_fingerprint": current_fix_fp[:12],
            })
            logger.info(
                f"[GATE-C] Errors: {previous_error_count} -> {current_error_count} "
                f"(delta={delta:+d}, top family: {iter_cluster['top_family']})"
            )

            # -- Update best snapshot if we improved --
            if current_error_count < best_error_count:
                best_error_count = current_error_count
                best_snapshot = self._snapshot_java_files(project_path)
                logger.info(f"[GATE-C] New best snapshot: {best_error_count} errors")

            if compilation_result["success"]:
                logger.info(f"[GATE-C] Convergence successful after {iteration} iterations")
                break

            # -- Unified no-progress detection --
            # Track both stagnation (error count didn't decrease) and oscillation
            # (error state is cycling) as a single "no_progress" counter.
            # This prevents the gap where oscillation resets stagnation because
            # the error count changes, even though no real progress is being made.
            no_progress = False

            if current_error_count < previous_error_count:
                stagnation_iterations = 0
            else:
                stagnation_iterations += 1
                no_progress = True

            # Oscillation detection:
            # 1) two-cycle error-state loop (A -> B -> A)
            # 2) repeated fix fingerprint with no improvement
            two_cycle = (
                len(error_fingerprint_history) >= 3 and
                error_fingerprint_history[-1] == error_fingerprint_history[-3] and
                error_fingerprint_history[-1] != error_fingerprint_history[-2]
            )
            repeated_fix_no_gain = (
                len(fix_fingerprint_history) >= 2 and
                fix_fingerprint_history[-1] == fix_fingerprint_history[-2] and
                current_error_count >= previous_error_count
            )
            if two_cycle or repeated_fix_no_gain:
                oscillation_iterations += 1
                # Oscillation IS stagnation — count it as such too
                stagnation_iterations = max(stagnation_iterations, oscillation_iterations)
                no_progress = True
                oscillation_reason = "two_cycle_error_state" if two_cycle else "repeated_fix_no_gain"
                oscillation_events.append({
                    "iteration": iteration,
                    "reason": oscillation_reason,
                    "previous_error_count": previous_error_count,
                    "current_error_count": current_error_count,
                    "error_fingerprint": current_error_fp[:12],
                    "fix_fingerprint": current_fix_fp[:12],
                })
                logger.warning(
                    f"[GATE-C] Oscillation detected ({oscillation_reason}) at iteration {iteration} "
                    f"[errors {previous_error_count}->{current_error_count}]"
                )

            # Trigger LLM RCA on first no-progress event (not after 2 cycles)
            if no_progress and iteration > 1 and not self.llm_root_cause_analysis_triggered:
                llm_fixes = self._convergence.perform_llm_root_cause_analysis(project_path, compilation_result)
                if llm_fixes:
                    self.fixes_applied.extend(llm_fixes)
                    compilation_result = self._error_classifier.compile_fast(project_path)
                    current_error_count = len(compilation_result.get("errors", []))
                    self.error_count_history[-1] = current_error_count
                    if current_error_count < previous_error_count:
                        stagnation_iterations = 0
                        no_progress = False

            # Hard stop: unified threshold — halt if stagnation OR oscillation
            # reaches 2 cycles.  Since oscillation now feeds into stagnation_iterations,
            # a single counter governs both.
            if stagnation_iterations >= 2:
                halt_reason = "oscillation" if oscillation_iterations >= 2 else "stagnation"
                logger.warning(
                    f"[GATE-C] Convergence halted: {halt_reason} "
                    f"(stagnation={stagnation_iterations}, oscillation={oscillation_iterations}, "
                    f"errors={current_error_count})"
                )
                # Rollback to best known good state if we regressed
                if best_snapshot and best_error_count < current_error_count:
                    restored = self._restore_java_files(best_snapshot)
                    rollback_performed = True
                    logger.info(
                        f"[GATE-C] Rolled back {restored} files to best snapshot "
                        f"({best_error_count} errors vs current {current_error_count})"
                    )
                    compilation_result = self._error_classifier.compile_fast(project_path)
                    current_error_count = len(compilation_result.get("errors", []))
                    self.error_count_history.append(current_error_count)
                    logger.info(f"[GATE-C] Post-rollback error count: {current_error_count}")
                break

            previous_error_count = current_error_count

        # Step 8.5: Post-healing import sanitizer — remove project-local imports
        # that shadow JDK/Spring classes in _STUB_BLOCKLIST, and delete any
        # stub files that were erroneously generated for blocklisted names.
        sanitizer_fixes = self._sanitize_post_healing_imports(project_path)
        if sanitizer_fixes:
            self.fixes_applied.extend(sanitizer_fixes)
            # Re-compile after sanitizer to pick up the cleaned state
            compilation_result = self._error_classifier.compile_fast(project_path)
            current_error_count = len(compilation_result.get("errors", []))
            logger.info(
                f"[GATE-C] Post-healing sanitizer: {len(sanitizer_fixes)} fixes, "
                f"{current_error_count} errors remain"
            )

        # Step 8.6: BigDecimal double-wrapping sanitizer — remove
        # new BigDecimal(new BigDecimal(...)) and new BigDecimal(CobolMath.xxx(...))
        # that may have been introduced by registry-based fixers.
        bd_sanitizer_count = self._sanitize_redundant_bigdecimal(project_path)
        if bd_sanitizer_count > 0:
            compilation_result = self._error_classifier.compile_fast(project_path)
            current_error_count = len(compilation_result.get("errors", []))
            logger.info(
                f"[GATE-C] BigDecimal sanitizer: {bd_sanitizer_count} unwraps, "
                f"{current_error_count} errors remain"
            )

        # Step 9: Final Maven validation (authoritative) if convergence used javac
        # This ensures the final result is Maven-verified
        if compilation_result["success"] and self._error_classifier._javac_available is True:
            logger.info("[GATE-C] Running final Maven validation (authoritative)...")
            compilation_result = self._error_classifier.compile_full(project_path)
            if not compilation_result["success"]:
                logger.warning(
                    f"[GATE-C] javac passed but Maven found {len(compilation_result.get('errors', []))} errors -- "
                    "running one more fix iteration"
                )
                # One more fix pass with Maven errors
                extra_fixes = self._convergence.apply_convergence_phase_fixes(
                    project_path, compilation_result["errors"], iteration + 1,
                    {"focus": "Final Cleanup", "description": "Maven-only errors"})
                if extra_fixes:
                    self.fixes_applied.extend(extra_fixes)
                    compilation_result = self._error_classifier.compile_full(project_path)

        # NOTE: Gate D healing is NOT invoked here.  Gate C is responsible for
        # deterministic compilation fixes only.  Gate D (post-compilation
        # healing with LLM governor, field discovery, semantic healing, RCA)
        # is invoked by the orchestrator layer AFTER Gate C completes.
        # This avoids the dual-invocation problem where PostCompilationHealingModule
        # was called both inside Gate C and again in the orchestrator.

        # Step 9.5: Cross-service call audit (warnings; callee API index)
        cross_audit_warnings: List[str] = []
        if run_cross_service_audit:
            try:
                from .cross_service_audit import audit_cross_service_calls
                cross_audit_warnings = audit_cross_service_calls(project_path)
            except Exception as exc:
                logger.warning("[GATE-C] cross-service audit skipped: %s", exc)

        # Step 10: Final result
        all_fixes = (pic_x_fixes + registry_fixes + compatibility_fixes + ebcdic_fixes
                     + tostring_fixes + structural_fixes + self.fixes_applied)

        # Final error clustering for the result payload
        final_cluster = self._cluster_errors(compilation_result.get("errors", []))

        final_result = {
            "success": compilation_result["success"],
            "fixes_applied": all_fixes,
            "ir_truth_java_field_count": len(self.ir_type_truth),
            "ir_truth_entity_fixes": truth_entity_fixes,
            "cross_service_audit_warnings": cross_audit_warnings,
            "compilation_errors": compilation_result.get("errors", []),
            "iterations": iteration,
            "message": self._convergence.generate_result_message(compilation_result["success"], iteration),
            "pic_x_fixes": len(pic_x_fixes),
            "registry_fixes": len(registry_fixes),
            "compatibility_fixes": len(compatibility_fixes),
            "ebcdic_fixes": len(ebcdic_fixes),
            "tostring_fixes": len(tostring_fixes),
            "structural_fixes": len(structural_fixes),
            "type_consistency_fixes": len(self.fixes_applied),
            "convergence_strategy": {
                "error_count_history": self.error_count_history,
                "final_phase": self._convergence.get_convergence_phase(iteration)["focus"] if iteration > 0 else "None",
                "llm_root_cause_analysis_triggered": self.llm_root_cause_analysis_triggered,
                "convergence_achieved": compilation_result["success"],
                "error_fingerprint_history": error_fingerprint_history,
                "fix_fingerprint_history": fix_fingerprint_history,
                "oscillation_detected": oscillation_iterations > 0,
                "oscillation_iterations": oscillation_iterations,
                "oscillation_events": oscillation_events,
                "rollback_performed": rollback_performed,
                "best_error_count_seen": best_error_count,
                "iteration_telemetry": iteration_telemetry,
                "final_error_cluster": final_cluster,
            },
            "llm_governor_stats": self.llm_governor.get_governor_statistics() if self.llm_governor else None,
            "compilation_stats": self._error_classifier.get_compilation_stats(),
        }

        if final_result["success"]:
            logger.info(f"[GATE-C] Compilation success! {len(all_fixes)} fixes, {iteration} iterations")
        else:
            logger.error(
                f"[GATE-C] Failed after {iteration} iterations, "
                f"{len(compilation_result.get('errors', []))} errors remain "
                f"(top family: {final_cluster['top_family']})"
            )
            self._log_remaining_errors(compilation_result.get("errors", []))

        return final_result


    # ==================================================================
    # Post-healing import sanitizer
    # ==================================================================
    def _sanitize_post_healing_imports(self, project_path: Path) -> List[Dict[str, Any]]:
        """Remove project-local imports that shadow JDK/Spring classes.

        During the convergence loop, Gate C/D healing may add imports like
        ``import com.company.xxx.domain.JpaRepository`` when a stub file is
        generated for a blocklisted class.  Even after the stub-generation
        guards are in place, previously-generated output may still contain
        these toxic imports.  This pass:

        1. Scans every ``.java`` file for import lines whose simple class
           name is in ``_STUB_BLOCKLIST`` and whose package is NOT a
           well-known standard library prefix.
        2. Removes those import lines.
        3. Deletes any stub ``.java`` files whose class name matches a
           blocklisted entry.

        This is data-driven — the blocklist is the single source of truth.
        """
        # Standard prefixes that should NEVER be removed
        _SAFE_PREFIXES = (
            "java.", "javax.", "jakarta.",
            "org.springframework.", "org.hibernate.",
            "org.slf4j.", "org.apache.", "org.junit.",
            "lombok.",
        )

        blocklist = self._STUB_BLOCKLIST  # delegated via __getattr__
        import_re = re.compile(r'^\s*import\s+(static\s+)?([\w.]+)\s*;\s*$')
        fixes: List[Dict[str, Any]] = []

        src_root = project_path / "src" / "main" / "java"
        if not safe_exists(str(src_root)):
            src_root = project_path  # fallback

        # --- Pass 1: Remove toxic imports from .java files ---
        for java_file in src_root.rglob("*.java"):
            try:
                content = safe_read_text(str(java_file))
            except Exception:
                continue
            if not content:
                continue

            lines = content.split('\n')
            new_lines = []
            removed = []
            for line in lines:
                m = import_re.match(line)
                if m:
                    fqn = m.group(2)
                    simple_name = fqn.rsplit('.', 1)[-1] if '.' in fqn else fqn
                    is_safe = any(fqn.startswith(p) for p in _SAFE_PREFIXES)
                    if simple_name in blocklist and not is_safe:
                        removed.append(line.strip())
                        continue  # skip this import line
                new_lines.append(line)

            if removed:
                safe_write_text(str(java_file), '\n'.join(new_lines))
                fixes.append({
                    "file": str(java_file),
                    "fix_type": "post_healing_import_sanitizer",
                    "removed_imports": removed,
                })
                logger.info(
                    f"[GATE-C] Sanitizer: removed {len(removed)} toxic import(s) "
                    f"from {java_file.name}: {removed}"
                )

        # --- Pass 2: Delete stub files for blocklisted class names ---
        for java_file in src_root.rglob("*.java"):
            stem = java_file.stem  # e.g. "JpaRepository"
            if stem in blocklist:
                try:
                    java_file.unlink()
                    fixes.append({
                        "file": str(java_file),
                        "fix_type": "post_healing_stub_deletion",
                        "deleted_stub": stem,
                    })
                    logger.info(f"[GATE-C] Sanitizer: deleted blocklisted stub {java_file}")
                except Exception as e:
                    logger.warning(f"[GATE-C] Sanitizer: failed to delete {java_file}: {e}")

        return fixes

    def _sanitize_redundant_bigdecimal(self, project_path: Path) -> int:
        """Final sweep to unwrap redundant BigDecimal double-wrapping.

        Detects and fixes patterns like:
          - new BigDecimal(new BigDecimal(...))  -> new BigDecimal(...)
          - new BigDecimal(BigDecimal.valueOf(...))  -> BigDecimal.valueOf(...)
          - new BigDecimal(CobolMath.add(...))  -> CobolMath.add(...)

        These arise when the registry-based fixer wraps an expression that
        the template generator (or a previous fixer pass) already converted
        to BigDecimal.

        Returns the total number of unwraps performed.
        """
        import re
        total_unwraps = 0
        src_root = project_path / "src"
        if not src_root.exists():
            src_root = project_path

        for java_file in src_root.rglob("*.java"):
            try:
                content = java_file.read_text(encoding="utf-8")
                original = content

                # Pattern 1: new BigDecimal(new BigDecimal(...))
                # Use a loop because replacements may be nested
                for _ in range(5):
                    new_content = re.sub(
                        r'new\s+BigDecimal\(\s*(new\s+BigDecimal\([^)]*\))\s*\)',
                        r'\1',
                        content,
                    )
                    if new_content == content:
                        break
                    content = new_content

                # Pattern 2: new BigDecimal(BigDecimal.valueOf(...))
                content = re.sub(
                    r'new\s+BigDecimal\(\s*(BigDecimal\.valueOf\([^)]*\))\s*\)',
                    r'\1',
                    content,
                )

                # Pattern 3: new BigDecimal(CobolMath.xxx(...))
                content = re.sub(
                    r'new\s+BigDecimal\(\s*(CobolMath\.\w+\([^)]*\))\s*\)',
                    r'\1',
                    content,
                )

                # Pattern 4: new BigDecimal(BigDecimal.ZERO/ONE/TEN)
                content = re.sub(
                    r'new\s+BigDecimal\(\s*(BigDecimal\.(?:ZERO|ONE|TEN))\s*\)',
                    r'\1',
                    content,
                )

                # Pattern 5: new BigDecimal(obj.getXxx()) where getter returns BigDecimal.
                # In COBOL-to-Java financial migrations, all numeric fields are BigDecimal.
                # Wrapping a BigDecimal getter in new BigDecimal() causes
                # "no suitable constructor found for BigDecimal(BigDecimal)".
                # We unwrap any getter call inside new BigDecimal(...) — if the getter
                # actually returns String, the compiler will emit a type-mismatch error
                # that Gate C already knows how to fix (a much better position).
                content = re.sub(
                    r'new\s+BigDecimal\(\s*(\w+\.get\w+\(\))\s*\)',
                    r'\1',
                    content,
                )

                if content != original:
                    safe_write_text(java_file, content)
                    # Count how many replacements were made
                    file_unwraps = original.count("new BigDecimal(new BigDecimal(") + \
                                   original.count("new BigDecimal(BigDecimal.valueOf(") + \
                                   original.count("new BigDecimal(CobolMath.") + \
                                   original.count("new BigDecimal(BigDecimal.ZERO)") + \
                                   original.count("new BigDecimal(BigDecimal.ONE)") + \
                                   original.count("new BigDecimal(BigDecimal.TEN)")
                    total_unwraps += max(file_unwraps, 1)
                    logger.info(
                        f"[GATE-C] BigDecimal sanitizer: unwrapped {file_unwraps} "
                        f"redundant wrapping(s) in {java_file.name}"
                    )
            except Exception as e:
                logger.warning(f"[GATE-C] BigDecimal sanitizer: failed on {java_file}: {e}")

        return total_unwraps

    def _close_unclosed_comments_all_files(self, project_path: Path) -> int:
        """Pre-compilation pass: close unclosed block comments in all Java files.

        The LLM sometimes truncates Javadoc comments (``/**`` without ``*/``),
        causing cascading compilation errors: "unclosed comment",
        "reached end of file while parsing", "implicitly declared classes",
        and "compact source file should not have package declaration".

        This runs the same ``_close_unclosed_block_comments`` logic from
        StructuralFixers on every Java file before the first compilation,
        so these errors never enter the convergence loop.

        Returns the number of files that were repaired.
        """
        files_fixed = 0
        src_root = project_path / "src"
        if not src_root.exists():
            src_root = project_path

        for java_file in src_root.rglob("*.java"):
            try:
                content = safe_read_text(java_file)
                if not content:
                    continue
                lines = content.split('\n')
                fixed_lines = StructuralFixers._close_unclosed_block_comments(lines)
                fixed_content = '\n'.join(fixed_lines)
                if fixed_content != content:
                    safe_write_text(java_file, fixed_content)
                    files_fixed += 1
                    logger.info(f"[GATE-C] Closed unclosed block comment(s) in {java_file.name}")
            except Exception as e:
                logger.warning(f"[GATE-C] Unclosed comment fix failed on {java_file}: {e}")

        return files_fixed

    # ==================================================================
    # Gate D healing (post-compilation) — DEPRECATED
    # ==================================================================
    def _apply_gate_d_healing(self, project_path: Path, compilation_result: Dict[str, Any],
                              ir_program) -> List[Dict[str, Any]]:
        """DEPRECATED: Gate D is now invoked by the orchestrator, not by Gate C.

        This method is retained for backward compatibility with the legacy
        ``cobol_conversion_service`` pipeline.  The modular pipeline
        (``generation_orchestrator``) uses ``GateDIntegration`` directly
        after Gate C completes, avoiding the dual-invocation problem.
        """
        if compilation_result["success"]:
            return []
        gate_d_fixes: List[Dict[str, Any]] = []
        try:
            try:
                from ..post_compilation_healing_module import PostCompilationHealingModule
            except ImportError:
                from core.post_compilation_healing_module import PostCompilationHealingModule
            gate_d = PostCompilationHealingModule(
                enhanced_registry=self.enhanced_registry, ir_program=ir_program)
            healing = gate_d.heal_compilation_errors(project_path)
            if healing.success:
                logger.info(f"✅ Gate D healing successful: {healing.message}")
            gate_d_fixes = healing.healing_actions
        except ImportError:
            logger.warning("Gate D not available — skipping")
        except Exception as e:
            logger.error(f"Gate D healing failed: {e}")
        return gate_d_fixes

    # ==================================================================
    # Validation
    # ==================================================================
    def validate_enhanced_variable_registry_consistency(self, ir_program) -> List[Dict[str, Any]]:
        """Validate Enhanced Variable Registry type consistency."""
        issues: List[Dict[str, Any]] = []
        try:
            metadata = ir_program.get("metadata", {}) if isinstance(ir_program, dict) else getattr(ir_program, 'metadata', {})
            enhanced_registry = metadata.get("enhanced_variable_registry") if isinstance(metadata, dict) else getattr(metadata, 'enhanced_variable_registry', None)
            if not enhanced_registry:
                return issues
            field_mappings = enhanced_registry.get("field_type_mappings", {}) if isinstance(enhanced_registry, dict) else getattr(enhanced_registry, 'field_type_mappings', {})
            for field_name, field_data in field_mappings.items():
                if isinstance(field_data, dict):
                    cti = field_data.get("cobol_type_info", {})
                    pic = cti.get("pic_clause", "")
                    purpose = cti.get("purpose", "")
                    java_type = cti.get("java_type", "")
                    if purpose == "NUMERIC" and pic and re.match(r'^9\([0-9]+\)', pic.strip()):
                        if java_type == "String":
                            issues.append({"field": field_name, "issue": "numeric_field_mapped_to_string",
                                           "description": f"Numeric field {field_name} with PIC {pic} mapped to String",
                                           "severity": "ERROR"})
                    fd_domain = field_data.get("domain_type", "")
                    if java_type and fd_domain and java_type != fd_domain:
                        issues.append({"field": field_name, "issue": "inconsistent_domain_type",
                                       "description": f"Inconsistent: java_type={java_type}, domain_type={fd_domain}",
                                       "severity": "WARNING"})
        except Exception as e:
            issues.append({"field": "SYSTEM", "issue": "validation_error",
                           "description": f"Failed to validate: {e}", "severity": "ERROR"})
        return issues

    # ==================================================================
    # Report generation
    # ==================================================================
    def generate_fix_report(self) -> str:
        return self.generate_enhanced_fix_report()

    def generate_enhanced_fix_report(self) -> str:
        """Generate a comprehensive fix report."""
        lines = ["=" * 60, "GATE C — TYPE CONSISTENCY FIX REPORT", "=" * 60, ""]
        lines.append(f"Total fixes applied: {len(self.fixes_applied)}")
        lines.append(f"Compilation attempts: {self.compilation_attempts}")
        lines.append(f"Error count history: {self.error_count_history}")
        lines.append(f"LLM RCA triggered: {self.llm_root_cause_analysis_triggered}")
        lines.append("")
        if self.fixes_applied:
            lines.append("Fixes:")
            for i, fix in enumerate(self.fixes_applied[:20], 1):
                desc = fix.get("description", fix.get("type", "unknown"))
                lines.append(f"  {i}. {desc}")
            if len(self.fixes_applied) > 20:
                lines.append(f"  ... and {len(self.fixes_applied) - 20} more")
        return "\n".join(lines)

    # ==================================================================
    # Shared utility methods
    # ==================================================================
    def _to_camel_case(self, name: str) -> str:
        if not name:
            return ""
        parts = re.split(r'[-_\s]+', name.lower())
        return parts[0] + ''.join(w.capitalize() for w in parts[1:]) if parts else name.lower()

    def _to_pascal_case(self, name: str) -> str:
        if not name:
            return ""
        parts = re.split(r'[-_\s]+', name.lower())
        return ''.join(w.capitalize() for w in parts) if parts else name.capitalize()

    def _pascal_to_camel_case(self, name: str) -> str:
        return name[0].lower() + name[1:] if len(name) > 1 else name.lower()

    def _pascal_to_snake_case(self, name: str) -> str:
        return re.sub(r'([a-z0-9])([A-Z])', r'\1_\2', name).lower() if name else ""

    def _pascal_to_kebab_case(self, name: str) -> str:
        return re.sub(r'([a-z0-9])([A-Z])', r'\1-\2', name).lower() if name else ""

    def _camel_to_snake_case(self, name: str) -> str:
        return re.sub(r'([a-z0-9])([A-Z])', r'\1_\2', name).lower() if name else ""

    def _camel_to_kebab_case(self, name: str) -> str:
        return re.sub(r'([a-z0-9])([A-Z])', r'\1-\2', name).lower() if name else ""

    def _extract_balanced_argument(self, line: str, start_index: int) -> str:
        """Extract a method argument handling nested parentheses."""
        return extract_balanced_argument(line, start_index)

    def _trim_existing_conversion_calls(self, value: str) -> str:
        """Trim existing .toString()/.toPlainString() calls to prevent double-wrapping."""
        v = value.strip()
        if v.endswith('.toString()'):
            v = v[:-11]
        if v.endswith('.toPlainString()'):
            v = v[:-16]
        if v.startswith('String.valueOf(') and v.endswith(')'):
            idx = v.find('(') + 1
            inner = extract_balanced_argument(v, idx)
            if inner:
                v = inner
        if v.startswith('(') and v.endswith(')'):
            inner = extract_balanced_argument(v, 1)
            if inner and len(inner) == len(v) - 2:
                v = inner
        return v.strip()

    def _find_file_in_project(self, project_path: Path, file_path: str) -> Optional[Path]:
        return self._error_classifier.find_file_in_project(project_path, file_path)

    def _log_remaining_errors(self, errors: List[Any]):
        for error in errors[:10]:
            if isinstance(error, dict):
                logger.error(f"  {error.get('file', '?')}:{error.get('line', '?')} — {error.get('message', '?')}")
            else:
                logger.error(f"  {error}")

    # ==================================================================
    # Delegation bridges — these methods are called by sub-modules
    # and delegate to the original monolith methods.
    # All remaining fix methods (~4000 lines) are inherited from
    # _OriginalMethodsMixin via __getattr__.
    # ==================================================================
    def __getattr__(self, name):
        """
        Fallback attribute lookup: if a method isn't found on this class,
        look it up on the original monolith class (lazy-loaded mixin).
        This allows sub-modules to call self.engine._fix_xxx() methods
        that haven't been extracted yet.
        """
        # Avoid infinite recursion for dunder attributes
        if name.startswith('__'):
            raise AttributeError(name)
        
        # Lazy-load the original class
        try:
            OriginalClass = _get_original_class()
            attr = getattr(OriginalClass, name, None)
            if attr is not None:
                if callable(attr):
                    import types
                    # Bind the method to this instance
                    return types.MethodType(attr, self)
                else:
                    # Non-callable class attributes (e.g. _STUB_BLOCKLIST set)
                    # return directly without binding
                    return attr
        except Exception:
            pass
        raise AttributeError(f"'{type(self).__name__}' object has no attribute '{name}'")
