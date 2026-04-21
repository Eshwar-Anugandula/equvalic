# Implementation Plan: Deep Agent Deployment

## Overview

Implement five deep agents (Gate B, Gate D, Idiomatic, Documentation, Consistency) plus a complexity tier classifier and configuration validation into the COBOL-to-Java conversion engine. Each task builds incrementally — data models and shared infrastructure first, then individual agents, then pipeline wiring. All code is Python, tests use `pytest` + `hypothesis`.

## Tasks

- [x] 1. Create data models and shared infrastructure
  - [x] 1.1 Create data models module with all shared types
    - Create `core/deep_agent_models.py` with: `ComplexityTier` enum, `TierResult`, `CompileResult`, `CompileError`, `GateBErrorType` enum, `GateBErrorClassification`, `GateBResult`, `MethodCompileCache`, `GateDState` TypedDict, `GateDResult`, `IdiomaticRefactoringResult`, `IdiomaticTransformation` Protocol (with `traversal_order` attribute), `DocumentationPlan`, `MethodDocPlan`, `ConsistencyReport`, `ConsistencyFinding`, `IterationSnapshot`
    - **Use the Data Models section definitions for all types — not the abbreviated Component section stubs.** Three types have fields in the Data Models section that are absent from the Component stubs: `MethodDocPlan` must include `has_stop_run: bool` and `has_cics_return: bool` (drives `@throws CobolStopRunException` emission); `IdiomaticRefactoringResult` must include `methods_transformed: int` and `methods_skipped: int`; `ConsistencyReport` must include `compile_results: Dict[str, bool]`
    - `CompileError` must include `context_line: Optional[str] = None` — this field is populated by the javac output parser with the source line the compiler highlights (the line containing `@Override` or the method call). It is required by `_classify_error()` to disambiguate `WRONG_SIGNATURE` from `TYPE_MISMATCH` when the javac message is `"cannot be applied to given types"`: if `context_line` contains `@Override`, it is `WRONG_SIGNATURE`; otherwise it is `TYPE_MISMATCH`
    - `GateDState` TypedDict must include `prev_fixed_count: int` field (initialised to `-1`) in addition to the fields shown in the design. This is required by `_should_continue()` to implement the no-progress termination condition: if `fixed_count == prev_fixed_count` after an ACT iteration, the loop exits rather than retrying indefinitely. See Task 5.2 for details
    - `MethodCompileCache` must implement `mark_clean()` and `is_clean()` with a monotonically growing set
    - `IdiomaticTransformation` Protocol must declare `name`, `traversal_order`, `applies_to()`, and `transform()`
    - _Requirements: 1.1, 1.2, 2.2, 2.9, 2.10, 3.1, 3.7, 4.2, 4.14, 5.2, 6.7_

  - [x] 1.2 Create configuration validation module
    - Create `core/deep_agent_config.py` with `validate_agent_config(config: dict)` that validates all agent sections per the Configuration Validation Rules table
    - Raise `ConfigValidationError` for: negative iterations, zero timeouts, `stub_budget < 1`, `max_iterations < 1`, `complexity_threshold < 1`, `large_file_threshold < 1`, `chunk_size < 1`, `max_cohort_size < min_cohort_size`, `min_cohort_size < 2`, `temperature` outside 0.0–1.0, `max_tokens < 1`
    - Missing agent sections use defaults and log a warning (no error)
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6_

  - [x] 1.3 Write property test for configuration validation (Property 27)
    - **Property 27: Configuration validation accepts valid schemas and rejects invalid ones**
    - Use `hypothesis` to generate valid and invalid config dicts; assert valid configs pass, invalid configs raise `ConfigValidationError`
    - Create `tests/test_agent_config_properties.py`
    - **Validates: Requirements 8.1, 8.2, 8.4, 8.5, 8.6**

