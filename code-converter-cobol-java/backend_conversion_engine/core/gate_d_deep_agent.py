"""
Gate D Deep Agent — Semantic Healing with IR Ground Truth.

This module contains:
  - ``GateDTools``: Eleven tools available to the Gate D agent for compilation,
    file I/O, IR lookup, variable registry queries, deterministic healing,
    blueprint queries, program summaries, COBOL AST lookup, and Java method
    AST extraction (tree-sitter).
  - ``GateDDeepAgent`` (Task 5.2): Observe->plan->act loop powered by LangGraph.

All file writes go through ``write_java_file()`` (atomic temp-file-then-rename).
All rollbacks go through ``rollback_file()`` — callers MUST check the return
value and set ``state['halt'] = True`` if it returns ``False``.

Requirements traced: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 3.9, 3.10
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import platform
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set

from langgraph.graph import StateGraph, END

from core.deep_agent_models import (
    CompileError,
    CompileResult,
    ComplexityTier,
    ExceptionAntiPattern,
    ErrorFamily,
    ExceptionTelemetry,
    FAMILY_PRIORITY,
    GateDResult,
    GateDState,
    IterationSnapshot,
    IterationTelemetry,
    LLMPhase,
    MECHANICAL_FAMILIES,
    OscillationTracker,
    SELECTIVE_LLM_FAMILIES,
)
from core.exception_mapping import (
    TAXONOMY_SPECS,
    JavaExceptionSpec,
    SqlcodeMapper,
    CicsRespMapper,
    _ensure_exception_imports,
)
from core.compile_log_parser import normalize_maven_report_path
from core.java_method_utils import (
    find_method_span as _jmu_find_method_span,
    replace_method_body as _jmu_replace_method_body,
    scan_balanced_brace as _jmu_scan_balanced_brace,
)
from utils.path_utils import safe_mkdir, safe_write_text

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Java method line detection (Gate D Deep Agent — enclosing method / header)
# ---------------------------------------------------------------------------

_METHOD_WITH_ACCESS = re.compile(
    r"(?:public|private|protected)\s+"
    r"(?:static\s+)?(?:final\s+)?(?:synchronized\s+)?"
    r"([\w<>\[\],\s]+?)\s+(\w+)\s*\(",
)

# Package-private / default access: optional static/final/synchronized, then return type + name + (
_PKG_METHOD = re.compile(
    r"(?:static\s+)?(?:final\s+)?(?:synchronized\s+)?"
    r"([\w<>\[\],\s]+?)\s+(\w+)\s*\(",
)

_BAD_JAVA_IDS = frozenset({
    "class", "interface", "enum", "new", "return", "throw", "if", "for",
    "while", "catch", "try", "switch", "synchronized", "import", "package",
})

# False positives when scanning javac context lines / generated stubs — not method names.
_METHOD_NAME_BLOCKLIST = frozenset({
    "class", "interface", "enum", "new", "return", "throw", "if", "for",
    "while", "catch", "try", "switch", "synchronized", "import", "package",
    "static", "final", "void", "super", "this", "else", "case", "default",
    "break", "continue", "assert", "var", "goto", "null", "true", "false",
    "program", "field", "modifier", "failure", "operations",
})

# Typical java.lang / java.io types mistaken for method names when regex hits the wrong span.
_COMMON_EXCEPTION_CLASS_NAMES = frozenset({
    "Exception", "Throwable", "Error", "RuntimeException", "IOException",
    "SQLException", "NullPointerException", "IllegalArgumentException",
    "IllegalStateException", "IndexOutOfBoundsException",
    "UnsupportedOperationException", "ClassNotFoundException",
    "NoSuchMethodException", "AssertionError", "CloneNotSupportedException",
    "InterruptedException", "NumberFormatException", "ParseException",
    "ArithmeticException", "ArrayIndexOutOfBoundsException", "ClassCastException",
    "StringIndexOutOfBoundsException", "NegativeArraySizeException",
    "ConcurrentModificationException", "IllegalAccessException",
    "InstantiationException", "InstantiationError", "OutOfMemoryError",
    "StackOverflowError", "VirtualMachineError", "SecurityException",
    "TypeNotPresentException", "UndeclaredThrowableException", "LinkageError",
    "NoClassDefFoundError", "UnknownError", "ThreadDeath",
})


def _looks_like_exception_type_identifier(name: str) -> bool:
    if name in _COMMON_EXCEPTION_CLASS_NAMES:
        return True
    if name.endswith("Exception") or name.endswith("Throwable"):
        return True
    return False


def _is_valid_method_identifier_for_extraction(
    name: str, class_name: Optional[str],
) -> bool:
    """Reject keywords and exception type names; allow constructors (name == class_name)."""
    if not name:
        return False
    if class_name and name == class_name:
        return True
    if name.lower() in _METHOD_NAME_BLOCKLIST:
        return False
    if _looks_like_exception_type_identifier(name):
        return False
    return True


def _method_name_from_javac_message(msg: str) -> Optional[str]:
    """Extract Java method name from javac ``symbol: method foo`` (incl. merged lines)."""
    if not msg:
        return None
    m = re.search(r"symbol:\s*method\s+(\w+)", msg, re.IGNORECASE)
    if m:
        return m.group(1)
    m = re.search(r"cannot find symbol[^\n]*method\s+(\w+)", msg, re.IGNORECASE)
    if m:
        return m.group(1)
    return None


def _match_method_name_in_line(line: str, class_name: Optional[str]) -> Optional[str]:
    """Return Java method/constructor name if *line* looks like a method declaration."""
    if not line or not line.strip():
        return None
    if re.search(r"\b(class|interface|enum)\s+\w+", line):
        return None
    m = _METHOD_WITH_ACCESS.search(line)
    if m:
        return_type, name = m.group(1).strip(), m.group(2)
        if return_type in ("class", "interface", "enum", "new"):
            return None
        if name in ("class", "interface", "enum"):
            return None
        if class_name and name == class_name:
            return name
        if not _is_valid_method_identifier_for_extraction(name, class_name):
            return None
        return name
    m2 = _PKG_METHOD.search(line)
    if not m2:
        return None
    return_type, name = m2.group(1).strip(), m2.group(2)
    if return_type in _BAD_JAVA_IDS or name in _BAD_JAVA_IDS:
        return None
    if return_type in ("class", "interface", "enum"):
        return None
    if class_name and name == class_name:
        return name
    if not _is_valid_method_identifier_for_extraction(name, class_name):
        return None
    return name


def compute_error_fingerprint(errors: List[dict]) -> str:
    """SHA-1 fingerprint of sorted deduplicated error signatures (same as OBSERVE)."""
    sigs = set()
    for err in errors:
        raw = err.get("message", "") if isinstance(err, dict) else ""
        if not isinstance(raw, str):
            raw = str(raw)
        idx = raw.lower().find("error:")
        sig = raw[idx + len("error:"):].strip() if idx >= 0 else raw.strip()
        sigs.add(sig)
    sorted_sigs = sorted(sigs)
    return hashlib.sha1("\n".join(sorted_sigs).encode("utf-8")).hexdigest()[:12]


# ---------------------------------------------------------------------------
# 9-family error classifier (module-level, pure function)
# ---------------------------------------------------------------------------

def classify_error(message: str) -> str:
    """Classify a javac error message into one of nine root-cause families.

    Delegates to :func:`core.compile_log_parser.classify_error_family` so
    that the deep agent, the integration path, ``cluster_errors``, and the
    structured ``compilation_errors.json`` all use the same classification
    logic (single source of truth).

    Returns one of: "CONSTRUCTOR", "ARITHMETIC", "CONTRACT_MISMATCH",
    "IMPORT_POISON", "TYPE_DRIFT", "STUB_COLLISION", "ANNOTATION",
    "SYNTAX", "OTHER".
    """
    from core.compile_log_parser import classify_error_family
    return classify_error_family(message)


# ---------------------------------------------------------------------------
# Error clustering with deduplication (module-level)
# ---------------------------------------------------------------------------

# Regex for Maven continuation lines: whitespace then "symbol:" or "location:"
_CONTINUATION_RE = re.compile(r"^\s+(symbol:|location:)")


def annotate_body_with_errors(
    body: str,
    errors: List[dict],
    body_start_line: int,
) -> str:
    """Annotate a code block with line numbers and inline error markers.

    Each line of *body* is prefixed with its file-level line number.  Lines
    that correspond to an error's ``line`` field are prefixed with ``>>>``
    and the error message is appended inline so the LLM can see exactly what
    is wrong without cross-referencing a separate error list.

    *body_start_line* is the 1-indexed file line number of the first line of
    *body*.  If it is ``<= 0`` the body is returned unchanged (we lack the
    mapping information to annotate).
    """
    if body_start_line <= 0 or not body or not errors:
        return body

    error_map: Dict[int, List[str]] = {}
    for err in errors:
        ln = err.get("line", 0)
        if ln > 0:
            error_map.setdefault(ln, []).append(err.get("message", ""))

    lines = body.splitlines()
    annotated: List[str] = []
    for idx, line in enumerate(lines):
        file_line = body_start_line + idx
        msgs = error_map.get(file_line)
        if msgs:
            combined = "; ".join(m for m in msgs if m)
            annotated.append(f"{file_line:>6} | >>> {line}  // ERROR: {combined}")
        else:
            annotated.append(f"{file_line:>6} |     {line}")
    return "\n".join(annotated)


def cluster_errors(errors: List[dict], *, priority_order: tuple = FAMILY_PRIORITY) -> dict:
    """Cluster compilation errors by root-cause family with deduplication.

    Requirements traced: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8
    """
    if not errors:
        return {"total_errors": 0, "families": {}, "top_family": "NONE", "sample_errors": {}}

    # Step 1: Merge Maven continuation lines into preceding error message
    merged_messages: List[str] = []
    for err in errors:
        raw = err.get("message", "") if isinstance(err, dict) else ""
        if not isinstance(raw, str):
            raw = str(raw)
        lines = raw.splitlines()
        consolidated: List[str] = []
        for line in lines:
            if _CONTINUATION_RE.match(line) and consolidated:
                consolidated[-1] = consolidated[-1] + " (" + line.strip() + ")"
            else:
                consolidated.append(line)
        merged_messages.append("\n".join(consolidated))

    # Step 2: Extract Error_Signature — strip everything before and including "error:"
    signatures: List[str] = []
    for msg in merged_messages:
        idx = msg.lower().find("error:")
        if idx >= 0:
            sig = msg[idx + len("error:"):].strip()
        else:
            sig = msg.strip()
        signatures.append(sig)

    # Step 3: Deduplicate by Error_Signature, classify each unique signature
    seen_sigs: dict = {}  # sig -> family
    family_counts: dict = {}
    sample_errors: dict = {}

    for sig, msg in zip(signatures, merged_messages):
        if sig in seen_sigs:
            continue
        family = classify_error(sig)
        seen_sigs[sig] = family
        family_counts[family] = family_counts.get(family, 0) + 1
        samples = sample_errors.setdefault(family, [])
        if len(samples) < 3:
            samples.append(msg)

    total = sum(family_counts.values())

    # Step 4: Determine top_family with tie-breaking by priority_order
    top_family = "NONE"
    top_count = 0
    top_priority = len(priority_order)  # worst possible priority
    for fam, count in family_counts.items():
        try:
            prio = priority_order.index(fam)
        except ValueError:
            prio = len(priority_order)
        if count > top_count or (count == top_count and prio < top_priority):
            top_family = fam
            top_count = count
            top_priority = prio

    return {
        "total_errors": total,
        "families": family_counts,
        "top_family": top_family,
        "sample_errors": sample_errors,
    }


def detect_oscillation(
    tracker: OscillationTracker,
    error_fp: str,
    fix_fp: str,
    error_count: int,
    prev_error_count: int,
) -> Optional[str]:
    """Evaluate three oscillation conditions and record at most one event.

    Conditions (all matched conditions are captured in the event's ``reasons``
    list, but ``oscillation_event_count`` increments by at most 1):

    1. **Two-cycle**: ``error_fp[N] == error_fp[N-2]`` and
       ``error_fp[N] != error_fp[N-1]``.  Requires
       ``len(error_fingerprint_history) >= 2`` *before* appending the current
       fingerprint (i.e. ≥3 total after append).
    2. **Repeated ineffective fix**: ``fix_fp[N] == fix_fp[N-1]`` and
       ``error_count >= prev_error_count``.  Requires
       ``len(fix_fingerprint_history) >= 1`` *before* appending.
    3. **Stagnation**: error count did not decrease for two consecutive
       iterations.  Requires ``len(prev_error_counts) >= 1`` *before*
       appending (i.e. ≥2 total after append).

    Returns the primary oscillation reason string if an event is detected,
    else ``None``.

    Requirements traced: 4.1, 4.2, 4.3
    """
    reasons: List[str] = []

    # --- Condition 1: Two-cycle pattern ---
    # Need at least 2 entries BEFORE appending (positions N-2 and N-1 exist)
    if len(tracker.error_fingerprint_history) >= 2:
        fp_n_minus_2 = tracker.error_fingerprint_history[-2]
        fp_n_minus_1 = tracker.error_fingerprint_history[-1]
        if error_fp == fp_n_minus_2 and error_fp != fp_n_minus_1:
            reasons.append("two_cycle")

    # --- Condition 2: Repeated ineffective fix ---
    # Need at least 1 entry BEFORE appending (position N-1 exists)
    if len(tracker.fix_fingerprint_history) >= 1:
        if fix_fp == tracker.fix_fingerprint_history[-1] and error_count >= prev_error_count:
            reasons.append("repeated_ineffective_fix")

    # --- Condition 3: Stagnation ---
    # Need at least 1 entry BEFORE appending (so >=2 total after append)
    if len(tracker.prev_error_counts) >= 1:
        prev_prev = tracker.prev_error_counts[-1]
        # Stagnation: error count did not decrease for two consecutive iterations
        # prev_prev -> prev_error_count was non-decreasing, AND
        # prev_error_count -> error_count is also non-decreasing
        if prev_error_count >= prev_prev and error_count >= prev_error_count:
            reasons.append("stagnation")

    # --- ALWAYS append to tracker history ---
    tracker.error_fingerprint_history.append(error_fp)
    tracker.fix_fingerprint_history.append(fix_fp)
    tracker.prev_error_counts.append(error_count)

    # --- Record at most one oscillation event ---
    if reasons:
        tracker.oscillation_event_count += 1
        event = {
            "reasons": reasons,
            "error_count": error_count,
            "error_fingerprint": error_fp,
            "fix_fingerprint": fix_fp,
        }
        tracker.oscillation_events.append(event)
        # Primary reason: stagnation > two_cycle > repeated_ineffective_fix
        if "stagnation" in reasons:
            return "stagnation"
        elif "two_cycle" in reasons:
            return "two_cycle"
        else:
            return reasons[0]

    return None


def snapshot_and_rollback(
    tracker: OscillationTracker,
    project_path: Path,
    current_error_count: int,
) -> bool:
    """Restore Java files from the best snapshot if oscillation threshold is met.

    Performs rollback only when ``tracker.oscillation_event_count >= 2`` **and**
    ``tracker.best_error_count < current_error_count``.

    Snapshot source resolution:
    1. ``tracker.best_snapshot`` (in-memory dict) — preferred for ≤100 files.
    2. ``tracker.best_snapshot_dir`` (temp directory) — used for >100 files.
    3. If both are ``None``, rollback is not possible.

    Returns ``True`` if rollback was performed, ``False`` otherwise.
    File write failures are logged and cause an immediate ``False`` return.

    Requirements traced: 4.4, 4.5, 4.6, 4.7, 4.8, 4.9, 4.10, 4.11, 4.12
    """
    # Guard: oscillation threshold not reached
    if tracker.oscillation_event_count < 2:
        return False

    # Guard: best snapshot is not better than current state
    if tracker.best_error_count >= current_error_count:
        return False

    # --- In-memory snapshot rollback ---
    if tracker.best_snapshot is not None:
        try:
            for rel_path, content in tracker.best_snapshot.items():
                target = project_path / rel_path
                safe_mkdir(target.parent)
                safe_write_text(target, content)
            logger.info(
                "Rolled back %d files from in-memory best snapshot "
                "(best_error_count=%d, current=%d)",
                len(tracker.best_snapshot),
                tracker.best_error_count,
                current_error_count,
            )
            return True
        except OSError as exc:
            logger.error("Rollback from in-memory snapshot failed: %s", exc)
            return False

    # --- Disk-based snapshot rollback (>100 files) ---
    if tracker.best_snapshot_dir is not None:
        try:
            snapshot_dir = tracker.best_snapshot_dir
            file_count = 0
            for src_file in snapshot_dir.rglob("*.java"):
                rel = src_file.relative_to(snapshot_dir)
                target = project_path / rel
                safe_mkdir(target.parent)
                shutil.copy2(str(src_file), str(target))
                file_count += 1
            logger.info(
                "Rolled back %d files from disk snapshot %s "
                "(best_error_count=%d, current=%d)",
                file_count,
                snapshot_dir,
                tracker.best_error_count,
                current_error_count,
            )
            return True
        except OSError as exc:
            logger.error("Rollback from disk snapshot failed: %s", exc)
            return False

    # Neither snapshot source available
    logger.warning(
        "Oscillation threshold reached but no snapshot available for rollback"
    )
    return False


def get_llm_phase(iteration: int, *, stagnation_count: int = 0) -> str:
    """Return the LLM escalation phase based on Maven error-count stagnation.

    Phase escalation is driven by *stagnation*, not fixed iteration numbers.
    ``stagnation_count`` must be **maven_stagnation_count**: consecutive
    observe-step compiles where the error count did not **decrease** vs the
    previous observe (same count, regression, or stuck at zero). Resets when
    ``cur_errors < prev_errors``. This is **not** the same as
    ``oscillation_event_count`` (pattern-based fingerprint/fix cycles).

    * stagnation_count == 0  -> DETERMINISTIC_ONLY
    * stagnation_count == 1  -> SELECTIVE_LLM
    * stagnation_count >= 2  -> FINAL_REFACTORING

    The ``iteration`` parameter is kept for logging/telemetry but does NOT
    drive the phase decision.  If ``iteration > 20`` we force MANUAL_REVIEW
    as a safety cap.

    Defensive: iteration <= 0 is treated as DETERMINISTIC_ONLY.
    """
    if iteration > 20:
        return LLMPhase.MANUAL_REVIEW.value
    if stagnation_count == 0:
        return LLMPhase.DETERMINISTIC_ONLY.value
    if stagnation_count == 1:
        return LLMPhase.SELECTIVE_LLM.value
    return LLMPhase.FINAL_REFACTORING.value



# ---------------------------------------------------------------------------
# Exception anti-pattern detection (Task 9.1)
# ---------------------------------------------------------------------------

_CATCH_RE = re.compile(r"catch\s*\(\s*(\w+)\s+\w+\s*\)")
_RUNTIME_CATCH_RE = re.compile(r"catch\s*\(\s*RuntimeException\s+\w+\s*\)")


def _is_trivial_body(catch_body: str) -> bool:
    """Return True if *catch_body* is empty or log-only (no rethrow)."""
    stripped = catch_body.strip().strip("{}")
    if not stripped:
        return True
    lines = [l.strip() for l in stripped.splitlines() if l.strip()]
    if not lines:
        return True
    for line in lines:
        low = line.lower()
        if any(kw in low for kw in ("throw", "return", "system.exit")):
            return False
    return True


def _extract_catch_blocks(java_source: str) -> List[dict]:
    """Extract catch blocks with their types and bodies from Java source."""
    blocks = []
    for m in _CATCH_RE.finditer(java_source):
        exc_type = m.group(1)
        # Find the opening brace after the catch
        start = java_source.find("{", m.end())
        if start < 0:
            continue
        # Simple brace-counting to find the matching close
        depth = 1
        pos = start + 1
        while pos < len(java_source) and depth > 0:
            if java_source[pos] == "{":
                depth += 1
            elif java_source[pos] == "}":
                depth -= 1
            pos += 1
        body = java_source[start + 1:pos - 1] if depth == 0 else ""
        blocks.append({
            "exception_type": exc_type,
            "body": body,
            "start": m.start(),
            "end": pos,
        })
    return blocks


def detect_exception_mismatches(
    java_source: str,
    ir_paragraphs: List[dict],
) -> List[tuple]:
    """Detect exception anti-patterns in generated Java source.

    Returns a list of ``(ExceptionAntiPattern, location, details)`` tuples.

    Parameters
    ----------
    java_source:
        The full Java source text of a single file.
    ir_paragraphs:
        List of IR paragraph dicts for the program (from ``procedure_division.paragraphs``).
    """
    violations: List[tuple] = []
    if not java_source or not ir_paragraphs:
        return violations

    catch_blocks = _extract_catch_blocks(java_source)

    # Build a set of IR conditions present across all paragraphs
    has_sql_context = False
    has_cics_context = False
    ir_handler_types: set = set()

    for para in ir_paragraphs:
        for stmt in para.get("statements", []):
            data = stmt.get("data", {})
            stype = stmt.get("stype", "")

            if data.get("at_end") or data.get("not_at_end"):
                ir_handler_types.add("AT_END")
            if data.get("invalid_key") or data.get("not_invalid_key"):
                ir_handler_types.add("INVALID_KEY")
            if data.get("on_size_error") or data.get("size_error_handler"):
                ir_handler_types.add("ON_SIZE_ERROR")

            sql_ctx = data.get("sql_context") or stmt.get("sql_context")
            if sql_ctx or stype in ("EXEC_SQL", "SQL"):
                has_sql_context = True

            cics_ctx = data.get("cics_context") or stmt.get("cics_context")
            if cics_ctx or stype in ("EXEC_CICS", "CICS"):
                has_cics_context = True

            # Generic error_handlers dict
            handlers = data.get("error_handlers") or stmt.get("error_handlers")
            if isinstance(handlers, dict):
                ir_handler_types.update(handlers.keys())
            elif isinstance(handlers, list):
                for h in handlers:
                    if isinstance(h, dict) and "handler_type" in h:
                        ir_handler_types.add(h["handler_type"])

    # Pattern 1: SWALLOWED_GENERIC — RuntimeException catch with IR error nodes
    if ir_handler_types or has_sql_context or has_cics_context:
        for cb in catch_blocks:
            if cb["exception_type"] == "RuntimeException":
                details = "catch(RuntimeException) in file with IR error-handling nodes"
                if _is_trivial_body(cb["body"]):
                    details += " [trivial body: empty or log-only]"
                violations.append((
                    ExceptionAntiPattern.SWALLOWED_GENERIC,
                    f"offset:{cb['start']}",
                    details,
                ))

    # Pattern 2: WRONG_SQL_TYPE — catch type doesn't match SqlcodeMapper
    if has_sql_context:
        for cb in catch_blocks:
            exc = cb["exception_type"]
            if exc.startswith("CobolSql") and exc in TAXONOMY_SPECS:
                # Check if this is the right SQL type — simplified: if there's
                # a specific SQL context we can cross-reference, flag mismatches
                pass  # Full cross-reference requires per-method IR mapping

    # Pattern 3: WRONG_CICS_TYPE — similar to WRONG_SQL_TYPE for CICS
    # (Full implementation requires per-method IR cross-reference)

    # Pattern 4: UNHANDLED_SQL — IR has sql_context but no try-catch
    if has_sql_context:
        has_sql_catch = any(
            cb["exception_type"].startswith("CobolSql") or
            cb["exception_type"] in ("SQLException", "RuntimeException")
            for cb in catch_blocks
        )
        if not has_sql_catch:
            violations.append((
                ExceptionAntiPattern.UNHANDLED_SQL,
                "file-level",
                "IR has sql_context but no SQL exception catch block found",
            ))

    # Pattern 5: UNHANDLED_CICS — IR has cics_context but no try-catch
    if has_cics_context:
        has_cics_catch = any(
            cb["exception_type"].startswith("CobolCics") or
            cb["exception_type"] in ("RuntimeException",)
            for cb in catch_blocks
        )
        if not has_cics_catch:
            violations.append((
                ExceptionAntiPattern.UNHANDLED_CICS,
                "file-level",
                "IR has cics_context but no CICS exception catch block found",
            ))

    # Pattern 6: EXCEPTION_MISMATCH — IR handler type vs catch clause type
    _HANDLER_TO_SPEC = {
        "AT_END": "CobolAtEndException",
        "INVALID_KEY": "CobolInvalidKeyException",
        "ON_SIZE_ERROR": "CobolSizeOverflowException",
    }
    for handler_type in ir_handler_types:
        expected_class = _HANDLER_TO_SPEC.get(handler_type)
        if not expected_class:
            continue
        # Check if any catch block uses the expected class
        has_correct = any(
            cb["exception_type"] == expected_class for cb in catch_blocks
        )
        if not has_correct and catch_blocks:
            # There are catch blocks but none match the expected type
            violations.append((
                ExceptionAntiPattern.EXCEPTION_MISMATCH,
                f"handler:{handler_type}",
                f"IR handler {handler_type} expects {expected_class} but not found in catch clauses",
            ))

    return violations


# ---------------------------------------------------------------------------
# Exception correction (Task 10.1)
# ---------------------------------------------------------------------------

def _build_typed_catch_from_ir(
    matched_catch: dict,
    ir_paragraph: dict,
) -> Optional[str]:
    """Build a typed catch block from IR error handler conditions.

    Walks the IR paragraph's statements to find the first error handler
    condition and returns a typed catch block string. Returns ``None`` if
    no matching condition is found (triggers L3 on LangGraph, L4 on legacy).
    """
    if not ir_paragraph:
        return None

    _CONDITION_MAP = {
        "AT_END": ("CobolAtEndException", "com.migration.runtime.exception"),
        "INVALID_KEY": ("CobolInvalidKeyException", "com.migration.runtime.exception"),
        "ON_SIZE_ERROR": ("CobolSizeOverflowException", "com.migration.runtime.exception"),
    }

    for stmt in ir_paragraph.get("statements", []):
        data = stmt.get("data", {})
        if data.get("at_end") or data.get("not_at_end"):
            cls, pkg = _CONDITION_MAP["AT_END"]
            return f"catch ({cls} e) {{\n    // AT END handler from IR\n    throw e;\n}}"
        if data.get("invalid_key") or data.get("not_invalid_key"):
            cls, pkg = _CONDITION_MAP["INVALID_KEY"]
            return f"catch ({cls} e) {{\n    // INVALID KEY handler from IR\n    throw e;\n}}"
        if data.get("on_size_error") or data.get("size_error_handler"):
            cls, pkg = _CONDITION_MAP["ON_SIZE_ERROR"]
            return f"catch ({cls} e) {{\n    // ON SIZE ERROR handler from IR\n    throw e;\n}}"

    return None


def heal_exception_violation(
    violation: tuple,
    java_source: str,
    ir_paragraph: Optional[dict],
    config: dict,
) -> Optional[str]:
    """Apply L1/L2/L4 correction for an exception anti-pattern.

    This module-level function handles deterministic corrections only.
    L3 (LLM-assisted) is scoped to ``GateDDeepAgent._heal_exception_violation()``.

    Parameters
    ----------
    violation:
        ``(ExceptionAntiPattern, location, details)`` tuple.
    java_source:
        Current Java source text.
    ir_paragraph:
        IR paragraph dict for cross-reference (may be None).
    config:
        Generation config dict.

    Returns
    -------
    Optional[str]
        Corrected Java source, or ``None`` if no correction could be applied.
    """
    sub_type, location, details = violation

    # L1: Deterministic pattern substitution — replace RuntimeException
    if sub_type == ExceptionAntiPattern.SWALLOWED_GENERIC:
        # Try to determine the correct type from IR
        replacement_class = None
        if ir_paragraph:
            for stmt in ir_paragraph.get("statements", []):
                data = stmt.get("data", {})
                if data.get("at_end") or data.get("not_at_end"):
                    replacement_class = "CobolAtEndException"
                    break
                if data.get("invalid_key") or data.get("not_invalid_key"):
                    replacement_class = "CobolInvalidKeyException"
                    break
                if data.get("on_size_error") or data.get("size_error_handler"):
                    replacement_class = "CobolSizeOverflowException"
                    break
                sql_ctx = data.get("sql_context") or stmt.get("sql_context")
                if sql_ctx:
                    replacement_class = "CobolSqlGenericException"
                    break
                cics_ctx = data.get("cics_context") or stmt.get("cics_context")
                if cics_ctx:
                    replacement_class = "CobolCicsGenericException"
                    break

        if replacement_class:
            corrected = _RUNTIME_CATCH_RE.sub(
                f"catch ({replacement_class} e)",
                java_source,
                count=1,
            )
            if corrected != java_source:
                spec = TAXONOMY_SPECS.get(replacement_class)
                if spec:
                    corrected = _ensure_exception_imports(corrected, [spec])
                return corrected

    # L2: IR-guided template reconstruction
    if sub_type in (
        ExceptionAntiPattern.EXCEPTION_MISMATCH,
        ExceptionAntiPattern.UNHANDLED_SQL,
        ExceptionAntiPattern.UNHANDLED_CICS,
    ):
        if ir_paragraph:
            typed_catch = _build_typed_catch_from_ir(None, ir_paragraph)
            if typed_catch:
                # For UNHANDLED cases, we'd need to wrap the relevant code
                # in a try-catch. For MISMATCH, replace the wrong catch.
                # Simplified: return None to escalate to L3/L4
                pass

    # L4: Stub + MANUAL_REVIEW
    stub_comment = f"// TODO: MANUAL_REVIEW — {sub_type.value}: {details}"
    # Insert the stub as a comment before the first catch block
    first_catch = _CATCH_RE.search(java_source)
    if first_catch:
        corrected = java_source[:first_catch.start()] + stub_comment + "\n" + java_source[first_catch.start():]
        return corrected

    return None


class GateDTools:
    """Eleven tools available to the Gate D agent.

    All file writes go through ``write_java_file()`` (atomic rename).
    All rollbacks go through ``rollback_file()`` — callers MUST check
    the return value and set ``state['halt'] = True`` if ``False``.

    Tool inventory (eleven public tool methods):
      1. compile_module
      2. read_java_file
      3. write_java_file
      4. rollback_file
      5. read_ir_for_method       — searches ALL programs' IR paragraphs
      6. query_variable_registry
      7. apply_deterministic_healer
      8. query_blueprint           — look up entity/field/method from blueprints
      9. read_program_summary      — get program summary
     10. read_ast_for_method       — get COBOL AST data for a method
     11. extract_java_method_ast   — tree-sitter parse of a Java method

    Plus one bookkeeping method:
      - snapshot_iteration  (captures file state before each ACT step)
    """

    def __init__(
        self,
        project_path: str,
        healing_module,
        enhanced_registry,
        ir_data: dict,
        *,
        ir_programs: Optional[Dict[str, dict]] = None,
        blueprints: Optional[Dict[str, dict]] = None,
        program_summaries: Optional[Dict[str, dict]] = None,
        ast_files: Optional[Dict[str, dict]] = None,
        maven_preference: str = "auto",
        per_program_evr: Optional[Dict[str, Any]] = None,
        maven_compile_timeout_seconds: int = 900,
        consolidated_program_name: Optional[str] = None,
    ) -> None:
        self.project_path = project_path
        self.healing_module = healing_module
        self.enhanced_registry = enhanced_registry
        self.per_program_evr = per_program_evr or {}
        self._maven_preference = (maven_preference or "auto").strip() or "auto"
        self._maven_compile_timeout_seconds = max(1, int(maven_compile_timeout_seconds))
        self._consolidated_program_name = consolidated_program_name
        # Legacy single-program IR kept for backward compat
        self.ir_data = ir_data
        # All programs' artifacts (keyed by program name)
        self.ir_programs = ir_programs or {}
        self.blueprints = blueprints or {}
        self.program_summaries = program_summaries or {}
        self.ast_files = ast_files or {}
        # iteration -> {absolute_path: file_content}
        self._snapshots: Dict[int, Dict[str, str]] = {}

    def _scoped_compile_args(self) -> List[str]:
        """Maven args scoped to the current program module (consolidated mode).

        Uses ``-pl {PROG}-module -am`` so Maven transitively builds all
        upstream dependencies (shared-module + sibling program modules).
        """
        args = ["-fae"]
        if self._consolidated_program_name:
            prog_module = f"{self._consolidated_program_name}-module"
            args.extend(["-pl", prog_module, "-am"])
        return args

    # ------------------------------------------------------------------
    # Tool 1: compile_module
    # ------------------------------------------------------------------

    def compile_module(self, timeout_ms: Optional[int] = None) -> List[dict]:
        """Run ``mvn clean compile`` against the project and return structured errors.

        Returns a list of error dicts, each with keys:
        ``file``, ``line``, ``column``, ``message``, ``family``.
        An empty list means compilation succeeded.

        Delegates to ``docker_maven.compile_project`` which handles
        local-vs-Docker Maven fallback, writes ``compilation.log``, and
        produces ``compilation_errors.json`` via the unified parser.

        ``timeout_ms`` overrides ``generation.compilation.maven_compile_timeout_seconds``
        when set; otherwise the reactor timeout from construction is used (default 900s).

        Validates: Requirement 3.7 (compile_module tool).
        """
        from core.docker_maven import compile_project
        from core.compile_log_parser import (
            parse_compile_errors_from_log,
            read_compilation_errors_json,
        )

        if timeout_ms is None:
            timeout_s = self._maven_compile_timeout_seconds
        else:
            timeout_s = max(1, timeout_ms // 1000)

        result = compile_project(
            Path(self.project_path),
            timeout_seconds=timeout_s,
            extra_maven_args=self._scoped_compile_args(),
            maven_preference=self._maven_preference,
        )

        if result.get("maven_unavailable"):
            logger.error(
                "Gate D compile_module: Maven not available (preference=%s) — "
                "see compilation.log",
                self._maven_preference,
            )
            return [{"file": "unknown", "line": 0, "column": 0,
                     "message": "Maven not available (local or Docker)"}]

        if result["success"]:
            return []

        # Prefer structured JSON (written by compile_project)
        errors = read_compilation_errors_json(Path(self.project_path))
        if errors is not None:
            return errors

        # Fallback: parse raw log if JSON is missing
        raw_log = result.get("raw_log", "")
        return parse_compile_errors_from_log(raw_log)

    # ------------------------------------------------------------------
    # Tool 2: read_java_file
    # ------------------------------------------------------------------

    def read_java_file(self, file_path: str) -> str:
        """Read a Java source file and return its content.

        Raises ``FileNotFoundError`` if the file does not exist.
        Raises ``ValueError`` if the path is outside the project directory.

        Validates: Requirement 3.7 (read_java_file tool).
        """
        abs_path = self._resolve_path(file_path)
        return abs_path.read_text(encoding="utf-8")

    # ------------------------------------------------------------------
    # Tool 3: write_java_file  (atomic: temp + rename)
    # ------------------------------------------------------------------

    def write_java_file(self, file_path: str, content: str) -> bool:
        """Atomic write: write to a temp file in the same directory, then rename.

        Returns ``True`` on success.  Never truncates in place — guarantees
        no partial-write state is visible to concurrent readers.

        Validates: Requirements 3.7, 3.10 (atomic write via write_java_file).
        """
        abs_path = self._resolve_path(file_path)
        parent = abs_path.parent
        safe_mkdir(parent)

        fd = None
        tmp_path: Optional[str] = None
        try:
            fd, tmp_path = tempfile.mkstemp(
                suffix=".java.tmp", dir=str(parent)
            )
            os.write(fd, content.encode("utf-8"))
            os.close(fd)
            fd = None  # prevent double-close in finally

            # Atomic rename (on POSIX this is truly atomic; on Windows
            # os.replace is the closest equivalent).
            os.replace(tmp_path, str(abs_path))
            tmp_path = None  # rename succeeded — nothing to clean up
            return True
        except OSError:
            logger.exception(
                "Gate D write_java_file: atomic write failed for %s", file_path
            )
            return False
        finally:
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
            if tmp_path is not None:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

    # ------------------------------------------------------------------
    # Tool 4: rollback_file
    # ------------------------------------------------------------------

    def rollback_file(self, file_path: str, iteration: int) -> bool:
        """Restore *file_path* to its content captured at the start of *iteration*.

        Returns ``True`` if the rollback succeeded and the file now contains
        the snapshot content.

        Returns ``False`` if no snapshot exists for the given iteration.
        **A False return indicates a non-recoverable state** — the caller
        SHALL treat it as a fatal error for this program, halt all further
        fix attempts, and mark the program for MANUAL_REVIEW.  The agent
        SHALL NOT continue applying fixes to any file in the current program
        after ``rollback_file()`` returns ``False``.

        The rollback uses the same atomic write-then-rename path as
        ``write_java_file()`` to avoid leaving a corrupted file on a
        mid-rollback crash.

        Validates: Requirements 3.7, 3.8 (rollback_file tool).
        """
        iter_snapshot = self._snapshots.get(iteration)
        if iter_snapshot is None:
            logger.error(
                "Gate D rollback_file: no snapshot for iteration %d — "
                "non-recoverable state", iteration
            )
            return False

        abs_path = str(self._resolve_path(file_path))
        if abs_path not in iter_snapshot:
            logger.error(
                "Gate D rollback_file: file %s not in snapshot for iteration %d "
                "— non-recoverable state", file_path, iteration
            )
            return False

        content = iter_snapshot[abs_path]
        return self.write_java_file(file_path, content)

    # ------------------------------------------------------------------
    # Tool 5: read_ir_for_method
    # ------------------------------------------------------------------

    def read_ir_for_method(self, method_name: str) -> Optional[dict]:
        """Retrieve the COBOL IR paragraph for *method_name*.

        Searches ALL programs' ``procedure_division.paragraphs`` for a
        paragraph whose ``name`` matches *method_name* (case-insensitive).
        Falls back to the legacy single-program ``ir_data`` when
        ``ir_programs`` is empty.

        Returns the paragraph dict or ``None`` if not found.

        Validates: Requirements 3.4, 3.7 (read_ir_for_method tool).
        """
        method_lower = method_name.lower()

        # Search across all programs first
        for _prog_name, ir_data in self.ir_programs.items():
            proc_div = ir_data.get("procedure_division", {})
            paragraphs = proc_div.get("paragraphs", [])
            for para in paragraphs:
                para_name = para.get("name", "")
                if para_name.lower() == method_lower:
                    return para
                mapped = para.get("java_method_name", "")
                if mapped and mapped.lower() == method_lower:
                    return para

        # Fallback: legacy single-program ir_data
        proc_div = self.ir_data.get("procedure_division", {})
        paragraphs = proc_div.get("paragraphs", [])
        for para in paragraphs:
            para_name = para.get("name", "")
            if para_name.lower() == method_lower:
                return para
            mapped = para.get("java_method_name", "")
            if mapped and mapped.lower() == method_lower:
                return para

        return None

    # ------------------------------------------------------------------
    # Tool 6: query_variable_registry
    # ------------------------------------------------------------------

    def infer_program_from_java_path(self, file_path: str) -> Optional[str]:
        """Map a compilation error file path to an IR program key (e.g. *Service.java)."""
        if not file_path:
            return None
        stem = Path(file_path).stem
        if stem.endswith("Service"):
            pascal = stem[:-7]
        else:
            pascal = stem
        try:
            from utils.naming_utils import NamingUtils
        except ImportError:
            NamingUtils = None
        for key in self.ir_programs:
            try:
                if NamingUtils and NamingUtils.to_pascal_case(key) == pascal:
                    return key
            except Exception:
                pass
            if key.upper().replace("-", "_") == pascal.upper().replace("-", "_"):
                return key
        return None

    def query_variable_registry(
        self,
        field_name: str,
        program_name: Optional[str] = None,
    ) -> Optional[dict]:
        """Query the EnhancedVariableRegistry for the authoritative Java type.

        When ``program_name`` is set and a per-program EVR exists (multi-program
        waves), that registry is used instead of the merged global EVR so field
        types match the program that owns the file being healed.

        Returns a dict with at least ``java_type`` and ``cobol_name`` keys,
        or ``None`` if the field is not in the registry.

        When ``None`` is returned the caller SHALL preserve the existing type
        in the code rather than guessing a replacement (Requirement 3.6).

        Validates: Requirements 3.5, 3.6, 3.7 (query_variable_registry tool).
        """
        reg = self.enhanced_registry
        if program_name and self.per_program_evr:
            prog_evr = self.per_program_evr.get(program_name)
            if prog_evr is not None:
                reg = prog_evr

        if reg is None:
            return None

        # Use the flexible lookup that handles WS-/WS_ prefixes and
        # hyphen/underscore variations.
        mapping = None
        if hasattr(reg, "get_field_mapping_flexible"):
            mapping = reg.get_field_mapping_flexible(field_name)

        if mapping is None:
            return None

        # Return a plain dict so the caller doesn't depend on the
        # FieldTypeMapping dataclass.
        result: dict = {"cobol_name": field_name}
        if hasattr(mapping, "getter_return_type") and getattr(mapping, "getter_return_type", None):
            result["java_type"] = mapping.getter_return_type
        elif hasattr(mapping, "domain_type") and getattr(mapping, "domain_type", None):
            result["java_type"] = mapping.domain_type
        elif hasattr(mapping, "java_type"):
            result["java_type"] = mapping.java_type
        elif hasattr(mapping, "__dict__"):
            result.update(vars(mapping))
        else:
            result["mapping"] = str(mapping)
        return result

    # ------------------------------------------------------------------
    # Tool 7: apply_deterministic_healer
    # ------------------------------------------------------------------

    def apply_deterministic_healer(self, error: dict) -> Optional[dict]:
        """Delegate a mechanical error to the PostCompilationHealingModule.

        Returns a dict describing the healing action taken, or ``None`` if
        the healer could not fix the error.  No LLM call is made.

        Validates: Requirements 3.3, 3.7 (apply_deterministic_healer tool).
        """
        if self.healing_module is None:
            logger.warning(
                "Gate D apply_deterministic_healer: no healing module configured"
            )
            return self._try_compilation_blocker_fixes(error)

        project_path = Path(self.project_path)
        healing_result = self.healing_module.heal_parsed_errors(
            [error], project_path
        )

        if healing_result and healing_result.success and healing_result.healing_actions:
            action = healing_result.healing_actions[0]
            return {
                "action_type": action.action_type,
                "file_path": action.file_path,
                "line_number": action.line_number,
                "description": action.description,
                "success": action.success,
            }
        # Fallback: try compilation-blocker fixes when healer returns None
        return self._try_compilation_blocker_fixes(error)

    _blocker_pattern_telemetry: Dict[str, int] = {}

    @classmethod
    def _load_blocker_pattern_registry(cls) -> Dict[str, dict]:
        """Load the blocker-pattern registry from config JSON."""
        cfg_path = (
            Path(__file__).resolve().parent.parent
            / "config"
            / "gate_d_blocker_patterns.json"
        )
        if not cfg_path.exists():
            return {}
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            return {p["id"]: p for p in data.get("patterns", []) if p.get("enabled", True)}
        except (json.JSONDecodeError, OSError, KeyError):
            return {}

    def _record_blocker_hit(self, pattern_id: str) -> None:
        """Track how often each blocker pattern fires for telemetry."""
        GateDTools._blocker_pattern_telemetry[pattern_id] = (
            GateDTools._blocker_pattern_telemetry.get(pattern_id, 0) + 1
        )

    def _try_compilation_blocker_fixes(self, error: dict) -> Optional[dict]:
        """Apply known compilation-blocker fixes when PostCompilationHealingModule returns None.

        Patterns are defined in ``config/gate_d_blocker_patterns.json``.
        Telemetry is tracked per pattern for observability.
        """
        msg = (error.get("message") or "").lower()
        file_path = error.get("file", "")
        if not file_path or not Path(file_path).exists():
            return None
        try:
            source = self.read_java_file(file_path)
        except Exception:
            return None
        if not source:
            return None

        registry = self._load_blocker_pattern_registry()

        # 0. Duplicate import lines (deterministic; matches PostCompilationHealingModule)
        if registry.get("dedupe_imports", {}).get("enabled", True) is False:
            pass
        try:
            fp = Path(file_path)
            lines_imp = source.splitlines()
            seen_imp: set = set()
            out_imp: List[str] = []
            ch_imp = False
            for ln in lines_imp:
                st = ln.strip()
                if st.startswith("import ") and st.endswith(";"):
                    if st in seen_imp:
                        ch_imp = True
                        continue
                    seen_imp.add(st)
                out_imp.append(ln)
            if ch_imp:
                new_src = "\n".join(out_imp)
                if source.endswith("\n"):
                    new_src += "\n"
                if self.write_java_file(file_path, new_src):
                    self._record_blocker_hit("dedupe_imports")
                    logger.info(
                        "Gate D fallback: removed duplicate import(s) in %s",
                        fp.name,
                    )
                    return {
                        "action_type": "dedupe_imports",
                        "file_path": file_path,
                        "line_number": error.get("line", 0),
                        "description": "removed duplicate import statements",
                        "success": True,
                    }
        except Exception:
            pass

        # 1. Unclosed constructor: "illegal start of expression" at execute/mainProcess line
        if "illegal start of expression" in msg:
            # Pattern: one or more constructor assignments followed by "public X execute(" or
            # "public void mainProcess(" without a closing }. Insert } before the next method.
            match = re.search(
                r"((?:this\.\w+\s*=\s*\w+;\s*\n)+)\s*(public\s+(?:[\w<>\[\],\s]+)\s+(?:execute|mainProcess)\s*\()",
                source,
                re.MULTILINE | re.DOTALL,
            )
            if match:
                insert_pos = match.end(1)
                fixed = source[:insert_pos] + "    }\n\n    " + source[insert_pos:]
                if self.write_java_file(file_path, fixed):
                    self._record_blocker_hit("unclosed_constructor")
                    logger.info(
                        "Gate D fallback: fixed unclosed constructor in %s",
                        Path(file_path).name,
                    )
                    return {
                        "action_type": "fix_unclosed_constructor",
                        "file_path": file_path,
                        "line_number": error.get("line", 0),
                        "description": "inserted } before execute/mainProcess",
                        "success": True,
                    }

            # Bug 6: TODO with orphaned .filter() — declaration commented but continuation not
            # Pattern: // TODO: ... — Inventory inventory = repo.findAll().stream()
            #          .filter(inv -> ...).findFirst().orElse(null);
            # Fix: uncomment the declaration line
            bug6_pattern = re.compile(
                r"(\s*)// TODO: Repository not available — (Inventory inventory = inventoryRepository\.findAll\(\)\.stream\(\))\s*\n"
                r"(\s*\.filter\(inv -> productId != null && productId\.equals\(inv\.getProductId\(\)\)\)\s*\n"
                r"\s*\.findFirst\(\)\s*\n"
                r"\s*\.orElse\(null\);)",
                re.MULTILINE,
            )
            if bug6_pattern.search(source):
                fixed = bug6_pattern.sub(
                    r"\1\2\n\3",
                    source,
                )
                # Ensure Inventory import
                if "import com.company.cobolconversion.shared.model.Inventory" not in fixed and "import com.company.shared.model.Inventory" not in fixed:
                    # Add after last import
                    import_end = fixed.rfind("import ")
                    if import_end >= 0:
                        line_end = fixed.find("\n", import_end)
                        while line_end >= 0 and "import " in fixed[import_end:line_end]:
                            import_end = line_end + 1
                            next_imp = fixed.find("import ", import_end)
                            if next_imp >= 0:
                                line_end = fixed.find("\n", next_imp)
                            else:
                                line_end = fixed.find("\n", import_end)
                        insert_at = line_end + 1 if line_end >= 0 else import_end
                        fixed = fixed[:insert_at] + "import com.company.cobolconversion.shared.model.Inventory;\n" + fixed[insert_at:]
                # Ensure DataAccessResourceFailureException import
                if "DataAccessResourceFailureException" in fixed and "import org.springframework.dao.DataAccessResourceFailureException" not in fixed:
                    import_end = fixed.rfind("import org.springframework")
                    if import_end >= 0:
                        line_end = fixed.find("\n", import_end) + 1
                        fixed = fixed[:line_end] + "import org.springframework.dao.DataAccessResourceFailureException;\n" + fixed[line_end:]
                if fixed != source and self.write_java_file(file_path, fixed):
                    logger.info(
                        "Gate D fallback: fixed Bug 6 (inventory undeclared + orphaned .filter) in %s",
                        Path(file_path).name,
                    )
                    return {
                        "action_type": "fix_undeclared_inventory",
                        "file_path": file_path,
                        "line_number": error.get("line", 0),
                        "description": "uncommented Inventory declaration, added imports",
                        "success": True,
                    }

            # Also try: single-line TODO with usage — // TODO: ... — Inventory inventory = ...; followed by if (inventory == null)
            bug6_single = re.compile(
                r"(\s*)// TODO: Repository not available — (Inventory inventory = inventoryRepository\.(?:findById|findAll\(\)\.stream\(\)\.filter\([^)]+\)\.findFirst\(\)\.orElse)\([^)]*\);\s*)",
                re.MULTILINE,
            )
            if "cannot find symbol" in msg and "inventory" in msg and bug6_single.search(source):
                fixed = bug6_single.sub(r"\1\2", source)
                if "import com.company.cobolconversion.shared.model.Inventory" not in fixed:
                    fixed = fixed.replace(
                        "import org.springframework.stereotype.Service;",
                        "import org.springframework.stereotype.Service;\nimport com.company.cobolconversion.shared.model.Inventory;",
                        1,
                    )
                if fixed != source and self.write_java_file(file_path, fixed):
                    logger.info(
                        "Gate D fallback: fixed Bug 6 (single-line inventory TODO) in %s",
                        Path(file_path).name,
                    )
                    return {
                        "action_type": "fix_undeclared_inventory",
                        "file_path": file_path,
                        "line_number": error.get("line", 0),
                        "description": "uncommented Inventory declaration",
                        "success": True,
                    }

        # 2. CobolFileStatusException fileStatus not initialized
        # (Error reports the file with the bug, which is CobolFileStatusException.java)
        if (
            "filestatus" in msg
            and ("not initialized" in msg or "might not have been initialized" in msg)
            and "cobolfilestatusexception" in file_path.lower()
        ):
            # Replace private final String fileStatus (with or without = null) with correct impl
            if "private final String fileStatus" in source and "private String fileStatus = \"\"" not in source:
                # Minimal broken version: has field + getter, missing constructors
                fixed = re.sub(
                    r"private final String fileStatus\s*(?:=\s*null)?\s*;",
                    "private String fileStatus = \"\";",
                    source,
                )
                # Ensure we have constructors; if only getter exists, add standard constructors
                if "public CobolFileStatusException()" not in fixed:
                    getter_match = re.search(r"(\s*public String getFileStatus\(\)[^{]*\{[^}]*\})", fixed)
                    if getter_match:
                        constructors = """
    public CobolFileStatusException() {
        super();
    }

    public CobolFileStatusException(String message) {
        super(message);
    }

    public CobolFileStatusException(String message, Throwable cause) {
        super(message, cause);
    }

    public CobolFileStatusException(String fileStatus, String message) {
        super(message);
        this.fileStatus = fileStatus;
    }

    """
                        fixed = fixed.replace(
                            getter_match.group(0),
                            constructors + "    " + getter_match.group(0).strip(),
                        )
                if fixed != source and self.write_java_file(file_path, fixed):
                    self._record_blocker_hit("cobol_file_status_exception")
                    logger.info(
                        "Gate D fallback: fixed CobolFileStatusException fileStatus in %s",
                        Path(file_path).name,
                    )
                    return {
                        "action_type": "fix_cobol_file_status_exception",
                        "file_path": file_path,
                        "line_number": error.get("line", 0),
                        "description": "initialized fileStatus field",
                        "success": True,
                    }

        # 3. Bug 6: Undeclared inventory + orphaned .filter (TODO comment left declaration
        #    commented but continuation lines as code -> "illegal start" or "cannot find symbol")
        if ("illegal start of expression" in msg or ("cannot find symbol" in msg and "inventory" in msg)) and "service" in file_path.lower():
            # Pattern: // TODO: Repository not available — Inventory inventory = inventoryRepository.findAll().stream()
            #           .filter(inv -> ...)  <- orphaned, not commented
            #           .findFirst()
            #           .orElse(null);
            pattern = re.compile(
                r"(\s*)//\s*TODO:\s*Repository not available\s*—\s*"
                r"(Inventory\s+inventory\s*=\s*inventoryRepository\.findAll\(\)\.stream\(\))\s*\n"
                r"(\s*\.filter\(inv\s*->\s*productId\s*!=\s*null\s*&&\s*productId\.equals\(inv\.getProductId\(\)\)\))\s*\n"
                r"(\s*\.findFirst\(\))\s*\n"
                r"(\s*\.orElse\(null\);)",
                re.MULTILINE,
            )
            fixed = pattern.sub(r"\1\2\n\3\4\5", source)
            # Also handle single-line TODO: // TODO: ... — Inventory inventory = ...
            fixed = re.sub(
                r"//\s*TODO:\s*Repository not available\s*—\s*(Inventory\s+inventory\s*=\s*inventoryRepository\.\w+\([^;]*\);)",
                r"\1",
                fixed,
            )
            if fixed != source:
                # Add missing imports if needed
                if "Inventory" in fixed and "import " in fixed and "model.Inventory" not in fixed and "cobolconversion.shared.model" in fixed:
                    pass  # Already has some shared import
                if "import com.company.cobolconversion.shared.model.Inventory" not in fixed and "Inventory inventory" in fixed:
                    # Insert after last import
                    last_import = max(
                        (m.end() for m in re.finditer(r"^import\s+[\w.]+;\s*$", fixed, re.MULTILINE)),
                        default=0,
                    )
                    if last_import > 0:
                        fixed = fixed[:last_import] + "import com.company.cobolconversion.shared.model.Inventory;\n" + fixed[last_import:]
                if "DataAccessResourceFailureException" in fixed and "import org.springframework.dao.DataAccessResourceFailureException" not in fixed:
                    last_import = max(
                        (m.end() for m in re.finditer(r"^import\s+[\w.]+;\s*$", fixed, re.MULTILINE)),
                        default=0,
                    )
                    if last_import > 0:
                        fixed = fixed[:last_import] + "import org.springframework.dao.DataAccessResourceFailureException;\n" + fixed[last_import:]
                if self.write_java_file(file_path, fixed):
                    logger.info(
                        "Gate D fallback: fixed undeclared inventory (Bug 6) in %s",
                        Path(file_path).name,
                    )
                    return {
                        "action_type": "fix_undeclared_inventory",
                        "file_path": file_path,
                        "line_number": error.get("line", 0),
                        "description": "uncommented inventory declaration, added imports",
                        "success": True,
                    }

        # 4. Bug 7: finalize() overrides Object.finalize (deprecated / invalid)
        # Rename method "finalize" to "doFinalize" to avoid Object override
        if ("finalize" in msg and ("override" in msg or "deprecated" in msg or "object" in msg)) or (
            "overrides" in msg and "finalize" in msg
        ):
            # Replace "public void finalize(" and "void finalize(" with doFinalize
            if re.search(r"\bvoid\s+finalize\s*\(", source):
                fixed = re.sub(
                    r"\bvoid\s+finalize\s*\(",
                    "void doFinalize(",
                    source,
                )
                fixed = re.sub(r"\bfinalize\s*\(", "doFinalize(", fixed)
                if fixed != source and self.write_java_file(file_path, fixed):
                    self._record_blocker_hit("finalize_override")
                    logger.info(
                        "Gate D fallback: renamed finalize -> doFinalize in %s",
                        Path(file_path).name,
                    )
                    return {
                        "action_type": "fix_finalize_override",
                        "file_path": file_path,
                        "line_number": error.get("line", 0),
                        "description": "renamed finalize to doFinalize (avoid Object override)",
                        "success": True,
                    }

        # 5. Service class not public
        if "is not public" in msg and "cannot be accessed from outside package" in msg:
            # Extract class name from message, e.g. "com.company.util.service.BALQUERYService is not public"
            class_match = re.search(r"([A-Za-z0-9_]+Service)\s+is not public", msg)
            if class_match:
                target_class = class_match.group(1)
                # Find file containing this class (same project)
                project_path = Path(self.project_path)
                for jf in project_path.rglob("*.java"):
                    try:
                        content = jf.read_text(encoding="utf-8")
                    except Exception:
                        continue
                    # Match "class BALQUERYService" or "class BalqueryService" (no public)
                    if re.search(r"\bclass\s+" + re.escape(target_class) + r"\b", content):
                        if "public class " + target_class not in content:
                            fixed = re.sub(
                                r"\bclass\s+" + re.escape(target_class) + r"\b",
                                "public class " + target_class,
                                content,
                                count=1,
                            )
                            if fixed != content and self.write_java_file(str(jf), fixed):
                                self._record_blocker_hit("service_not_public")
                                logger.info(
                                    "Gate D fallback: made %s public in %s",
                                    target_class,
                                    jf.name,
                                )
                                return {
                                    "action_type": "fix_service_visibility",
                                    "file_path": str(jf),
                                    "line_number": error.get("line", 0),
                                    "description": f"added public to {target_class}",
                                    "success": True,
                                }
                        break  # found and fixed or already public

        return None

    # ------------------------------------------------------------------
    # Tool 8: query_blueprint
    # ------------------------------------------------------------------

    def query_blueprint(self, entity_or_method_name: str) -> Optional[dict]:
        """Look up an entity, field, or method from ALL programs' blueprints.

        Searches entities, services, and their methods across every program's
        blueprint.  Returns a dict with the matching definition or ``None``.

        Validates: Requirements 3.4, 3.5 (blueprint-aware healing).
        """
        name_lower = entity_or_method_name.lower()

        for prog_name, bp in self.blueprints.items():
            # Search entities
            for entity in bp.get("entities", []):
                if entity.get("name", "").lower() == name_lower:
                    return {"program": prog_name, "type": "entity", "data": entity}
                # Search entity fields
                for field in entity.get("fields", []):
                    if field.get("name", "").lower() == name_lower:
                        return {
                            "program": prog_name,
                            "type": "entity_field",
                            "entity": entity.get("name"),
                            "data": field,
                        }

            # Search services and their methods
            for service in bp.get("services", []):
                if service.get("name", "").lower() == name_lower:
                    return {"program": prog_name, "type": "service", "data": service}
                for method in service.get("methods", []):
                    if method.get("name", "").lower() == name_lower:
                        return {
                            "program": prog_name,
                            "type": "service_method",
                            "service": service.get("name"),
                            "data": method,
                        }

        return None

    # ------------------------------------------------------------------
    # Tool 9: read_program_summary
    # ------------------------------------------------------------------

    def read_program_summary(self, program_name: str) -> Optional[dict]:
        """Return the program summary for *program_name*.

        Tries exact match first, then case-insensitive match.
        Returns ``None`` if no summary exists for the program.

        Validates: Requirements 3.4 (program-summary-aware healing).
        """
        # Exact match
        summary = self.program_summaries.get(program_name)
        if summary is not None:
            return summary

        # Case-insensitive fallback
        name_lower = program_name.lower()
        for key, val in self.program_summaries.items():
            if key.lower() == name_lower:
                return val

        return None

    # ------------------------------------------------------------------
    # Tool 10: read_ast_for_method
    # ------------------------------------------------------------------

    def read_ast_for_method(self, method_name: str) -> Optional[dict]:
        """Retrieve AST data for *method_name* across ALL programs.

        Searches each program's AST for a method node whose name matches
        *method_name* (case-insensitive).  Returns the AST node dict or
        ``None`` if not found.

        Validates: Requirements 3.4 (AST-aware healing).
        """
        method_lower = method_name.lower()

        for _prog_name, ast_data in self.ast_files.items():
            # AST may be structured as a list of nodes or a dict with methods
            methods = ast_data.get("methods", [])
            if isinstance(methods, list):
                for node in methods:
                    node_name = node.get("name", "")
                    if node_name.lower() == method_lower:
                        return node

            # Also check top-level nodes if AST is a flat list
            nodes = ast_data.get("nodes", [])
            if isinstance(nodes, list):
                for node in nodes:
                    if node.get("type") == "method" and node.get("name", "").lower() == method_lower:
                        return node

        return None

    # ------------------------------------------------------------------
    # Tool 11: extract_java_method_ast
    # ------------------------------------------------------------------

    def extract_java_method_ast(self, file_path: str, method_name: str) -> Optional[dict]:
        """Parse a Java file with tree-sitter and extract the named method's AST.

        Returns a dict with structured information about the Java method:
          - ``name``: method name
          - ``return_type``: return type string
          - ``params``: list of {type, name} dicts
          - ``body_source``: the raw source of the method body
          - ``invocations``: list of {object, method, arguments} dicts
            scoped to this method's byte range
          - ``local_vars``: list of {type, name} dicts scoped to this method
          - ``has_errors``: whether tree-sitter detected parse errors

        Returns ``None`` if tree-sitter is unavailable, the file can't be
        read, or the method is not found.

        Validates: Requirement 3.4 (AST-aware healing — Java side).
        """
        from core.java_ast_service import JavaAstService

        if not JavaAstService.is_available():
            logger.debug("extract_java_method_ast: tree-sitter not available")
            return None

        try:
            source = self.read_java_file(file_path)
        except (FileNotFoundError, ValueError, OSError):
            return None

        ast_svc = JavaAstService()
        parse_result = ast_svc.parse(source)

        method_lower = method_name.lower()
        target_method = None
        for m in parse_result.methods:
            if m.name.lower() == method_lower:
                target_method = m
                break

        if target_method is None:
            return None

        source_bytes = source.encode("utf-8")

        # Extract method body source and its file-level start line (1-indexed)
        body_source = ""
        body_start_line = 0
        if target_method.body_start_byte and target_method.body_end_byte:
            body_source = source_bytes[
                target_method.body_start_byte:target_method.body_end_byte
            ].decode("utf-8", errors="replace")
            body_start_line = (
                source_bytes[:target_method.body_start_byte].count(b"\n") + 1
            )

        # Scope invocations to this method's byte range
        scoped_invocations = [
            {"object": inv.object_name, "method": inv.method_name,
             "arguments": inv.arguments_text}
            for inv in parse_result.invocations
            if target_method.start_byte <= inv.start_byte <= target_method.end_byte
        ]

        # Scope local vars to this method's byte range
        scoped_locals = [
            {"type": lv.type_name, "name": lv.var_name}
            for lv in parse_result.local_vars
            if target_method.start_byte <= lv.start_byte <= target_method.end_byte
        ]

        return {
            "name": target_method.name,
            "return_type": target_method.return_type,
            "params": [
                {"type": p.type_name, "name": p.param_name}
                for p in target_method.params
            ],
            "body_source": body_source,
            "body_start_line": body_start_line,
            "invocations": scoped_invocations,
            "local_vars": scoped_locals,
            "has_errors": parse_result.has_errors,
        }

    # ------------------------------------------------------------------
    # Bookkeeping: snapshot_iteration
    # ------------------------------------------------------------------

    def snapshot_iteration(self, iteration: int, file_paths: List[str]) -> None:
        """Snapshot all modifiable files before any ACT step in this iteration.

        Captures the current on-disk content of each file in *file_paths*
        so that ``rollback_file()`` can restore any of them to this point.

        Must be called once per iteration, **before** any writes.

        Validates: Requirement 3.1 (per-iteration snapshot before act).
        """
        snapshot: Dict[str, str] = {}
        for fp in file_paths:
            try:
                abs_path = self._resolve_path(fp)
                if abs_path.exists():
                    snapshot[str(abs_path)] = abs_path.read_text(encoding="utf-8")
            except (OSError, ValueError):
                logger.warning(
                    "Gate D snapshot_iteration: could not snapshot %s", fp
                )
        self._snapshots[iteration] = snapshot
        logger.debug(
            "Gate D snapshot_iteration: captured %d files for iteration %d",
            len(snapshot), iteration,
        )

    # ------------------------------------------------------------------
    # JavaParser validation
    # ------------------------------------------------------------------

    def validate_java_with_javaparser(self, file_path: str) -> Optional[dict]:
        """Validate a Java file using the bundled JavaParser (real Java parser).

        Returns a dict with:
          - ``success`` (bool): True if the file parses without errors.
          - ``error_count`` (int): Number of parse errors.
          - ``errors`` (list): Each entry has ``message``, ``line``, ``column``.
          - ``structure`` (dict|None): If parsing succeeds, the class/method/field
            structure extracted from the file.

        Returns ``None`` if JavaParser is not available.

        This is more accurate than tree-sitter for Java-specific constructs
        (annotations, generics, sealed classes) and provides exact error
        locations that can guide targeted healing.
        """
        try:
            from core import javaparser_service as jp
        except ImportError:
            return None

        if not jp.is_available():
            return None

        result = jp.validate_file(file_path)
        if result is None:
            return None

        # If validation passed, also extract structure
        if result.get("success", False):
            structure = jp.get_structure(file_path)
            result["structure"] = structure
        else:
            result["structure"] = None

        return result

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _resolve_path(self, file_path: str) -> Path:
        """Resolve *file_path* to an absolute path within the project.

        Raises ``ValueError`` if the resolved path escapes the project root.
        """
        project_root = Path(self.project_path).resolve()
        file_path = normalize_maven_report_path(file_path)
        candidate = Path(file_path)
        if not candidate.is_absolute():
            candidate = project_root / candidate
        resolved = candidate.resolve()

        # Security: ensure the path is within the project
        try:
            resolved.relative_to(project_root)
        except ValueError:
            raise ValueError(
                f"Path {file_path!r} resolves outside the project root "
                f"{project_root}"
            )
        return resolved


# ---------------------------------------------------------------------------
# Mechanical error patterns — used by _is_mechanical() and _plan()
# ---------------------------------------------------------------------------

_MECHANICAL_PATTERNS = [
    "cannot find symbol",          # MISSING_IMPORT (bare class name)
    "is already defined",          # DUPLICATE_VARIABLE
    "missing return statement",
    "unreachable statement",
    "';' expected",
    "illegal start of expression",
    "reached end of file while parsing",
    "not a statement",
    "class, interface, or enum expected",
]


# ---------------------------------------------------------------------------
# GateDDeepAgent — Observe->Plan->Act loop powered by LangGraph
# ---------------------------------------------------------------------------

class GateDDeepAgent:
    """Observe->plan->act loop agent powered by LangGraph.

    LangGraph manages state transitions between OBSERVE, PLAN, and ACT nodes.
    The LLMClient is NOT replaced — all LLM calls go through ``self.llm_client``
    exactly as in every other agent.  LangGraph provides the state graph,
    per-node tracing, and conditional edge routing only.

    Requirements traced: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 3.9, 3.10
    """

    def __init__(
        self,
        config: dict,
        llm_client,
        tools: GateDTools,
        tier: ComplexityTier,
        sse_callback: Optional[Callable[[str, dict], None]] = None,
        phase_b_history: Optional[Dict[str, List[dict]]] = None,
    ) -> None:
        self.config = config
        self.llm_client = llm_client
        self.tools = tools
        self.tier = tier
        self.sse_callback = sse_callback
        self._error_history: Dict[str, int] = {}  # error_signature -> count
        # Repair history: keyed by method_name, each value is a list of
        # attempt dicts {iteration, error_message, approach, outcome}.
        # Injected into every _build_regeneration_prompt call so the LLM
        # avoids repeating approaches that already produced regressions.
        self._repair_history: Dict[str, List[dict]] = {}
        self._phase_b_history: Dict[str, List[dict]] = phase_b_history or {}

        spring_boot_ver = self.config.get("spring_boot_version", "3")
        java_ver = self.config.get("java_version", "17")
        try:
            major = int(str(spring_boot_ver).split(".")[0])
            jakarta_ns = "jakarta" if major >= 3 else "javax"
        except (ValueError, IndexError):
            jakarta_ns = "jakarta"
        self._platform_header: str = (
            f"Target platform: Spring Boot {spring_boot_ver}, "
            f"Java {java_ver}, Jakarta EE 10 — "
            f"use {jakarta_ns}.* (NOT javax.*) for persistence/validation annotations.\n"
        )
        self._autowired_beans: str = self._extract_autowired_beans()

        self._graph = build_gate_d_graph(self)

    # ------------------------------------------------------------------
    # Issue 7: Persistent repair history
    # ------------------------------------------------------------------

    _REPAIR_HISTORY_FILE = "gate_d_repair_history.json"

    def _repair_history_path(self) -> Path:
        return Path(self.tools.project_path) / self._REPAIR_HISTORY_FILE

    def _load_repair_history(self) -> Dict[str, List[dict]]:
        """Load prior repair history from disk if it exists."""
        p = self._repair_history_path()
        if not p.exists():
            return {}
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (json.JSONDecodeError, OSError):
            logger.warning("Gate D: corrupt repair history at %s — starting fresh", p)
        return {}

    def _save_repair_history(self) -> None:
        """Persist current repair history to disk."""
        p = self._repair_history_path()
        try:
            p.write_text(
                json.dumps(self._repair_history, indent=2, default=str),
                encoding="utf-8",
            )
        except OSError:
            logger.warning("Gate D: could not save repair history to %s", p)

    def _extract_autowired_beans(self) -> str:
        """Spring bean field names from blueprints for prompt injection."""
        lines: List[str] = []
        try:
            for _prog, bp in self.tools.blueprints.items():
                for repo in bp.get("repositories", []):
                    if isinstance(repo, dict):
                        rname = repo.get("field_name") or repo.get("name", "")
                        rtype = repo.get("class_name") or repo.get("type", "")
                        if rname and rtype:
                            entry = f"  @Autowired {rtype} {rname}"
                            if entry not in lines:
                                lines.append(entry)
                for svc in bp.get("injected_services", []):
                    if isinstance(svc, dict):
                        sname = svc.get("field_name") or svc.get("name", "")
                        stype = svc.get("class_name") or svc.get("type", "")
                        if sname and stype:
                            entry = f"  @Autowired {stype} {sname}"
                            if entry not in lines:
                                lines.append(entry)
                ctx = bp.get("context_class")
                if ctx:
                    ctx_name = ctx if isinstance(ctx, str) else (ctx[0] if ctx else "")
                    if ctx_name:
                        param = ctx_name[0].lower() + ctx_name[1:]
                        entry = f"  (method param) {ctx_name} {param}"
                        if entry not in lines:
                            lines.append(entry)
        except Exception:
            pass
        if not lines:
            return ""
        return (
            "Available Spring beans / injected fields in this service:\n"
            + "\n".join(lines)
        )

    def _get_called_method_signatures(self, method_body: str) -> str:
        """Blueprint signatures for methods invoked as this.foo(...) from method_body."""
        if not method_body:
            return ""
        called = set(re.findall(r'(?:this\.)(\w+)\s*\(', method_body))
        if not called:
            return ""
        lines: List[str] = []
        for name in sorted(called):
            try:
                bp = self.tools.query_blueprint(name) or {}
                sig = bp.get("signature") or bp.get("method_signature", "")
                if sig:
                    lines.append(f"  {sig}")
            except Exception:
                pass
        if not lines:
            return ""
        return "Signatures of sibling methods called by this method:\n" + "\n".join(lines)

    def _format_phase_b_history(self, method_name: str, iteration: int) -> str:
        """Gate B correction history for iteration-1 prompts when Gate D has none yet."""
        if iteration > 1:
            return ""
        if self._repair_history.get(method_name):
            return ""
        attempts = self._phase_b_history.get(method_name, [])
        if not attempts:
            return ""
        lines = [
            f"  Iter {a.get('iteration', '?')}: tried '{a.get('approach', '')}' "
            f"for '{str(a.get('error_message', ''))[:80]}' -> {a.get('outcome', '')}"
            for a in attempts[-5:]
        ]
        return (
            "Gate B (generation phase) already attempted these corrections "
            "— do NOT repeat them:\n" + "\n".join(lines)
        )

    # ------------------------------------------------------------------
    # SSE callback helper
    # ------------------------------------------------------------------

    def _emit_sse(self, event_type: str, data: dict) -> None:
        """Invoke the SSE callback if provided, swallowing exceptions."""
        if self.sse_callback is not None:
            try:
                self.sse_callback(event_type, data)
            except Exception:
                logger.warning(
                    "SSE callback raised an exception for event %r",
                    event_type,
                    exc_info=True,
                )

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def run(self) -> GateDResult:
        """Invoke the compiled LangGraph and return the final result."""
        # --- Task 4.1: Initialize oscillation tracker and snapshot ---
        project_path = Path(self.tools.project_path)
        self._tracker = OscillationTracker(best_error_count=999_999)
        self._llm_attempt_ledger: Dict[str, bool] = {}
        self._rollback_performed = False
        self._iteration_telemetry: list = []
        # Load persisted repair history from a prior run (if any),
        # then layer fresh per-run state on top.
        self._error_history = {}
        self._repair_history = self._load_repair_history()

        # Capture initial snapshot of Java files
        java_files = list(project_path.rglob("*.java"))
        if len(java_files) > 100:
            snapshot_dir = Path(tempfile.mkdtemp(prefix="gate_d_snapshot_"))
            for jf in java_files:
                rel = jf.relative_to(project_path)
                dest = snapshot_dir / rel
                safe_mkdir(dest.parent)
                shutil.copy2(str(jf), str(dest))
            self._tracker.best_snapshot_dir = snapshot_dir
            logger.info("Initial snapshot: %d Java files saved to disk at %s", len(java_files), snapshot_dir)
        else:
            snapshot = {}
            for jf in java_files:
                rel = str(jf.relative_to(project_path))
                try:
                    snapshot[rel] = jf.read_text(encoding="utf-8")
                except OSError:
                    pass
            self._tracker.best_snapshot = snapshot
            logger.info("Initial snapshot: %d Java files saved in-memory", len(snapshot))

        initial_state: GateDState = {
            # Non-empty sentinel so _should_continue doesn't fire END before the
            # first OBSERVE populates the real error list.  OBSERVE always runs
            # first and overwrites this with the actual compile output.
            "errors": [{"message": "__init__", "file": "", "line": 0}],
            "plan": [],
            "iteration": 0,
            "fixed_count": 0,
            "manual_review": [],
            "halt": False,
            "prev_fixed_count": -1,
        }
        final_state = self._graph.invoke(initial_state)

        # --- Task 4.9: Populate GateDResult with oscillation/telemetry ---
        initial_error_count = self._iteration_telemetry[0]["error_count"] if self._iteration_telemetry else 0
        final_error_count = len(final_state["errors"])
        oscillation_detected = len(self._tracker.oscillation_events) > 0

        logger.info(
            "Gate D complete: initial_errors=%d final_errors=%d iterations=%d oscillation=%s",
            initial_error_count, final_error_count,
            final_state["iteration"], oscillation_detected,
        )

        self._save_repair_history()

        return GateDResult(
            success=final_error_count == 0,
            iterations_used=final_state["iteration"],
            errors_fixed=final_state["fixed_count"],
            manual_review_methods=final_state["manual_review"],
            oscillation_detected=oscillation_detected,
            oscillation_events=list(self._tracker.oscillation_events),
            rollback_performed=self._rollback_performed,
            iteration_telemetry=[t if isinstance(t, dict) else t.__dict__ for t in self._iteration_telemetry],
            initial_error_count=initial_error_count,
            final_error_count=final_error_count,
            llm_attempts=sum(1 for v in self._llm_attempt_ledger.values() if v),
        )

    # ------------------------------------------------------------------
    # LangGraph node: OBSERVE
    # ------------------------------------------------------------------

    def _observe(self, state: GateDState) -> GateDState:
        """Run compile, parse structured error list, increment iteration.

        Validates: Requirement 3.2 (observe step of observe->plan->act loop).
        """
        iteration = state["iteration"] + 1
        errors = self.tools.compile_module()
        logger.info(
            "Gate D observe: iteration %d — %d compile error(s)",
            iteration, len(errors),
        )

        # Collapse cascading errors to root causes before plan phase
        from core.error_collapser import ErrorCollapser

        _collapser = ErrorCollapser()
        error_groups = _collapser.collapse(errors)
        if len(error_groups) < len(errors):
            logger.info(
                "Collapsed %d errors into %d root causes",
                len(errors), len(error_groups),
            )

        # Task 4.2: cluster errors and compute fingerprint
        error_cluster = cluster_errors(errors)
        error_fp = compute_error_fingerprint(errors)

        # Maven stagnation (no improvement vs previous observe) — drives get_llm_phase
        if hasattr(self, "_tracker"):
            prev_ec = self._tracker.last_observe_error_count
            cur_ec = len(errors)
            if prev_ec is not None:
                if cur_ec < prev_ec:
                    self._tracker.maven_stagnation_count = 0
                    # Progress detected — reset per-group error counters so
                    # partially-fixed methods get fresh attempts instead of
                    # being prematurely stubbed.
                    self._error_history.clear()
                else:
                    # Same count, regression, or zero progress — escalate LLM phase
                    self._tracker.maven_stagnation_count += 1
            self._tracker.last_observe_error_count = cur_ec
            _ph = get_llm_phase(
                iteration, stagnation_count=self._tracker.maven_stagnation_count
            )
            logger.info(
                "Gate D observe: error_count=%d maven_stagnation=%d -> llm_phase=%s",
                cur_ec,
                self._tracker.maven_stagnation_count,
                _ph,
            )

        new_state = {
            **state,
            "errors": errors,
            "iteration": iteration,
        }
        new_state["error_cluster"] = error_cluster
        new_state["error_fingerprint"] = error_fp
        new_state["error_groups"] = error_groups

        # Task 9.2: Detect exception anti-patterns when feature flag is enabled
        exc_cfg = self.config.get('generation', {}).get('exception_handling', {})
        if exc_cfg.get('exception_hierarchy_enabled', False):
            try:
                # Read all Java files and IR paragraphs
                project_path = Path(self.tools.project_path)
                ir_paragraphs = []
                for _prog, ir_data in self.tools.ir_programs.items():
                    proc_div = ir_data.get("procedure_division", {})
                    ir_paragraphs.extend(proc_div.get("paragraphs", []))
                if not ir_paragraphs:
                    proc_div = self.tools.ir_data.get("procedure_division", {})
                    ir_paragraphs = proc_div.get("paragraphs", [])

                # Scan Java files for exception mismatches
                src_dir = project_path / "src" / "main" / "java"
                if src_dir.exists():
                    for java_file in src_dir.rglob("*.java"):
                        try:
                            java_src = java_file.read_text(encoding="utf-8")
                            violations = detect_exception_mismatches(java_src, ir_paragraphs)
                            for sub_type, loc, details in violations:
                                errors.append({
                                    "file": str(java_file),
                                    "line": 0,
                                    "column": 0,
                                    "message": f"error: {sub_type.value}: {details}",
                                    "error_family": ErrorFamily.CONTRACT_MISMATCH.value,
                                    "sub_type": sub_type.value,
                                })
                        except OSError:
                            pass
                new_state["errors"] = errors
            except Exception:
                logger.warning("Exception detection failed", exc_info=True)

        return new_state

    # ------------------------------------------------------------------
    # LangGraph node: PLAN
    # ------------------------------------------------------------------

    def _plan(self, state: GateDState) -> GateDState:
        """Classify errors (mechanical vs semantic), cross-reference IR,
        blueprint, program summary, and AST to produce action plan.

        For semantic errors, queries ``read_ir_for_method``,
        ``query_variable_registry``, ``query_blueprint``,
        ``read_program_summary``, and ``read_ast_for_method`` to build
        a comprehensive ground-truth context that the ACT node will use
        for LLM regeneration.

        After per-error classification:
        1. ErrorCollapser groups are used to mark derivative errors so
           ``_act`` skips them (the root-cause fix will eliminate them).
        2. Non-derivative semantic errors sharing the same
           ``(file, method_name)`` are merged into a single grouped action
           so the LLM sees all errors for a method in one prompt.

        Validates: Requirements 3.2, 3.3, 3.4, 3.5, 3.6.
        """
        plan: List[dict] = []

        # Task 4.3: phased LLM escalation (Maven stagnation, not oscillation count)
        stagnation = getattr(self, '_tracker', None)
        sc = stagnation.maven_stagnation_count if stagnation else 0
        llm_phase = get_llm_phase(state["iteration"], stagnation_count=sc)

        for error in state["errors"]:
            method_name = self._extract_method_name(error)

            # Task 4.3: use classify_error + MECHANICAL_FAMILIES
            family = classify_error(error.get("message", ""))
            mechanical = family in {f.value for f in MECHANICAL_FAMILIES}

            # Phase-based overrides
            if llm_phase == LLMPhase.DETERMINISTIC_ONLY.value:
                # Force deterministic for normal method errors.
                # Class-header errors are exempt: the deterministic healer
                # cannot fix field declarations or import zone issues, so
                # locking them to mechanical=True would waste every iteration.
                # They are handled by _act's class-header path regardless of
                # this flag, but setting mechanical=False here ensures _plan
                # populates the full IR/blueprint context in the action dict.
                if method_name != "__class_header__":
                    mechanical = True
            elif llm_phase == LLMPhase.MANUAL_REVIEW.value:
                # Flag for manual review, skip LLM
                mechanical = True
            elif llm_phase == LLMPhase.SELECTIVE_LLM.value and not mechanical:
                # Only permit LLM for the selective family set
                selective_family_values = {f.value for f in SELECTIVE_LLM_FAMILIES}
                in_eligible_set = family in selective_family_values
                in_ledger = family in getattr(self, '_llm_attempt_ledger', {})
                logger.info(
                    "[Gate D] SELECTIVE_LLM branch: family=%s method=%s "
                    "eligible=%s in_ledger=%s",
                    family, method_name, in_eligible_set, in_ledger,
                )
                if not in_eligible_set:
                    mechanical = True
                elif in_ledger:
                    # Only block re-attempts when error count for this family
                    # is low (close to done).  If many errors of this family
                    # remain, the previous LLM attempt didn't solve the root
                    # cause and another attempt is warranted.
                    remaining_in_family = sum(
                        1 for e in state.get("errors", [])
                        if classify_error(e.get("message", "")) == family
                    )
                    if remaining_in_family < 3:
                        mechanical = True  # close to done, don't waste LLM budget
                    else:
                        logger.info(
                            "[Gate D] SELECTIVE_LLM ledger override: family=%s "
                            "has %d remaining errors, permitting re-attempt",
                            family, remaining_in_family,
                        )
            elif llm_phase == LLMPhase.FINAL_REFACTORING.value and not mechanical:
                # FINAL_REFACTORING: allow LLM for ALL families including OTHER.
                # Errors that classify as OTHER (e.g. uninitialized variable in
                # constructor, unbalanced parentheses that the deterministic healer
                # cannot resolve) must have an LLM attempt before we give up.
                # The ledger still prevents re-attempting the same family twice
                # unless many errors of that family remain.
                if family in getattr(self, '_llm_attempt_ledger', {}):
                    remaining_in_family = sum(
                        1 for e in state.get("errors", [])
                        if classify_error(e.get("message", "")) == family
                    )
                    if remaining_in_family < 3:
                        mechanical = True  # already attempted this family, close to done
                    else:
                        logger.info(
                            "[Gate D] FINAL_REFACTORING ledger override: family=%s "
                            "has %d remaining errors, permitting re-attempt",
                            family, remaining_in_family,
                        )

            action: dict = {
                "error": error,
                "method_name": method_name,
                "mechanical": mechanical,
                "error_family": family,
            }

            if not mechanical:
                # Cross-reference IR ground truth for semantic errors
                ir_paragraph = self.tools.read_ir_for_method(method_name) if method_name else None
                variable_types: Dict[str, Optional[dict]] = {}
                prog_for_reg = self.tools.infer_program_from_java_path(
                    error.get("file", "") or "",
                )

                if ir_paragraph:
                    # Query variable registry for each field referenced in IR
                    fields = self._extract_fields_from_ir(ir_paragraph)
                    for field_name in fields:
                        reg_result = self.tools.query_variable_registry(
                            field_name, program_name=prog_for_reg,
                        )
                        variable_types[field_name] = reg_result

                action["ir_paragraph"] = ir_paragraph
                action["variable_types"] = variable_types

                # Blueprint context — entity/field/method definitions
                blueprint_ctx = self.tools.query_blueprint(method_name) if method_name else None
                action["blueprint_context"] = blueprint_ctx

                # AST context — original COBOL AST for the method
                ast_node = self.tools.read_ast_for_method(method_name) if method_name else None
                action["ast_context"] = ast_node

                # Java method AST — tree-sitter parse of the current Java method
                java_ast = None
                file_path = error.get("file", "")
                if method_name and file_path:
                    java_ast = self.tools.extract_java_method_ast(file_path, method_name)
                action["java_method_ast"] = java_ast

            if method_name == "__class_header__":
                self._enrich_class_header_action(action, error)

            plan.append(action)

        # ── Post-processing: mark derivatives + group by (file, method) ──
        plan = self._collapse_and_group_plan(plan, state)

        new_state = {
            **state,
            "plan": plan,
        }
        new_state["llm_phase"] = llm_phase
        # Explicitly re-stamp all observation/planning metadata so it survives
        # LangGraph's TypedDict-based state transitions between nodes.
        # Without this, keys not declared in GateDState are silently dropped.
        if "error_fingerprint" in state:
            new_state["error_fingerprint"] = state["error_fingerprint"]
        if "error_cluster" in state:
            new_state["error_cluster"] = state["error_cluster"]
        return new_state

    # ------------------------------------------------------------------
    # Plan post-processing: derivative marking + method-level grouping
    # ------------------------------------------------------------------

    def _collapse_and_group_plan(
        self, plan: List[dict], state: GateDState,
    ) -> List[dict]:
        """Mark derivative errors and group remaining actions by method.

        1. Uses ``state["error_groups"]`` (from ErrorCollapser in _observe)
           to identify derivative errors.  The *primary* error of each
           group is kept; derivatives are marked ``skip_derivative=True``
           so _act skips them — the root-cause fix eliminates them.

        2. Non-derivative *semantic* (non-mechanical) actions sharing the
           same ``(file, method_name)`` are merged into a single grouped
           action.  The grouped action carries an ``errors`` list and the
           richest context among its members.  Mechanical actions stay
           individual (deterministic healer works per-error).
        """
        from core.error_collapser import ErrorGroup

        # ── Step 1: identify derivative errors ──
        error_groups: List[ErrorGroup] = state.get("error_groups") or []
        derivative_keys: set = set()
        for group in error_groups:
            for deriv in group.derivatives:
                dk = (
                    deriv.get("file", ""),
                    deriv.get("line", 0),
                    deriv.get("message", ""),
                )
                derivative_keys.add(dk)

        for action in plan:
            err = action["error"]
            ek = (err.get("file", ""), err.get("line", 0), err.get("message", ""))
            if ek in derivative_keys:
                action["skip_derivative"] = True

        # ── Step 2: group non-derivative semantic actions by (file, method) ──
        final_plan: List[dict] = []
        semantic_groups: Dict[str, dict] = {}  # group_key -> merged action

        for action in plan:
            if action.get("skip_derivative"):
                final_plan.append(action)
                continue

            if action.get("mechanical"):
                final_plan.append(action)
                continue

            file_path = action["error"].get("file", "")
            method_name = action.get("method_name", "")
            group_key = f"{file_path}::{method_name}"

            if group_key not in semantic_groups:
                merged = dict(action)
                merged["errors"] = [action["error"]]
                semantic_groups[group_key] = merged
            else:
                existing = semantic_groups[group_key]
                existing["errors"].append(action["error"])
                # Keep the richest context: prefer non-None over None
                for ctx_key in (
                    "ir_paragraph", "blueprint_context", "ast_context",
                    "java_method_ast",
                ):
                    if not existing.get(ctx_key) and action.get(ctx_key):
                        existing[ctx_key] = action[ctx_key]
                # Merge variable_types dicts
                existing_vt = existing.get("variable_types") or {}
                action_vt = action.get("variable_types") or {}
                for k, v in action_vt.items():
                    if k not in existing_vt:
                        existing_vt[k] = v
                existing["variable_types"] = existing_vt

        # Append grouped semantic actions after individual mechanical ones
        final_plan.extend(semantic_groups.values())

        skipped = sum(1 for a in final_plan if a.get("skip_derivative"))
        grouped = sum(1 for a in semantic_groups.values() if len(a.get("errors", [])) > 1)
        if skipped or grouped:
            logger.info(
                "Gate D plan: %d derivative(s) will be skipped, "
                "%d method group(s) with multiple errors",
                skipped, grouped,
            )

        return final_plan

    # ------------------------------------------------------------------
    # LangGraph node: ACT
    # ------------------------------------------------------------------

    def _act(self, state: GateDState) -> GateDState:
        """Execute fixes, snapshot before first write, rollback on regression.

        - Derivative errors (marked by _collapse_and_group_plan) are skipped.
        - Mechanical errors -> ``apply_deterministic_healer`` (no LLM).
        - Semantic errors -> LLM regeneration from IR ground truth.
          Grouped actions (multiple errors per method) produce a single
          multi-error prompt and one recompile.
        - Same method group failing twice -> stub + MANUAL_REVIEW.
        - Snapshot before first write via ``tools.snapshot_iteration()``.
        - Rollback on regression (new errors after fix).
        - Sets ``halt=True`` if ``rollback_file()`` returns ``False``.
        - Task 4.4: oscillation detection, snapshot update, telemetry.

        Validates: Requirements 3.1, 3.3, 3.4, 3.5, 3.6, 3.8, 3.9, 3.10.
        """
        import json as _json

        # Update prev_fixed_count to current fixed_count BEFORE applying fixes
        fixed_count = state["fixed_count"]
        manual_review = list(state["manual_review"])
        halt = state["halt"]
        iteration = state["iteration"]
        llm_phase = state.get("llm_phase", get_llm_phase(iteration))
        early_return = False
        early_return_category = ""
        fix_signatures: list = []

        # Snapshot all Java files before any writes this iteration.
        # Snapshotting only the plan files (_collect_modifiable_files) is
        # insufficient: a fix to ServiceA.java can introduce a compile error in
        # ServiceB.java (e.g. a changed method signature that ServiceB calls).
        # ServiceB was not in the plan-file snapshot, so rollback would leave it
        # in a broken intermediate state that didn't exist before this iteration.
        project_path = Path(self.tools.project_path)
        all_java_files = [str(f) for f in project_path.rglob("*.java")]
        self.tools.snapshot_iteration(iteration, all_java_files)

        for action in state["plan"]:
            if halt:
                break
            # Check oscillation halt mid-act
            if hasattr(self, '_tracker') and self._tracker.oscillation_event_count >= 2:
                logger.info("Gate D act: oscillation halt — abandoning remaining fixes")
                break

            # --- Skip derivative errors (root-cause fix eliminates them) ---
            if action.get("skip_derivative"):
                continue

            error = action["error"]
            errors_list = action.get("errors", [error])
            method_name = action.get("method_name", "")
            mechanical = action.get("mechanical", False)

            # Track repeat failures by the full error signature so we only
            # escalate when the *same* file:line:message recurs across
            # iterations. Different errors within the same method should not
            # be collapsed into one bucket.
            group_key = f"{error.get('file', '')}::{method_name}"
            error_signature = self._error_signature(error)

            # --- Class-header zone errors ---
            # Errors in the class header (field declarations, imports,
            # annotations) have method_name == "__class_header__".
            # They cannot be fixed by method-body rewriting — route to the
            # dedicated class-header LLM path instead.
            if method_name == "__class_header__":
                file_path = error.get("file", "")
                header_key = f"__class_header__{file_path}"
                if header_key not in fix_signatures:
                    family = action.get("error_family", "OTHER")
                    if hasattr(self, '_llm_attempt_ledger'):
                        self._llm_attempt_ledger[f"class_header:{file_path}"] = True
                    self._repair_history.setdefault("__class_header__", []).append({
                        "iteration": iteration,
                        "error_message": error.get("message", "")[:120],
                        "approach": "class_header_llm",
                        "outcome": "unknown",
                    })
                    success = self._regenerate_class_header(action, error)
                    if success:
                        fixed_count += 1
                        fix_signatures.append(header_key)
                        if self._repair_history.get("__class_header__"):
                            self._repair_history["__class_header__"][-1]["outcome"] = "applied"
                    else:
                        if self._repair_history.get("__class_header__"):
                            self._repair_history["__class_header__"][-1]["outcome"] = "failed"
                continue

            # --- Same method group failing twice -> structural repair or stub ---
            self._error_history[error_signature] = (
                self._error_history.get(error_signature, 0) + 1
            )

            if self._error_history[error_signature] >= 2:
                error_family = action.get("error_family", classify_error(error.get("message", "")))

                # SYNTAX errors: attempt structural repair, not stubbing
                if error_family == "SYNTAX":
                    file_path = error.get("file", "")
                    repaired = self._attempt_structural_repair(file_path, error)
                    if repaired:
                        fixed_count += 1
                        fix_signatures.append(f"structural_repair:{group_key}")
                        logger.info(
                            "Gate D act: structural repair succeeded for %s (was: %s)",
                            method_name, error.get("message", "")[:80],
                        )
                        continue
                    logger.warning(
                        "Gate D act: structural repair failed for %s — "
                        "flagging for manual review (not stubbing)",
                        method_name,
                    )
                    if method_name and method_name not in manual_review:
                        manual_review.append(method_name)
                    continue

                logger.warning(
                    "Gate D act: error signature %s for method group %s failed %d times, "
                    "stubbing method %s",
                    error_signature, group_key, self._error_history[error_signature], method_name,
                )
                if self._is_synthetic_method_name(method_name):
                    logger.info(
                        "Gate D act: '%s' is a synthetic name "
                        "(enclosing method unknown) — skipping stub, "
                        "deferring to fallback healer", method_name,
                    )
                    if method_name and method_name not in manual_review:
                        manual_review.append(method_name)
                    continue
                self._stub_method(error, method_name)
                fixed_count += 1
                if method_name and method_name not in manual_review:
                    manual_review.append(method_name)
                fix_signatures.append(f"stub:{method_name}")
                continue

            # --- Apply fix ---
            if mechanical:
                result = self.tools.apply_deterministic_healer(error)
                if result:
                    fixed_count += 1
                    sig = self._error_signature(error)
                    fix_signatures.append(f"healer:{sig}")
            else:
                family = action.get("error_family", "OTHER")
                if hasattr(self, '_llm_attempt_ledger'):
                    self._llm_attempt_ledger[family] = True

                err_summary = "; ".join(
                    e.get("message", "")[:60] for e in errors_list[:3]
                )
                self._repair_history.setdefault(method_name, []).append({
                    "iteration": iteration,
                    "error_message": err_summary[:200],
                    "error_count": len(errors_list),
                    "approach": f"llm_regenerate (family={family})",
                    "outcome": "unknown",
                })

                success = self._regenerate_from_ir(action, error, method_name)
                if success:
                    fixed_count += 1
                    fix_signatures.append(f"llm:{method_name}")
                    if self._repair_history.get(method_name):
                        self._repair_history[method_name][-1]["outcome"] = "applied"
                else:
                    if self._repair_history.get(method_name):
                        self._repair_history[method_name][-1]["outcome"] = "llm_failed"

        # --- Batched regression check: compile ONCE after all fixes ---
        llm_files_touched: set = set()
        for action in state["plan"]:
            if action.get("skip_derivative") or action.get("mechanical"):
                continue
            fp = action.get("error", {}).get("file", "")
            if fp:
                llm_files_touched.add(fp)

        # Map files to method names for manual_review attribution
        _file_to_methods: Dict[str, List[str]] = {}
        for action in state["plan"]:
            if action.get("skip_derivative") or action.get("mechanical"):
                continue
            fp = action.get("error", {}).get("file", "")
            mn = action.get("method_name", "")
            if fp and mn:
                _file_to_methods.setdefault(fp, []).append(mn)

        if llm_files_touched:
            batch_errors = self.tools.compile_module()
            baseline = len(state["errors"])
            if len(batch_errors) > baseline:
                regressed_files = self._identify_regressed_files(
                    state["errors"], batch_errors, llm_files_touched,
                )
                for rfile in regressed_files:
                    rollback_ok = self.tools.rollback_file(rfile, iteration)
                    if not rollback_ok:
                        halt = True
                        for mn in _file_to_methods.get(rfile, []):
                            if mn and mn not in manual_review:
                                manual_review.append(mn)
                        logger.error(
                            "Gate D act: rollback failed for %s — halting",
                            rfile,
                        )
                        break
                    logger.warning(
                        "Gate D act: rolled back %s (regression detected)", rfile,
                    )
                    for mn, entries in self._repair_history.items():
                        for e in entries:
                            if e.get("outcome") == "applied":
                                e["outcome"] = "regression"

        # --- Post-fix: recompile, snapshot update, oscillation, telemetry ---
        if not early_return:
            post_errors = self.tools.compile_module()
            post_error_count = len(post_errors)

            # Update best snapshot if strictly better
            if hasattr(self, '_tracker') and post_error_count < self._tracker.best_error_count:
                self._tracker.best_error_count = post_error_count
                project_path = Path(self.tools.project_path)
                java_files = list(project_path.rglob("*.java"))
                if len(java_files) <= 100:
                    snapshot = {}
                    for jf in java_files:
                        rel = str(jf.relative_to(project_path))
                        try:
                            snapshot[rel] = jf.read_text(encoding="utf-8")
                        except OSError:
                            pass
                    self._tracker.best_snapshot = snapshot

            # Compute fix fingerprint
            sorted_fix_sigs = sorted(set(fix_signatures))
            fix_fp = hashlib.sha1("\n".join(sorted_fix_sigs).encode("utf-8")).hexdigest()[:12]

            # Post-act error signature (must match observe — not stale pre-act fp)
            error_fp_post = compute_error_fingerprint(post_errors)
            post_error_cluster = cluster_errors(post_errors)

            # Oscillation detection (fingerprint = state after this iteration's fixes)
            prev_error_count = len(state["errors"])
            if hasattr(self, '_tracker'):
                detect_oscillation(
                    self._tracker, error_fp_post, fix_fp,
                    post_error_count, prev_error_count,
                )
                if self._tracker.oscillation_event_count >= 2:
                    rb = snapshot_and_rollback(self._tracker, Path(self.tools.project_path), post_error_count)
                    self._rollback_performed = rb

            # Emit telemetry
            telemetry = {
                "iteration": iteration,
                "error_count": post_error_count,
                "error_families": post_error_cluster.get("families", {}),
                "top_family": post_error_cluster.get("top_family", "NONE"),
                "delta": prev_error_count - post_error_count,
                "fixes_applied": fixed_count - state["fixed_count"],
                "error_fingerprint": error_fp_post,
                "fix_fingerprint": fix_fp,
                "llm_phase": llm_phase,
                "maven_stagnation_count": (
                    getattr(self._tracker, "maven_stagnation_count", 0)
                    if hasattr(self, "_tracker")
                    else 0
                ),
                "early_return": early_return,
                "early_return_category": early_return_category,
            }
            logger.info("Gate D telemetry: %s", _json.dumps(telemetry))
            if hasattr(self, '_iteration_telemetry'):
                self._iteration_telemetry.append(telemetry)
            self._emit_sse("gate_d_iteration", telemetry)

        return_state = {
            **state,
            "fixed_count": fixed_count,
            "manual_review": manual_review,
            "halt": halt,
            "prev_fixed_count": state["fixed_count"],
        }
        # Carry forward plan/phase; stamp post-act compile fingerprint + errors
        # so telemetry/oscillation are not stuck on 000000000000 or stale clusters.
        if not early_return:
            return_state["errors"] = post_errors
            return_state["error_fingerprint"] = error_fp_post
            return_state["error_cluster"] = post_error_cluster
        else:
            for key in ("error_fingerprint", "error_cluster", "llm_phase"):
                if key in state:
                    return_state[key] = state[key]
        if "llm_phase" in state:
            return_state["llm_phase"] = state["llm_phase"]
        return return_state

    # ------------------------------------------------------------------
    # LangGraph conditional edge: _should_continue
    # ------------------------------------------------------------------

    def _should_continue(self, state: GateDState) -> str:
        """Returns ``'observe'`` to continue or ``END`` to exit.

        Implements ALL FIVE termination conditions:
          1. errors empty -> END
          2. halt=True -> END
          3. iteration >= max_iterations -> END
          4. fixed_count == prev_fixed_count -> END (no progress)
             BUT: suppressed when LLM phase can still escalate, so the
             deterministic-only phase doesn't prematurely kill the loop
             before SELECTIVE_LLM or FINAL_REFACTORING get a chance.
          5. oscillation_event_count >= 2 -> END (oscillation halt)

        ``prev_fixed_count`` is initialised to -1 so the first iteration
        always proceeds.

        Validates: Requirement 3.2, 4.4 (loop termination).
        """
        # (1) No errors remaining — compile clean
        if not state["errors"]:
            return END

        # (2) Halt flag set (rollback_file returned False)
        if state["halt"]:
            return END

        # (3) Max iterations reached
        max_iter = self.config.get("max_iterations", 5)
        if state["iteration"] >= max_iter:
            return END

        # (5) Oscillation halt — tracker reached threshold (checked before #4
        #     so that phase escalation suppression in #4 doesn't override a
        #     confirmed oscillation pattern)
        if hasattr(self, '_tracker') and self._tracker.oscillation_event_count >= 2:
            return END

        # (6) All remaining errors are in the class header zone.
        #     Only exit early when FINAL_REFACTORING has been reached
        #     (stagnation_count >= 2), meaning the LLM has had at least one
        #     SELECTIVE_LLM pass and one FINAL_REFACTORING pass.  Exiting
        #     after iteration 2 while still in DETERMINISTIC_ONLY (the old
        #     behaviour) meant the LLM class-header correction path in _act
        #     never got a chance to fire.
        if state["errors"] and state["iteration"] >= 2:
            all_class_header = all(
                e.get("method_name", "") == "__class_header__"
                or self._extract_method_name(e) == "__class_header__"
                for e in state["errors"]
            )
            if all_class_header:
                stagnation_count = 0
                if hasattr(self, '_tracker'):
                    stagnation_count = self._tracker.maven_stagnation_count
                current_phase = get_llm_phase(
                    state["iteration"], stagnation_count=stagnation_count
                )
                # Only exit when LLM phases are exhausted
                if current_phase in (
                    LLMPhase.FINAL_REFACTORING.value,
                    LLMPhase.MANUAL_REVIEW.value,
                ):
                    logger.info(
                        "Gate D: all %d remaining error(s) are class-header errors "
                        "and LLM phases exhausted (phase=%s) — exiting, "
                        "deferring to fallback healer",
                        len(state["errors"]), current_phase,
                    )
                    return END
                # LLM phases not yet exhausted — let the class-header LLM path run
                logger.info(
                    "Gate D: all errors are class-header zone — "
                    "continuing so LLM phases can attempt fixes (phase=%s)",
                    current_phase,
                )

        # (4) No progress — fixed_count unchanged from previous iteration.
        #     Suppressed when the LLM phase has room to escalate: if we're
        #     still in DETERMINISTIC_ONLY or SELECTIVE_LLM, the next
        #     iteration's _plan() will escalate the phase and unlock new
        #     fix strategies.  Only exit on no-progress when we've already
        #     reached FINAL_REFACTORING (stagnation_count >= 2).
        if state["fixed_count"] == state["prev_fixed_count"]:
            stagnation_count = 0
            if hasattr(self, '_tracker'):
                stagnation_count = self._tracker.maven_stagnation_count
            current_phase = get_llm_phase(
                state["iteration"], stagnation_count=stagnation_count
            )
            if current_phase in (
                LLMPhase.FINAL_REFACTORING.value,
                LLMPhase.MANUAL_REVIEW.value,
            ):
                return END
            # Phase can still escalate — allow another iteration
            logger.info(
                "Gate D: no progress but LLM phase can escalate "
                "(current=%s, stagnation=%d) — continuing",
                current_phase, stagnation_count,
            )

        return "observe"

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _is_mechanical(self, error: dict) -> bool:
        """Check if error is deterministic (MISSING_IMPORT, DUPLICATE_VARIABLE, etc.).

        Delegates to ``classify_error()`` + ``MECHANICAL_FAMILIES`` check.
        Kept for backward compatibility with existing tests.

        Validates: Requirement 3.3.
        """
        family = classify_error(error.get("message", ""))
        if family in {f.value for f in MECHANICAL_FAMILIES}:
            return True
        # Fallback: also check legacy patterns for full backward compat
        msg = error.get("message", "").lower()
        for pattern in _MECHANICAL_PATTERNS:
            if pattern.lower() in msg:
                return True
        return False

    def _extract_method_name(self, error: dict) -> str:
        """Extract the enclosing method name from an error dict.

        Walks backwards from the error line to find the nearest method
        declaration.  Excludes constructors (name == class name) and
        class/interface declarations.

        Falls back to a unique synthetic name ``"<file_stem>_line<N>"``
        so that the error-history dedup in ``_act`` doesn't conflate
        unrelated errors from the same file.
        """
        msg = error.get("message", "") or ""
        from_compiler = _method_name_from_javac_message(msg)
        if from_compiler and not _looks_like_exception_type_identifier(from_compiler):
            if from_compiler.lower() not in _METHOD_NAME_BLOCKLIST:
                return from_compiler

        file_path = error.get("file", "")
        if file_path:
            file_path = normalize_maven_report_path(file_path)
        line_num = error.get("line", 0)

        if file_path and line_num > 0:
            try:
                content = self.tools.read_java_file(file_path)
                lines = content.splitlines()

                # Determine the class name so we can skip constructors
                class_name = None
                class_match = re.search(
                    r'(?:public|private|protected)?\s*(?:abstract\s+)?class\s+(\w+)',
                    content,
                )
                if class_match:
                    class_name = class_match.group(1)

                # Walk backwards from error line to find method declaration
                for i in range(min(line_num - 1, len(lines) - 1), -1, -1):
                    line = lines[i]
                    stripped = line.strip()
                    # Skip annotations and comment-only lines (walk to real signature)
                    if stripped.startswith("@"):
                        continue
                    if stripped.startswith("//") or stripped.startswith("*"):
                        continue
                    if not stripped:
                        continue
                    name = _match_method_name_in_line(line, class_name)
                    if name:
                        return name
            except (FileNotFoundError, ValueError, OSError):
                pass

        # Fallback: if the backward-walk found no enclosing method the error
        # is in the class header zone (field declarations, import zone,
        # constructor body that the regex missed, or before any class member).
        # Return the sentinel so _act routes to the class-header correction
        # path instead of producing a synthetic name that burns iterations
        # on a method that doesn't exist.
        stem = Path(file_path).stem if file_path else "unknown"
        if stem:
            logger.info(
                f"Gate D _extract_method_name: could not find enclosing method "
                f"for {stem} line {line_num} — routing to class-header correction"
            )
        return "__class_header__"

    def _infer_program_key_from_java_path(self, file_path: str) -> Optional[str]:
        """Map ``*Service.java`` (or similar) to an ``ir_programs`` / blueprint key."""
        if not file_path:
            return None
        stem = Path(normalize_maven_report_path(file_path)).stem
        base = stem[:-7] if stem.endswith("Service") else stem
        if not base:
            return None
        programs = getattr(self.tools, "ir_programs", None) or {}
        for k in programs:
            if k.lower() == base.lower():
                return k
            if k.replace("_", "").lower() == base.replace("_", "").lower():
                return k
        bps = getattr(self.tools, "blueprints", None) or {}
        for k in bps:
            if k.lower() == base.lower():
                return k
        if len(programs) == 1:
            return next(iter(programs.keys()))
        ir_one = getattr(self.tools, "ir_data", None) or {}
        pn = ir_one.get("program_name")
        if isinstance(pn, str) and pn.strip():
            return pn.strip()
        return None

    def _enrich_class_header_action(self, action: dict, error: dict) -> None:
        """Attach IR, blueprint, AST, and program summary for class-header LLM fixes."""
        fp = error.get("file", "")
        prog = self._infer_program_key_from_java_path(fp)
        if not prog:
            return

        if not action.get("blueprint_context"):
            bp_root = self.tools.blueprints.get(prog) if self.tools.blueprints else None
            if bp_root:
                svcs = bp_root.get("services") or []
                if svcs:
                    action["blueprint_context"] = {
                        "program": prog,
                        "type": "service",
                        "data": svcs[0],
                    }
                else:
                    ents = bp_root.get("entities") or []
                    if ents:
                        action["blueprint_context"] = {
                            "program": prog,
                            "type": "entity",
                            "data": ents[0],
                        }

        if not action.get("ir_paragraph"):
            ir_data = self.tools.ir_programs.get(prog) if self.tools.ir_programs else None
            if ir_data is None:
                ir_data = self.tools.ir_data or {}
            paras = ir_data.get("procedure_division", {}).get("paragraphs", [])
            if paras:
                action["ir_paragraph"] = paras[0]
                if len(paras) > 1:
                    action["ir_paragraph_overview"] = {
                        "program": prog,
                        "paragraph_names": [p.get("name") for p in paras[:24]],
                    }

        if not action.get("ast_context") and self.tools.ast_files:
            ast_data = self.tools.ast_files.get(prog)
            if ast_data:
                action["ast_context"] = ast_data

        if not action.get("program_summary"):
            ps = self.tools.read_program_summary(prog)
            if ps:
                action["program_summary"] = ps

    def _extract_fields_from_ir(self, ir_paragraph: dict) -> List[str]:
        """Extract field names referenced in an IR paragraph's statements."""
        fields: List[str] = []
        statements = ir_paragraph.get("statements", [])
        for stmt in statements:
            # Collect field references from various statement types
            for key in ("target", "source", "field", "variable"):
                val = stmt.get(key)
                if isinstance(val, str) and val:
                    fields.append(val)
            # Also check nested operands
            operands = stmt.get("operands", [])
            if isinstance(operands, list):
                for op in operands:
                    if isinstance(op, str) and op:
                        fields.append(op)
                    elif isinstance(op, dict):
                        ref = op.get("field") or op.get("name")
                        if ref:
                            fields.append(ref)
        return fields

    def _error_signature(self, error: dict) -> str:
        """Create a unique signature from an error's file, line, and message."""
        return f"{error.get('file', '')}:{error.get('line', 0)}:{error.get('message', '')}"

    # ------------------------------------------------------------------
    # Issue 3 helper: attribute regressions to specific files
    # ------------------------------------------------------------------

    @staticmethod
    def _identify_regressed_files(
        old_errors: List[dict],
        new_errors: List[dict],
        touched_files: set,
    ) -> List[str]:
        """Return touched files that gained new errors after the batch fix."""
        old_by_file: Dict[str, int] = {}
        for e in old_errors:
            f = e.get("file", "")
            if f:
                old_by_file[f] = old_by_file.get(f, 0) + 1

        new_by_file: Dict[str, int] = {}
        for e in new_errors:
            f = e.get("file", "")
            if f:
                new_by_file[f] = new_by_file.get(f, 0) + 1

        regressed: List[str] = []
        for f in touched_files:
            if new_by_file.get(f, 0) > old_by_file.get(f, 0):
                regressed.append(f)
        return regressed

    # ------------------------------------------------------------------
    # Issue 5: Cross-file caller scan before signature-changing fixes
    # ------------------------------------------------------------------

    def _scan_callers_of_method(self, method_name: str) -> List[dict]:
        """Find call-sites across the project that invoke *method_name*.

        Returns a list of dicts ``{'file': path, 'line': n, 'snippet': text}``
        for each call-site found outside the owning file.
        """
        project_path = Path(self.tools.project_path)
        caller_pattern = re.compile(
            rf'(?:this\.)?{re.escape(method_name)}\s*\(', re.MULTILINE,
        )
        callers: List[dict] = []
        src_dir = project_path / "src" / "main" / "java"
        if not src_dir.exists():
            return callers
        for jf in src_dir.rglob("*.java"):
            try:
                text = jf.read_text(encoding="utf-8")
            except OSError:
                continue
            for m in caller_pattern.finditer(text):
                line_no = text[:m.start()].count("\n") + 1
                line_text = text.splitlines()[line_no - 1] if line_no <= text.count("\n") + 1 else ""
                callers.append({
                    "file": str(jf),
                    "line": line_no,
                    "snippet": line_text.strip()[:120],
                })
        return callers

    def _caller_context_for_prompt(self, method_name: str) -> str:
        """Build a short caller-context section for inclusion in LLM prompts.

        Prevents signature-changing fixes from silently breaking callers.
        """
        callers = self._scan_callers_of_method(method_name)
        if not callers:
            return ""
        lines = [
            f"WARNING: {len(callers)} call-site(s) reference "
            f"'{method_name}'. Preserve the method signature exactly "
            f"(name, parameter types/order, return type).",
        ]
        for c in callers[:5]:
            lines.append(f"  {Path(c['file']).name}:{c['line']} → {c['snippet']}")
        if len(callers) > 5:
            lines.append(f"  ... and {len(callers) - 5} more call-sites")
        return "\n".join(lines)

    @staticmethod
    def _is_synthetic_method_name(method_name: str) -> bool:
        """Return True if method_name is an old-style synthetic fallback.

        After the __class_header__ sentinel was introduced, truly synthetic
        names (stem_lineN) should no longer appear.  This guard is kept for
        backward compatibility with any state that was serialised before the
        change.
        """
        return bool(re.search(r'_line\d+$', method_name))

    # ------------------------------------------------------------------
    # Class-header correction (Fix 5)
    # ------------------------------------------------------------------

    def _extract_class_header_block(self, file_path: str) -> str:
        """Extract the class header block from a Java source file.

        Returns everything from the top of the file up to (but not including)
        the opening brace of the first method body.  This covers:
          - package declaration
          - import statements
          - class-level annotations
          - class declaration line
          - field declarations and @Autowired injections

        Falls back to the first 80 lines if the method boundary cannot be found.
        """
        try:
            fp = normalize_maven_report_path(file_path) if file_path else file_path
            source = self.tools.read_java_file(fp)
        except Exception:
            return ""

        lines = source.splitlines()
        class_name = None
        class_match = re.search(
            r"(?:public|private|protected)?\s*(?:abstract\s+)?class\s+(\w+)",
            source,
        )
        if class_match:
            class_name = class_match.group(1)

        for i, line in enumerate(lines):
            if _match_method_name_in_line(line, class_name):
                return "\n".join(lines[:i]).rstrip()

        # No method found — return first 80 lines
        return "\n".join(lines[:80])

    def _try_deterministic_class_header_fix(
        self, error: dict, file_path: str, source: str
    ) -> Optional[str]:
        """Attempt deterministic fixes for common class-header error types.

        Handles:
        1. Duplicate field declarations — remove duplicates.
        2. Missing imports — scan for unresolved simple names and add imports.
        3. Wrong annotation namespace (javax vs jakarta) — swap.

        Returns the fixed source on success, or None.
        """
        msg = (error.get("message") or "").lower()
        changed = False
        fixed = source

        # 1. Duplicate field declarations
        if "is already defined" in msg:
            lines = fixed.splitlines()
            seen_fields: set = set()
            out_lines: List[str] = []
            for ln in lines:
                stripped = ln.strip()
                field_match = re.match(
                    r'(?:private|protected|public)\s+(?:static\s+)?(?:final\s+)?'
                    r'([\w<>\[\]]+\s+\w+)\s*[;=]', stripped,
                )
                if field_match:
                    key = field_match.group(1)
                    if key in seen_fields:
                        changed = True
                        continue
                    seen_fields.add(key)
                out_lines.append(ln)
            if changed:
                fixed = "\n".join(out_lines)

        # 2. Missing imports — simple heuristic for "cannot find symbol: class X"
        symbol_match = re.search(
            r"cannot find symbol.*?symbol\s*:\s*class\s+(\w+)", msg, re.IGNORECASE,
        )
        if symbol_match:
            missing_class = symbol_match.group(1)
            common = {
                "BigDecimal": "java.math.BigDecimal",
                "RoundingMode": "java.math.RoundingMode",
                "List": "java.util.List",
                "ArrayList": "java.util.ArrayList",
                "Map": "java.util.Map",
                "HashMap": "java.util.HashMap",
                "Optional": "java.util.Optional",
                "Arrays": "java.util.Arrays",
                "Collections": "java.util.Collections",
                "Stream": "java.util.stream.Stream",
                "Collectors": "java.util.stream.Collectors",
                "LocalDate": "java.time.LocalDate",
                "LocalDateTime": "java.time.LocalDateTime",
                "Autowired": "org.springframework.beans.factory.annotation.Autowired",
                "Service": "org.springframework.stereotype.Service",
                "Repository": "org.springframework.stereotype.Repository",
                "Transactional": "org.springframework.transaction.annotation.Transactional",
            }
            fqn = common.get(missing_class)
            if fqn and f"import {fqn};" not in fixed:
                last_import_end = 0
                for m in re.finditer(r"^import\s+[\w.]+;\s*$", fixed, re.MULTILINE):
                    last_import_end = m.end()
                if last_import_end > 0:
                    fixed = (
                        fixed[:last_import_end]
                        + f"\nimport {fqn};"
                        + fixed[last_import_end:]
                    )
                    changed = True

        # 3. Wrong annotation namespace (javax vs jakarta)
        if "package javax." in msg or ("does not exist" in msg and "javax." in msg):
            fixed = re.sub(r'\bimport\s+javax\.persistence\.', 'import jakarta.persistence.', fixed)
            fixed = re.sub(r'\bimport\s+javax\.validation\.', 'import jakarta.validation.', fixed)
            fixed = re.sub(r'\bimport\s+javax\.transaction\.', 'import jakarta.transaction.', fixed)
            if fixed != source:
                changed = True

        return fixed if changed else None

    def _collect_method_signatures_from_source(self, source: str) -> List[str]:
        """Extract all method signatures from a Java source for prompt context."""
        sigs: List[str] = []
        for m in re.finditer(
            r'(?:(?:public|private|protected)\s+)?'
            r'(?:static\s+)?(?:final\s+)?(?:synchronized\s+)?'
            r'([\w<>\[\]]+\s+\w+\s*\([^)]*\))',
            source,
        ):
            sig = m.group(1).strip()
            if sig and not sig.startswith("new "):
                sigs.append(sig)
        return sigs

    def _regenerate_class_header(self, action: dict, error: dict) -> bool:
        """Fix an error in the class header zone.

        First attempts deterministic fixes (duplicate fields, missing
        imports, wrong annotation namespace).  Falls back to LLM
        regeneration if deterministic fixes don't apply.

        The LLM prompt now includes a summary of all method signatures
        in the class so the LLM knows which fields must be preserved.

        Returns True if the file was updated successfully.
        """
        file_path = error.get("file", "")
        if not file_path:
            return False

        # Try deterministic fix first
        try:
            source = self.tools.read_java_file(file_path)
            if source:
                det_fix = self._try_deterministic_class_header_fix(
                    error, file_path, source,
                )
                if det_fix is not None:
                    if self.tools.write_java_file(file_path, det_fix):
                        logger.info(
                            "Gate D: deterministic class-header fix applied for %s",
                            Path(file_path).name,
                        )
                        return True
        except Exception:
            pass

        header_block = self._extract_class_header_block(file_path)
        if not header_block:
            logger.warning(
                "Gate D _regenerate_class_header: could not extract header "
                "from %s", file_path
            )
            return False

        history_entries = self._repair_history.get("__class_header__", [])
        repair_history_text = ""
        if history_entries:
            hist_lines = [
                f"  Iteration {a['iteration']}: tried '{a['approach']}' "
                f"for '{a['error_message']}' -> {a['outcome']}"
                for a in history_entries
            ]
            repair_history_text = (
                "Previous class-header repair attempts (do not repeat):\n"
                + "\n".join(hist_lines)
            )

        blueprint_ctx = action.get("blueprint_context")

        current_iteration = len(self._repair_history.get("__class_header__", [])) + 1
        gate_b_history = self._format_phase_b_history("__class_header__", current_iteration)

        # Collect method signatures for context
        method_sigs_text = ""
        try:
            full_source = self.tools.read_java_file(file_path)
            if full_source:
                sigs = self._collect_method_signatures_from_source(full_source)
                if sigs:
                    method_sigs_text = (
                        "Methods in this class (preserve all fields they reference):\n"
                        + "\n".join(f"  - {s}" for s in sigs[:30])
                    )
        except Exception:
            pass

        prompt = self._build_class_header_prompt(
            error,
            header_block,
            blueprint_context=blueprint_ctx,
            repair_history=repair_history_text,
            gate_b_history=gate_b_history,
            ir_paragraph=action.get("ir_paragraph"),
            ir_overview=action.get("ir_paragraph_overview"),
            ast_context=action.get("ast_context"),
            program_summary=action.get("program_summary"),
            method_signatures=method_sigs_text,
        )

        try:
            corrected_header = self.llm_client.generate(prompt)
        except Exception:
            logger.exception(
                "Gate D _regenerate_class_header: LLM call failed for %s",
                file_path,
            )
            return False

        if not corrected_header or not corrected_header.strip():
            return False

        # Strip Markdown fences
        clean_header = re.sub(
            r"^```(?:java|Java)?\s*\n", "", corrected_header.strip(),
            flags=re.MULTILINE,
        )
        clean_header = re.sub(r"\n```\s*$", "", clean_header, flags=re.MULTILINE).strip()

        # RCA Bug 1 fix: For header-only splice, strip trailing `}` to avoid
        # premature class closure (applied below in header-only branch).

        try:
            source = self.tools.read_java_file(file_path)
        except Exception:
            return False

        # Splice strategy: find the first method declaration boundary and
        # replace everything before it with the corrected header.
        method_re = re.compile(
            r'(?:public|private|protected)\s+'
            r'(?:static\s+)?(?:final\s+)?(?:synchronized\s+)?'
            r'[\w<>\[\],\s]+?\s+\w+\s*\(',
        )
        method_match = method_re.search(source)
        if not method_match:
            # No methods — replace the whole file
            updated = clean_header
        else:
            # If the LLM returned a full file (contains method declarations),
            # use it directly rather than splicing
            if method_re.search(clean_header):
                updated = clean_header
            else:
                # Header-only response — splice with existing method bodies.
                # RCA Bug 1 fix: Strip trailing `}` to avoid premature class closure.
                header_no_brace = re.sub(r'\s*}\s*$', '', clean_header)
                updated = header_no_brace + "\n\n" + source[method_match.start():]

        try:
            return self.tools.write_java_file(file_path, updated)
        except Exception:
            logger.exception(
                "Gate D _regenerate_class_header: write failed for %s", file_path
            )
            return False

    def _build_class_header_prompt(
        self,
        error: dict,
        header_block: str,
        *,
        blueprint_context: Optional[dict] = None,
        repair_history: str = "",
        gate_b_history: str = "",
        ir_paragraph: Optional[dict] = None,
        ir_overview: Optional[dict] = None,
        ast_context: Optional[dict] = None,
        program_summary: Optional[dict] = None,
        method_signatures: str = "",
    ) -> str:
        """Build an LLM prompt for fixing a class-header-zone compilation error."""
        error_list = [error] if isinstance(error, dict) else list(error)
        annotated_header = annotate_body_with_errors(
            header_block, error_list, 1,
        )

        if len(error_list) == 1:
            e = error_list[0]
            error_desc = (
                f"  Error: {e.get('message', '')}\n"
                f"  File:  {e.get('file', '')}, Line: {e.get('line', 0)}\n\n"
            )
        else:
            err_lines = []
            for i, e in enumerate(error_list, 1):
                err_lines.append(
                    f"  {i}. [Line {e.get('line', 0)}] {e.get('message', '')}"
                )
            error_desc = "\n".join(err_lines) + f"\n  File: {error_list[0].get('file', '')}\n\n"

        parts = [
            self._platform_header + "\n",
            f"The following Java file has a compilation error in the class "
            f"header zone (package declaration, imports, field declarations, "
            f"or class-level annotations — NOT inside any method body):\n"
            f"{error_desc}"
            f"CURRENT CLASS HEADER (error lines marked with >>>, the section "
            f"with the error):\n"
            f"```java\n{annotated_header}\n```\n\n"
        ]

        if program_summary:
            parts.append(
                f"Program summary (ground truth):\n  {program_summary}\n\n"
            )

        if ir_paragraph:
            parts.append(
                f"COBOL IR (first paragraph — data flow / naming hints):\n"
                f"  {ir_paragraph}\n\n"
            )
        if ir_overview:
            parts.append(
                f"IR procedure overview: {ir_overview}\n\n"
            )

        if ast_context:
            parts.append(
                f"COBOL AST (structure reference):\n  {ast_context}\n\n"
            )

        if blueprint_context:
            bp_type = blueprint_context.get("type", "unknown")
            bp_data = blueprint_context.get("data", {})
            parts.append(
                f"Blueprint context ({bp_type}) — use to verify field types "
                f"and class references:\n  {bp_data}\n\n"
            )

        if self._autowired_beans:
            parts.append(f"{self._autowired_beans}\n\n")

        if gate_b_history:
            parts.append(f"{gate_b_history}\n\n")

        if repair_history:
            parts.append(f"{repair_history}\n\n")

        if method_signatures:
            parts.append(f"{method_signatures}\n\n")

        parts.append(
            "Fix the compilation error in the class header shown above.\n"
            "Common causes to check:\n"
            "  - Missing import for a type used in a field declaration\n"
            "  - Wrong type in a field declaration (e.g. Integer vs int, wrong generic)\n"
            "  - Incorrect or missing @Autowired / @Service annotation\n"
            "  - Unresolved class reference\n\n"
            "Return ONLY the corrected class header "
            "(everything up to and including the last field declaration, "
            "before the first method). Do NOT include method bodies.\n"
            "CRITICAL: Do NOT include a closing brace `}`. The existing code "
            "provides the class closure."
        )
        return "".join(parts)

    def _stub_method(self, error: dict, method_name: str) -> None:
        """Stub a method via PostCompilationHealingModule.

        Creates a stub that throws ``UnsupportedOperationException`` and
        flags the method for MANUAL_REVIEW.

        Validates: Requirement 3.9.
        """
        # Delegate to the healing module's stub creation
        stub_error = {
            **error,
            "action": "stub_method",
            "method_name": method_name,
        }
        self.tools.apply_deterministic_healer(stub_error)

    def _attempt_structural_repair(self, file_path: str, error: dict) -> bool:
        """Attempt JavaParser-based structural repair for SYNTAX errors.

        Tries two strategies:
          1. JavaParser ``fix-braces`` — handles unbalanced braces.
          2. Regex comment-code split + brace balancing — handles the
             template newline-eating bug.

        Returns True if the file was modified and now parses cleanly.
        """
        if not file_path:
            return False

        # Resolve to absolute path
        abs_path = Path(file_path)
        if not abs_path.is_file():
            abs_path = Path(self.tools.project_path) / file_path
        if not abs_path.is_file():
            return False

        try:
            from core import javaparser_service as jp
        except ImportError:
            jp = None

        # Strategy 1: JavaParser fix-braces (most accurate)
        if jp and jp.is_available():
            result = jp.fix_braces(str(abs_path))
            if result and result.get("modified"):
                # Verify the fix actually resolved the error
                check = jp.validate_file(str(abs_path))
                if check and check.get("success", False):
                    logger.info(
                        "[Gate D structural repair] JavaParser fix-braces "
                        "resolved %s", abs_path.name,
                    )
                    return True

        # Strategy 2: Regex-based comment-code split + brace balancing
        try:
            content = abs_path.read_text(encoding="utf-8")
            original = content

            # Fix comment-code collisions
            import re as _re
            content = _re.compile(
                r"^([ \t]*//[^\n]+\S)((?:public|private|protected)\s)",
                _re.MULTILINE,
            ).sub(r"\1\n\2", content)

            # Fix brace balancing
            from core.java_syntax_validator import _strip_java_comments
            stripped = _strip_java_comments(content)
            diff = stripped.count("{") - stripped.count("}")
            if diff > 0:
                content = content.rstrip() + "\n" + ("}\n" * diff)

            if content != original:
                safe_write_text(abs_path, content)

                # Verify with JavaParser if available
                if jp and jp.is_available():
                    check = jp.validate_file(str(abs_path))
                    if check and check.get("success", False):
                        logger.info(
                            "[Gate D structural repair] Regex repair "
                            "resolved %s", abs_path.name,
                        )
                        return True
                else:
                    # No JavaParser to verify — assume regex fix helped
                    logger.info(
                        "[Gate D structural repair] Applied regex repair "
                        "to %s (no JavaParser to verify)", abs_path.name,
                    )
                    return True
        except Exception as e:
            logger.debug(
                "[Gate D structural repair] Failed for %s: %s",
                abs_path.name, e,
            )

        return False

    def _regenerate_from_ir(
        self, action: dict, error: dict, method_name: str
    ) -> bool:
        """Regenerate a method from IR ground truth using LLM.

        Queries the variable registry for each field in the IR and injects
        authoritative Java types into the regeneration prompt.  If the
        registry returns ``None`` for a field, the existing type is preserved.

        When tree-sitter is unavailable or produces no ``java_method_ast``,
        falls back to reading the raw method body from disk so the LLM always
        receives the actual broken code rather than an empty context.

        Injects repair history so the LLM avoids repeating approaches that
        already produced regressions.

        For grouped actions (multiple errors per method), ``action["errors"]``
        contains all errors — they are passed together in a single LLM prompt
        so the model can reason about all failures holistically.

        Validates: Requirements 3.4, 3.5, 3.6.
        """
        ir_paragraph = action.get("ir_paragraph")
        variable_types = action.get("variable_types", {})
        blueprint_context = action.get("blueprint_context")
        ast_context = action.get("ast_context")
        java_method_ast = action.get("java_method_ast")
        file_path = error.get("file", "")
        errors_for_prompt = action.get("errors", [error])

        if not file_path:
            return False

        # Build type context — preserve existing type when registry returns None
        type_context: Dict[str, str] = {}
        for field_name, reg_result in variable_types.items():
            if reg_result is not None:
                type_context[field_name] = reg_result.get("java_type", "Object")

        # Fallback: if tree-sitter produced no method AST, read the raw body
        # from disk so the LLM sees the broken code regardless.
        raw_method_body = ""
        raw_body_start_line = 0
        if not java_method_ast:
            try:
                content = self.tools.read_java_file(file_path)
                line_num = error.get("line", 0)
                if content and line_num > 0:
                    lines = content.splitlines()
                    sig_idx = None
                    for i in range(min(line_num - 1, len(lines) - 1),
                                   max(-1, line_num - 300), -1):
                        if re.search(
                            r'\s+(?:public|private|protected)\s+\S+\s+\w+\s*\(',
                            lines[i],
                        ):
                            sig_idx = i
                            break
                    if sig_idx is not None:
                        raw_body_start_line = sig_idx + 1  # 1-indexed
                        brace_count = 0
                        in_body = False
                        end_idx = sig_idx
                        for i in range(sig_idx, min(len(lines), sig_idx + 500)):
                            for ch in lines[i]:
                                if ch == '{':
                                    brace_count += 1
                                    in_body = True
                                elif ch == '}':
                                    brace_count -= 1
                            if in_body and brace_count == 0:
                                end_idx = i
                                break
                        body_lines = lines[sig_idx: end_idx + 1]
                        if len(body_lines) > 200:
                            body_lines = (
                                body_lines[:100]
                                + ["    // ... (truncated) ..."]
                                + body_lines[-50:]
                            )
                        raw_method_body = "\n".join(body_lines)
            except Exception:
                pass  # Leave empty — prompt still has IR ground truth

        # Build repair history text for this method
        repair_history_text = ""
        history_entries = self._repair_history.get(method_name, [])
        if history_entries:
            hist_lines = [
                f"  Iteration {a['iteration']}: tried '{a['approach']}' "
                f"for '{a['error_message']}' -> {a['outcome']}"
                for a in history_entries
            ]
            repair_history_text = (
                "Previous repair attempts (do not repeat these approaches):\n"
                + "\n".join(hist_lines)
            )

        current_iteration = len(self._repair_history.get(method_name, [])) + 1
        gate_b_history = self._format_phase_b_history(method_name, current_iteration)

        body_for_sigs = raw_method_body or (
            (action.get("java_method_ast") or {}).get("body_source", "")
        )
        called_sigs = self._get_called_method_signatures(body_for_sigs)

        caller_ctx = self._caller_context_for_prompt(method_name)

        prompt = self._build_regeneration_prompt(
            method_name, errors_for_prompt, ir_paragraph, type_context,
            blueprint_context=blueprint_context,
            ast_context=ast_context,
            java_method_ast=java_method_ast,
            raw_method_body=raw_method_body,
            raw_body_start_line=raw_body_start_line,
            repair_history=repair_history_text,
            autowired_beans=self._autowired_beans,
            called_sigs=called_sigs,
            gate_b_history=gate_b_history,
            caller_context=caller_ctx,
        )

        try:
            regenerated_code = self.llm_client.generate(prompt)
        except Exception:
            logger.exception(
                "Gate D _regenerate_from_ir: LLM call failed for method %s",
                method_name,
            )
            return False

        if not regenerated_code:
            return False

        try:
            current_content = self.tools.read_java_file(file_path)
            updated_content = self._replace_method_body(
                current_content, method_name, regenerated_code,
            )
            if updated_content is None:
                logger.info(
                    "Gate D _regenerate_from_ir: splice failed for '%s' "
                    "— retrying with full-method prompt", method_name,
                )
                full_method_prompt = (
                    prompt
                    + "\n\nIMPORTANT: Your previous response could not be spliced "
                    "into the file because the method signature was missing or "
                    "did not match.  Return the COMPLETE method including its "
                    "full signature line (access modifier, return type, method "
                    "name, parameters, throws clause if any) followed by the "
                    "complete body in braces.  Do NOT return body-only code."
                )
                try:
                    retry_code = self.llm_client.generate(full_method_prompt)
                    if retry_code:
                        updated_content = self._replace_method_body(
                            current_content, method_name, retry_code,
                        )
                except Exception:
                    pass

            if updated_content is None:
                logger.warning(
                    "Gate D _regenerate_from_ir: _replace_method_body returned None "
                    "for method '%s' — skipping write", method_name,
                )
                return False

            # Issue 8: lightweight pre-write validation via JavaParser
            if not self._pre_write_validate(file_path, updated_content, method_name):
                logger.warning(
                    "Gate D _regenerate_from_ir: pre-write validation failed "
                    "for '%s' — skipping write", method_name,
                )
                return False

            return self.tools.write_java_file(file_path, updated_content)
        except (FileNotFoundError, ValueError, OSError):
            logger.exception(
                "Gate D _regenerate_from_ir: file I/O failed for %s", file_path,
            )
            return False

    def _build_regeneration_prompt(
        self,
        method_name: str,
        error: dict,
        ir_paragraph: Optional[dict],
        type_context: Dict[str, str],
        *,
        blueprint_context: Optional[dict] = None,
        ast_context: Optional[dict] = None,
        java_method_ast: Optional[dict] = None,
        raw_method_body: str = "",
        raw_body_start_line: int = 0,
        repair_history: str = "",
        autowired_beans: str = "",
        called_sigs: str = "",
        gate_b_history: str = "",
        caller_context: str = "",
    ) -> str:
        """Build a targeted regeneration prompt (platform, IR, AST, beans, Gate B history)."""
        type_lines = "\n".join(
            f"  - {field}: {java_type}"
            for field, java_type in type_context.items()
        )

        error_list = [error] if isinstance(error, dict) else list(error)

        parts = [self._platform_header + "\n"]

        if len(error_list) == 1:
            e = error_list[0]
            parts.append(
                f"Regenerate the Java method '{method_name}' to fix the following "
                f"compilation error:\n"
                f"  Error: {e.get('message', '')}\n"
                f"  File: {e.get('file', '')}, Line: {e.get('line', 0)}\n\n"
            )
        else:
            parts.append(
                f"Regenerate the Java method '{method_name}' to fix ALL of "
                f"these compilation errors:\n"
            )
            for i, e in enumerate(error_list, 1):
                parts.append(
                    f"  {i}. [Line {e.get('line', 0)}] {e.get('message', '')}\n"
                )
            parts.append(f"  File: {error_list[0].get('file', '')}\n\n")

        if ast_context:
            parts.append(
                f"Original COBOL AST (primary reference — use this to understand "
                f"the original program structure, control flow, and data movement):\n"
                f"  {ast_context}\n\n"
            )

        if ir_paragraph:
            parts.append(
                f"COBOL IR ground truth (normalised semantic specification):\n"
                f"  IR Paragraph: {ir_paragraph.get('name', method_name)}\n"
                f"  Statements: {ir_paragraph.get('statements', [])}\n\n"
                f"Authoritative Java types from the variable registry:\n"
                f"{type_lines}\n"
            )
        elif type_lines:
            parts.append(
                f"Authoritative Java types from the variable registry:\n"
                f"{type_lines}\n"
            )

        if java_method_ast:
            params_str = ", ".join(
                f"{p['type']} {p['name']}" for p in java_method_ast.get("params", [])
            )
            invocations_str = "\n".join(
                f"    - {inv.get('object', '')}.{inv['method']}({inv.get('arguments', '')})"
                for inv in java_method_ast.get("invocations", [])
            )
            locals_str = "\n".join(
                f"    - {lv['type']} {lv['name']}"
                for lv in java_method_ast.get("local_vars", [])
            )
            parts.append(
                f"\nCurrent Java method (tree-sitter parsed — this is the broken code "
                f"you need to fix):\n"
                f"  Signature: {java_method_ast.get('return_type', 'void')} "
                f"{java_method_ast.get('name', method_name)}({params_str})\n"
            )
            if java_method_ast.get("local_vars"):
                parts.append(f"  Local variables:\n{locals_str}\n")
            if java_method_ast.get("invocations"):
                parts.append(f"  Method calls:\n{invocations_str}\n")
            body = java_method_ast.get("body_source", "")
            if body:
                if len(body) > 3000:
                    body = body[:3000] + "\n    // ... (truncated)"
                bsl = java_method_ast.get("body_start_line", 0)
                annotated = annotate_body_with_errors(body, error_list, bsl)
                parts.append(f"  Method body (error lines marked with >>>):\n{annotated}\n")
            if java_method_ast.get("has_errors"):
                parts.append(
                    "  ⚠ tree-sitter detected parse errors in this file — "
                    "the method body may be malformed.\n"
                )
        elif raw_method_body:
            annotated = annotate_body_with_errors(
                raw_method_body, error_list, raw_body_start_line,
            )
            parts.append(
                f"\nCurrent Java method (raw source — tree-sitter unavailable, "
                f"error lines marked with >>>):\n"
                f"```java\n{annotated}\n```\n"
                f"Fix the compilation errors shown above. Do not change logic that "
                f"is already correct.\n"
            )

        if blueprint_context:
            bp_type = blueprint_context.get("type", "unknown")
            bp_data = blueprint_context.get("data", {})
            parts.append(
                f"\nBlueprint context ({bp_type}):\n"
                f"  {bp_data}\n"
            )

        if gate_b_history:
            parts.append(f"\n{gate_b_history}\n")

        if repair_history:
            parts.append(f"\n{repair_history}\n")

        if autowired_beans:
            parts.append(f"\n{autowired_beans}\n")

        if called_sigs:
            parts.append(f"\n{called_sigs}\n")

        if caller_context:
            parts.append(f"\n{caller_context}\n")

        parts.append(
            "\nCompare the COBOL AST/IR against the current Java method to identify "
            "the specific divergence causing the error. Fix only what's broken — "
            "preserve correct logic that already matches the COBOL source.\n"
            "Return ONLY the complete method implementation."
        )

        return "".join(parts)

    def _replace_method_body(
        self, source: str, method_name: str, new_body: str
    ) -> Optional[str]:
        """Replace a method body using the shared lexer-aware java_method_utils.

        Delegates to ``replace_method_body`` which handles multi-line
        parameter lists, generic return types, annotations, and properly
        skips braces inside string literals and comments.
        """
        return _jmu_replace_method_body(source, method_name, new_body)

    def _pre_write_validate(
        self, file_path: str, content: str, method_name: str
    ) -> bool:
        """Lightweight pre-write check before committing LLM output to disk.

        1. Verify the content contains a method with the expected name.
        2. Use JavaParser (if available) to check for parse errors.
        3. Fall back to balanced-brace sanity check.

        Returns True if the content passes validation.
        """
        if not re.search(rf'\b{re.escape(method_name)}\s*\(', content):
            logger.warning(
                "Pre-write validate: method '%s' not found in spliced content",
                method_name,
            )
            return False

        # Try JavaParser validation on a temp file
        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".java", delete=False, encoding="utf-8",
            ) as tmp:
                tmp.write(content)
                tmp_path = tmp.name

            vr = self.tools.validate_java_with_javaparser(tmp_path)
            if vr is not None:
                if not vr.get("success", False):
                    err_count = vr.get("error_count", 0)
                    if err_count > 5:
                        logger.warning(
                            "Pre-write validate: JavaParser found %d errors "
                            "for '%s' — rejecting", err_count, method_name,
                        )
                        return False
                    logger.info(
                        "Pre-write validate: %d minor parse errors for '%s' "
                        "— allowing (Maven will catch them)", err_count, method_name,
                    )
                return True
        except Exception:
            pass
        finally:
            if tmp_path:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

        # Fallback: balanced brace check on the full content
        depth = 0
        for ch in content:
            if ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
            if depth < 0:
                return False
        return depth == 0

    def _collect_modifiable_files(self, plan: List[dict]) -> List[str]:
        """Collect unique file paths from the action plan for snapshotting."""
        files: List[str] = []
        seen: set = set()
        for action in plan:
            fp = action.get("error", {}).get("file", "")
            if fp and fp not in seen:
                files.append(fp)
                seen.add(fp)
        return files


# ---------------------------------------------------------------------------
# LangGraph graph builder
# ---------------------------------------------------------------------------

def build_gate_d_graph(agent: GateDDeepAgent):
    """Build and compile the LangGraph StateGraph for Gate D.

    Graph structure:
      OBSERVE -> PLAN -> ACT -> (conditional) -> OBSERVE | END

    The conditional edge from ACT uses ``agent._should_continue`` to decide
    whether to loop back to OBSERVE or terminate.

    Validates: Requirement 3.2 (observe->plan->act loop).
    """
    graph = StateGraph(GateDState)

    graph.add_node("observe", agent._observe)
    graph.add_node("plan", agent._plan)
    graph.add_node("act", agent._act)

    graph.set_entry_point("observe")
    graph.add_edge("observe", "plan")
    graph.add_edge("plan", "act")

    graph.add_conditional_edges(
        "act",
        agent._should_continue,
        {"observe": "observe", END: END},
    )

    return graph.compile()
