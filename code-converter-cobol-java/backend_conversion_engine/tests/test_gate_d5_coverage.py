"""
Unit tests for compute_coverage and generate_verdict (Task 4 — Coverage Computation and Verdict).

Validates: Requirements REQ-4.1, REQ-4.2, REQ-4.3, REQ-4.4, REQ-4.5, REQ-4.6,
           REQ-8.1, REQ-8.2, REQ-8.3
"""

import pytest

from core.structural_completeness_checker import (
    DefectType,
    StatementBucket,
    StructuralDefect,
    Verdict,
    compute_coverage,
    generate_verdict,
)


# ---------------------------------------------------------------------------
# Helpers — build threshold dicts
# ---------------------------------------------------------------------------

def _exact(threshold: float = 1.0) -> dict:
    return {"bucket": StatementBucket.EXACT_MATCH, "threshold": threshold}


def _ratio(threshold: float) -> dict:
    return {"bucket": StatementBucket.RATIO_BOUNDED, "threshold": threshold}


def _ignore() -> dict:
    return {"bucket": StatementBucket.IGNORE, "threshold": 0.0}


# ---------------------------------------------------------------------------
# compute_coverage — EXACT_MATCH pass/fail (REQ-4.1, REQ-4.6)
# ---------------------------------------------------------------------------

class TestExactMatchCoverage:
    def test_exact_match_pass_equal_counts(self):
        """java_count == cobol_count -> no defect."""
        defects = compute_coverage(
            cobol_counts={"EVALUATE": 3},
            java_counts={"EVALUATE": 3},
            thresholds={"EVALUATE": _exact()},
        )
        assert defects == []

    def test_exact_match_pass_over_generation(self):
        """java_count > cobol_count -> no defect (REQ-4.6)."""
        defects = compute_coverage(
            cobol_counts={"EVALUATE": 2},
            java_counts={"EVALUATE": 5},
            thresholds={"EVALUATE": _exact()},
        )
        assert defects == []

    def test_exact_match_fail_under_generation(self):
        """java_count < cobol_count -> defect."""
        defects = compute_coverage(
            cobol_counts={"EVALUATE": 4},
            java_counts={"EVALUATE": 1},
            thresholds={"EVALUATE": _exact()},
        )
        assert len(defects) == 1
        d = defects[0]
        assert d.defect_type == DefectType.MISSING_BRANCH
        assert d.statement_type == "EVALUATE"
        assert d.cobol_count == 4
        assert d.java_count == 1
        assert d.expected_ratio == 1.0
        assert d.actual_ratio == pytest.approx(0.25)

    def test_exact_match_fail_zero_java(self):
        """java_count == 0 -> defect with actual_ratio 0."""
        defects = compute_coverage(
            cobol_counts={"EXEC_SQL": 2},
            java_counts={},
            thresholds={"EXEC_SQL": _exact()},
        )
        assert len(defects) == 1
        assert defects[0].defect_type == DefectType.MISSING_SQL_CALL
        assert defects[0].actual_ratio == 0.0

    def test_exact_match_missing_items_human_readable(self):
        """Defect missing_items contains human-readable description (REQ-4.5)."""
        defects = compute_coverage(
            cobol_counts={"EVALUATE": 5},
            java_counts={"EVALUATE": 3},
            thresholds={"EVALUATE": _exact()},
        )
        assert len(defects) == 1
        assert len(defects[0].missing_items) >= 1
        assert "Missing 2" in defects[0].missing_items[0]


# ---------------------------------------------------------------------------
# compute_coverage — RATIO_BOUNDED pass/fail (REQ-4.2)
# ---------------------------------------------------------------------------

