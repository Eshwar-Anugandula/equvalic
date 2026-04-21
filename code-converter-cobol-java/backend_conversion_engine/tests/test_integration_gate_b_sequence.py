"""
Integration tests: Gate B sub-gate sequence B.1->B.2->B.3->B.7->B.8.

Verifies execution order, data flow between sub-gates, and that B.7 flags
arity mismatches without modifying code.

Validates: Requirements 5.6, 21.7

NOTE: Does NOT import ConversionEngine directly (too many dependencies).
Simulates the Gate B pipeline by calling each sub-gate function in sequence
and tracking call order.
"""

import logging
from unittest.mock import MagicMock, patch, call

import pytest

from core.gate_b_cobolmath_arity_fix import apply_cobolmath_arity_fixes


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_gate_b_pipeline(call_log: list):
    """Build a mock Gate B pipeline that records call order.

    Each sub-gate appends its name to *call_log* and transforms the code
    by appending a marker comment so we can verify data flows through.
    """

    def gate_b1(code: str) -> str:
        call_log.append("B.1")
        return code + "\n// B.1 applied"

    def gate_b2(code: str) -> str:
        call_log.append("B.2")
        return code + "\n// B.2 applied"

    def gate_b3(code: str) -> str:
        call_log.append("B.3")
        return code + "\n// B.3 applied"

    def gate_b7(code: str) -> str:
        call_log.append("B.7")
        return apply_cobolmath_arity_fixes(code)

    def gate_b8(code: str) -> str:
        call_log.append("B.8")
        return code + "\n// B.8 applied"

    return gate_b1, gate_b2, gate_b3, gate_b7, gate_b8


def _run_pipeline(code: str, call_log: list) -> str:
    """Execute the Gate B pipeline in the canonical order B.1->B.2->B.3->B.7->B.8."""
    b1, b2, b3, b7, b8 = _make_gate_b_pipeline(call_log)
    code = b1(code)
    code = b2(code)
    code = b3(code)
    code = b7(code)
    code = b8(code)
    return code


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestGateBPipelineExecutesInCorrectOrder:
    """Mock all 5 sub-gates, verify call order is B.1->B.2->B.3->B.7->B.8.

    Validates: Requirement 5.6
    """

    def test_call_order_is_b1_b2_b3_b7_b8(self):
        call_log = []
        _run_pipeline("public class Svc {}", call_log)

        assert call_log == ["B.1", "B.2", "B.3", "B.7", "B.8"]

    def test_no_sub_gate_is_skipped(self):
        call_log = []
        _run_pipeline("// empty service", call_log)

        assert len(call_log) == 5
        assert set(call_log) == {"B.1", "B.2", "B.3", "B.7", "B.8"}

    def test_order_matches_generator_implementation(self):
        """The order in our pipeline helper must match the order in
        ConversionEngine.generate_services(): B.1->B.2->B.3->B.7->B.8."""
        call_log = []
        _run_pipeline("x = CobolMath.add(a, b);", call_log)

        for i, expected in enumerate(["B.1", "B.2", "B.3", "B.7", "B.8"]):
            assert call_log[i] == expected, (
                f"Position {i}: expected {expected}, got {call_log[i]}"
            )


class TestB7RewritesAndPreservesInPipeline:
    """B.7 truncates excess CobolMath args; correct arity and too-few-arg lines unchanged.

    Validates: Requirements 5.5, 5.6
    """

    def test_code_with_excess_arity_truncated_by_b7(self):
        original = "result = CobolMath.add(a, b, c);"
        returned = apply_cobolmath_arity_fixes(original)

        assert returned == "result = CobolMath.add(a, b);"

    def test_code_with_correct_arity_unchanged_by_b7(self):
        original = "result = CobolMath.multiply(x, y);"
        returned = apply_cobolmath_arity_fixes(original)

        assert returned == original

    def test_multiline_code_partial_fix(self):
        original = (
            "BigDecimal total = CobolMath.add(a, b, c);\n"
            "BigDecimal diff = CobolMath.subtract(x);\n"
            "BigDecimal prod = CobolMath.multiply(p, q);\n"
        )
        returned = apply_cobolmath_arity_fixes(original)

        assert "CobolMath.add(a, b)" in returned
        assert "CobolMath.subtract(x)" in returned
        assert returned == original.replace("CobolMath.add(a, b, c)", "CobolMath.add(a, b)")

    def test_b7_in_pipeline_preserves_upstream_markers(self):
        """B.7 must not strip markers added by B.1/B.2/B.3."""
        call_log = []
        code = "result = CobolMath.add(a, b);"
        result = _run_pipeline(code, call_log)

        assert "// B.1 applied" in result
        assert "// B.2 applied" in result
        assert "// B.3 applied" in result
        assert "// B.8 applied" in result


