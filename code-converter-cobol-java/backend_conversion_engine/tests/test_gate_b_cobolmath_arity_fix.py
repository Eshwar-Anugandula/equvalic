"""
Unit tests for Gate B.7 — CobolMath Arity Fix.

Validates: Requirements 21.3
- Correct arity (2 args) produces no warning
- Wrong arity (3 args) produces a logged warning flag
- Nested expressions with inner parentheses are handled correctly
  by balanced-paren scanning
- Empty args string returns arity 0
"""

import logging

import pytest

from core.gate_b_cobolmath_arity_fix import (
    COBOLMATH_METHODS,
    _count_top_level_args,
    apply_cobolmath_arity_fixes,
)


class TestCorrectArityNoWarning:
    """Correct arity (2 args) produces no warning."""

    def test_add_two_args_no_warning(self, caplog):
        code = "result = CobolMath.add(a, b);"
        with caplog.at_level(logging.WARNING):
            returned = apply_cobolmath_arity_fixes(code)
        assert returned == code
        assert not any("arity mismatch" in msg for msg in caplog.messages)

    def test_all_methods_two_args_no_warning(self, caplog):
        lines = [
            f"x = {method}(arg1, arg2);"
            for method in COBOLMATH_METHODS
        ]
        code = "\n".join(lines)
        with caplog.at_level(logging.WARNING):
            returned = apply_cobolmath_arity_fixes(code)
        assert returned == code
        assert not any("arity mismatch" in msg for msg in caplog.messages)


class TestWrongArityProducesWarning:
    """Wrong arity (too few args) still warns; excess args are fixed without warning."""

    def test_three_args_fixed_no_warning(self, caplog):
        code = "result = CobolMath.add(a, b, c);"
        with caplog.at_level(logging.WARNING):
            out = apply_cobolmath_arity_fixes(code)
        assert out == "result = CobolMath.add(a, b);"
        warnings = [m for m in caplog.messages if "arity mismatch" in m]
        assert warnings == []

    def test_single_arg_logs_warning(self, caplog):
        code = "result = CobolMath.subtract(onlyArg);"
        with caplog.at_level(logging.WARNING):
            apply_cobolmath_arity_fixes(code)
        warnings = [m for m in caplog.messages if "arity mismatch" in m]
        assert len(warnings) == 1
        assert "CobolMath.subtract" in warnings[0]
        assert "got 1" in warnings[0]

    def test_excess_args_are_truncated(self, caplog):
        code = "result = CobolMath.divide(a, b, c);"
        with caplog.at_level(logging.WARNING):
            returned = apply_cobolmath_arity_fixes(code)
        assert returned == "result = CobolMath.divide(a, b);"
        assert not any("arity mismatch" in msg for msg in caplog.messages)


class TestNestedExpressions:
    """Nested expressions with inner parentheses are handled correctly
    by balanced-paren scanning."""

    def test_nested_method_calls_counted_as_single_arg(self, caplog):
        code = "result = CobolMath.multiply(foo(x, y), bar(a, b));"
        with caplog.at_level(logging.WARNING):
            apply_cobolmath_arity_fixes(code)
        assert not any("arity mismatch" in msg for msg in caplog.messages)

    def test_deeply_nested_parens_still_two_args(self, caplog):
        code = "result = CobolMath.add(calc(inner(1, 2), 3), other(a));"
        with caplog.at_level(logging.WARNING):
            apply_cobolmath_arity_fixes(code)
        assert not any("arity mismatch" in msg for msg in caplog.messages)

    def test_nested_with_wrong_top_level_arity_fixed(self, caplog):
        code = "result = CobolMath.divide(foo(x, y), bar(a), extra);"
        with caplog.at_level(logging.WARNING):
            out = apply_cobolmath_arity_fixes(code)
        assert out == "result = CobolMath.divide(foo(x, y), bar(a));"
        warnings = [m for m in caplog.messages if "arity mismatch" in m]
        assert warnings == []


class TestEmptyArgsReturnsZero:
    """Empty args string returns arity 0."""

    def test_empty_string(self):
        assert _count_top_level_args("") == 0

    def test_whitespace_only(self):
        assert _count_top_level_args("   ") == 0

    def test_single_arg(self):
        assert _count_top_level_args("a") == 1

    def test_two_args(self):
        assert _count_top_level_args("a, b") == 2

    def test_three_args(self):
        assert _count_top_level_args("a, b, c") == 3

    def test_nested_commas_not_counted(self):
        assert _count_top_level_args("foo(x, y), bar(a, b)") == 2
