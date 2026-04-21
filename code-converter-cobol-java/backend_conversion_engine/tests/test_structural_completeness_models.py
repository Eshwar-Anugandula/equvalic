"""
Unit tests for Gate D.5 core data models and enums.

Validates: Requirements REQ-6.3, REQ-6.4, REQ-14.1, REQ-14.2, REQ-14.3, REQ-14.4
"""

import pytest

from core.structural_completeness_checker import (
    DefectType,
    StatementBucket,
    StructuralCheckResult,
    StructuralDefect,
    Verdict,
)


# ---------------------------------------------------------------------------
# StatementBucket enum (REQ-14.1)
# ---------------------------------------------------------------------------

class TestStatementBucket:
    def test_has_exact_match(self):
        assert StatementBucket.EXACT_MATCH.value == "exact_match"

    def test_has_ratio_bounded(self):
        assert StatementBucket.RATIO_BOUNDED.value == "ratio_bounded"

    def test_has_ignore(self):
        assert StatementBucket.IGNORE.value == "ignore"

    def test_exactly_three_members(self):
        assert len(StatementBucket) == 3


# ---------------------------------------------------------------------------
# DefectType enum (REQ-6.4)
# ---------------------------------------------------------------------------

class TestDefectType:
    EXPECTED_MEMBERS = [
        "MISSING_BRANCH",
        "MISSING_SQL_CALL",
        "MISSING_PERFORM_LOOP",
        "MISSING_PERFORM_CONTENT",
        "MISSING_ERROR_HANDLER",
        "MISSING_CICS_HANDLER",
        "MISSING_CICS_DATA_CALL",
        "LOW_COMPUTE_RATIO",
        "LOW_IF_RATIO",
        "PARSE_FAILURE",
    ]

    def test_all_required_members_present(self):
        for name in self.EXPECTED_MEMBERS:
            assert hasattr(DefectType, name), f"DefectType missing member: {name}"

    def test_exactly_ten_members(self):
        assert len(DefectType) == 10

    def test_values_are_snake_case(self):
        for member in DefectType:
            assert member.value == member.name.lower()

    def test_each_defect_type_is_distinct(self):
        values = [m.value for m in DefectType]
        assert len(values) == len(set(values))


# ---------------------------------------------------------------------------
# Verdict enum (REQ-14.2)
# ---------------------------------------------------------------------------

class TestVerdict:
    def test_has_pass(self):
        assert Verdict.PASS.value == "pass"

    def test_has_fail(self):
        assert Verdict.FAIL.value == "fail"

    def test_has_skip(self):
        assert Verdict.SKIP.value == "skip"

    def test_exactly_three_members(self):
        assert len(Verdict) == 3


# ---------------------------------------------------------------------------
# StructuralDefect dataclass (REQ-14.3)
# ---------------------------------------------------------------------------

class TestStructuralDefect:
    def test_construction_with_all_fields(self):
        defect = StructuralDefect(
            defect_type=DefectType.MISSING_BRANCH,
            statement_type="EVALUATE",
            cobol_count=3,
            java_count=1,
            expected_ratio=1.0,
            actual_ratio=0.33,
            source_paragraphs=["PARA-A", "PARA-B"],
            method_name="processTransaction",
            missing_items=["Missing 2 EVALUATE branches"],
        )
        assert defect.defect_type == DefectType.MISSING_BRANCH
        assert defect.statement_type == "EVALUATE"
        assert defect.cobol_count == 3
        assert defect.java_count == 1
        assert defect.expected_ratio == 1.0
        assert defect.actual_ratio == pytest.approx(0.33)
        assert defect.source_paragraphs == ["PARA-A", "PARA-B"]
        assert defect.method_name == "processTransaction"
        assert defect.missing_items == ["Missing 2 EVALUATE branches"]

    def test_missing_items_is_list_of_strings(self):
        defect = StructuralDefect(
            defect_type=DefectType.MISSING_SQL_CALL,
            statement_type="EXEC_SQL",
            cobol_count=2,
            java_count=0,
            expected_ratio=1.0,
            actual_ratio=0.0,
            source_paragraphs=["SQL-PARA"],
            method_name="fetchData",
            missing_items=["Missing SELECT on ACCOUNT table", "Missing INSERT on LOG table"],
        )
        assert len(defect.missing_items) == 2
        assert all(isinstance(item, str) for item in defect.missing_items)

    def test_empty_missing_items(self):
        defect = StructuralDefect(
            defect_type=DefectType.LOW_COMPUTE_RATIO,
            statement_type="COMPUTE",
            cobol_count=10,
            java_count=7,
            expected_ratio=0.8,
            actual_ratio=0.7,
            source_paragraphs=[],
            method_name="calculate",
            missing_items=[],
        )
        assert defect.missing_items == []
        assert defect.source_paragraphs == []

    def test_each_defect_type_can_be_used(self):
        """Every DefectType value can be assigned to a StructuralDefect."""
        for dt in DefectType:
            defect = StructuralDefect(
                defect_type=dt,
                statement_type="TEST",
                cobol_count=1,
                java_count=0,
                expected_ratio=1.0,
                actual_ratio=0.0,
                source_paragraphs=[],
                method_name="test",
                missing_items=[],
            )
            assert defect.defect_type is dt


# ---------------------------------------------------------------------------
# StructuralCheckResult dataclass (REQ-14.4)
# ---------------------------------------------------------------------------

class TestStructuralCheckResult:
    def test_construction_with_defaults(self):
        result = StructuralCheckResult(defects=[], passed=True)
        assert result.defects == []
        assert result.passed is True
        assert result.parse_failed is False
        assert result.cursor_collapsed is False
        assert result.perform_inlined == []

    def test_construction_with_all_fields(self):
        defect = StructuralDefect(
            defect_type=DefectType.MISSING_BRANCH,
            statement_type="EVALUATE",
            cobol_count=2,
            java_count=0,
            expected_ratio=1.0,
            actual_ratio=0.0,
            source_paragraphs=["MAIN-PARA"],
            method_name="mainPara",
            missing_items=["Missing switch statement"],
        )
        result = StructuralCheckResult(
            defects=[defect],
            passed=False,
            parse_failed=False,
            cursor_collapsed=True,
            perform_inlined=["UTIL-PARA"],
        )
        assert len(result.defects) == 1
        assert result.passed is False
        assert result.cursor_collapsed is True
        assert result.perform_inlined == ["UTIL-PARA"]

    def test_parse_failed_result(self):
        result = StructuralCheckResult(
            defects=[],
            passed=False,
            parse_failed=True,
        )
        assert result.parse_failed is True
        assert result.passed is False

    def test_perform_inlined_default_is_independent_list(self):
        """Each instance gets its own default list (no shared mutable default)."""
        r1 = StructuralCheckResult(defects=[], passed=True)
        r2 = StructuralCheckResult(defects=[], passed=True)
        r1.perform_inlined.append("PARA-X")
        assert r2.perform_inlined == []

    def test_defects_list_is_independent(self):
        """Defects list passed in is stored, not shared across instances."""
        defects = []
        r1 = StructuralCheckResult(defects=defects, passed=True)
        r2 = StructuralCheckResult(defects=[], passed=True)
        r1.defects.append(
            StructuralDefect(
                defect_type=DefectType.PARSE_FAILURE,
                statement_type="",
                cobol_count=0,
                java_count=0,
                expected_ratio=0.0,
                actual_ratio=0.0,
                source_paragraphs=[],
                method_name="",
                missing_items=[],
            )
        )
        assert len(r2.defects) == 0
