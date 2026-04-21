# Implementation Plan: Deterministic Seed Generation

## Overview

Implement a deterministic template-based code generator (`DeterministicSeedGenerator`) that produces structurally correct Java reference implementations from IR and blueprint data. The module is integrated at Gate B (seed injection into LLM prompts) and Gate B.2 (correction assist via cached seeds in GateBDeepAgent). All gates are controlled by a single config flag. Implementation language is Python, matching the existing conversion engine codebase.

## Tasks

- [x] 1. Create data models and DeterministicSeedGenerator skeleton
  - [x] 1.1 Create `core/deterministic_seed_generator.py` with `CicsContext`, `SeedResult`, and `SeedTelemetry` dataclasses
    - Define `CicsContext` with fields: `repo_field`, `entity_type`, `finder_method`, `ridfld_getter`, `into_var`, `from_var`, `file_name`, `command_type`, `is_complete`
    - Define `SeedResult` with fields: `paragraph_name`, `snippet`, `cics_snippet`, `compute_snippet`, `status`, `unresolved_fields`, `cics_command_types`, `compute_count`, `skipped_compute_count`
    - Define `SeedTelemetry` with counters and `coverage_ratio` property
    - Implement `DeterministicSeedGenerator.__init__(ir_data, blueprint)` with `_build_entity_map()` and `_build_repo_map()` lookups
    - Implement `generate_seed(paragraph) -> SeedResult` public method skeleton with snippet assembly logic (CICS precedes COMPUTE, `'\n\n'` separator) and status derivation rule (complete/partial/none)
    - _Requirements: 1.1, 1.2, 1.10, 7.2_

  - [x] 1.2 Write property test for deterministic output (Property 1)
    - **Property 1: Deterministic output (idempotence)**
    - Generate random IR_Data + Blueprint pairs; call `generate_seed()` twice; assert byte-identical output
    - **Validates: Requirements 1.10, 5.5, 6.5**

  - [x] 1.3 Write property test for telemetry counter invariant (Property 20)
    - **Property 20: Telemetry counter invariant**
    - Process random sets of paragraphs; assert `complete + partial + none == total`
    - **Validates: Requirements 7.2**

- [x] 2. Implement CICS context resolution and snippet generation
  - [x] 2.1 Implement `_resolve_cics_context(cics_cmd)` in `DeterministicSeedGenerator`
    - Resolve `repo_field`, `entity_type`, `finder_method`, `ridfld_getter` from IR + blueprint
    - Use normalized camelCase Java field names from Blueprint for `findByXxx` (NOT raw COBOL names)
    - Return partial `CicsContext` with None for unresolved fields (no exceptions)
    - Implement `_find_repository_for_file()`, `_find_entity_for_file()` helpers
    - _Requirements: 1.6, 1.7, 5.1, 5.2_

  - [x] 2.2 Implement `_generate_cics_snippet(paragraph)` with full CICS command support matrix
    - Iterate CICS statements (identified by `stmt['stmt_type'] == 'EXEC_CICS'`), resolve context per-command
    - Implement JPA translations for all 14 CICS commands: READ, WRITE, REWRITE, DELETE, SEND, RECEIVE, LINK, XCTL, SYNCPOINT, ROLLBACK (`throw new CobolCicsGenericException`), RETURN, STARTBR, READNEXT, ENDBR
    - Handle INTO/FROM variable mapping, RIDFLD key resolution
    - Generate TODO comments for unresolved fields in partial contexts
    - _Requirements: 1.3, 1.4, 5.1, 5.2, 5.3, 5.4_

  - [x] 2.3 Implement `_resolve_variable_getter(cobol_name)` for mapping COBOL variables to Java getters
    - Use IR `data_division.working_storage` variable definitions
    - _Requirements: 5.2, 6.3_

  - [x] 2.4 Write property tests for CICS resolution (Properties 2, 6, 16, 17, 18, 19)
    - **Property 2: CICS paragraphs produce non-empty snippets** — For any paragraph containing at least one CICS command with a resolvable file reference, assert `result.snippet` is non-None, non-empty, and contains at least one JPA pattern (`.findBy`, `.save(`, or `.delete(`). Do NOT assert `isinstance(result, str)` — `generate_seed()` returns `SeedResult`, never a bare string. Validates: Requirements 1.3
    - **Property 6: Partial CICS context on missing blueprint data** — Validates: Requirements 1.7
    - **Property 16: CICS file-to-repository resolution** — Validates: Requirements 5.1
    - **Property 17: CICS RIDFLD-to-getter resolution** — Validates: Requirements 5.2
    - **Property 18: Independent multi-command resolution** — Validates: Requirements 5.3
    - **Property 19: CICS INTO variable mapping** — Validates: Requirements 5.4

