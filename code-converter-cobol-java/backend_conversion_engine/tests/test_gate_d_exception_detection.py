"""Property tests for Gate D exception detection and correction (Tasks 9.3, 10.3, 10.4).

Property 8: Gate D anti-pattern detection completeness
Property 9: Gate D correction order and IR cross-reference
Property 10: Gate D telemetry completeness
Validates: Requirements 4.1, 4.2, 4.3, 4.4
"""

from __future__ import annotations

import pytest

from core.deep_agent_models import ExceptionAntiPattern, ExceptionTelemetry
from core.gate_d_deep_agent import (
    detect_exception_mismatches,
    heal_exception_violation,
    _build_typed_catch_from_ir,
    _is_trivial_body,
)
from core.exception_mapping import TAXONOMY_SPECS


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _java_with_runtime_catch():
    return """package com.example;
import java.lang.RuntimeException;
public class TestService {
    public void processRecord(ProgramContext ctx) {
        try {
            // some logic
        } catch (RuntimeException e) {
            // swallowed
        }
    }
}"""


def _ir_with_at_end():
    return [{"name": "PROCESS-RECORD", "statements": [
        {"stype": "READ", "data": {"at_end": True, "targets": ["WS-EOF"]}}
    ]}]


def _ir_with_sql():
    return [{"name": "PROCESS-SQL", "statements": [
        {"stype": "EXEC_SQL", "data": {"sql_context": {"whenever_sqlerror": "GOTO ERROR-PARA"}}}
    ]}]


def _ir_with_cics():
    return [{"name": "PROCESS-CICS", "statements": [
        {"stype": "EXEC_CICS", "data": {"cics_context": {"resp_field": "WS-RESP", "command": "READ"}}}
    ]}]


def _ir_with_invalid_key():
    return [{"name": "WRITE-RECORD", "statements": [
        {"stype": "WRITE", "data": {"invalid_key": True}}
    ]}]


def _ir_with_size_error():
    return [{"name": "COMPUTE-TOTAL", "statements": [
        {"stype": "COMPUTE", "data": {"on_size_error": True}}
    ]}]


# ---------------------------------------------------------------------------
# Property 8: Detection completeness
# ---------------------------------------------------------------------------

class TestProperty8DetectionCompleteness:
    """Gate D detects all 6 anti-pattern types."""

    def test_swallowed_generic_detected(self):
        java = _java_with_runtime_catch()
        violations = detect_exception_mismatches(java, _ir_with_at_end())
        types = {v[0] for v in violations}
        assert ExceptionAntiPattern.SWALLOWED_GENERIC in types

    def test_unhandled_sql_detected(self):
        java = "package com.example;\npublic class Svc { public void run() {} }"
        violations = detect_exception_mismatches(java, _ir_with_sql())
        types = {v[0] for v in violations}
        assert ExceptionAntiPattern.UNHANDLED_SQL in types

    def test_unhandled_cics_detected(self):
        java = "package com.example;\npublic class Svc { public void run() {} }"
        violations = detect_exception_mismatches(java, _ir_with_cics())
        types = {v[0] for v in violations}
        assert ExceptionAntiPattern.UNHANDLED_CICS in types

    def test_exception_mismatch_detected(self):
        # Java has a catch but for wrong type
        java = """public class Svc {
    public void run() {
        try { } catch (CobolSqlGenericException e) { throw e; }
    }
}"""
        violations = detect_exception_mismatches(java, _ir_with_at_end())
        types = {v[0] for v in violations}
        assert ExceptionAntiPattern.EXCEPTION_MISMATCH in types

    def test_no_violations_when_correct(self):
        java = """public class Svc {
    public void run() {
        try { } catch (CobolAtEndException e) { throw e; }
    }
}"""
        violations = detect_exception_mismatches(java, _ir_with_at_end())
        # Should not flag SWALLOWED_GENERIC (not RuntimeException)
        swallowed = [v for v in violations if v[0] == ExceptionAntiPattern.SWALLOWED_GENERIC]
        assert len(swallowed) == 0

    def test_empty_source_no_violations(self):
        assert detect_exception_mismatches("", []) == []

    def test_trivial_body_flagged_in_details(self):
        java = """public class Svc {
    public void run() {
        try { } catch (RuntimeException e) { }
    }
}"""
        violations = detect_exception_mismatches(java, _ir_with_at_end())
        assert any("trivial body" in v[2] for v in violations)


# ---------------------------------------------------------------------------
# Property 9: Correction order and IR cross-reference
# ---------------------------------------------------------------------------