class TestRatioBoundedCoverage:
    def test_ratio_bounded_pass_at_threshold(self):
        """Exactly at threshold -> no defect."""
        defects = compute_coverage(
            cobol_counts={"COMPUTE": 10},
            java_counts={"COMPUTE": 8},
            thresholds={"COMPUTE": _ratio(0.8)},
        )
        assert defects == []

    def test_ratio_bounded_pass_above_threshold(self):
        """Above threshold -> no defect."""
        defects = compute_coverage(
            cobol_counts={"IF": 10},
            java_counts={"IF": 10},
            thresholds={"IF": _ratio(0.9)},
        )
        assert defects == []

    def test_ratio_bounded_fail_below_threshold(self):
        """Below threshold -> defect."""
        defects = compute_coverage(
            cobol_counts={"COMPUTE": 10},
            java_counts={"COMPUTE": 6},
            thresholds={"COMPUTE": _ratio(0.8)},
        )
        assert len(defects) == 1
        d = defects[0]
        assert d.defect_type == DefectType.LOW_COMPUTE_RATIO
        assert d.actual_ratio == pytest.approx(0.6)
        assert d.expected_ratio == 0.8

    def test_ratio_bounded_if_fail(self):
        """IF below 0.9 threshold -> LOW_IF_RATIO defect."""
        defects = compute_coverage(
            cobol_counts={"IF": 10},
            java_counts={"IF": 8},
            thresholds={"IF": _ratio(0.9)},
        )
        assert len(defects) == 1
        assert defects[0].defect_type == DefectType.LOW_IF_RATIO

    def test_ratio_bounded_missing_items_contains_ratio(self):
        """Ratio-bounded defect missing_items mentions ratio and threshold."""
        defects = compute_coverage(
            cobol_counts={"COMPUTE": 10},
            java_counts={"COMPUTE": 6},
            thresholds={"COMPUTE": _ratio(0.8)},
        )
        assert len(defects) == 1
        item = defects[0].missing_items[0]
        assert "0.6" in item
        assert "0.8" in item


# ---------------------------------------------------------------------------
# compute_coverage — zero cobol_count skip (REQ-4.4)
# ---------------------------------------------------------------------------

class TestZeroCobolCountSkip:
    def test_zero_cobol_count_no_defect(self):
        """cobol_count == 0 -> skip, no defect, no division error."""
        defects = compute_coverage(
            cobol_counts={"EVALUATE": 0},
            java_counts={"EVALUATE": 0},
            thresholds={"EVALUATE": _exact()},
        )
        assert defects == []

    def test_zero_cobol_count_with_java_present(self):
        """cobol_count == 0 but java_count > 0 -> still skip."""
        defects = compute_coverage(
            cobol_counts={"COMPUTE": 0},
            java_counts={"COMPUTE": 5},
            thresholds={"COMPUTE": _ratio(0.8)},
        )
        assert defects == []

    def test_zero_cobol_count_no_division_error(self):
        """Ensure no ZeroDivisionError when cobol_count == 0."""
        # Should not raise
        defects = compute_coverage(
            cobol_counts={"IF": 0, "EVALUATE": 0, "COMPUTE": 0},
            java_counts={"IF": 3, "EVALUATE": 2, "COMPUTE": 1},
            thresholds={
                "IF": _ratio(0.9),
                "EVALUATE": _exact(),
                "COMPUTE": _ratio(0.8),
            },
        )
        assert defects == []


# ---------------------------------------------------------------------------
# compute_coverage — IGNORE types excluded (REQ-4.3)
# ---------------------------------------------------------------------------

class TestIgnoreTypesExcluded:
    def test_ignore_type_not_checked(self):
        """IGNORE bucket types produce no defects regardless of counts."""
        defects = compute_coverage(
            cobol_counts={"MOVE": 10},
            java_counts={"MOVE": 0},
            thresholds={"MOVE": _ignore()},
        )
        assert defects == []


# ---------------------------------------------------------------------------
# compute_coverage — DefectType mapping
# ---------------------------------------------------------------------------

class TestDefectTypeMapping:
    @pytest.mark.parametrize("stmt_type,expected_defect", [
        ("EVALUATE", DefectType.MISSING_BRANCH),
        ("EXEC_SQL", DefectType.MISSING_SQL_CALL),
        ("PERFORM_LOOP", DefectType.MISSING_PERFORM_LOOP),
        ("ON_SIZE_ERROR", DefectType.MISSING_ERROR_HANDLER),
        ("AT_END", DefectType.MISSING_ERROR_HANDLER),
        ("INVALID_KEY", DefectType.MISSING_ERROR_HANDLER),
        ("EXEC_CICS_DATA_ACCESS", DefectType.MISSING_CICS_DATA_CALL),
        ("EXEC_CICS_ERROR_HANDLER", DefectType.MISSING_CICS_HANDLER),
        ("COMPUTE", DefectType.LOW_COMPUTE_RATIO),
        ("IF", DefectType.LOW_IF_RATIO),
    ])
    def test_defect_type_for_statement(self, stmt_type, expected_defect):
        bucket = StatementBucket.EXACT_MATCH if expected_defect not in (
            DefectType.LOW_COMPUTE_RATIO, DefectType.LOW_IF_RATIO
        ) else StatementBucket.RATIO_BOUNDED
        threshold = 1.0 if bucket == StatementBucket.EXACT_MATCH else 0.8
        defects = compute_coverage(
            cobol_counts={stmt_type: 5},
            java_counts={stmt_type: 0},
            thresholds={stmt_type: {"bucket": bucket, "threshold": threshold}},
        )
        assert len(defects) == 1
        assert defects[0].defect_type == expected_defect


