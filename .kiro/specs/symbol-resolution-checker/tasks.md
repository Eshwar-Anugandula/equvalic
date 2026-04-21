# Implementation Plan: Symbol Resolution Checker

**Version:** 1.1
**Status:** Ready for implementation
**Supersedes:** Plan v1.0
**Corresponds to:** Requirements v2.1, Design v2.2

## Changelog from v1.0

| Area | Change |
|---|---|
| Task 3.4 | Decomposed into 3.4a–3.4e by AST node category |
| Task 1.3 (new) | Added `generation_config.yaml` update for symbol_resolution section |
| Task 2.1.a (new) | Verify entity_catalog shape before Lombok derivation |
| Task 2.4.a (new) | Grep existing `_find_similar_methods` callers, run full suite after refactor |
| Task 5.1.a (new) | Feature-flag task — `enabled: false` kill switch |
| Task 5.3 | Reference design Section 8 for oscillation_record shape |
| Task 6.1 | Added exact call-site reference in `service_generator.py` |
| Task 8.1 | Decomposed into 8.1a–8.1c (metrics plumbing across 3 modules) |
| Task 9.3 | Added `test_lombok_data_getters_derived` and `test_repository_derived_query_passes` |
| Task 9.8.a (new) | Assemble regression corpus (5 failing + 10 passing programs) |
| Checkpoints | Replaced "ask user if questions arise" with explicit pre-conditions and deliverables |
| Task 11 (new) | Documentation sync task |

## Overview

Implement an AST-based `SymbolResolutionChecker` module that detects hallucinated symbol references in LLM-generated Java method code during Gate B Phase-2 self-correction. Tasks are ordered by dependency: configuration files first, then data models, core checker, integration points, metrics, and finally testing. Each task builds incrementally on the previous.

## Tasks

- [x] 1. Create configuration files
  - [x] 1.1 Create `config/framework_contract.yaml` with framework ctx methods
    - Define `framework_ctx_methods` list: getSqlCode, setSqlCode, getCurrentDate, setCurrentDate, getCurrentTime, setCurrentTime, getSqlerrmc, setSqlerrmc, getReturnCode, setReturnCode
    - Include top-of-file comment explaining that edits take effect on next program generation without redeployment
    - _Requirements: 1.5, NFR-5_

  - [x] 1.2 Create `config/stdlib_method_contract.yaml` with stdlib type method allow-lists
    - Define method lists for: Optional, List, Set, Map, Stream (per Design Section 2)
    - Include top-of-file comment explaining that degraded mode (missing file) treats stdlib types as unknown → R5.5 pass-through
    - _Requirements: 5.4, NFR-5_

  - [x] 1.3 Update existing `generation_config.yaml` to add `symbol_resolution` section
    - Add under `generation`:
      ```yaml
      symbol_resolution:
        enabled: true             # Master kill switch — see Task 5.1.a
        severity: "warn"          # "warn" | "soft_fail" | "hard_fail"
      ```
    - Inline-comment each value with meaning
    - Confirm yaml parses without breaking existing config loaders
    - _Requirements: 11.3_