- [x] 2. Implement ComplexityTierClassifier
  - [x] 2.1 Create complexity tier classifier
    - Create `core/complexity_tier_classifier.py` with `ComplexityTierClassifier` class
    - Implement `classify(ir_data) -> TierResult` with priority-ordered evaluation: COMPLEX first (cc > 15 OR pc > 100), SIMPLE second (cc < 5 AND pc < 20), STANDARD last (catch-all)
    - Implement `classify_from_metrics(cc: int, pc: int) -> TierResult` as a thin wrapper that bypasses IR parsing and accepts raw cyclomatic complexity and paragraph count integers directly. This method is used exclusively in property and unit tests to avoid constructing synthetic `ir_data` dicts; it calls the same priority-ordered evaluation logic as `classify()`
    - Implement `_compute_cyclomatic_complexity(ir_data)` summing complexity across paragraphs
    - Implement `_count_paragraphs(ir_data)` counting procedure division paragraphs
    - _Requirements: 1.1, 1.2_

  - [x] 2.2 Write property test for tier classification (Property 1)
    - **Property 1: Complexity tier classification is exhaustive and mutually exclusive**
    - Use `hypothesis` with `st.integers(min_value=0, max_value=200)` for cc and `st.integers(min_value=0, max_value=500)` for pc
    - Call `classify_from_metrics(cc, pc)` — not `classify(ir_data)` — so the test does not depend on IR structure
    - Assert exactly one tier assigned; verify priority rules match
    - Add to `tests/test_complexity_tier_properties.py`
    - **Validates: Requirements 1.1, 1.2**

  - [x] 2.3 Write unit tests for tier classifier boundary values
    - Test exact boundary values where tier flips: cc=15 (STANDARD), cc=16 (COMPLEX); cc=4 (SIMPLE), cc=5 (STANDARD); pc=100 (STANDARD if cc<=15), pc=101 (COMPLEX); cc=4+pc=19 (SIMPLE), cc=4+pc=20 (STANDARD)
    - Test OR rule: cc=2, pc=101 → COMPLEX even though cc is low; cc=20, pc=5 → COMPLEX even though pc is low
    - Add to `tests/test_complexity_tier_properties.py`
    - **Validates: Requirements 1.1, 1.2**

- [x] 3. Checkpoint — Ensure data models, config validation, and tier classifier tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 4. Implement Gate B Deep Agent
  - [x] 4.1 Implement GateBDeepAgent core with error classification and correction loop
    - Create `core/gate_b_deep_agent.py` with `GateBDeepAgent` class
    - Implement `run(service_code) -> GateBResult` main loop: compile → classify → correct → recompile
    - Implement `_classify_error(error) -> GateBErrorType` with strict ordered evaluation (SCOPE_ERROR → WRONG_ENTITY_GETTER → WRONG_CTX_GETTER → MISSING_IMPORT → TYPE_MISMATCH → WRONG_SIGNATURE → SYNTAX_ERROR catch-all)
    - Implement `_resolve_receiver_type(error)` using AST lookup to disambiguate `cannot find symbol` errors
    - **In `__init__`, initialise `self._entity_class_names: Set[str]` from `blueprint['entities']` (the list of `@Entity` class names produced by Phase 2). Initialise `self._ctx_class_names: Set[str]` from the known ProgramContext DTO class hierarchy (passed in from the conversion engine at construction time, or derived from `blueprint['context_class']`). Both sets are required by `_classify_error()` — without them, every `cannot find symbol` error on an entity getter or ctx getter falls through to `SYNTAX_ERROR` and receives the wrong correction prompt, re-generating the method from IR rather than injecting the correct getter name**
    - Implement `_generate_correction_prompt(method, error_type, error)` with per-type strategies: entity field list injection, ctx contract injection, FIELD_TYPES authority injection, blueprint signature injection, scope fix, IR re-generation
    - Implement `_stub_method(method_name)` replacing body with `UnsupportedOperationException`
    - Implement `_get_max_iterations()` and `_get_compile_timeout()` per tier
    - MISSING_IMPORT errors delegate to B.8 deterministically (no LLM call)
    - Same error twice on same method → stub immediately
    - Stubbed methods >= `stub_budget` → set `stop_ship=True`
    - Incremental compilation from iteration 2 onward (`_should_use_incremental`)
    - Use `MethodCompileCache` for >200 method files to exclude clean methods
    - SIMPLE tier: single compile check, no correction loop, stub failures immediately
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9, 2.10_

  - [x] 4.2 Write property tests for Gate B error classification (Property 3)
    - **Property 3: Gate B error classification is exhaustive with ordered evaluation**
    - Generate arbitrary javac error message strings; assert exactly one `GateBErrorType` returned; verify specific patterns matched before SYNTAX_ERROR catch-all
    - Add to `tests/test_gate_b_deep_agent_properties.py`
    - **Validates: Requirements 2.2**

  - [x] 4.3 Write property tests for Gate B tier limits (Property 4)
    - **Property 4: Gate B tier-based iteration and timeout limits**
    - For each tier, assert iteration count never exceeds configured max and timeout matches tier config
    - Add to `tests/test_gate_b_deep_agent_properties.py`
    - **Validates: Requirements 2.5, 2.6, 2.7**

  - [x] 4.4 Write property test for Gate B same-error stubbing (Property 5)
    - **Property 5: Gate B same-error stubbing**
    - Simulate same error on same method across two iterations; assert method is stubbed
    - Add to `tests/test_gate_b_deep_agent_properties.py`
    - **Validates: Requirements 2.4**

  - [x] 4.5 Write property test for Gate B incremental compilation (Property 6)
    - **Property 6: Gate B incremental compilation from iteration 2**
    - Assert iteration >= 2 uses incremental compilation
    - Add to `tests/test_gate_b_deep_agent_properties.py`
    - **Validates: Requirements 2.8**

  - [x] 4.6 Write property test for MethodCompileCache (Property 7)
    - **Property 7: MethodCompileCache exclusion invariant**
    - Generate sequences of mark_clean/is_clean calls; assert set is monotonically non-decreasing and clean methods are always excluded
    - Add to `tests/test_gate_b_deep_agent_properties.py`
    - **Validates: Requirements 2.9, 2.10**

  - [x] 4.7 Write unit tests for Gate B error classification with known javac messages
    - Test each of the seven error types with a concrete javac message string:
      - `"variable accountBalance might not have been initialized"` → `SCOPE_ERROR`
      - `"cannot find symbol"` with entity receiver (e.g., `AccountEntity`) → `WRONG_ENTITY_GETTER`
      - `"cannot find symbol"` with ctx receiver (e.g., `ProgramContext`) → `WRONG_CTX_GETTER`
      - `"cannot find symbol"` with no receiver (bare class name) → `MISSING_IMPORT`
      - `"incompatible types: String cannot be converted to BigDecimal"` → `TYPE_MISMATCH`
      - `"method does not override or implement a method from a supertype"` → `WRONG_SIGNATURE`
      - `"missing return statement"` → `SYNTAX_ERROR`
    - Test that MISSING_IMPORT triggers B.8 delegation and makes zero LLM calls
    - Test stub_budget enforcement: after `stub_budget` stubs, `GateBResult.stop_ship == True`
    - Add to `tests/test_gate_b_deep_agent_properties.py`
    - **Validates: Requirements 2.2, 2.3, 2.4**

