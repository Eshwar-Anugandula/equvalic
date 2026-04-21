"""
Property-based tests for Gate B.8 — Sandbox Sanitizer Port.

Tests for sanitizers #6–#10 ported from sandbox to production.
Each sanitizer is tested for:
  - Pattern detection (fix is applied when pattern is present)
  - Idempotency (double application produces same result)
  - Clean code preservation (clean code passes through unchanged)

**Validates: Requirements REQ-1, REQ-2, REQ-3, REQ-4, REQ-5, REQ-7, REQ-8, REQ-9**
"""

import os
import string
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

import hypothesis.strategies as st
from hypothesis import given, settings, HealthCheck, assume

from core.guaranteed_post_llm_validation import GuaranteedPostLLMValidation, GateB8Result

# Shared instance for all tests
_validator = GuaranteedPostLLMValidation(enabled=True)

# ---------------------------------------------------------------------------
# Shared strategies
# ---------------------------------------------------------------------------

_java_ident = st.from_regex(r"[a-zA-Z_][a-zA-Z0-9_]{0,12}", fullmatch=True)

_java_type = st.sampled_from([
    "String", "Integer", "Long", "Double", "BigDecimal",
    "Account", "Transaction", "Entity", "Record",
])

_simple_expr = st.one_of(
    _java_ident,
    st.integers(min_value=0, max_value=9999).map(str),
    st.from_regex(r'"[a-zA-Z0-9]{1,8}"', fullmatch=True),
)

# Clean Java code that should NOT trigger any sanitizer
_clean_java = st.sampled_from([
    'String name = "hello";',
    "int x = 42;",
    "if (x > 0) { return x; }",
    "for (int i = 0; i < 10; i++) { sum += i; }",
    "while (running) { process(); }",
    'Optional<String> opt = Optional.of("val");',
    '"ACTIVE".equals(status)',
    "ctx.setField(value);",
    "result = condition ? val1 : val2;",
    "",
])


# ===========================================================================
# Sanitizer #6: Optional Variable Scoping
# ===========================================================================

def _make_optional_scoping_input(opt_type: str, var_name: str, expr: str) -> str:
    """Build a Java snippet with Optional declared inside try, referenced after."""
    return (
        f"    try {{\n"
        f"        Optional<{opt_type}> {var_name} = {expr};\n"
        f"    }} catch (Exception e) {{\n"
        f"        log(e);\n"
        f"    }}\n"
        f"    {var_name}.get();"
    )


@st.composite
def _optional_scoping_input(draw):
    opt_type = draw(_java_type)
    var_name = draw(_java_ident)
    assume(var_name.isidentifier() and not var_name.startswith("_"))
    expr = f'repository.findById("{draw(_java_ident)}")'
    return _make_optional_scoping_input(opt_type, var_name, expr)


class TestSanitizer6OptionalVariableScoping:
    """**Validates: Requirements REQ-1, REQ-7, REQ-8, REQ-9**"""

    @given(code=_optional_scoping_input())
    @settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    def test_hoists_optional_declaration(self, code):
        """When Optional is declared in try and referenced after, it must be hoisted."""
        result = _validator._fix_optional_variable_scoping(code)
        assert "Optional.empty();" in result, (
            f"Expected hoisted Optional.empty() declaration.\n"
            f"Input:\n{code}\nOutput:\n{result}"
        )

    @given(code=_optional_scoping_input())
    @settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    def test_idempotency(self, code):
        """Applying the fix twice must produce the same result."""
        once = _validator._fix_optional_variable_scoping(code)
        twice = _validator._fix_optional_variable_scoping(once)
        assert once == twice, (
            f"Not idempotent!\nOnce:\n{once}\nTwice:\n{twice}"
        )

    @given(code=_clean_java)
    @settings(max_examples=100, deadline=None)
    def test_clean_code_unchanged(self, code):
        """Clean code must pass through unchanged."""
        result = _validator._fix_optional_variable_scoping(code)
        assert result == code, (
            f"Clean code was modified!\nInput: {code!r}\nOutput: {result!r}"
        )


# ===========================================================================
# Sanitizer #7: Placeholder Conditions
# ===========================================================================

@st.composite
def _placeholder_condition_input(draw):
    """Generate if/while/for with comment-only condition."""
    keyword = draw(st.sampled_from(["if", "while", "for"]))
    comment = draw(st.sampled_from([
        "// TODO: implement condition",
        "// placeholder",
        "/* condition */",
        "/* TODO */",
    ]))
    return f"{keyword}({comment}) {{\n    doSomething();\n}}"