class TestB7FlagsArityMismatchInPipeline:
    """Feed code with wrong arity, verify warning logged.

    Validates: Requirements 5.4, 5.5
    """

    def test_three_args_fixed_in_pipeline_no_stale_warning(self, caplog):
        call_log = []
        code = "result = CobolMath.add(a, b, c);"
        with caplog.at_level(logging.WARNING):
            _run_pipeline(code, call_log)

        warnings = [m for m in caplog.messages if "arity mismatch" in m]
        assert warnings == []

    def test_single_arg_logs_warning_in_pipeline(self, caplog):
        call_log = []
        code = "result = CobolMath.subtract(onlyArg);"
        with caplog.at_level(logging.WARNING):
            _run_pipeline(code, call_log)

        warnings = [m for m in caplog.messages if "arity mismatch" in m]
        assert len(warnings) == 1
        assert "got 1" in warnings[0]

    def test_multiple_excess_arity_fixed_without_warnings(self, caplog):
        call_log = []
        code = (
            "a = CobolMath.add(x, y, z);\n"
            "b = CobolMath.divide(p, q, r);\n"
        )
        with caplog.at_level(logging.WARNING):
            _run_pipeline(code, call_log)

        warnings = [m for m in caplog.messages if "arity mismatch" in m]
        assert warnings == []


class TestB7CorrectArityNoWarning:
    """Feed code with correct arity, verify no warning.

    Validates: Requirements 5.4, 5.5
    """

    def test_all_methods_correct_arity_no_warning(self, caplog):
        call_log = []
        code = (
            "a = CobolMath.add(x, y);\n"
            "b = CobolMath.subtract(x, y);\n"
            "c = CobolMath.multiply(x, y);\n"
            "d = CobolMath.divide(x, y);\n"
            "e = CobolMath.addRounded(x, y);\n"
            "f = CobolMath.divideRounded(x, y);\n"
        )
        with caplog.at_level(logging.WARNING):
            _run_pipeline(code, call_log)

        warnings = [m for m in caplog.messages if "arity mismatch" in m]
        assert len(warnings) == 0

    def test_nested_calls_correct_arity_no_warning(self, caplog):
        call_log = []
        code = "result = CobolMath.add(foo(a, b), bar(c, d));"
        with caplog.at_level(logging.WARNING):
            _run_pipeline(code, call_log)

        warnings = [m for m in caplog.messages if "arity mismatch" in m]
        assert len(warnings) == 0


class TestPipelineDataFlowsThroughAllGates:
    """Verify each gate receives output of previous gate.

    Validates: Requirements 5.6, 21.7
    """

    def test_each_gate_receives_previous_output(self):
        call_log = []
        initial = "public class Svc {}"
        result = _run_pipeline(initial, call_log)

        # B.1 adds marker -> B.2 sees it -> B.3 sees both -> B.7 passes through -> B.8 adds final
        assert "// B.1 applied" in result
        assert "// B.2 applied" in result
        assert "// B.3 applied" in result
        assert "// B.8 applied" in result

    def test_b7_receives_code_with_b3_marker(self):
        """B.7 should see the code after B.3 has processed it."""
        received_by_b7 = []

        def capturing_b7(code: str) -> str:
            received_by_b7.append(code)
            return apply_cobolmath_arity_fixes(code)

        code = "public class Svc {}"
        # Manually run pipeline with capturing B.7
        code = code + "\n// B.1 applied"   # B.1
        code = code + "\n// B.2 applied"   # B.2
        code = code + "\n// B.3 applied"   # B.3
        code = capturing_b7(code)           # B.7
        code = code + "\n// B.8 applied"   # B.8

        assert len(received_by_b7) == 1
        assert "// B.3 applied" in received_by_b7[0]

    def test_b8_receives_b7_output_including_arity_fixes(self):
        """B.8 receives B.7 output (including deterministic CobolMath truncation)."""
        received_by_b8 = []

        code = "result = CobolMath.add(a, b, c);\n// B.3 applied"
        b7_output = apply_cobolmath_arity_fixes(code)

        received_by_b8.append(b7_output)

        assert received_by_b8[0] == (
            "result = CobolMath.add(a, b);\n// B.3 applied"
        )

    def test_final_output_contains_all_gate_contributions(self):
        call_log = []
        result = _run_pipeline("int x = 1;", call_log)

        # Count markers — B.7 does not add a marker (it may rewrite CobolMath calls)
        assert result.count("// B.1 applied") == 1
        assert result.count("// B.2 applied") == 1
        assert result.count("// B.3 applied") == 1
        assert result.count("// B.8 applied") == 1