- [x] 5. Implement Gate D Deep Agent with LangGraph
  - [x] 5.0 Add LangGraph to project dependencies
    - Add `langgraph>=0.2` to `requirements.txt` (or `pyproject.toml` depending on project convention)
    - Verify `from langgraph.graph import StateGraph, END` imports cleanly in the project environment
    - Run `pip install -r requirements.txt` and confirm no version conflicts with existing dependencies
    - This task must be completed before any Gate D implementation or test task begins
    - _Requirements: 3.2 (LangGraph is the framework for Gate D — see Agent Framework Decisions)_

  - [x] 5.1 Implement GateDTools with seven tool methods
    - Create `core/gate_d_deep_agent.py` with `GateDTools` class
    - Implement all seven tools: `compile_module`, `read_java_file`, `write_java_file` (atomic: write temp + rename), `rollback_file` (returns False if no snapshot → caller must halt), `read_ir_for_method`, `query_variable_registry`, `apply_deterministic_healer`
    - Implement `snapshot_iteration(iteration, file_paths)` capturing file contents before act
    - `write_java_file` must use temp-file-then-rename for atomicity
    - `rollback_file` returning False is non-recoverable — documented contract
    - _Requirements: 3.1, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 3.9, 3.10_

  - [x] 5.2 Implement GateDDeepAgent with LangGraph state graph
    - Add `GateDDeepAgent` class and `build_gate_d_graph()` function to `core/gate_d_deep_agent.py`
    - Build LangGraph `StateGraph(GateDState)` with nodes: `observe` (compile + parse errors), `plan` (classify mechanical vs semantic, cross-reference IR), `act` (delegate mechanical to healer, regenerate semantic from IR with variable registry)
    - **NOTE — `_should_continue` is incomplete in the design code sample.** The design docstring lists four termination conditions but the code only implements three. Implement the full set: (1) errors empty → END; (2) `halt=True` → END; (3) `iteration >= max_iterations` → END; **(4) `fixed_count == prev_fixed_count` → END** (no progress in last iteration — avoids burning the full iteration budget on unfixable errors). `prev_fixed_count` must be updated to the current `fixed_count` at the start of each ACT node, before any fixes are applied. It is initialised to `-1` in the initial state so the first iteration always proceeds. This field is already defined in `GateDState` (added in Task 1.1)
    - `_act` must snapshot before first write, rollback on regression, set `halt=True` if rollback returns False
    - `_plan` must query `read_ir_for_method` and `query_variable_registry` for semantic errors; preserve existing type when registry returns None
    - Same error twice on same method → stub via PostCompilationHealingModule + MANUAL_REVIEW flag
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 3.9, 3.10_

  - [x] 5.3 Write property test for Gate D per-iteration snapshot (Property 8)
    - **Property 8: Gate D per-iteration snapshot before act**
    - Assert snapshot taken before any act step in each iteration; snapshot captures current iteration state
    - Add to `tests/test_gate_d_deep_agent_properties.py`
    - **Validates: Requirements 3.1**

  - [x] 5.4 Write property test for Gate D mechanical error delegation (Property 9)
    - **Property 9: Gate D mechanical errors delegate to deterministic healer without LLM**
    - Assert mechanical errors go to `apply_deterministic_healer` with zero LLM calls
    - Add to `tests/test_gate_d_deep_agent_properties.py`
    - **Validates: Requirements 3.3**