class TestSanitizer7PlaceholderConditions:
    """**Validates: Requirements REQ-2, REQ-7, REQ-8, REQ-9**"""

    @given(code=_placeholder_condition_input())
    @settings(max_examples=100, deadline=None)
    def test_replaces_comment_condition(self, code):
        """Comment-only conditions must be replaced with safe defaults."""
        result = _validator._fix_placeholder_conditions(code)
        if code.startswith("for"):
            assert "for(;;)" in result, (
                f"Expected for(;;) replacement.\nInput: {code!r}\nOutput: {result!r}"
            )
        else:
            keyword = "if" if code.startswith("if") else "while"
            assert f"{keyword}(true)" in result, (
                f"Expected {keyword}(true) replacement.\nInput: {code!r}\nOutput: {result!r}"
            )

    @given(code=_placeholder_condition_input())
    @settings(max_examples=100, deadline=None)
    def test_preserves_comment(self, code):
        """The original comment must be preserved as trailing comment."""
        result = _validator._fix_placeholder_conditions(code)
        # At least one comment marker should remain
        assert "//" in result or "/*" in result, (
            f"Comment was lost!\nInput: {code!r}\nOutput: {result!r}"
        )

    @given(code=_placeholder_condition_input())
    @settings(max_examples=100, deadline=None)
    def test_idempotency(self, code):
        """Applying the fix twice must produce the same result."""
        once = _validator._fix_placeholder_conditions(code)
        twice = _validator._fix_placeholder_conditions(once)
        assert once == twice, (
            f"Not idempotent!\nOnce: {once!r}\nTwice: {twice!r}"
        )

    @given(code=_clean_java)
    @settings(max_examples=100, deadline=None)
    def test_clean_code_unchanged(self, code):
        """Clean code must pass through unchanged."""
        result = _validator._fix_placeholder_conditions(code)
        assert result == code, (
            f"Clean code was modified!\nInput: {code!r}\nOutput: {result!r}"
        )


# ===========================================================================
# Sanitizer #8: Broken Ternary Expressions
# ===========================================================================

@st.composite
def _broken_ternary_input(draw):
    """Generate a broken ternary split across 3 lines."""
    condition = draw(_java_ident)
    val1 = draw(_simple_expr)
    val2 = draw(_simple_expr)
    indent = draw(st.sampled_from(["    ", "        ", ""]))
    return f'{indent}{condition} ?\n{indent}    {val1}\n{indent}    {val2};'


class TestSanitizer8BrokenTernaryExpressions:
    """**Validates: Requirements REQ-3, REQ-7, REQ-8, REQ-9**"""

    @given(code=_broken_ternary_input())
    @settings(max_examples=100, deadline=None)
    def test_recombines_ternary(self, code):
        """Broken ternary must be recombined into single line with colon."""
        result = _validator._fix_broken_ternary_expressions(code)
        assert " : " in result, (
            f"Expected colon separator in recombined ternary.\n"
            f"Input:\n{code}\nOutput:\n{result}"
        )
        # Should be fewer lines after combining
        assert result.count("\n") < code.count("\n"), (
            f"Expected fewer lines after recombination.\n"
            f"Input:\n{code}\nOutput:\n{result}"
        )

    @given(code=_broken_ternary_input())
    @settings(max_examples=100, deadline=None)
    def test_idempotency(self, code):
        """Applying the fix twice must produce the same result."""
        once = _validator._fix_broken_ternary_expressions(code)
        twice = _validator._fix_broken_ternary_expressions(once)
        assert once == twice, (
            f"Not idempotent!\nOnce:\n{once}\nTwice:\n{twice}"
        )

    @given(code=_clean_java)
    @settings(max_examples=100, deadline=None)
    def test_clean_code_unchanged(self, code):
        """Clean code must pass through unchanged."""
        result = _validator._fix_broken_ternary_expressions(code)
        assert result == code, (
            f"Clean code was modified!\nInput: {code!r}\nOutput: {result!r}"
        )


# ===========================================================================
# Sanitizer #9: Broken Multiline Setter
# ===========================================================================

@st.composite
def _broken_setter_input(draw):
    """Generate a setter call split across 3 lines."""
    obj = draw(_java_ident)
    method = draw(st.sampled_from(["setField", "setValue", "setName", "setStatus"]))
    value = draw(_simple_expr)
    indent = draw(st.sampled_from(["    ", "        "]))
    return f"{indent}{obj}.{method}(\n{indent}    {value}\n{indent});"