- [x] 3. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 4. Implement COMPUTE expression translation
  - [x] 4.1 Implement `_traverse_ast_node(node)` for ANTLR expression tree traversal
    - Handle node types: `binary_op`, `identifier`, `literal`, `unary_minus`
    - Map operators: `+` → `CobolMath.add`, `-` → `CobolMath.subtract`, `*` → `CobolMath.multiply`, `/` → `CobolMath.divide`
    - For `divide`, include scale and roundingMode arguments
    - Resolve identifier nodes via `_resolve_variable_getter()`
    - _Requirements: 6.1, 6.4, 8.2_

  - [x] 4.2 Implement `_generate_compute_snippet(paragraph)` and `_get_scale_and_rounding(target_var)`
    - Iterate COMPUTE statements (identified by `stmt['stmt_type'] == 'COMPUTE'`)
    - Read `java_scale` and `rounding_mode` from IR_Data; default to `(0, "DOWN")` if absent
    - Apply `setScale()` to ROOT of AST expression only, NOT every CobolMath call
    - Skip COMPUTE statements with absent/null `_ast_node`; log WARNING; do NOT fall back to regex
    - Track `skipped_compute_count` for status derivation
    - _Requirements: 1.5, 1.8, 1.9, 6.2, 8.2, 8.3, 8.4_

  - [x] 4.3 Write property tests for COMPUTE translation (Properties 3, 4, 5)
    - **Property 3: COMPUTE AST traversal produces correct CobolMath chains** — Validates: Requirements 6.1, 6.4, 8.2
    - **Property 4: COMPUTE scale application from IR** — Validates: Requirements 1.5, 6.2
    - **Property 5: COMPUTE variable resolution** — Validates: Requirements 6.3

- [x] 5. Implement ServiceGenerator integration (Gate B seed injection)
  - [x] 5.1 Add seed generation wiring to `ServiceGenerator.generate_service()` and `_generate_method_from_paragraph()`
    - Clear `self._seed_cache = {}` at start of `generate_service()`
    - Read `deterministic_seed.enabled` flag from config (default False)
    - Instantiate `DeterministicSeedGenerator(ir_data, blueprint)` when enabled
    - Instantiate `SeedTelemetry` when enabled
    - Pass `seed_generator` and `seed_telemetry` to `_generate_method_from_paragraph()` signature
    - In `_generate_method_from_paragraph()`: call `generate_seed()`, update telemetry counters, cache snippet by Java method name (from Blueprint, NOT raw COBOL paragraph name), set `context['reference_implementation']` and `context['reference_implementation_partial']`
    - Log per-paragraph seed status at INFO level
    - Emit summary log with coverage ratio after paragraph loop completes
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 3.5, 4.1, 4.2, 7.1, 7.2, 7.4, 9.1_

  - [x] 5.2 Write property tests for seed injection (Properties 7, 8, 14, 15, 21)
    - **Property 7: Seed injection when enabled** — Validates: Requirements 2.1, 2.2
    - **Property 8: No seed injection when disabled or SeedResult.snippet is None** — Validates: Requirements 2.3, 2.4
    - **Property 14: Seed caching completeness** — Validates: Requirements 3.5
    - **Property 15: Config flag consistency** — Validates: Requirements 4.1, 4.2, 4.3, 4.4
    - **Property 21: Seed cache cleared per program** — Validates: Requirements 9.1

- [x] 6. Implement PromptBuilder integration
  - [x] 6.1 Add `_build_reference_implementation(snippet, is_partial)` method to `PromptBuilder`
    - Render complete seeds with header "REFERENCE IMPLEMENTATION — use this as your starting point, refine as needed"
    - Render partial seeds with header "REFERENCE IMPLEMENTATION (PARTIAL)" and TODO guidance
    - In `build_prompt()`: insert reference implementation section as second-to-last (before `_build_requirements()`)
    - Inject top-of-prompt reminder using `prompt_parts.insert(0, reminder)` unconditionally (NOT hardcoded `insert(1)`)
    - Omit reference implementation section entirely when `reference_implementation` is absent/empty
    - _Requirements: 2.5, 2.6, 2.7_

  - [x] 6.2 Write property tests for prompt ordering (Properties 9, 10)
    - **Property 9: Prompt section ordering** — Validates: Requirements 2.5, 2.6
    - **Property 10: Prompt omission when no seed** — Validates: Requirements 2.7