l
  - [x] 5.5 Write property test for Gate D semantic error handling (Property 10)
    - **Property 10: Gate D semantic errors use IR ground truth with variable registry**
    - Assert semantic errors trigger `read_ir_for_method` + `query_variable_registry`; None registry result preserves existing type
    - Add to `tests/test_gate_d_deep_agent_properties.py`
    - **Validates: Requirements 3.4, 3.5, 3.6**

  - [x] 5.6 Write property test for Gate D rollback on regression (Property 11)
    - **Property 11: Gate D rollback on regression**
    - Assert new errors after fix trigger rollback; False rollback return halts agent and flags MANUAL_REVIEW
    - Add to `tests/test_gate_d_deep_agent_properties.py`
    - **Validates: Requirements 3.8**

  - [x] 5.7 Write property test for Gate D same-error stub (Property 12)
    - **Property 12: Gate D same-error stub and manual review**
    - Assert same error twice → stub + MANUAL_REVIEW flag
    - Add to `tests/test_gate_d_deep_agent_properties.py`
    - **Validates: Requirements 3.9**

  - [x] 5.8 Write property tests for Gate D atomic write, loop order, and tool count (Properties 29, 30, 31)
    - **Property 29: Gate D atomic write leaves no partial state visible**
    - **Property 30: Gate D observe→plan→act execution order is enforced per iteration**
    - **Property 31: GateDTools exposes exactly seven callable tools**
    - Assert write uses temp+rename; assert strict observe→plan→act order; assert exactly 7 public tool methods
    - Add to `tests/test_gate_d_deep_agent_properties.py`
    - **Validates: Requirements 3.2, 3.7, 3.9, 3.10**

  - [x] 5.9 Write unit tests for Gate D graph structure and no-progress termination
    - Test `build_gate_d_graph()` produces a correctly wired graph: node set is exactly `{observe, plan, act}`; fixed edges are `observe→plan` and `plan→act`; conditional edge exits from `act` routing to either `observe` or `END`
    - Test `_should_continue` for each termination condition in isolation: (1) empty errors → END; (2) `halt=True` → END; (3) `iteration >= max_iterations` → END; (4) `fixed_count == prev_fixed_count` → END (no-progress case); (5) errors present + below limit + progress made → `"observe"`
    - Test rollback_file False → `halt` flag set in state → subsequent `_should_continue` returns END immediately
    - Add to `tests/test_gate_d_deep_agent_properties.py`
    - **Validates: Requirements 3.2, 3.7, 3.8**