# ---------------------------------------------------------------------------
# compute_coverage — multiple types
# ---------------------------------------------------------------------------

class TestMultipleTypes:
    def test_mixed_pass_and_fail(self):
        """Some types pass, some fail — only failing types produce defects."""
        defects = compute_coverage(
            cobol_counts={"EVALUATE": 3, "EXEC_SQL": 2, "COMPUTE": 10},
            java_counts={"EVALUATE": 3, "EXEC_SQL": 1, "COMPUTE": 6},
            thresholds={
                "EVALUATE": _exact(),
                "EXEC_SQL": _exact(),
                "COMPUTE": _ratio(0.8),
            },
        )
        assert len(defects) == 2
        types = {d.statement_type for d in defects}
        assert types == {"EXEC_SQL", "COMPUTE"}

    def test_type_not_in_thresholds_skipped(self):
        """Statement types not in thresholds dict are silently skipped."""
        defects = compute_coverage(
            cobol_counts={"UNKNOWN_TYPE": 5},
            java_counts={"UNKNOWN_TYPE": 0},
            thresholds={},
        )
        assert defects == []


# ---------------------------------------------------------------------------
# generate_verdict (REQ-8.1)
# ---------------------------------------------------------------------------

class TestGenerateVerdict:
    def test_pass_when_no_defects(self):
        assert generate_verdict(defects=[], parse_failed=False) is Verdict.PASS

    def test_fail_when_defects_present(self):
        defect = StructuralDefect(
            defect_type=DefectType.MISSING_BRANCH,
            statement_type="EVALUATE",
            cobol_count=3,
            java_count=1,
            expected_ratio=1.0,
            actual_ratio=0.33,
            source_paragraphs=[],
            method_name="",
            missing_items=["Missing 2 EVALUATE branches"],
        )
        assert generate_verdict(defects=[defect], parse_failed=False) is Verdict.FAIL

    def test_skip_when_parse_failed(self):
        """parse_failed=True -> SKIP regardless of defects (REQ-8.1)."""
        assert generate_verdict(defects=[], parse_failed=True) is Verdict.SKIP

    def test_skip_overrides_defects(self):
        """parse_failed=True -> SKIP even if defects exist."""
        defect = StructuralDefect(
            defect_type=DefectType.MISSING_BRANCH,
            statement_type="EVALUATE",
            cobol_count=3,
            java_count=1,
            expected_ratio=1.0,
            actual_ratio=0.33,
            source_paragraphs=[],
            method_name="",
            missing_items=[],
        )
        assert generate_verdict(defects=[defect], parse_failed=True) is Verdict.SKIP

    def test_fail_with_multiple_defects(self):
        """Multiple defects -> FAIL (REQ-8.2)."""
        defects = [
            StructuralDefect(
                defect_type=DefectType.MISSING_BRANCH,
                statement_type="EVALUATE",
                cobol_count=3, java_count=1,
                expected_ratio=1.0, actual_ratio=0.33,
                source_paragraphs=[], method_name="",
                missing_items=[],
            ),
            StructuralDefect(
                defect_type=DefectType.MISSING_SQL_CALL,
                statement_type="EXEC_SQL",
                cobol_count=2, java_count=0,
                expected_ratio=1.0, actual_ratio=0.0,
                source_paragraphs=[], method_name="",
                missing_items=[],
            ),
        ]
        assert generate_verdict(defects=defects, parse_failed=False) is Verdict.FAIL