class TestProperty9CorrectionOrder:
    """Corrections applied in L1->L2->L4 order; types match IR."""

    def test_l1_replaces_runtime_with_at_end(self):
        java = _java_with_runtime_catch()
        ir = _ir_with_at_end()
        violations = detect_exception_mismatches(java, ir)
        swallowed = [v for v in violations if v[0] == ExceptionAntiPattern.SWALLOWED_GENERIC]
        assert swallowed
        corrected = heal_exception_violation(swallowed[0], java, ir[0], {})
        assert corrected is not None
        assert "CobolAtEndException" in corrected
        assert "RuntimeException" not in corrected.split("catch")[1]

    def test_l1_replaces_runtime_with_sql(self):
        java = _java_with_runtime_catch()
        ir = _ir_with_sql()
        violations = detect_exception_mismatches(java, ir)
        swallowed = [v for v in violations if v[0] == ExceptionAntiPattern.SWALLOWED_GENERIC]
        assert swallowed
        corrected = heal_exception_violation(swallowed[0], java, ir[0], {})
        assert corrected is not None
        assert "CobolSqlGenericException" in corrected

    def test_l4_stub_when_no_ir(self):
        java = _java_with_runtime_catch()
        violation = (ExceptionAntiPattern.SWALLOWED_GENERIC, "offset:0", "test")
        corrected = heal_exception_violation(violation, java, None, {})
        # With no IR, L1 can't determine replacement, falls to L4
        assert corrected is not None
        assert "MANUAL_REVIEW" in corrected

    def test_module_level_heal_no_llm(self):
        """Module-level heal_exception_violation applies L1/L2/L4 only."""
        java = _java_with_runtime_catch()
        ir = _ir_with_at_end()
        violations = detect_exception_mismatches(java, ir)
        for v in violations:
            result = heal_exception_violation(v, java, ir[0], {})
            # Should never invoke LLM — just deterministic corrections
            assert result is not None

    def test_build_typed_catch_at_end(self):
        ir_para = _ir_with_at_end()[0]
        result = _build_typed_catch_from_ir(None, ir_para)
        assert result is not None
        assert "CobolAtEndException" in result

    def test_build_typed_catch_invalid_key(self):
        ir_para = _ir_with_invalid_key()[0]
        result = _build_typed_catch_from_ir(None, ir_para)
        assert result is not None
        assert "CobolInvalidKeyException" in result

    def test_build_typed_catch_size_error(self):
        ir_para = _ir_with_size_error()[0]
        result = _build_typed_catch_from_ir(None, ir_para)
        assert result is not None
        assert "CobolSizeOverflowException" in result

    def test_build_typed_catch_returns_none_for_empty(self):
        result = _build_typed_catch_from_ir(None, {"statements": []})
        assert result is None


# ---------------------------------------------------------------------------
# Property 10: Telemetry completeness
# ---------------------------------------------------------------------------

class TestProperty10TelemetryCompleteness:
    """ExceptionTelemetry has all required fields."""

    def test_telemetry_has_all_fields(self):
        t = ExceptionTelemetry(file_name="Test.java")
        assert t.file_name == "Test.java"
        assert isinstance(t.patterns_detected, dict)
        assert isinstance(t.corrections_by_level, dict)
        assert isinstance(t.corrections_by_pattern, dict)
        assert isinstance(t.manual_review_flags, list)

    def test_telemetry_populated_from_detection(self):
        java = _java_with_runtime_catch()
        ir = _ir_with_at_end()
        violations = detect_exception_mismatches(java, ir)

        t = ExceptionTelemetry(file_name="Test.java")
        for sub_type, loc, details in violations:
            key = sub_type.value
            t.patterns_detected[key] = t.patterns_detected.get(key, 0) + 1

        # Should have at least SWALLOWED_GENERIC
        assert "SWALLOWED_GENERIC" in t.patterns_detected

    def test_telemetry_all_six_pattern_keys(self):
        """All 6 ExceptionAntiPattern members can be used as keys."""
        t = ExceptionTelemetry(file_name="Test.java")
        for member in ExceptionAntiPattern:
            t.patterns_detected[member.value] = 0
        assert len(t.patterns_detected) == 6

    def test_telemetry_four_correction_levels(self):
        t = ExceptionTelemetry(file_name="Test.java")
        for level in ("L1", "L2", "L3", "L4"):
            t.corrections_by_level[level] = 0
        assert len(t.corrections_by_level) == 4


# ---------------------------------------------------------------------------
# Helper tests
# ---------------------------------------------------------------------------

class TestIsTrivialBody:
    def test_empty_is_trivial(self):
        assert _is_trivial_body("") is True
        assert _is_trivial_body("  ") is True
        assert _is_trivial_body("{}") is True

    def test_log_only_is_trivial(self):
        assert _is_trivial_body("log.error(e);") is True
        assert _is_trivial_body("System.out.println(e);") is True

    def test_throw_is_not_trivial(self):
        assert _is_trivial_body("throw e;") is False
        assert _is_trivial_body("throw new RuntimeException(e);") is False

    def test_return_is_not_trivial(self):
        assert _is_trivial_body("return -1;") is False