- [x] 6. Checkpoint — Ensure Gate B and Gate D agent tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 7. Implement Idiomatic Refactoring Agent
  - [x] 7.1 Implement IdiomaticAgent with seven AST transformations
    - Create `core/idiomatic_agent.py` with `IdiomaticAgent` class and transformation classes (T1–T7)
    - Implement `T1CobolMathToBigDecimal` with depth-first post-order traversal, `CONVERTIBLE_METHODS` = {add, subtract, multiply, divide}, `PRESERVED_METHODS` = {divideRounded}
    - Implement T2 (EVALUATE → switch) with exhaustiveness guard (default arm or full case coverage)
    - Implement T3 (string flag → boolean), T4 (ctx get/set → local var), T5 (flag PERFORM → while), T6 (Optional isPresent/get → map/orElse), T7 (@Transactional class → method)
    - All transforms use `JavaAstService` for AST parsing — no regex on Java source
    - Implement `refactor(source, classpath) -> IdiomaticRefactoringResult` with compile-before-commit per transform
    - Tier-gated transform sets: SIMPLE={T4,T3,T1,T5}, COMPLEX={T4,T3,T1}, STANDARD=all
    - Execution order: T4→T3→T1→T5→T2→T6→T7 (filtered by tier)
    - Skip T2, T6, T7 for methods exceeding `complexity_threshold`
    - Chunked processing for >200 method files (chunks of 20, compile per chunk, rollback failing chunk only)
    - Zero LLM calls — all deterministic AST rewrites
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9, 4.10, 4.11, 4.12, 4.13, 4.14_

  - [x] 7.2 Write property test for T1 ROUNDED preservation (Property 13)
    - **Property 13: Idiomatic Agent T1 preserves ROUNDED variants**
    - Generate source with CobolMath calls; assert only convertible methods replaced, divideRounded preserved, nested calls processed depth-first
    - Add to `tests/test_idiomatic_agent_properties.py`
    - **Validates: Requirements 4.4, 4.5**

  - [x] 7.3 Write property test for T2 exhaustiveness guard (Property 14)
    - **Property 14: Idiomatic Agent T2 exhaustiveness guard**
    - Assert T2 only applied when switch is exhaustive; non-exhaustive → original source preserved
    - Add to `tests/test_idiomatic_agent_properties.py`
    - **Validates: Requirements 4.6**

  - [x] 7.4 Write property test for compile-before-commit (Property 15)
    - **Property 15: Idiomatic Agent compile-before-commit**
    - Assert failed compilation discards transform; `compile_verified` always True on result
    - Add to `tests/test_idiomatic_agent_properties.py`
    - **Validates: Requirements 4.7, 4.14**

  - [x] 7.5 Write property test for tier-gated transforms (Property 16)
    - **Property 16: Idiomatic Agent tier-gated transform sets**
    - For each tier, assert only allowed transforms applied in correct order
    - Add to `tests/test_idiomatic_agent_properties.py`
    - **Validates: Requirements 4.8, 4.9, 4.10**

  - [x] 7.6 Write property tests for high-complexity skip and zero LLM (Properties 17, 18)
    - **Property 17: Idiomatic Agent high-complexity method skip**
    - **Property 18: Idiomatic Agent zero LLM calls**
    - Assert T2/T6/T7 skipped for methods above threshold; assert LLM client never called
    - Add to `tests/test_idiomatic_agent_properties.py`
    - **Validates: Requirements 4.12, 4.13**

  - [x] 7.7 Write property test for chunked processing (Property 19)
    - **Property 19: Idiomatic Agent chunked processing for large files**
    - Assert >200 method files processed in chunks of 20 with per-chunk compile and per-chunk rollback
    - Add to `tests/test_idiomatic_agent_properties.py`
    - **Validates: Requirements 4.11**

  - [x] 7.8 Write unit tests for Idiomatic Agent specific transforms
    - Test T1 on a known CobolMath pattern: `CobolMath.add(a, b)` → `a.add(b)`
    - Test T1 nested depth-first: `CobolMath.subtract(CobolMath.subtract(a, b), c)` → `a.subtract(b).subtract(c)` (not `CobolMath.subtract(a.subtract(b), c)`)
    - Test T1 preservation: `CobolMath.divideRounded(a, b, 2)` remains unchanged
    - Test T2 skipped for non-exhaustive switch (no default arm, not all cases covered)
    - Test `_strip_cobol_prefix` on known cases: `WS-ACCOUNT-NUMBER` → `accountNumber`; `WS_NET_PAY` → `netPay`; `WS-GROSS-PAY-AMOUNT` → `grossPayAmount`; field with no WS prefix → unchanged camelCase
    - Test that a method with cc > `complexity_threshold` skips T2, T6, T7 but still applies T1, T4
    - Add to `tests/test_idiomatic_agent_properties.py`
    - **Validates: Requirements 4.4, 4.5, 4.6, 4.12**