- [x] 2. Create core data models and helpers
  - [x] 2.1 Create `symbol_resolution_checker.py` with `ResolutionContext` dataclass
    - Implement `@dataclass(frozen=True)` with `MappingProxyType` wrappers for nested dicts and `FrozenSet` for sets
    - Include fields: `available_fields`, `method_params`, `ctx_type`, `ctx_methods`, `known_types`, `static_members`, `callee_services`, `entity_methods`, `repository_methods`, `stdlib_methods`, `program_name`
    - Implement `from_service_config()` factory method assembling all fields from blueprint, registry, repos, callee_services, entity_catalog, imports, project_path
    - Implement `_load_framework_contract()` with yaml loading and hardcoded fallback
    - Implement `_load_stdlib_contract()` with yaml loading and degraded fallback
    - Implement `_derive_entity_methods()` with Lombok @Data getter/setter derivation from entity catalog fields
      - WHEN falling back to Lombok derivation (no explicit methods in catalog or no `lombok: false` indicator), log at INFO level: `"[SymRes] Entity '{name}': deriving {count} getter/setter methods from {field_count} fields (Lombok assumption). Risk: non-standard accessors will pass through unchecked."`
      - This makes the assumption visible in logs so that false passes on non-Lombok entities can be traced
    - Implement `_discover_repository_methods()` reusing `cics_fixers._discover_repo_interface_methods` + JPA standard methods
    - Implement `_autowired_fields_from_blueprint()` helper
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 5.4_

    - [x] 2.1.a Verify entity_catalog shape before implementing Lombok derivation
      - Grep `entity_catalog` construction sites (likely `blueprint_planner.py`, `architecture_orchestrator.py`, or `entity_generator.py`)
      - Document actual shape of each entity entry: does it include a `lombok: bool` field? An `annotations` list? Neither?
      - If Lombok status cannot be determined, document the assumption: "All entities treated as Lombok-annotated — derive getters/setters from fields unconditionally. Risk: pass-through on non-Lombok entities (safe direction)."
      - If Lombok status IS determinable, use it to gate derivation
      - Record finding in a code comment above `_derive_entity_methods`
      - _Requirements: 1.1 (entity_methods population)_

  - [x] 2.2 Implement `Scope` class with push/pop block scoping
    - Implement `add_local(name, type_name)` with first-declaration-wins semantics
    - Implement `resolves(name)` with parent chain lookup
    - Implement `get_type(name)` for R5.4 type inference
    - Implement `push()` and `pop()` for nested block scopes
    - _Requirements: 3.1, 3.2, 3.3, 3.4_

  - [x] 2.2.t Write unit tests for Scope (TDD — concurrent with implementation)
    - Test add_local and resolves with parent chain
    - Test push/pop block scoping isolation
    - Test reassignment keeps declared type (first-declaration-wins)
    - Test get_type returns correct type through parent chain
    - These tests MUST pass before proceeding to Task 3
    - _Requirements: 3.1, 3.2, 3.3, 3.4_

  - [x] 2.3 Implement `UnresolvedSymbolIssue` dataclass
    - Fields: symbol, kind, line, column, scopes_searched, hint
    - Implement `to_validation_issue()` converting to `_validate_code()` dict format
    - _Requirements: 4.2, 6.6_

  - [x] 2.4 Extract `find_similar_identifiers` to module level in `ground_truth_registry.py`
    - Implement module-level function with `max_results`, `min_similarity`, `length_proportional` parameters
    - Refactor existing `_find_similar_methods` instance method to thin wrapper
    - Add docstring noting that the new module-level function is the canonical entry point; instance method is preserved for backward compatibility
    - _Requirements: 6.1, 6.2_

    - [x] 2.4.a Grep for existing `_find_similar_methods` callers and verify suite before proceeding
      - Before refactor: `grep -rn "_find_similar_methods" backend_conversion_engine/` — enumerate all call sites
      - List callers as a comment on the new wrapper
      - After refactor: run `pytest backend_conversion_engine/` end-to-end and confirm no pre-existing tests regress
      - If any test fails, fix before moving to Task 3
      - _Requirements: 6.1 (reuse guarantee, not new impl)_