- [x] 7. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 8. Implement GateBDeepAgent integration (Gate B.2 correction assist)
  - [x] 8.1 Add `seed_cache` parameter to `GateBDeepAgent.__init__()` and wire `_get_seed_reference()`
    - Add `seed_cache: Optional[dict] = None` to constructor; store as `self._seed_cache`
    - Read `deterministic_seed.enabled` flag from config (same path as ServiceGenerator)
    - Implement `_get_seed_reference(method)`: direct cache lookup by Java method name, then verify CICS-relatedness via `_find_ir_paragraph()` (check `stmt['stmt_type'] == 'EXEC_CICS'`)
    - When `_find_ir_paragraph()` returns None after a cache hit, do NOT trust cache — log WARNING and return None
    - Append "KNOWN-GOOD REFERENCE" section to correction prompt in `_generate_correction_prompt()` when seed available
    - Log at INFO level when seed reference is included in correction prompt
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 4.3, 4.4, 9.2, 9.3_

  - [x] 8.2 Wire `seed_cache` from `ServiceGenerator` to `GateBDeepAgent` constructor
    - Pass `self._seed_cache` explicitly when constructing `GateBDeepAgent` in the Gate B.2 flow
    - Ensure seed_cache is passed as constructor parameter, NOT via shared mutable global
    - _Requirements: 9.2_

  - [x] 8.3 Write property tests for Gate B.2 correction (Properties 11, 12, 13)
    - **Property 11: Gate B.2 correction includes seed for CICS methods** — Validates: Requirements 3.1, 3.2
    - **Property 12: Gate B.2 fallback on cache miss** — Validates: Requirements 3.3, 9.3
    - **Property 13: CICS-related detection accuracy** — Validates: Requirements 3.4

- [x] 9. Create golden fixture tests and IR path mapping audit
  - [x] 9.1 Create `tests/fixtures/seed_golden/` directory with golden fixture files
    - Create representative `ir_data.json` and `blueprint.json` fixtures capturing main engine IR paths
    - Create `expected_output.java` with the expected deterministic output
    - Include fixtures for: CICS READ with INTO, CICS WRITE, CICS REWRITE, CICS DELETE, COMPUTE with nested AST, mixed CICS+COMPUTE paragraph, partial context (missing blueprint entity), COMPUTE with absent `_ast_node`, Gate B.2 name-collision (no paragraph whose `cobol_paragraph_name` resolves to the method under test; `blueprint.json` with a populated Seed_Cache entry for that method name; no `expected_output.java` needed — expected outcome is absence of "KNOWN-GOOD REFERENCE" in the correction prompt and presence of a WARNING log entry containing the method name)
    - _Requirements: 1.11, 3.3, 9.3_

  - [x] 9.2 Create `tests/test_seed_generator_golden.py` with golden fixture test
    - Load each fixture, run `generate_seed()`, assert output matches `expected_output.java` exactly
    - For the Gate B.2 name-collision fixture: assert correction prompt does NOT contain "KNOWN-GOOD REFERENCE", and assert exactly one WARNING was emitted containing the method name (use `assertLogs` or a log capture fixture at WARNING level)
    - Test MUST run in CI — divergence from golden fixture is a build failure, not a warning
    - _Requirements: 1.11, 3.3, 9.3_

  - [x] 9.3 Produce IR path mapping audit document as code comments in `deterministic_seed_generator.py`
    - Document the CICS command, variable definition, COMPUTE expression tree, and repository/entity key paths in main engine IR
    - Reference the IR Path Mapping Table from the design document
    - Verify `stmt['stmt_type']` field (not `type`) for both EXEC_CICS and COMPUTE
    - _Requirements: 1.11_

- [x] 10. Error handling hardening and edge cases
  - [x] 10.1 Implement error handling in `DeterministicSeedGenerator`
    - Catch exceptions in `generate_seed()` per-paragraph; return `SeedResult(status='none')` on exception, never None
    - Handle: missing `control_flow`/`paragraphs` in IR_Data, None blueprint (disable CICS, COMPUTE still works), malformed `_ast_node`
    - _Requirements: 1.7, 8.3, 8.4_

  - [x] 10.2 Implement error handling in `ServiceGenerator` seed integration
    - Catch `DeterministicSeedGenerator` constructor failure; set `seed_generator = None`; proceed without seeds
    - Handle unexpected exceptions in caller code around `generate_seed()` call
    - _Requirements: 2.3, 2.4_

- [x] 11. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Property tests validate universal correctness properties from the design document (Properties 1–21)
- Golden fixture tests enforce CI-level regression detection
- The Seed_Cache is keyed by Java method name (from Blueprint), NOT raw COBOL paragraph name
- `setScale()` is applied to ROOT of AST expression only
- `_resolve_cics_context()` uses normalized camelCase Java field names from Blueprint for `findByXxx`
- `generate_seed()` returns `SeedResult` (not `Optional[str]`); returns `SeedResult(status='none')` on exception, never None
- Top-of-prompt reminder uses `insert(0)` unconditionally
- ROLLBACK maps to `CobolCicsGenericException`, not `RuntimeException`