- [x] 8. Implement Documentation Agent
  - [x] 8.1 Implement DocumentationAgent with async/sync dispatch
    - Create `core/documentation_agent.py` with `DocumentationAgent` class
    - Implement `enrich(blueprint, ir_data, program_summary) -> Future[DocumentationPlan] | DocumentationPlan`
    - SIMPLE/STANDARD: submit batched LLM call to thread-pool executor, return Future
    - COMPLEX: execute synchronously on calling thread, return resolved DocumentationPlan
    - `enrich()` never mutates blueprint — caller merges plan into B.1 prompts
    - Implement `_build_prompt()` for single batched LLM call (temperature 0.2, max_tokens 2000)
    - Implement `_parse_response()` raising ValueError on malformed JSON
    - Implement `_strip_cobol_prefix(field_name)` stripping WS-/WS_ and converting to camelCase
    - MethodDocPlan must include `has_stop_run` and `has_cics_return` for @throws tag emission
    - Inline comments for EXEC CICS, EVALUATE, PERFORM UNTIL blocks
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.9, 5.10, 5.11_

  - [x] 8.2 Write property test for naming hint transformation (Property 20)
    - **Property 20: Documentation Agent naming hint transformation**
    - Generate COBOL field names with WS-/WS_ prefixes; assert prefix stripped, camelCase applied, result is valid Java identifier
    - Add to `tests/test_documentation_agent_properties.py`
    - **Validates: Requirements 5.4**

  - [x] 8.3 Write property test for async/sync mode by tier (Property 21)
    - **Property 21: Documentation Agent async/sync mode by tier**
    - Assert SIMPLE/STANDARD returns Future; COMPLEX returns resolved DocumentationPlan
    - Add to `tests/test_documentation_agent_properties.py`
    - **Validates: Requirements 5.7, 5.10**

  - [x] 8.4 Write property test for graceful fallback (Property 22)
    - **Property 22: Documentation Agent graceful fallback on unresolved Future or malformed JSON**
    - Assert unresolved Future → paragraph generated without hints; malformed JSON → treated as unresolved + logged
    - Add to `tests/test_documentation_agent_properties.py`
    - **Validates: Requirements 5.8, 5.9**

  - [x] 8.5 Write unit tests for Documentation Agent naming and @throws emission
    - Test `_strip_cobol_prefix` on known cases: `WS-ACCOUNT-NUMBER` → `accountNumber`; `WS_NET_PAY` → `netPay`; field with no prefix → camelCase unchanged; `WS-` alone → empty string handled gracefully
    - Test that `MethodDocPlan.has_stop_run=True` causes `@throws CobolStopRunException` to appear in the generated javadoc block; `has_stop_run=False` and `has_cics_return=False` → no `@throws` tag
    - Test that `_parse_response` raises `ValueError` on malformed JSON (truncated, mismatched brackets, plain text)
    - Test COMPLEX tier executes synchronously: calling `enrich()` on a COMPLEX-tier agent returns a `DocumentationPlan` directly (not a Future), before the method returns
    - Add to `tests/test_documentation_agent_properties.py`
    - **Validates: Requirements 5.3, 5.4, 5.9, 5.10**

- [x] 9. Implement Consistency Agent
  - [x] 9.1 Implement ConsistencyAgent with cohort building and four scan phases
    - Create `core/consistency_agent.py` with `ConsistencyAgent` class
    - Implement `scan_wave(wave_programs, project_path) -> ConsistencyReport`
    - Implement `_build_cohorts()` using connected component analysis on sharing graph (JPA entities, shared copybooks, dependency edges)
    - Implement `_split_large_cohort()` splitting by entity-sharing density when > `max_cohort_size`
    - Skip singleton programs (cohort size < `min_cohort_size`)
    - Implement four scan phases: `_scan_field_naming`, `_scan_business_rules` (>0.9 structural similarity), `_scan_transaction_boundaries`, `_scan_error_handling`
    - **Each scan method must set `touches_public_api` correctly on every `ConsistencyFinding` it constructs.** `_determine_compile_scope()` reads this field to choose between module-level and file-level compile — if all findings default to `False`, every patch is verified with file-level `javac` only, and cross-program API contract violations after shared-surface patches go undetected. Rules: set `touches_public_api=True` when the finding involves a public method signature rename, a shared DTO field rename, or a shared entity field name change (`_scan_field_naming` and `_scan_business_rules` findings typically); set `touches_public_api=False` for local variable renames, method-level annotation additions, and error handling pattern fixes (`_scan_transaction_boundaries` and `_scan_error_handling` findings typically). When in doubt, default to `True`
    - Implement `_apply_patches()` with snapshot before patching, compile verification, atomic rollback on failure
    - Implement `_determine_compile_scope(finding)`: module-level `mvn compile` for public API changes (`finding.touches_public_api=True`), file-level `javac` for local-only changes (`finding.touches_public_api=False`)
    - Rollback ALL files in patch set on any compile failure — no partial patches
    - Produce `consistency_report.json` per wave
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7, 6.8, 6.9, 6.10, 6.11, 6.12_

  - [x] 9.2 Write property test for cohort construction (Property 23)
    - **Property 23: Consistency Agent cohort construction via connected components**
    - Generate sharing graphs; assert connected component grouping, singleton skip, max cohort size enforced
    - Add to `tests/test_consistency_agent_properties.py`
    - **Validates: Requirements 6.2, 6.3, 6.4**

  - [x] 9.3 Write property test for compile scope matching (Property 24)
    - **Property 24: Consistency Agent compile scope matches patch surface**
    - Assert public API patches → module compile; local-only patches → file compile
    - Add to `tests/test_consistency_agent_properties.py`
    - **Validates: Requirements 6.9, 6.10**

  - [x] 9.4 Write property test for atomic rollback (Property 25)
    - **Property 25: Consistency Agent atomic rollback on compile failure**
    - Assert compile failure → ALL files in patch set rolled back; no partial patches remain
    - Add to `tests/test_consistency_agent_properties.py`
    - **Validates: Requirements 6.11, 6.12**

  - [x] 9.5 Write unit tests for Consistency Agent cohort building and compile scope
    - Test `_build_cohorts()` with a known sharing graph: three programs sharing one entity form a single cohort; two isolated pairs form two cohorts; a singleton program is excluded
    - Test `_split_large_cohort()`: a cohort of 35 programs (> `max_cohort_size=30`) is split into two sub-cohorts
    - Test `_determine_compile_scope()` directly: a `ConsistencyFinding` with `touches_public_api=True` → returns `"module"`; `touches_public_api=False` → returns `"file"`
    - Test that `_scan_field_naming` findings for entity field renames have `touches_public_api=True`; `_scan_error_handling` findings for annotation-only changes have `touches_public_api=False`
    - Add to `tests/test_consistency_agent_properties.py`
    - **Validates: Requirements 6.2, 6.3, 6.9, 6.10**