- [x] 3. Implement the checker core
  - [x] 3.1 Implement `SymbolResolutionChecker.__init__` and severity resolution
    - Import `_STANDARD_CLASSES` from `java_compilation_validator.py` (single source of truth, no duplication)
    - Implement `_resolve_severity()` with env var → config → default precedence and invalid-value fallback
    - Initialize `parse_failure_count` and `check_duration_ms_samples`
    - Define `_JAVA_KEYWORDS` frozenset
    - _Requirements: 4.3, 4.4, 11.3, 11.4_

  - [x] 3.2 Implement `_parse_method()` with detect-and-wrap logic
    - Detect full-method vs body-only snippets using `_METHOD_SIGNATURE_PATTERN` regex
    - Wrap in synthetic class (full method) or synthetic class+method (body only)
    - Parse via `JavaAstService.parse()`
    - Return None on parse failure
    - _Requirements: 2.1, 2.2, 2.3_

  - [x] 3.3 Implement `check()` method with parse failure tracking
    - Call `_parse_method()`, increment `parse_failure_count` on failure
    - Log WARNING normally, ERROR when count > 10
    - Seed scope with `available_fields` and `method_params`
    - Call `_walk_ast()` and return issues
    - Track `check_duration_ms` per call via `time.perf_counter()`
    - _Requirements: 2.2, 2.4, NFR-3_

  - [x] 3.4 Implement `_walk_ast()` with scope tracking and resolution
    - **Prerequisite**: before coding, confirm which AST backend is in use (JavaParser vs tree-sitter) by reading `java_ast_service.py` and matching node type naming conventions. Document the backend assumption in a comment.
    - _Requirements: 3.1, 3.2, 3.3, 4.1, 5.1–5.6_

    - [x] 3.4.a Handle declaration nodes (scope population, not resolution)
      - Walk `local_variable_declaration` → extract declarators → `scope.add_local(name, type)`
      - Walk `formal_parameter` nodes only within method declarations (not lambda — that's 3.4.b)
      - Skip identifier-in-declaration pattern: in `String foo = ...`, `foo` is a declaration, not a reference — do not flag
      - Skip method-name-in-declaration: in `void doFoo()`, `doFoo` is a declaration — do not flag
      - _Requirements: 3.1_

    - [x] 3.4.b Handle block-scope entry nodes (push scope)
      - `lambda_expression` → push scope, add lambda params with type `'var'` if type not declared
      - `catch_clause` → push scope, add exception variable with its declared type
      - `enhanced_for_statement` → push scope, add loop variable with its declared type
      - `try_with_resources_statement` → push scope, add resource variable with its declared type
      - On block exit for each of these → pop scope
      - Handle nested lambdas correctly — scope stack must maintain order
      - _Requirements: 3.2, 3.3_

    - [x] 3.4.c Handle identifier-reference nodes (R4 resolution)
      - For each `identifier` node in name position (not declaration, not method-name-in-declaration, not left-hand-of-assignment-that-is-also-a-declaration): call `_resolve_name()`
      - Skip identifier nodes that are children of `variable_declarator` (already handled by 3.4.a)
      - Skip identifier nodes that are the `name` field of a method declaration
      - For qualified names like `a.b.c`, only `a` requires name resolution — `b` and `c` are member accesses handled by 3.4.d
      - _Requirements: 4.1, 4.3, 4.4_

    - [x] 3.4.d Handle method invocation nodes (R5 resolution)
      - For each `method_invocation` node: extract qualifier (may be None for unqualified calls) and method name
      - Unqualified calls like `foo()` resolve against local methods of the enclosing class — for Phase 1 scope, treat as resolved (pass) and log at DEBUG
      - Qualified calls: invoke `_resolve_method_call(qualifier, method, scope)`
      - Method-reference nodes (`List::of`) — extract the left-hand type and verify type resolves; do not verify the referenced method (conservative pass) — log at DEBUG
      - _Requirements: 5.1–5.6_

    - [x] 3.4.e Handle remaining node types (conservative pass-through)
      - `cast_expression`, `instanceof`, `class_literal`, annotations — verify the referenced type resolves via `_resolve_name()`, skip method/member verification
      - String interpolation constructs not standard in Java — N/A
      - Any node type not explicitly handled: log at DEBUG ("unhandled node type: X") and pass through. This ensures the checker never fails on unexpected nodes.
      - _Requirements: 4.1 (type references)_

  - [x] 3.4.t Write unit tests for AST walker (TDD — concurrent with 3.4.a–3.4.e)
    - Test local variable declarations add to scope correctly
    - Test lambda parameters create nested scope and are invisible after block exit
    - Test catch clause variables scoped to catch block
    - Test enhanced-for variables scoped to loop body
    - Test try-with-resources variables scoped to try block
    - Test identifier-in-declaration not flagged (declaration vs reference distinction)
    - Test qualified name `a.b.c` only resolves `a`
    - Test unqualified method call `foo()` treated as resolved (pass)
    - Test method reference `List::of` type resolution only
    - Test cast/instanceof type resolution
    - Test unhandled node type passes through without error
    - These tests MUST pass before proceeding to Checkpoint 4
    - _Requirements: 3.1, 3.2, 3.3, 4.1, 5.1–5.6_

  - [x] 3.5 Implement `_resolve_name()` with full resolution chain
    - Check: Java keywords → _STANDARD_CLASSES → scope locals → available_fields → method_params → known_types → static_members → callee_services
    - _Requirements: 4.1, 4.3, 4.4_

  - [x] 3.6 Implement `_resolve_method_call()` with all resolution branches
    - Branch 1: ctx/this → verify against ctx_methods
    - Branch 2: static member → verify against static_members
    - Branch 3: stdlib static → pass
    - Branch 4: callee service → pass
    - Branch 5: typed local → `_check_typed_method()` (R5.4)
    - Branch 6: class field with known type → `_check_repository_method()` or pass
    - Branch 7: qualifier resolves elsewhere → pass with DEBUG log (R5.5)
    - Branch 8: qualifier unresolved → field_or_variable issue
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6_

  - [x] 3.7 Implement `_check_typed_method()` for limited type inference
    - Check stdlib_methods contract for Optional/List/Set/Map/Stream
    - Check entity_methods for entity types
    - Check repository_methods for repository types
    - Pass through for unknown types (R5.5)
    - _Requirements: 5.4, 5.5_

  - [x] 3.8 Implement `_check_repository_method()` with derived-query pattern recognition
    - Validate against discovered repository_methods
    - Pass Spring Data derived-query patterns (`findByX`, `countByX`, `existsByX`, `deleteByX`) with DEBUG log
    - _Requirements: 5.4 (repository branch)_

  - [x] 3.9 Implement `_make_issue()` with hint generation using `find_similar_identifiers`
    - Call module-level `find_similar_identifiers` from ground_truth_registry
    - Format multi-line hint with scopes searched and closest matches
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6_

  - [x] 3.10 Implement `filter_by_severity()` with warn/soft_fail/hard_fail modes
    - warn: log all issues at WARNING, return empty list
    - soft_fail: return field_or_variable, ctx_method, repository_method, entity_method issues; log others
    - hard_fail: return all issues
    - _Requirements: 11.1, 11.2, 11.3_

- [x] 4. Checkpoint — Core checker validation
  - **Pre-conditions**: tasks 1.x, 2.x, 3.x marked complete (including TDD tests 2.2.t and 3.4.t)
  - **Deliverable**: `pytest backend_conversion_engine/tests/test_symbol_resolution_checker.py -v` passes for all unit tests written in tasks 2.2.t, 3.4.t, 9.1, 9.3, 9.4, 9.5, 9.6
  - **Exit criterion**: all checker unit tests green; no existing tests regressed
  - If any fail: loop back to the failing task — do NOT proceed to Task 5

- [x] 5. Wire into TwoPhaseGenerator
  - [x] 5.1 Add `resolution_context` parameter to `TwoPhaseGenerator.__init__`
    - Accept optional `ResolutionContext`, store as `self._resolution_context`
    - _Requirements: 7.1_

    - [x] 5.1.a Implement kill-switch feature flag
      - In `_validate_code()`, before invoking the checker, read `config.generation.symbol_resolution.enabled` (default `true`)
      - When `false`, skip the entire symbol resolution check even if `resolution_context` is provided — log DEBUG "[SymRes] disabled by config"
      - This is the production rollback escape hatch — no code change needed to disable, just config flip
      - _Requirements: NFR — operational safety (not in original requirements doc; add to Requirements v2.2 under "operability")_

  - [x] 5.2 Add symbol resolution as final check in `_validate_code()`
    - Instantiate `SymbolResolutionChecker` with resolution context and configured severity
    - Call `check()` and `filter_by_severity()`, append to issues list
    - Skip with DEBUG log when no ResolutionContext provided
    - Store reference to last checker instance as `self._last_symbol_checker` for metrics harvesting (Task 8.1a)
    - _Requirements: 7.2, 7.3, 7.4_

  - [x] 5.3 Implement set-based oscillation detection in correction loop
    - Track `prev_symbols: Optional[FrozenSet[str]]` across iterations
    - On each iteration: build `current_symbols` from issues where `type == 'unresolved_symbol'`
    - Exit with `exit_reason='set_equality'` when `current_symbols == prev_symbols` (R9.2)
    - Track `consecutive_growth` counter; exit with `exit_reason='runaway_growth'` when count increases 2 times in a row (R9.3)
    - Reset `consecutive_growth` to 0 when count does not grow
    - Populate `oscillation_record` with exactly the shape specified in **Design Section 8** (`exit_reason` + `history[]` of `{iteration, count, symbols}`)
    - Store on `self._oscillation_state` for metrics harvesting (Task 8.1a)
    - _Requirements: 9.1, 9.2, 9.3_

  - [x] 5.4 Extend `_build_correction_prompt()` with UNRESOLVED SYMBOLS section
    - Add section after ERRORS FOUND, before VALID METHODS
    - Include each issue's hint text
    - Include correction instructions (remove / use alternative / use ctx)
    - Omit section when no unresolved issues
    - _Requirements: 8.1, 8.2, 8.3_

  - [ ]* 5.5 Expose SymbolResolutionChecker as a reusable tool interface for multi-agent ecosystem
    - Create `SymbolResolutionTool` wrapper class with a `run(code: str, resolution_context: ResolutionContext) -> List[Dict]` method
    - The wrapper delegates to `SymbolResolutionChecker.check()` + `filter_by_severity()` and returns the standard issue dict format
    - Register the tool in the Reviewer Agent's available tool set (if the agent supports dynamic tool registration) or document the import path for manual wiring
    - This enables the Gate B.2 Reviewer Agent to invoke symbol resolution during its semantic reviews without duplicating logic
    - _Requirements: Open Design Question #2 (Reviewer Agent interaction)_

- [x] 6. Wire into ServiceGenerator
  - [x] 6.1 Build `ResolutionContext` in ServiceGenerator and pass to TwoPhaseGenerator
    - **Call-site**: inside `ServiceGenerator.generate_service()` (or equivalent entry point), after the following state is populated: `self._blueprint`, `self._ground_truth_registry`, `self._available_repo_variables`, `self._callee_service_signatures`, `self._entity_field_catalog`, `self._computed_imports`. Before `TwoPhaseGenerator` is constructed.
    - Call `ResolutionContext.from_service_config(...)` with those exact attributes plus `program_name` and `project_path=self.writer.output_dir`
    - Store as `self._resolution_context` (instance attribute on ServiceGenerator)
    - Pass `resolution_context=self._resolution_context` to `TwoPhaseGenerator(...)` constructor
    - If `generation.symbol_resolution.enabled == false`, still build the context (cheap) but wire to TwoPhaseGenerator regardless — kill switch lives in the checker invocation (Task 5.1.a), not here
    - _Requirements: 1.1, 1.2_

  - [x] 6.2 Implement post-B.8 advisory re-check
    - After Gate B.8 sanitizers run, re-run `SymbolResolutionChecker` in warn mode on final code
    - Record results under `post_b8_symbol_drift` in metrics
    - Do NOT trigger further correction iterations
    - _Requirements: 12.1, 12.2, 12.3_

- [x] 7. Checkpoint — Integration validation
  - **Pre-conditions**: tasks 5.x, 6.x complete
  - **Deliverable**: a minimal end-to-end test runs a single method through TwoPhaseGenerator with a non-empty ResolutionContext and confirms:
    - Unresolved symbols from Phase-1 LLM output are detected
    - Correction prompt includes UNRESOLVED SYMBOLS section
    - Oscillation detection triggers correctly on crafted input
    - Post-B.8 re-check runs and emits metrics
  - **Exit criterion**: integration test passes; Task 9.8's ORDINV regression test can now be meaningfully attempted
  - If integration test fails: identify whether the gap is in checker (loop back to Task 3), wiring (Task 5), or ServiceGenerator (Task 6)

- [x] 8. Implement metrics reporting
  - [x] 8.1 Record `gate_b_symbol_resolution` metrics in conversion report

    - [x] 8.1.a Expose per-component counters
      - `SymbolResolutionChecker.get_metrics()` → returns `{parse_failure_count, check_duration_ms_samples, issues_by_kind}` dict
      - `TwoPhaseGenerator.get_symbol_resolution_metrics()` → returns `{pre_correction_count, post_correction_count, oscillation_state, per_iteration_history}` dict
      - These are read-only snapshots — do not mutate internal state
      - _Requirements: 10.1_

    - [x] 8.1.b Aggregate in ServiceGenerator
      - After all methods for a program are generated: collect per-method metrics from TwoPhaseGenerator snapshots
      - Compute percentiles (p50, p95, p99, max) from `check_duration_ms_samples` across all methods
      - Assemble the top-level `gate_b_symbol_resolution` dict per the schema in **Design Section 9 (Metrics Schema)**
      - Include `post_b8_symbol_drift` section from Task 6.2
      - Mark `advisory: true` when mode is `warn` (R10.3)
      - _Requirements: 10.1, 10.2, 10.3_

    - [x] 8.1.c Serialize into conversion_report.json at phase-exit
      - Identify the write-point for `conversion_report.json` in existing code (likely `generator.py` or `conversion_report.py`)
      - Inject the `gate_b_symbol_resolution` block alongside existing report sections
      - Verify JSON validity with a smoke test: write report, re-read, parse, assert structure
      - _Requirements: 10.1_

- [x] 9. Write tests
  - [x] 9.1 Write unit tests for ResolutionContext
    - Test `from_service_config()` assembles all fields correctly
    - Test deep immutability (MappingProxyType rejects mutation, frozenset rejects add)
    - Test framework methods loaded from yaml, fallback on missing file
    - Test stdlib methods loaded from yaml, degraded fallback
    - Test entity_methods derivation with Lombok @Data getters
    - Test repository_methods discovery with JPA standard methods
    - Test degraded mode (registry=None) produces framework-only ctx_methods
    - _Requirements: 1.1, 1.3, 1.4, 1.5_

  - [x] 9.2 Write unit tests for Scope (supplementary — core tests in 2.2.t)
    - Additional edge cases beyond 2.2.t: deeply nested scopes (5+ levels), empty scope resolves nothing, pop on root scope returns self
    - _Requirements: 3.1, 3.2, 3.3, 3.4_

  - [x] 9.3 Write unit tests for SymbolResolutionChecker core (supplementary — AST walker tests in 3.4.t)
    - Test _STANDARD_CLASSES not flagged
    - Test Java keywords not flagged
    - Test ctx method resolution (valid and invalid)
    - Test static member resolution (valid and invalid)
    - Test repository method validation (valid, invalid)
    - **Test Spring Data derived-query pattern passes** (`findByX`, `countByX`, `existsByX`, `deleteByX`)
    - Test typed local inference (Optional, List, entity)
    - **Test Lombok @Data entity getters derived correctly** (entity field `productId` → `getProductId`/`setProductId` resolve)
    - **Test Lombok assumption logging** (verify INFO log emitted when falling back to Lombok derivation)
    - Test uninferred type not flagged (R5.5)
    - Test synthetic wrapper detection (full method vs body only)
    - Test parse failure count and ERROR threshold
    - _Requirements: 2.1–2.4, 4.1–4.4, 5.1–5.6_

  - [x] 9.4 Write unit tests for severity and configuration
    - Test warn returns empty list
    - Test soft_fail filters by kind
    - Test hard_fail returns all
    - Test env var override precedence
    - Test invalid env var falls through to config
    - Test invalid config falls through to default
    - **Test kill switch (`enabled: false`) skips check entirely** (Task 5.1.a)
    - _Requirements: 11.1–11.4_

  - [x] 9.5 Write unit tests for hint generation and similarity
    - Test find_similar_identifiers with length_proportional filtering (confirm `str` does NOT suggest `set`)
    - Test exact match wins over fuzzy
    - Test hint contains available alternatives
    - Test hint format (multi-line with scopes searched)
    - _Requirements: 6.1–6.6_

  - [x] 9.6 Write unit tests for oscillation detection
    - Test set-equality exit (same symbols two iterations → exit with `exit_reason='set_equality'`)
    - Test progress continues (different symbol sets, even at same count, continues iterating)
    - Test runaway growth exit (2 consecutive increases → exit with `exit_reason='runaway_growth'`)
    - Test growth counter resets on non-growth iteration
    - Test oscillation history recorded correctly per Design Section 8
    - _Requirements: 9.1, 9.2, 9.3_

  - [ ]* 9.7 Write property-based tests (Hypothesis)
    - Random method code with known declared/undeclared symbols → detection accuracy
    - Random scope push/pop sequences → isolation invariant
    - Random severity + env var combinations → precedence correctness
    - _Requirements: Properties 1–13_

  - [x] 9.8 Write integration tests
    - End-to-end ORDINV regression: `inventoryRepository` caught at Phase 2, correction succeeds, file compiles through Gate B.2, Gate D never reached for this error
    - End-to-end repository method hallucination: `findByNonExistent` caught and corrected
    - Post-B.8 re-check captures drift in metrics (Task 6.2)
    - Metrics appear in `conversion_report.json` with correct structure including `advisory: true` under warn mode
    - Severity override via `SYMBOL_RESOLUTION_SEVERITY=hard_fail` env var during batch conversion
    - _Requirements: NFR-1, NFR-2, R10, R12_

    - [x] 9.8.a Assemble regression corpus for NFR verification
      - Identify 4 additional previously-failing programs from recent conversion runs (in addition to ORDINV) — record program names and failure signatures in `tests/fixtures/regression_corpus_failing.json`
      - Identify 10 previously-passing programs for false-positive measurement — record in `tests/fixtures/regression_corpus_passing.json`
      - If fewer than the target number are available, note this as "NFR-1/NFR-2 verified against N programs; goal ≥5/≥10" and flag for post-deployment expansion
      - _Requirements: NFR-1 (≥80% catch), NFR-2 (≤2% false positive)_

- [x] 10. Final checkpoint — Full validation
  - **Pre-conditions**: all prior tasks complete
  - **Deliverables**:
    - Full unit test suite passes (`pytest backend_conversion_engine/ -v`)
    - Integration tests from 9.8 pass
    - Regression corpus metrics: NFR-1 catch rate ≥80% on assembled corpus, NFR-2 false-positive rate ≤2%
    - `check_duration_ms.p95` on regression corpus ≤150ms (NFR-3)
    - Metrics from a sample conversion run visible in `conversion_report.json` and well-formed
  - **Exit criterion**: above all satisfied OR non-satisfied items explicitly accepted as deferred with rationale
  - If exit criterion not met: triage per failure type — false positives (loop back to R5.5 handling in Task 3), missed catches (expand scope walker in Task 3.4), performance (profile, optimize hot path)

- [x] 11. Documentation sync
  - Update Requirements doc to v2.2 if any deviations surfaced during implementation (add Task 5.1.a feature-flag requirement formally; document entity_catalog shape finding from Task 2.1.a; capture any resolved ambiguities as explicit requirements)
  - Update Design doc to v2.3 if implementation diverged from v2.2 design
  - Tag the commit that closes Task 10 with the version tag
  - Archive v1.x artifacts in `docs/archive/gate_b_symbol_resolution/`

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Checkpoints (Task 4, 7, 10) have explicit pre-conditions, deliverables, and exit criteria — they are enforcement points, not advisory pauses
- The implementation language is Python, matching the existing codebase
- All file paths use `pathlib` for cross-platform compatibility per workspace rules
- `find_similar_identifiers` refactor in `ground_truth_registry.py` must maintain backward compatibility with existing `_find_similar_methods` callers (see Task 2.4.a)
- Task 3.4 decomposition (3.4.a–3.4.e) is load-bearing — the AST walker is the hardest component and the source of most bugs if rushed. Do not collapse these sub-tasks during implementation.
- The feature flag in Task 5.1.a is the production rollback mechanism — ensure it is tested before Task 10 closes (Task 9.4 covers this)

## Dependencies

```
1.1, 1.2, 1.3 ──┐
                ├──► 2.1 (ResolutionContext needs configs)
2.1.a ──────────┘    │
                     ├──► 2.2 + 2.2.t (Scope + TDD tests — concurrent)
                     ├──► 2.3 (independent of context)
                     ├──► 2.4, 2.4.a (independent refactor)
                     │
                     └──► 3.1 ──► 3.2 ──► 3.3 ──► 3.4.a ──► 3.4.b ──► 3.4.c ──► 3.4.d ──► 3.4.e + 3.4.t (TDD tests)
                                                     │
                                                     └──► 3.5, 3.6, 3.7, 3.8, 3.9, 3.10
                                                          │
                                                          └──► ✓ Checkpoint 4 (requires 2.2.t + 3.4.t green)
                                                               │
                                                               └──► 5.1, 5.1.a, 5.2, 5.3, 5.4, 5.5* (tool interface)
                                                                    │
                                                                    └──► 6.1, 6.2
                                                                         │
                                                                         └──► ✓ Checkpoint 7
                                                                              │
                                                                              └──► 8.1.a, 8.1.b, 8.1.c
                                                                                   │
                                                                                   └──► 9.x (supplementary tests + integration)
                                                                                        │
                                                                                        └──► ✓ Checkpoint 10
                                                                                             │
                                                                                             └──► 11
```