class TestSanitizer9BrokenMultilineSetter:
    """**Validates: Requirements REQ-4, REQ-7, REQ-8, REQ-9**"""

    @given(code=_broken_setter_input())
    @settings(max_examples=100, deadline=None)
    def test_recombines_setter(self, code):
        """Broken multiline setter must be recombined into single line."""
        result = _validator._fix_broken_multiline_setter(code)
        # Should be a single line (no newlines in the call)
        result_lines = [l for l in result.strip().split("\n") if l.strip()]
        assert len(result_lines) == 1, (
            f"Expected single-line setter call.\n"
            f"Input:\n{code}\nOutput:\n{result}"
        )
        assert ");" in result, (
            f"Expected proper closing );\nOutput: {result!r}"
        )

    @given(code=_broken_setter_input())
    @settings(max_examples=100, deadline=None)
    def test_idempotency(self, code):
        """Applying the fix twice must produce the same result."""
        once = _validator._fix_broken_multiline_setter(code)
        twice = _validator._fix_broken_multiline_setter(once)
        assert once == twice, (
            f"Not idempotent!\nOnce: {once!r}\nTwice: {twice!r}"
        )

    @given(code=_clean_java)
    @settings(max_examples=100, deadline=None)
    def test_clean_code_unchanged(self, code):
        """Clean code must pass through unchanged."""
        result = _validator._fix_broken_multiline_setter(code)
        assert result == code, (
            f"Clean code was modified!\nInput: {code!r}\nOutput: {result!r}"
        )


# ===========================================================================
# Sanitizer #10: String Relational Operators
# ===========================================================================

@st.composite
def _string_eq_input(draw):
    """Generate var == 'literal' or var != 'literal' comparison."""
    var = draw(_java_ident)
    literal = draw(st.from_regex(r'"[A-Z]{1,8}"', fullmatch=True))
    op = draw(st.sampled_from(["==", "!="]))
    ordering = draw(st.sampled_from(["var_first", "lit_first"]))
    if ordering == "var_first":
        return f"if ({var} {op} {literal}) {{"
    else:
        return f"if ({literal} {op} {var}) {{"


class TestSanitizer10StringRelationalOperators:
    """**Validates: Requirements REQ-5, REQ-7, REQ-8, REQ-9**"""

    @given(code=_string_eq_input())
    @settings(max_examples=100, deadline=None)
    def test_rewrites_to_equals(self, code):
        """String == / != must be rewritten to .equals() form."""
        result = _validator._fix_string_relational_operators(code)
        assert ".equals(" in result, (
            f"Expected .equals() rewrite.\nInput: {code!r}\nOutput: {result!r}"
        )
        # No == or != with string literals should remain
        assert '==' not in result or '"' not in result.split('==')[1].split(')')[0] if '==' in result else True, (
            f"String == still present.\nOutput: {result!r}"
        )

    @given(code=_string_eq_input())
    @settings(max_examples=100, deadline=None)
    def test_literal_is_receiver(self, code):
        """The string literal must be the receiver of .equals() (null-safe)."""
        result = _validator._fix_string_relational_operators(code)
        # The pattern should be "LITERAL".equals(var) or !"LITERAL".equals(var)
        import re
        assert re.search(r'"[^"]+"\s*\.equals\(', result), (
            f"Literal should be receiver of .equals().\nOutput: {result!r}"
        )

    @given(code=_string_eq_input())
    @settings(max_examples=100, deadline=None)
    def test_idempotency(self, code):
        """Applying the fix twice must produce the same result."""
        once = _validator._fix_string_relational_operators(code)
        twice = _validator._fix_string_relational_operators(once)
        assert once == twice, (
            f"Not idempotent!\nOnce: {once!r}\nTwice: {twice!r}"
        )

    @given(code=_clean_java)
    @settings(max_examples=100, deadline=None)
    def test_clean_code_unchanged(self, code):
        """Clean code must pass through unchanged."""
        result = _validator._fix_string_relational_operators(code)
        assert result == code, (
            f"Clean code was modified!\nInput: {code!r}\nOutput: {result!r}"
        )

    @given(
        obj=_java_ident,
        getter=st.sampled_from(["getField", "getName", "getStatus"]),
        literal=st.from_regex(r'"[A-Z]{1,6}"', fullmatch=True),
    )
    @settings(max_examples=100, deadline=None)
    def test_getter_chain_support(self, obj, getter, literal):
        """Chained getter calls like obj.getField() == 'lit' must be handled."""
        code = f"if ({obj}.{getter}() == {literal}) {{"
        result = _validator._fix_string_relational_operators(code)
        assert ".equals(" in result, (
            f"Getter chain not handled.\nInput: {code!r}\nOutput: {result!r}"
        )