- [x] 10. Checkpoint — Ensure all agent tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 11. Pipeline integration and orchestration wiring
  - [x] 11.1 Wire complexity tier computation at Phase 0 and self-learning bypass at Phase 5
    - Modify `core/generator.py` to compute `ComplexityTier` at **Phase 0** — alongside `EnhancedVariableRegistry` initialisation and IR load — via `ComplexityTierClassifier.classify(ir_data)`. Store the result on the program context so all subsequent phases can read it
    - **Rationale for Phase 0 (not Phase 5):** The Documentation Agent at Phase 4.5 branches on the tier — COMPLEX executes synchronously on the critical path, SIMPLE/STANDARD executes async. If the tier is not computed until Phase 5, Phase 4.5 has no tier value and the async/sync dispatch silently breaks. Phase 0 is the correct placement because the IR data needed for tier computation is already loaded there
    - Pass the computed tier to all five agents at their construction points (Phase 4.5 for Documentation Agent, Phase 5 B.2 for Gate B, Phase 5.5 for Idiomatic, Phase 9 for Gate D; Consistency Agent is tier-independent)
    - Implement self-learning bypass at Phase 5: skip B.1 generation and Gate B entirely when pattern score >= 0.6, use cached pattern as service output
    - _Requirements: 1.1, 1.2, 1.3, 1.4_

  - [x] 11.2 Write property test for self-learning bypass (Property 2)
    - **Property 2: Self-learning bypass skips Gate B**
    - Assert score >= 0.6 → Gate B not invoked, cached pattern used
    - Add to `tests/test_complexity_tier_properties.py`
    - **Validates: Requirements 1.3**

  - [x] 11.3 Wire Gate B Deep Agent at Phase 5 B.2
    - Modify `core/generator.py` to replace static Reviewer Agent with `GateBDeepAgent.run()` at Phase 5 B.2
    - Pass classpath with Phase 2–4 compiled classes and stub repository interfaces
    - _Requirements: 7.1_

  - [x] 11.4 Wire Documentation Agent at Phase 4.5
    - Modify `core/generator.py` to call `DocumentationAgent.enrich()` after `BlueprintPlanner.plan()` and before B.1
    - Modify `generators/service_generator.py` to check `doc_future.done()` per paragraph and merge plan into B.1 prompt when available
    - Handle graceful fallback: generate without hints when Future unresolved
    - Handle malformed JSON: catch ValueError, log parse failure, treat as unresolved
    - _Requirements: 7.3, 5.6, 5.7, 5.8, 5.9_

  - [x] 11.5 Wire Idiomatic Agent at Phase 5.5
    - Modify `core/generator.py` to call `IdiomaticAgent.refactor()` after Gate B exits clean and before Gate C
    - _Requirements: 7.2_

  - [x] 11.6 Wire Gate D Deep Agent at Phase 9
    - Modify `core/generator.py` to replace 4-phase LLM Governor with `GateDDeepAgent.run()` at Phase 9
    - Share `EnhancedVariableRegistry` instance between B.1 generation and Gate D's `query_variable_registry` tool
    - _Requirements: 7.4, 7.8_

  - [x] 11.7 Wire Consistency Agent as post-wave step
    - Modify `core/wave_plan_consumer.py` to call `ConsistencyAgent.scan_wave()` after all per-program workers complete in `BatchConversionOrchestrator`
    - _Requirements: 7.5_

  - [x] 11.8 Wire thread safety: per-thread JavaAstService parser and shared resources
    - Ensure tree-sitter language definition shared across all worker threads (immutable)
    - Initialize one `JavaAstService` parser instance per worker thread in ThreadPoolExecutor
    - Generate stub repositories once per wave, share compiled `.class` files via shared temp directory
    - Wire Docker fallback for compilation when `javac` not on PATH
    - _Requirements: 7.6, 7.7, 7.9, 7.10_

  - [x] 11.9 Write property test for per-thread parser isolation (Property 28)
    - **Property 28: Per-thread JavaAstService parser isolation**
    - Assert each thread has its own parser instance; language definition shared; no two threads share mutable Parser
    - Add to `tests/test_agent_config_properties.py`
    - **Validates: Requirements 7.7**

  - [x] 11.10 Write property test for agent feature gating (Property 26)
    - **Property 26: Agent feature gating — disabled agent passes input unchanged**
    - Assert `enabled=false` → agent skipped, output identical to input
    - Add to `tests/test_agent_config_properties.py`
    - **Validates: Requirements 8.3**

  - [x] 11.11 Write unit tests for config validation and pipeline phase ordering
    - Test `validate_agent_config()` with specific invalid values: `stub_budget=0` → `ConfigValidationError`; `simple_compile_timeout_ms=0` → error; `max_cohort_size=1, min_cohort_size=2` → error; `temperature=1.5` → error; `chunk_size=0` → error
    - Test that valid configs (all keys within bounds, all sections present) pass without error
    - Test that a missing agent section (e.g., no `gate_b_agent:` block) produces a warning and uses defaults — does NOT raise `ConfigValidationError`
    - Test pipeline phase ordering: with all agents enabled, assert tier computation is called before Phase 4.5 Documentation Agent; assert Gate B is called before Idiomatic Agent; assert Idiomatic Agent is called before Gate D
    - Test Docker fallback: when `javac` is not on PATH, compilation calls route to `docker_maven.py` for all agents
    - Add to `tests/test_agent_config_properties.py`
    - **Validates: Requirements 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 7.10**

  - [x] 11.12 Add agent `enabled` flag gating in pipeline
    - Modify `core/generator.py` to check each agent's `enabled` flag before invocation; skip agent and pass input unchanged when disabled
    - Load and validate `generation_config.yaml` at startup via `validate_agent_config()`
    - _Requirements: 8.3_

