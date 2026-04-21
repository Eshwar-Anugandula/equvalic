# Tasks: Port Sandbox Sanitizers to B.8

## Task 1: Add `validate_and_fix()` orchestrator and update sanitizer registry
- [x] 1.1 Update `sanitizer_names` list in `__init__` to include 5 new entries: `optional_variable_scoping`, `placeholder_conditions`, `broken_ternary_expressions`, `broken_multiline_setter`, `string_relational_operators`
- [x] 1.2 Add `validate_and_fix(self, code: str) -> GateB8Result` method that chains all sanitizers by name dispatch and returns result with applied fix names
- [x] 1.3 Add `_run_sanitizer(self, code: str, name: str) -> Tuple[str, bool]` helper that dispatches to the correct `_fix_*` method and returns (new_code, was_modified)

Requirements: REQ-6
Files: `code-converter-cobol-java/backend_conversion_engine/core/guaranteed_post_llm_validation.py`

## Task 2: Implement `_fix_optional_variable_scoping` sanitizer
- [x] 2.1 Add `_fix_optional_variable_scoping(self, java_code: str) -> str` method that scans for `try {` blocks containing `Optional<T> var = expr;` declarations, checks if `var` is referenced after the try-catch, and hoists the declaration before the try block with `Optional.empty()` initialization
- [x] 2.2 Write hypothesis property tests: pattern detection, idempotency, clean code preservation, edge cases (nested try blocks, multiple Optional declarations)

Requirements: REQ-1, REQ-7, REQ-8, REQ-9
Files: `code-converter-cobol-java/backend_conversion_engine/core/guaranteed_post_llm_validation.py`, `code-converter-cobol-java/backend_conversion_engine/tests/test_b8_sanitizer_properties.py`

## Task 3: Implement `_fix_placeholder_conditions` sanitizer
- [x] 3.1 Add `_fix_placeholder_conditions(self, java_code: str) -> str` method that replaces comment-only conditions in `if`/`while`/`for` with safe defaults (`true` for if/while, `;;` for for-loops) while preserving the comment
- [x] 3.2 Write hypothesis property tests: pattern detection for if/while/for, idempotency, clean code preservation, edge cases (block vs line comments, nested conditions)

Requirements: REQ-2, REQ-7, REQ-8, REQ-9
Files: `code-converter-cobol-java/backend_conversion_engine/core/guaranteed_post_llm_validation.py`, `code-converter-cobol-java/backend_conversion_engine/tests/test_b8_sanitizer_properties.py`

## Task 4: Implement `_fix_broken_ternary_expressions` sanitizer
- [x] 4.1 Add `_fix_broken_ternary_expressions(self, java_code: str) -> str` method that detects lines ending with `?`, checks if next two lines are values without a `:` separator, and combines into proper ternary syntax
- [x] 4.2 Write hypothesis property tests: pattern detection, idempotency, clean code preservation, edge cases (already-correct ternaries, multi-line strings)

Requirements: REQ-3, REQ-7, REQ-8, REQ-9
Files: `code-converter-cobol-java/backend_conversion_engine/core/guaranteed_post_llm_validation.py`, `code-converter-cobol-java/backend_conversion_engine/tests/test_b8_sanitizer_properties.py`

## Task 5: Implement `_fix_broken_multiline_setter` sanitizer
- [x] 5.1 Add `_fix_broken_multiline_setter(self, java_code: str) -> str` method that detects setter/method calls split across lines with missing closing paren and recombines into single-line calls
- [x] 5.2 Write hypothesis property tests: pattern detection, idempotency, clean code preservation, edge cases (multi-arg setters, chained calls)

Requirements: REQ-4, REQ-7, REQ-8, REQ-9
Files: `code-converter-cobol-java/backend_conversion_engine/core/guaranteed_post_llm_validation.py`, `code-converter-cobol-java/backend_conversion_engine/tests/test_b8_sanitizer_properties.py`

## Task 6: Implement `_fix_string_relational_operators` sanitizer
- [x] 6.1 Add `_fix_string_relational_operators(self, java_code: str) -> str` method that rewrites `==`/`!=` String literal comparisons to `.equals()` form with literal as receiver (null-safe)
- [x] 6.2 Write hypothesis property tests: pattern detection for == and !=, both orderings (var=="lit" and "lit"==var), idempotency, clean code preservation, edge cases (getter chains, already-correct .equals())

Requirements: REQ-5, REQ-7, REQ-8, REQ-9
Files: `code-converter-cobol-java/backend_conversion_engine/core/guaranteed_post_llm_validation.py`, `code-converter-cobol-java/backend_conversion_engine/tests/test_b8_sanitizer_properties.py`

## Task 7: Integration validation
- [x] 7.1 Add integration test that runs `validate_and_fix()` on a code sample containing all 5 patterns and verifies all are fixed in a single pass
- [x] 7.2 Add integration test that runs `validate_and_fix()` on clean Java code and verifies no modifications are made
- [x] 7.3 Run full test suite and verify all tests pass

Requirements: REQ-6, REQ-7, REQ-8
Files: `code-converter-cobol-java/backend_conversion_engine/tests/test_b8_sanitizer_properties.py`