# ===========================================================================
# Integration Tests: validate_and_fix() end-to-end
# ===========================================================================

class TestIntegrationValidateAndFix:
    """Integration tests for the full validate_and_fix() pipeline."""

    def test_all_five_patterns_fixed_in_single_pass(self):
        """
        Build a Java code string containing ALL 5 bug patterns and verify
        validate_and_fix() fixes all of them in a single pass.

        **Validates: Requirements REQ-6, REQ-7, REQ-8**
        """
        code = '''public class AllPatterns {
    public void process() {
        // Pattern 1: Optional declared inside try, referenced after catch
        try {
            Optional<String> result = repository.findById(id);
            data = result.get();
        } catch (Exception e) {
            log(e);
        }
        String value = result.orElse("default");

        // Pattern 2: if with comment-only condition
        if (/* TODO: implement condition */) {
            doSomething();
        }

        // Pattern 3: Broken ternary split across 3 lines
        String status = isActive ?
"ENABLED"
"DISABLED";

        // Pattern 4: Broken multiline setter
        ctx.setField(
value
);

        // Pattern 5: String == comparison with literal
        if (name == "JOHN") {
            greet();
        }
    }
}'''

        validator = GuaranteedPostLLMValidation(enabled=True)
        result = validator.validate_and_fix(code)

        # All 5 fix names must appear in applied_fixes
        assert "optional_variable_scoping" in result.applied_fixes, (
            f"optional_variable_scoping not in applied_fixes: {result.applied_fixes}"
        )
        assert "placeholder_conditions" in result.applied_fixes, (
            f"placeholder_conditions not in applied_fixes: {result.applied_fixes}"
        )
        assert "broken_ternary_expressions" in result.applied_fixes, (
            f"broken_ternary_expressions not in applied_fixes: {result.applied_fixes}"
        )
        assert "broken_multiline_setter" in result.applied_fixes, (
            f"broken_multiline_setter not in applied_fixes: {result.applied_fixes}"
        )
        assert "string_relational_operators" in result.applied_fixes, (
            f"string_relational_operators not in applied_fixes: {result.applied_fixes}"
        )

        # Verify the output code contains the fixed patterns
        out = result.code

        # Pattern 1 fix: Optional.empty() hoisted before try
        assert "Optional.empty()" in out, (
            "Optional.empty() not found in output — optional scoping fix not applied"
        )

        # Pattern 2 fix: true replaces comment-only condition
        assert "true" in out, (
            "'true' not found in output — placeholder condition fix not applied"
        )

        # Pattern 3 fix: colon present in ternary
        assert ":" in out, (
            "Colon not found in output — broken ternary fix not applied"
        )

        # Pattern 4 fix: setter recombined to single line
        assert "ctx.setField(value);" in out, (
            "Single-line setter not found — broken multiline setter fix not applied"
        )

        # Pattern 5 fix: .equals() used instead of ==
        assert ".equals(" in out, (
            ".equals() not found in output — string relational operator fix not applied"
        )

        assert result.success is True

    def test_clean_code_no_modifications(self):
        """
        Pass clean Java code through validate_and_fix() and verify
        no modifications are made.

        **Validates: Requirements REQ-6, REQ-7, REQ-8**
        """
        clean_code = '''public class CleanService {
    private String name;
    private int count;

    public CleanService(String name) {
        this.name = name;
        this.count = 0;
    }

    public String getName() {
        return this.name;
    }

    public void increment() {
        this.count++;
    }

    public boolean isActive() {
        return this.count > 0;
    }

    public String describe() {
        return "CleanService".equals(this.name) ? "default" : this.name;
    }
}'''

        validator = GuaranteedPostLLMValidation(enabled=True)
        result = validator.validate_and_fix(clean_code)

        assert result.applied_fixes == [], (
            f"Clean code triggered fixes: {result.applied_fixes}"
        )
        assert result.code == clean_code, (
            "Clean code was modified by validate_and_fix()"
        )
        assert result.success is True
