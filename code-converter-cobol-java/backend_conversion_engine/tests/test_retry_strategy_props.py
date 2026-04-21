"""
Property-based tests for Error Scope Classification in load_before_snapshot.

# Feature: repair-engine-v3, Property 5: Error Scope Classification
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Dict

from hypothesis import given, settings
from hypothesis import strategies as st

from core.retry_strategy import load_before_snapshot

# ── Family sets matching the implementation in retry_strategy.py ──────

CLASS_LEVEL_FAMILIES = ["IMPORT_POISON", "Missing Package", "Missing Import"]
METHOD_LOCAL_FAMILIES = ["CONTRACT_MISMATCH", "TYPE_DRIFT", "CONSTRUCTOR", "ARITHMETIC"]
ALL_KNOWN_FAMILIES = CLASS_LEVEL_FAMILIES + METHOD_LOCAL_FAMILIES


# ── Strategies ────────────────────────────────────────────────────────

def _family_counts(families: list[str]) -> st.SearchStrategy[Dict[str, int]]:
    """Build a strategy that picks a non-empty subset of *families* with positive counts."""
    return (
        st.lists(st.sampled_from(families), min_size=1, max_size=len(families), unique=True)
        .flatmap(
            lambda fams: st.fixed_dictionaries(
                {f: st.integers(min_value=1, max_value=20) for f in fams}
            )
        )
    )


# Strategy: only class-level families
_class_only = _family_counts(CLASS_LEVEL_FAMILIES)

# Strategy: only method-local families
_method_only = _family_counts(METHOD_LOCAL_FAMILIES)

# Strategy: mix of at least one class-level AND at least one method-local
@st.composite
def _mixed_families(draw: st.DrawFn) -> Dict[str, int]:
    class_part = draw(_family_counts(CLASS_LEVEL_FAMILIES))
    method_part = draw(_family_counts(METHOD_LOCAL_FAMILIES))
    merged = {**class_part, **method_part}
    return merged


def _build_report_with_families(
    program_name: str, families: Dict[str, int], tmp_path: Path
) -> None:
    """Write a conversion_report.json whose gate_d telemetry yields the given families."""
    total = sum(families.values())
    report = {
        "program_outcomes": {
            program_name: {"gate_failed": "Gate D", "status": "FAIL"},
        },
        "compilation_report": {"programs": {}},
        "gate_d": {
            "result": {
                "final_error_count": total,
                "initial_error_count": total,
                "iteration_telemetry": [
                    {"error_families": families},
                ],
            },
        },
    }
    (tmp_path / "conversion_report.json").write_text(
        json.dumps(report), encoding="utf-8"
    )


# ── Property 5: Error Scope Classification ────────────────────────────
# **Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.7**
#
# For any set of compilation errors with known Error_Family values:
# - If all families are in {IMPORT_POISON, "package does not exist"}, scope = "class_level"
# - If all families are in {CONTRACT_MISMATCH, TYPE_DRIFT, CONSTRUCTOR, ARITHMETIC},
#   scope = "method_local"
# - If the set contains a mix of class-level and method-local families,
#   scope = "class_level" (class-level takes precedence)
# - If the error set is empty, scope = "none"


PROG = "TESTPROG"


@given(families=_class_only)
@settings(max_examples=100)
def test_scope_class_level_only(families: Dict[str, int]) -> None:
    """
    # Feature: repair-engine-v3, Property 5: Error Scope Classification

    When all error families are class-level, scope SHALL be "class_level".

    **Validates: Requirements 3.1, 3.2**
    """
    work_dir = Path(tempfile.mkdtemp())
    _build_report_with_families(PROG, families, work_dir)
    snapshot = load_before_snapshot(PROG, str(work_dir))
    assert snapshot["error_scope"] == "class_level", (
        f"Expected 'class_level' for families {families}, got {snapshot['error_scope']!r}"
    )


@given(families=_method_only)
@settings(max_examples=100)
def test_scope_method_local_only(families: Dict[str, int]) -> None:
    """
    # Feature: repair-engine-v3, Property 5: Error Scope Classification

    When all error families are method-local, scope SHALL be "method_local".

    **Validates: Requirements 3.1, 3.3**
    """
    work_dir = Path(tempfile.mkdtemp())
    _build_report_with_families(PROG, families, work_dir)
    snapshot = load_before_snapshot(PROG, str(work_dir))
    assert snapshot["error_scope"] == "method_local", (
        f"Expected 'method_local' for families {families}, got {snapshot['error_scope']!r}"
    )


@given(families=_mixed_families())
@settings(max_examples=100)
def test_scope_mixed_families(families: Dict[str, int]) -> None:
    """
    # Feature: repair-engine-v3, Property 5: Error Scope Classification

    When the set contains both class-level and method-local families,
    scope SHALL be "class_level" (class-level takes precedence).

    **Validates: Requirements 3.1, 3.4**
    """
    work_dir = Path(tempfile.mkdtemp())
    _build_report_with_families(PROG, families, work_dir)
    snapshot = load_before_snapshot(PROG, str(work_dir))
    assert snapshot["error_scope"] == "class_level", (
        f"Expected 'class_level' for mixed families {families}, got {snapshot['error_scope']!r}"
    )


def test_scope_empty_errors(tmp_path: Path) -> None:
    """
    # Feature: repair-engine-v3, Property 5: Error Scope Classification

    When the error set is empty, scope SHALL be "none".

    **Validates: Requirements 3.7**
    """
    snapshot = load_before_snapshot(PROG, str(tmp_path))
    assert snapshot["error_scope"] == "none"
