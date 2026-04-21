"""
Retry Strategy Selector — determines the optimal retry approach for a failed program.

Reads the prior conversion report to identify which gate failed first,
then maps that to a strategy that targets the root cause.

Strategy mapping:
    Gate B (or no report)  → full_pipeline   (re-run A→E)
    Gate C                 → from_gate_b     (re-run B→E with type hints)
    Gate D                 → from_gate_b_enhanced (B→E with gate_d_feedback + cache)
    Gate E                 → gate_e_only     (re-run tests only)
    missing/unknown        → full_pipeline   (safe default)
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


class RetryStrategy(str, Enum):
    FULL_PIPELINE = "full_pipeline"
    FROM_GATE_B = "from_gate_b"
    FROM_GATE_B_ENHANCED = "from_gate_b_enhanced"
    GATE_E_ONLY = "gate_e_only"
    METHOD_LEVEL = "method_level"


VALID_STRATEGIES = {s.value for s in RetryStrategy}

# Gate name patterns → strategy mapping.
# Keys are normalised to lowercase for matching.
_GATE_STRATEGY_MAP: Dict[str, RetryStrategy] = {
    "gate b": RetryStrategy.FULL_PIPELINE,
    "gate a": RetryStrategy.FULL_PIPELINE,
    "gate c": RetryStrategy.FROM_GATE_B,
    "gate d": RetryStrategy.FROM_GATE_B_ENHANCED,
    "compilation (gate d)": RetryStrategy.FROM_GATE_B_ENHANCED,
    "gate e": RetryStrategy.GATE_E_ONLY,
    "testing (gate e)": RetryStrategy.GATE_E_ONLY,
}


@dataclass
class StrategySelection:
    strategy: RetryStrategy
    reason: str
    gate_failed: Optional[str]



def select_retry_strategy(
    program_name: str,
    output_dir: str,
    override: Optional[str] = None,
) -> StrategySelection:
    """
    Read conversion_report.json from output_dir, find the program's
    first failing gate, and return the appropriate strategy.

    If override is provided and valid, use it directly.
    If no report data exists, default to full_pipeline.
    """
    # Handle explicit override
    if override is not None:
        override_lower = override.strip().lower()
        if override_lower not in VALID_STRATEGIES:
            raise ValueError(
                f"Invalid strategy: {override}. "
                f"Must be one of: {', '.join(sorted(VALID_STRATEGIES))}"
            )
        return StrategySelection(
            strategy=RetryStrategy(override_lower),
            reason=f"Caller override: {override_lower}",
            gate_failed=None,
        )

    # Auto-detect from conversion report
    gate_failed = _read_gate_failed(program_name, output_dir)

    if gate_failed is None:
        return StrategySelection(
            strategy=RetryStrategy.FULL_PIPELINE,
            reason="No conversion report data found; defaulting to full_pipeline",
            gate_failed=None,
        )

    gate_key = gate_failed.strip().lower()
    strategy = _GATE_STRATEGY_MAP.get(gate_key, RetryStrategy.FULL_PIPELINE)

    if gate_key not in _GATE_STRATEGY_MAP:
        return StrategySelection(
            strategy=RetryStrategy.FULL_PIPELINE,
            reason=f"Unknown gate_failed value '{gate_failed}'; defaulting to full_pipeline",
            gate_failed=gate_failed,
        )

    return StrategySelection(
        strategy=strategy,
        reason=f"Auto-detected from gate_failed='{gate_failed}'",
        gate_failed=gate_failed,
    )


def _read_gate_failed(program_name: str, output_dir: str) -> Optional[str]:
    """Extract gate_failed for a program from conversion_report.json."""
    report_path = Path(output_dir) / "conversion_report.json"
    if not report_path.is_file():
        return None

    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("Could not read conversion_report.json: %s", exc)
        return None

    # Check program_outcomes first
    outcomes = report.get("program_outcomes") or {}
    prog_outcome = outcomes.get(program_name) or outcomes.get(program_name.upper())
    if prog_outcome:
        gf = prog_outcome.get("gate_failed")
        if gf:
            return gf

    # Check dashboard.per_program
    dashboard = report.get("dashboard") or {}
    per_prog = dashboard.get("per_program") or {}
    prog_dash = per_prog.get(program_name) or per_prog.get(program_name.upper())
    if prog_dash:
        gf = prog_dash.get("gate_failed")
        if gf:
            return gf

    # Check compilation_report for Gate D failures
    comp = report.get("compilation_report") or {}
    comp_progs = comp.get("programs") or {}
    comp_prog = comp_progs.get(program_name) or comp_progs.get(program_name.upper())
    if comp_prog:
        status = comp_prog.get("compilation_status", "")
        if status in ("FAIL", "PENDING"):
            return "Gate D"

    # Check top-level gate_d_maven_compile_ok
    if report.get("gate_d_maven_compile_ok") is False:
        return "Gate D"

    return None


def load_before_snapshot(
    program_name: str,
    output_dir: str,
) -> Dict[str, Any]:
    """
    Capture pre-retry metrics from existing reports:
    gate_failed, compilation_error_count, semantic_coverage_pct, test_pass_count.
    """
    snapshot: Dict[str, Any] = {
        "gate_failed": None,
        "compilation_error_count": 0,
        "semantic_coverage_pct": 0.0,
        "test_pass_count": 0,
        "error_types": {},
        "error_scope": "none",
    }

    report_path = Path(output_dir) / "conversion_report.json"
    if report_path.is_file():
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
            snapshot["gate_failed"] = _read_gate_failed(program_name, output_dir)

            # Compilation errors — try multiple sources
            errors_list: list = []
            error_count = 0
            type_counts: Dict[str, int] = {}

            # Source 1: compilation_report.programs.<name>.errors
            comp = report.get("compilation_report") or {}
            comp_progs = comp.get("programs") or {}
            prog_comp = comp_progs.get(program_name) or comp_progs.get(program_name.upper()) or {}
            errors_list = prog_comp.get("errors") or []
            error_count = prog_comp.get("compilation_errors", 0) or len(errors_list)

            # Source 2: gate_d.result telemetry (final_error_count)
            if error_count == 0:
                gate_d = report.get("gate_d") or {}
                gate_d_result = gate_d.get("result") or {}
                final_err = (
                    gate_d_result.get("final_error_count", 0)
                    or gate_d.get("final_error_count", 0)
                )
                initial_err = (
                    gate_d_result.get("initial_error_count", 0)
                    or gate_d.get("initial_error_count", 0)
                )
                if final_err and final_err > 0:
                    error_count = final_err
                elif initial_err and initial_err > 0:
                    error_count = initial_err
                # Also extract error families from iteration_telemetry
                if error_count > 0 and not errors_list:
                    telemetry = gate_d_result.get("iteration_telemetry") or []
                    if telemetry:
                        last_iter = telemetry[-1] if telemetry else {}
                        families = last_iter.get("error_families") or {}
                        for fam, cnt in families.items():
                            type_counts[fam] = type_counts.get(fam, 0) + cnt

            # Source 3: dashboard.per_program telemetry
            if error_count == 0:
                dashboard = report.get("dashboard") or {}
                per_prog = dashboard.get("per_program") or {}
                prog_dash = per_prog.get(program_name) or per_prog.get(program_name.upper()) or {}
                gate_d_dash = prog_dash.get("gate_d") or {}
                if gate_d_dash.get("final_error_count", 0) > 0:
                    error_count = gate_d_dash["final_error_count"]

            snapshot["compilation_error_count"] = error_count

            # Extract error type breakdown from structured errors list
            for err in errors_list:
                msg = err.get("message", "") if isinstance(err, dict) else str(err)
                etype = _classify_error_type(msg)
                type_counts[etype] = type_counts.get(etype, 0) + 1

            # If no structured errors but we have error_count, try gate_d_feedback
            if not type_counts and error_count > 0:
                feedback_path = Path(output_dir) / "gate_d_feedback.json"
                if feedback_path.is_file():
                    try:
                        feedback = json.loads(feedback_path.read_text(encoding="utf-8"))
                        for pattern in feedback.get("error_patterns") or []:
                            if isinstance(pattern, dict):
                                msg = pattern.get("pattern", "")
                                cnt = pattern.get("count", 1)
                                # Skip Maven boilerplate patterns
                                if any(skip in msg for skip in [
                                    "COMPILATION ERROR", "Failed to execute goal",
                                    "Help", "stack trace", "Re-run Maven",
                                    "resume the build", "possible solutions",
                                    "correcting the problems",
                                ]):
                                    continue
                                etype = _classify_error_type(msg)
                                type_counts[etype] = type_counts.get(etype, 0) + cnt
                    except (json.JSONDecodeError, OSError):
                        pass

            snapshot["error_types"] = type_counts

            # Classify error scope based on Error_Family distribution
            _CLASS_LEVEL_FAMILIES = {"IMPORT_POISON", "Missing Package", "Missing Import"}
            _METHOD_LOCAL_FAMILIES = {
                "CONTRACT_MISMATCH", "TYPE_DRIFT", "CONSTRUCTOR", "ARITHMETIC",
            }
            families_present = set(type_counts.keys())
            has_class = bool(families_present & _CLASS_LEVEL_FAMILIES)
            has_method = bool(families_present & _METHOD_LOCAL_FAMILIES)

            if families_present:
                if has_class:
                    snapshot["error_scope"] = "class_level"
                elif has_method:
                    snapshot["error_scope"] = "method_local"
                else:
                    # Unknown families default to class_level for safety
                    snapshot["error_scope"] = "class_level"
            else:
                snapshot["error_scope"] = "none"
        except (json.JSONDecodeError, OSError):
            pass

    # Semantic coverage
    sem_path = Path(output_dir) / "semantic_equivalence_report.json"
    if sem_path.is_file():
        try:
            sem = json.loads(sem_path.read_text(encoding="utf-8"))
            for prog in sem.get("programs") or []:
                pname = prog.get("program_name", "")
                if pname.upper() == program_name.upper():
                    snapshot["semantic_coverage_pct"] = prog.get("overall_coverage", 0.0)
                    break
            else:
                snapshot["semantic_coverage_pct"] = sem.get("overall_coverage_pct", 0.0)
        except (json.JSONDecodeError, OSError):
            pass

    # Test pass count
    test_path = Path(output_dir) / "testing_report.json"
    if test_path.is_file():
        try:
            test_report = json.loads(test_path.read_text(encoding="utf-8"))
            test_result = test_report.get("test_result") or {}
            snapshot["test_pass_count"] = test_result.get("tests_run", 0) - test_result.get("failures", 0) - test_result.get("errors", 0)
            if snapshot["test_pass_count"] < 0:
                snapshot["test_pass_count"] = 0
        except (json.JSONDecodeError, OSError):
            pass

    return snapshot


def _classify_error_type(message: str) -> str:
    """Classify a compilation error message into a human-readable category."""
    msg = message.lower()
    if "cannot find symbol" in msg and "class" in msg:
        return "Missing Import"
    if "cannot find symbol" in msg and "variable" in msg:
        return "Missing Variable"
    if "cannot find symbol" in msg and "method" in msg:
        return "Missing Method"
    if "cannot find symbol" in msg:
        return "Missing Symbol"
    if "incompatible types" in msg or "cannot be converted" in msg:
        return "Type Mismatch"
    if "cannot be applied to given types" in msg:
        return "Wrong Arguments"
    if "package" in msg and "does not exist" in msg:
        return "Missing Package"
    if "already defined" in msg:
        return "Duplicate Definition"
    if "missing return" in msg:
        return "Missing Return"
    if "not a statement" in msg or "illegal start" in msg:
        return "Syntax Error"
    return "Other"
