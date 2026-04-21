# Requirements: Port Sandbox Sanitizers to B.8

## Overview
Port 5 battle-tested deterministic sanitizers from the sandbox (`code-converter-cobol-java-re-sandbox`) into production's Gate B.8 (`guaranteed_post_llm_validation.py`). These sanitizers fix common LLM hallucination patterns discovered during real COBOL→Java conversions (BANKCICS, INVCICS) that production doesn't yet handle.

## Requirements

### REQ-1: Optional Variable Scoping Sanitizer (#6)
When the LLM declares an `Optional<Entity>` variable inside a `try` block and references it after the `try-catch`, the sanitizer MUST hoist the declaration before the `try` block with `Optional.empty()` initialization and convert the inner declaration to an assignment.
- Source: sandbox `_fix_optional_variable_scoping` (line 5274)
- Pattern: `try { Optional<X> v = expr; } ... v.get()` → `Optional<X> v = Optional.empty(); try { v = expr; } ... v.get()`

### REQ-2: Placeholder Condition Sanitizer (#7)
When the LLM generates `if(/* TODO: implement condition */)` or `while(/* condition */)`, the sanitizer MUST replace the comment-only condition with a safe default (`true` for if/while, `;;` for for-loops) while preserving the comment.
- Source: sandbox `_fix_placeholder_conditions` (line 6050)
- Pattern: `if (// TODO)` → `if (true) // TODO`

### REQ-3: Broken Ternary Expression Sanitizer (#8)
When the LLM splits a ternary expression across lines and omits the colon separator, the sanitizer MUST recombine the expression with proper `? value1 : value2` syntax.
- Source: sandbox `_fix_broken_ternary_expressions` (line 5827)
- Pattern: `condition ?\n"val1"\n"val2";` → `condition ? "val1" : "val2";`

### REQ-4: Broken Multiline Setter Sanitizer (#9)
When the LLM splits a setter call across lines with a missing closing parenthesis, the sanitizer MUST recombine into a single-line call with proper `);` termination.
- Source: sandbox `_fix_broken_multiline_setter` (line 5859)
- Pattern: `ctx.setField(\nvalue\n;` → `ctx.setField(value);`

### REQ-5: String Relational Operator Sanitizer (#10)
When the LLM uses `==` or `!=` to compare a variable with a String literal, the sanitizer MUST rewrite to `.equals()` form with the literal as the receiver (null-safe).
- Source: sandbox `_fix_string_relational_operators` (line 5907)
- Pattern: `name == "JOHN"` → `"JOHN".equals(name)`, `status != "ACTIVE"` → `!"ACTIVE".equals(status)`

### REQ-6: Sanitizer Registration
All 5 new sanitizers MUST be registered in `GuaranteedPostLLMValidation.sanitizer_names` (positions #6–#10) and invoked in order after the existing 5 sanitizers.

### REQ-7: Idempotency
Each sanitizer MUST be idempotent — applying it twice to the same input MUST produce identical output.

### REQ-8: Clean Code Preservation
Each sanitizer MUST NOT modify code that doesn't contain the target pattern. Passing clean Java code through any sanitizer MUST return it unchanged.

### REQ-9: Property Tests
Each sanitizer MUST have hypothesis property tests verifying:
- The fix is applied when the pattern is present
- Idempotency (double application produces same result)
- Clean code passes through unchanged
- Edge cases (empty string, no match, partial match)
