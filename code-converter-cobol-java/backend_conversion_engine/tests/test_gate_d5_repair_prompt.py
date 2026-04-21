"""
Unit tests for Gate D.5 Repair Prompt Builder.

Validates: Requirements REQ-10.1, REQ-10.2, REQ-10.3, REQ-10.4, REQ-10.5, REQ-10.6
"""

import pytest

from core.structural_completeness_checker import (
    DefectType,
    StructuralCheckResult,
    StructuralDefect,
    _build_repair_prompt,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_defect(
    defect_type: DefectType,
    statement_type: str = "TEST",
    cobol_count: int = 5,
    java_count: int = 2,
    expected_ratio: float = 1.0,
    actual_ratio: float = 0.4,
    source_paragraphs: list = None,
    method_name: str = "processTransaction",
    missing_items: list = None,
) -> StructuralDefect:
    return StructuralDefect(
        defect_type=defect_type,
        statement_type=statement_type,
        cobol_count=cobol_count,
        java_count=java_count,
        expected_ratio=expected_ratio,
        actual_ratio=actual_ratio,
        source_paragraphs=source_paragraphs or [],
        method_name=method_name,
        missing_items=missing_items or [],
    )


def _make_result(*defects: StructuralDefect) -> StructuralCheckResult:
    return StructuralCheckResult(
        defects=list(defects),
        passed=False,
    )


# ---------------------------------------------------------------------------
# Header and global instruction tests (REQ-10.6)
# ---------------------------------------------------------------------------


class TestRepairPromptHeader:
    """All prompts must include the header and 'Do NOT remove existing code'."""

    _ALL_DEFECT_TYPES = [
        DefectType.MISSING_BRANCH,
        DefectType.MISSING_SQL_CALL,
        DefectType.MISSING_PERFORM_LOOP,
        DefectType.MISSING_PERFORM_CONTENT,
        DefectType.MISSING_ERROR_HANDLER,
        DefectType.MISSING_CICS_HANDLER,
        DefectType.MISSING_CICS_DATA_CALL,
        DefectType.LOW_COMPUTE_RATIO,
        DefectType.LOW_IF_RATIO,
    ]

    def test_header_present(self):
        defect = _make_defect(DefectType.MISSING_BRANCH, missing_items=["case A"])
        result = _make_result(defect)
        prompt = _build_repair_prompt(result, "PROG1", "public class Svc {}")
        assert "structural validation detected missing business logic" in prompt.lower()

    @pytest.mark.parametrize("defect_type", _ALL_DEFECT_TYPES)
    def test_header_present_for_every_defect_type(self, defect_type):
        """REQ-10.8: All prompts SHALL begin with 'Structural validation detected...'."""
        defect = _make_defect(defect_type, missing_items=["item1"])
        result = _make_result(defect)
        prompt = _build_repair_prompt(result, "PROG1", "int resp = 0;")
        assert prompt.lower().startswith("structural validation detected")

    @pytest.mark.parametrize("defect_type", _ALL_DEFECT_TYPES)
    def test_no_compilation_reference(self, defect_type):
        """REQ-10.8: Prompts SHALL never reference compilation status."""
        defect = _make_defect(defect_type, missing_items=["item1"])
        result = _make_result(defect)
        prompt = _build_repair_prompt(result, "PROG1", "int resp = 0;")
        prompt_lower = prompt.lower()
        assert "compiled successfully" not in prompt_lower
        assert "compilation" not in prompt_lower

    def test_do_not_remove_instruction_present(self):
        defect = _make_defect(DefectType.MISSING_BRANCH, missing_items=["case A"])
        result = _make_result(defect)
        prompt = _build_repair_prompt(result, "PROG1", "public class Svc {}")
        assert "Do NOT remove existing code" in prompt

    def test_empty_defects_returns_empty(self):
        result = StructuralCheckResult(defects=[], passed=True)
        prompt = _build_repair_prompt(result, "PROG1", "")
        assert prompt == ""

    @pytest.mark.parametrize("defect_type", _ALL_DEFECT_TYPES)
    def test_do_not_remove_for_every_defect_type(self, defect_type):
        """REQ-10.6: All prompts SHALL include 'Do NOT remove existing code'."""
        defect = _make_defect(defect_type, missing_items=["item1"])
        result = _make_result(defect)
        prompt = _build_repair_prompt(result, "PROG1", "int resp = 0;")
        assert "Do NOT remove existing code" in prompt or "Do NOT remove existing branches" in prompt


# ---------------------------------------------------------------------------
# Branch shortfall (REQ-10.1, Design S7.1)
# ---------------------------------------------------------------------------

class TestBranchShortfallPrompt:
    def test_missing_count_in_prompt(self):
        defect = _make_defect(
            DefectType.MISSING_BRANCH,
            cobol_count=5,
            java_count=2,
            source_paragraphs=["EVALUATE-STATUS"],
            missing_items=["case ACTIVE", "case PENDING", "case CLOSED"],
        )
        prompt = _build_repair_prompt(_make_result(defect), "PROG1", "")
        assert "Missing 3 branch(es)" in prompt

    def test_cobol_evaluate_source_in_prompt(self):
        defect = _make_defect(
            DefectType.MISSING_BRANCH,
            source_paragraphs=["EVALUATE-STATUS"],
            missing_items=["case ACTIVE"],
        )
        prompt = _build_repair_prompt(_make_result(defect), "PROG1", "")
        assert "EVALUATE-STATUS" in prompt
        assert "COBOL EVALUATE source" in prompt

    def test_do_not_remove_existing_branches(self):
        defect = _make_defect(DefectType.MISSING_BRANCH, missing_items=["case X"])
        prompt = _build_repair_prompt(_make_result(defect), "PROG1", "")
        assert "Do NOT remove existing branches" in prompt

    def test_missing_items_populate_template(self):
        items = ["case ACTIVE", "case PENDING"]
        defect = _make_defect(DefectType.MISSING_BRANCH, missing_items=items)
        prompt = _build_repair_prompt(_make_result(defect), "PROG1", "")
        for item in items:
            assert item in prompt


# ---------------------------------------------------------------------------
# CICS handler (REQ-10.2, Design S7.2)
# ---------------------------------------------------------------------------

class TestCicsHandlerPrompt:
    def test_resp_present_instruction(self):
        """When resp is in Java source, prompt says it's already declared."""
        defect = _make_defect(
            DefectType.MISSING_CICS_HANDLER,
            missing_items=["switch(resp) for READ"],
        )
        java_source = "int resp = cicsService.read(key);"
        prompt = _build_repair_prompt(_make_result(defect), "PROG1", java_source)
        assert "resp is already declared" in prompt
        assert "add the switch block" in prompt

    def test_resp_absent_instruction(self):
        """When resp is NOT in Java source, prompt instructs to declare it."""
        defect = _make_defect(
            DefectType.MISSING_CICS_HANDLER,
            missing_items=["switch(resp) for READ"],
        )
        java_source = "cicsService.read(key);"
        prompt = _build_repair_prompt(_make_result(defect), "PROG1", java_source)
        assert "resp is NOT declared" in prompt
        assert "declare it from the CICS service call return value" in prompt

    def test_do_not_remove_existing_code(self):
        defect = _make_defect(DefectType.MISSING_CICS_HANDLER, missing_items=["handler"])
        prompt = _build_repair_prompt(_make_result(defect), "PROG1", "")
        assert "Do NOT remove existing code" in prompt


# ---------------------------------------------------------------------------
# CICS data-access call (REQ-10.7)
# ---------------------------------------------------------------------------

class TestCicsDataCallPrompt:
    def test_missing_data_call_prompt(self):
        """Prompt addresses missing repository/service call, not switch(resp)."""
        defect = _make_defect(
            DefectType.MISSING_CICS_DATA_CALL,
            missing_items=["repository call for READ"],
        )
        prompt = _build_repair_prompt(_make_result(defect), "PROG1", "")
        assert "MISSING CICS DATA-ACCESS CALL" in prompt
        assert "repository or service method invocation" in prompt

    def test_does_not_mention_resp(self):
        """Data-access prompt should NOT mention resp variable."""
        defect = _make_defect(
            DefectType.MISSING_CICS_DATA_CALL,
            missing_items=["repository call for WRITE"],
        )
        prompt = _build_repair_prompt(_make_result(defect), "PROG1", "int resp = 0;")
        assert "resp is already declared" not in prompt
        assert "switch block" not in prompt

    def test_do_not_remove_existing_code(self):
        defect = _make_defect(DefectType.MISSING_CICS_DATA_CALL, missing_items=["call"])
        prompt = _build_repair_prompt(_make_result(defect), "PROG1", "")
        assert "Do NOT remove existing code" in prompt

    def test_missing_items_in_prompt(self):
        items = ["repository call for READ", "repository call for WRITE"]
        defect = _make_defect(DefectType.MISSING_CICS_DATA_CALL, missing_items=items)
        prompt = _build_repair_prompt(_make_result(defect), "PROG1", "")
        for item in items:
            assert item in prompt


# ---------------------------------------------------------------------------
# SQL call shortfall (REQ-10.3, Design S7.3)
# ---------------------------------------------------------------------------

class TestSqlCallPrompt:
    def test_repo_field_name_in_prompt(self):
        defect = _make_defect(
            DefectType.MISSING_SQL_CALL,
            source_paragraphs=["accountRepository"],
            missing_items=["INSERT into ACCOUNT", "UPDATE ACCOUNT"],
        )
        prompt = _build_repair_prompt(_make_result(defect), "PROG1", "")
        assert "accountRepository" in prompt

    def test_missing_items_populate_sql_details(self):
        items = ["INSERT into ACCOUNT", "UPDATE ACCOUNT"]
        defect = _make_defect(
            DefectType.MISSING_SQL_CALL,
            source_paragraphs=["accountRepository"],
            missing_items=items,
        )
        prompt = _build_repair_prompt(_make_result(defect), "PROG1", "")
        for item in items:
            assert item in prompt

    def test_do_not_remove_existing_code(self):
        defect = _make_defect(DefectType.MISSING_SQL_CALL, missing_items=["op"])
        prompt = _build_repair_prompt(_make_result(defect), "PROG1", "")
        assert "Do NOT remove existing code" in prompt


# ---------------------------------------------------------------------------
# PERFORM loop shortfall (REQ-10.4, Design S7.4)
# ---------------------------------------------------------------------------

class TestPerformLoopPrompt:
    def test_paragraph_name_in_prompt(self):
        defect = _make_defect(
            DefectType.MISSING_PERFORM_LOOP,
            source_paragraphs=["PROCESS-RECORDS"],
            missing_items=["UNTIL WS-EOF = 'Y'"],
            cobol_count=12,
        )
        prompt = _build_repair_prompt(_make_result(defect), "PROG1", "")
        assert "PROCESS-RECORDS" in prompt

    def test_condition_in_prompt(self):
        defect = _make_defect(
            DefectType.MISSING_PERFORM_LOOP,
            source_paragraphs=["PROCESS-RECORDS"],
            missing_items=["UNTIL WS-EOF = 'Y'"],
            cobol_count=12,
        )
        prompt = _build_repair_prompt(_make_result(defect), "PROG1", "")
        assert "UNTIL WS-EOF = 'Y'" in prompt

    def test_statement_count_in_prompt(self):
        defect = _make_defect(
            DefectType.MISSING_PERFORM_LOOP,
            source_paragraphs=["PROCESS-RECORDS"],
            missing_items=["UNTIL WS-EOF = 'Y'"],
            cobol_count=12,
        )
        prompt = _build_repair_prompt(_make_result(defect), "PROG1", "")
        assert "12" in prompt

    def test_too_large_to_inline_note(self):
        defect = _make_defect(
            DefectType.MISSING_PERFORM_LOOP,
            missing_items=["UNTIL done"],
        )
        prompt = _build_repair_prompt(_make_result(defect), "PROG1", "")
        assert "too large to inline" in prompt

    def test_do_not_remove_existing_code(self):
        defect = _make_defect(DefectType.MISSING_PERFORM_LOOP, missing_items=["cond"])
        prompt = _build_repair_prompt(_make_result(defect), "PROG1", "")
        assert "Do NOT remove existing code" in prompt


# ---------------------------------------------------------------------------
# PERFORM content shortfall (REQ-10.5, Design S7.5)
# ---------------------------------------------------------------------------

class TestPerformContentPrompt:
    def test_missing_signatures_in_prompt(self):
        items = ["ctx.setWsFieldA(...)", "accountRepository.save(...)"]
        defect = _make_defect(
            DefectType.MISSING_PERFORM_CONTENT,
            missing_items=items,
        )
        prompt = _build_repair_prompt(_make_result(defect), "PROG1", "")
        for item in items:
            assert item in prompt

    def test_inlining_note(self):
        defect = _make_defect(
            DefectType.MISSING_PERFORM_CONTENT,
            missing_items=["ctx.setField(...)"],
        )
        prompt = _build_repair_prompt(_make_result(defect), "PROG1", "")
        assert "<= 3 statements" in prompt or "<= 3 statement" in prompt

    def test_do_not_remove_existing_code(self):
        defect = _make_defect(DefectType.MISSING_PERFORM_CONTENT, missing_items=["sig"])
        prompt = _build_repair_prompt(_make_result(defect), "PROG1", "")
        assert "Do NOT remove existing code" in prompt


# ---------------------------------------------------------------------------
# Ratio shortfall (LOW_COMPUTE_RATIO, LOW_IF_RATIO)
# ---------------------------------------------------------------------------

class TestRatioPrompt:
    def test_low_compute_ratio_details(self):
        defect = _make_defect(
            DefectType.LOW_COMPUTE_RATIO,
            cobol_count=10,
            java_count=6,
            expected_ratio=0.8,
            actual_ratio=0.6,
        )
        prompt = _build_repair_prompt(_make_result(defect), "PROG1", "")
        assert "COMPUTE" in prompt
        assert "0.80" in prompt
        assert "0.60" in prompt

    def test_low_if_ratio_details(self):
        defect = _make_defect(
            DefectType.LOW_IF_RATIO,
            cobol_count=10,
            java_count=7,
            expected_ratio=0.9,
            actual_ratio=0.7,
        )
        prompt = _build_repair_prompt(_make_result(defect), "PROG1", "")
        assert "IF" in prompt
        assert "0.90" in prompt
        assert "0.70" in prompt

    def test_do_not_remove_existing_code(self):
        defect = _make_defect(DefectType.LOW_COMPUTE_RATIO)
        prompt = _build_repair_prompt(_make_result(defect), "PROG1", "")
        assert "Do NOT remove existing code" in prompt


# ---------------------------------------------------------------------------
# Error handler shortfall
# ---------------------------------------------------------------------------

class TestErrorHandlerPrompt:
    def test_handler_type_in_prompt(self):
        defect = _make_defect(
            DefectType.MISSING_ERROR_HANDLER,
            statement_type="ON_SIZE_ERROR",
            missing_items=["catch block for arithmetic overflow"],
        )
        prompt = _build_repair_prompt(_make_result(defect), "PROG1", "")
        assert "ON_SIZE_ERROR" in prompt

    def test_do_not_remove_existing_code(self):
        defect = _make_defect(DefectType.MISSING_ERROR_HANDLER, missing_items=["handler"])
        prompt = _build_repair_prompt(_make_result(defect), "PROG1", "")
        assert "Do NOT remove existing code" in prompt


# ---------------------------------------------------------------------------
# Multiple defects in one result
# ---------------------------------------------------------------------------

class TestMultipleDefects:
    def test_multiple_defect_sections(self):
        d1 = _make_defect(DefectType.MISSING_BRANCH, missing_items=["case A"])
        d2 = _make_defect(DefectType.MISSING_SQL_CALL, missing_items=["INSERT"])
        result = _make_result(d1, d2)
        prompt = _build_repair_prompt(result, "PROG1", "")
        assert "MISSING BRANCHES" in prompt
        assert "MISSING SQL CALLS" in prompt
        # Sections separated by ---
        assert "---" in prompt


# ---------------------------------------------------------------------------
# missing_items populates template variables
# ---------------------------------------------------------------------------

class TestMissingItemsPopulation:
    """Verify that missing_items values appear in the generated prompt."""

    @pytest.mark.parametrize("defect_type,items", [
        (DefectType.MISSING_BRANCH, ["case ACTIVE", "case CLOSED"]),
        (DefectType.MISSING_SQL_CALL, ["INSERT ACCOUNT", "DELETE ACCOUNT"]),
        (DefectType.MISSING_PERFORM_CONTENT, ["ctx.setWsFieldA(...)"]),
        (DefectType.MISSING_CICS_HANDLER, ["switch(resp) for WRITE"]),
        (DefectType.MISSING_CICS_DATA_CALL, ["repository call for READ"]),
        (DefectType.MISSING_PERFORM_LOOP, ["UNTIL WS-DONE = 'Y'"]),
    ])
    def test_missing_items_appear_in_prompt(self, defect_type, items):
        defect = _make_defect(defect_type, missing_items=items)
        result = _make_result(defect)
        prompt = _build_repair_prompt(result, "PROG1", "int resp = 0;")
        for item in items:
            assert item in prompt, f"Expected '{item}' in prompt for {defect_type}"
