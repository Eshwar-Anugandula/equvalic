"""
Property-based tests for Gate B.7 — CobolMath Arity Fix.

CP-14: Arity Detection Correctness
  For any CobolMath method call string with exactly 2 top-level
  comma-separated arguments, `apply_cobolmath_arity_fixes` produces
  no warning log entries.
  **Validates: Requirements 5.4, 5.5**

CP-15: B.7 Idempotence
  Applying `apply_cobolmath_arity_fixes` twice yields the same result.
  Valid two-argument CobolMath calls are unchanged.
  **Validates: Requirements 5.4, 5.5**
"""

import logging
import logging.handlers
import string

import hypothesis.strategies as st
from hypothesis import given, settings, HealthCheck

from core.gate_b_cobolmath_arity_fix import (
    COBOLMATH_METHODS,
    _count_top_level_args,
    apply_cobolmath_arity_fixes,
)

# Logger used by the module under test
_B7_LOGGER_NAME = "core.gate_b_cobolmath_arity_fix"

# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

# Simple Java-like identifier
_java_ident = st.from_regex(r"[a-zA-Z_][a-zA-Z0-9_]{0,15}", fullmatch=True)

# A leaf expression: identifier, number literal, or string literal
_leaf_expr = st.one_of(
    _java_ident,
    st.integers(min_value=0, max_value=99999).map(str),
    st.from_regex(r'"[a-zA-Z0-9 ]{0,10}"', fullmatch=True),
)


def _nested_expr(max_depth: int = 3) -> st.SearchStrategy:
    """Generate a Java-like expression that may contain nested parentheses.

    At depth 0 we only produce leaf expressions.  At higher depths we may
    wrap a sub-expression in a method call like ``foo(inner, inner)`` which
    introduces nested parentheses — exactly the scenario that exercises
    balanced-paren scanning.
    """
    if max_depth <= 0:
        return _leaf_expr

    inner = st.deferred(lambda: _nested_expr(max_depth - 1))

    method_call = st.tuples(_java_ident, inner, inner).map(
        lambda t: f"{t[0]}({t[1]}, {t[2]})"
    )

    return st.one_of(_leaf_expr, method_call)


def _two_arg_call() -> st.SearchStrategy:
    """Generate a full ``CobolMath.<method>(arg1, arg2)`` call with exactly
    2 top-level arguments (which may themselves contain nested parens)."""
    method = st.sampled_from(list(COBOLMATH_METHODS.keys()))
    arg = _nested_expr(max_depth=3)
    return st.tuples(method, arg, arg).map(
        lambda t: f"{t[0]}({t[1]}, {t[2]})"
    )


def _code_with_two_arg_call() -> st.SearchStrategy:
    """Generate a Java-like code line containing a CobolMath call with
    exactly 2 top-level arguments, optionally surrounded by assignment
    and trailing semicolons."""
    prefix = st.one_of(
        st.just(""),
        _java_ident.map(lambda v: f"{v} = "),
        _java_ident.map(lambda v: f"BigDecimal {v} = "),
    )
    call = _two_arg_call()
    suffix = st.one_of(st.just(";"), st.just(";\n"))
    return st.tuples(prefix, call, suffix).map(lambda t: t[0] + t[1] + t[2])


# Arbitrary text that may or may not contain CobolMath references
_arbitrary_code = st.text(
    alphabet=string.printable,
    min_size=0,
    max_size=500,
)


# ---------------------------------------------------------------------------
# CP-14: Arity Detection Correctness
# ---------------------------------------------------------------------------

class TestCP14ArityDetection:
    """**Validates: Requirements 5.4, 5.5**

    CP-14: For any CobolMath method call string with exactly 2 top-level
    comma-separated arguments, `apply_cobolmath_arity_fixes` produces no
    warning log entries.
    """

    @given(code=_code_with_two_arg_call())
    @settings(max_examples=200, deadline=None)
    def test_two_arg_calls_produce_no_warning(self, code):
        """Correctly-arited calls (2 args) must never trigger a warning."""
        log_handler = logging.handlers.MemoryHandler(capacity=1000)
        logger = logging.getLogger(_B7_LOGGER_NAME)
        logger.addHandler(log_handler)
        logger.setLevel(logging.WARNING)
        try:
            log_handler.buffer.clear()
            apply_cobolmath_arity_fixes(code)
            warnings = [
                r for r in log_handler.buffer
                if "arity mismatch" in r.getMessage()
            ]
            assert warnings == [], (
                f"Unexpected arity warning for valid 2-arg call:\n"
                f"  code={code!r}\n"
                f"  warnings={[r.getMessage() for r in warnings]}"
            )
        finally:
            logger.removeHandler(log_handler)


# ---------------------------------------------------------------------------
# CP-15: B.7 idempotence / valid calls preserved
# ---------------------------------------------------------------------------

class TestCP15Idempotence:
    """**Validates: Requirements 5.4, 5.5**"""

    @given(code=_arbitrary_code)
    @settings(max_examples=200, deadline=None)
    def test_idempotent(self, code):
        once = apply_cobolmath_arity_fixes(code)
        twice = apply_cobolmath_arity_fixes(once)
        assert once == twice

    @given(code=_code_with_two_arg_call())
    @settings(max_examples=200, deadline=None)
    def test_valid_calls_not_modified(self, code):
        """Valid CobolMath calls must not be modified."""
        result = apply_cobolmath_arity_fixes(code)
        assert result == code
