# Design: Port Sandbox Sanitizers to B.8

## Architecture

All 5 new sanitizers are added to `guaranteed_post_llm_validation.py` as methods on `GuaranteedPostLLMValidation`. Each is a pure function: `str → str`, no side effects, no external dependencies. They run in sequence after the existing 5 sanitizers.

## Sanitizer Pipeline (after port)

| # | Name | Source | Status |
|---|------|--------|--------|
| 1 | `_fix_invalid_bigdecimal_constructors` | existing | ✅ |
| 2 | `_fix_undeclared_cics_repository_vars` | existing | ✅ |
| 3 | `_fix_undeclared_logic_variables` | existing | ✅ |
| 4 | `_fix_intra_class_method_calls` | existing | ✅ |
| 5 | `_fix_duplicate_cics_repository_blocks` | existing | ✅ |
| 6 | `_fix_optional_variable_scoping` | REQ-1 | new |
| 7 | `_fix_placeholder_conditions` | REQ-2 | new |
| 8 | `_fix_broken_ternary_expressions` | REQ-3 | new |
| 9 | `_fix_broken_multiline_setter` | REQ-4 | new |
| 10 | `_fix_string_relational_operators` | REQ-5 | new |

## Implementation Details

### Sanitizer #6: `_fix_optional_variable_scoping`
- Scans for `try {` blocks containing `Optional<T> var = expr;` declarations
- Checks if `var` is referenced after the try-catch block
- If so, hoists declaration before try as `Optional<T> var = Optional.empty();`
- Converts inner declaration to assignment: `var = expr;`
- Uses brace counting to track block boundaries

### Sanitizer #7: `_fix_placeholder_conditions`
- Regex matches `if|while|for` with comment-only conditions: `(keyword)\s*\(\s*(//.*|/\*.*?\*/)\s*\)`
- Replaces with `keyword(true)` for if/while, `keyword(;;)` for for-loops
- Preserves the original comment as a trailing comment

### Sanitizer #8: `_fix_broken_ternary_expressions`
- Detects lines ending with `?` (ternary start)
- Checks if next two lines are values without a `:` separator
- Combines into `condition ? value1 : value2;`

### Sanitizer #9: `_fix_broken_multiline_setter`
- Detects setter/method calls that open a paren but don't close on same line
- Checks if next line is a value and line after is `;` or `);`
- Combines into single-line `method(value);`

### Sanitizer #10: `_fix_string_relational_operators`
- Regex replaces `var == "literal"` → `"literal".equals(var)`
- Regex replaces `var != "literal"` → `!"literal".equals(var)`
- Handles both `var == "lit"` and `"lit" == var` orderings
- Supports chained getter calls: `obj.getField() == "lit"`

## File Changes

| File | Change |
|------|--------|
| `guaranteed_post_llm_validation.py` | Add 5 sanitizer methods, update `sanitizer_names` list, add `validate_and_fix()` orchestrator |
| `tests/test_b8_sanitizer_properties.py` | New test file with hypothesis property tests for all 5 sanitizers |

## Design Decisions

1. All sanitizers are methods on `GuaranteedPostLLMValidation` (not standalone functions) to match existing pattern
2. Each sanitizer returns the modified code string — no exceptions, no side effects
3. The `validate_and_fix()` method chains all 10 sanitizers in order and returns `GateB8Result` with applied fix names
4. Sanitizers are ported from sandbox with minimal modification — proven regex patterns preserved as-is
5. No new files beyond the test file — all sanitizer code goes in `guaranteed_post_llm_validation.py`