- [x] 12. Integration tests
  - [x] 12.1 Write integration tests for full agent pipeline
    - Create `tests/test_integration_deep_agents.py`
    - Test full Gate B loop: B.1 → compile → classify → correct → recompile → clean exit
    - Test full Gate D loop: observe → plan → act → verify with LangGraph graph invocation
    - Test Documentation Agent async flow: Future submission → B.1 fallback → Future resolution
    - Test Consistency Agent: cohort build → scan → patch → module compile → rollback on failure
    - Test full pipeline with all agents enabled on a sample COBOL program IR
    - Test disabled agent passthrough
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5_

- [x] 13. Final checkpoint — Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Property tests validate universal correctness properties (31 properties from design)
- Unit tests validate specific examples, boundary values, and edge cases — added alongside property tests for each agent (Tasks 2.3, 4.7, 5.9, 7.8, 8.5, 9.5, 11.11)
- Integration tests validate end-to-end flows (Task 12.1)
- All code targets `code-converter-cobol-java/backend_conversion_engine/` — source in `core/`, tests in `tests/`
- LangGraph is used **only** for Gate D (Task 5.0 adds the dependency); all other agents use custom loops or single calls
- Python with `pytest` + `hypothesis` for all tests
- **Complexity tier must be computed at Phase 0** (Task 11.1), not Phase 5 — the Documentation Agent at Phase 4.5 branches on tier for async/sync dispatch
- All types in `core/deep_agent_models.py` use the canonical **Data Models section** definitions from the design document, not the abbreviated Component section stubs (Task 1.1)