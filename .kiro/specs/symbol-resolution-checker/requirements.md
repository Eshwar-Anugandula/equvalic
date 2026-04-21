# Requirements Document — Gate B Symbol Resolution Checker

**Version:** 2.2
**Status:** Implemented
**Supersedes:** Gate B Symbol Resolution Requirements v2.0

## Changelog from v2.0

| Area | Change |
|---|---|
| Version | Bumped to 2.2 to reflect implementation findings |
| Status | Changed from "Draft for implementation" to "Implemented" |
| NFR-6 | Added Feature Flag Kill Switch requirement (from Task 5.1.a) |
| Requirement 1 | Added Implementation Note documenting entity_catalog dual-shape finding (Task 2.1.a) |

## Introduction

The Gate B Phase-2 self-checker (`TwoPhaseGenerator._validate_code()` in `two_phase_generator.py`) currently performs structural validation — method signatures, type patterns, repository field names — but never verifies whether referenced symbols actually exist in scope. When the LLM hallucinates a variable name like `inventoryRepository`, a non-existent `ctx` method, or an undeclared local variable, the self-checker reports no issues and the error propagates to Gate D compilation, wasting healing iterations and triggering method stubbing.

This feature introduces a `Symbol_Resolution_Checker` module that performs AST-based scope analysis on generated Java method code. It plugs into `_validate_code()` as an additional check, resolving every name and method reference against a `Resolution_Context` built from class-level metadata (fields, parameters, ctx type, known types, static members, callee services). Unresolved symbols produce structured `Unresolved_Symbol_Issue` objects with specific hints for the Phase-2 correction prompt.

## Glossary

- **Symbol_Resolution_Checker**: The new Python module (`symbol_resolution_checker.py`) that performs AST-based scope analysis on generated Java method code to detect references to undeclared or non-existent symbols.
- **Resolution_Context**: An immutable dataclass aggregating all symbols that are legitimately in scope for a generated method — class fields, method parameters, ctx accessor methods, known types, static members, and callee services.
- **Two_Phase_Generator**: The existing `TwoPhaseGenerator` class in `two_phase_generator.py` that generates Java code (Phase 1) and then validates and self-corrects it (Phase 2).
- **Validate_Code**: The `_validate_code()` method on `Two_Phase_Generator` that runs a series of checks on generated code and returns a list of issues.
- **Ground_Truth_Registry**: The existing registry (`ground_truth_registry.py`) that holds valid getter/setter methods, entities, repositories, and paragraphs for a given program.
- **Java_AST_Service**: The existing hybrid Java AST parser (`java_ast_service.py`) that uses JavaParser as primary and tree-sitter-java as fallback to extract fields, methods, invocations, and local variables from Java source.
- **Unresolved_Symbol_Issue**: A structured object returned by the Symbol_Resolution_Checker describing a symbol that could not be resolved, including the symbol name, location, scope searched, and a corrective hint.
- **Service_Generator**: The existing `ServiceGenerator` class (`service_generator.py`) that orchestrates per-program Java service generation and holds class-level metadata.
- **Correction_Prompt**: The Phase-2 prompt built by `Two_Phase_Generator._build_correction_prompt()` that instructs the LLM to fix detected issues.
- **Standard_Classes_Allowlist**: The `_STANDARD_CLASSES` set already defined in `java_compilation_validator.py`, used as the single source of truth for implicitly-resolved Java stdlib and framework identifiers.
- **Framework_Contract**: The configuration file defining framework methods (getSqlCode, etc.) and base-class ProgramContext members — loaded at startup, versioned alongside `type_mappings.json`.
- **Gate_B_8_Sanitizers**: The 5 post-LLM sanitizers in `_apply_gate_b8()` that run after Phase 2 completes.
- **Gate_B**: The code generation gate in the conversion pipeline where COBOL paragraphs are translated to Java methods.
- **Scope**: The set of symbols (variables, fields, parameters, types) that are legitimately accessible at a given point in the generated Java code.

## Requirements

### Requirement 1: Build Resolution Context from Class-Level Metadata

**User Story:** As a conversion pipeline operator, I want the system to assemble a complete picture of all legitimately available symbols before checking generated code, so that the checker has an accurate baseline for resolution.

#### Acceptance Criteria

1. WHEN a service generation run begins for a program, THE Service_Generator SHALL construct a Resolution_Context containing: available class fields with their types, method parameters with their types, the ProgramContext type name, the set of valid ctx accessor methods from the Ground_Truth_Registry, the set of known entity and DTO type names populated from the blueprint and shared module, a mapping of static members per known type, and a mapping of callee service field names to their types from `_callee_service_signatures`.
2. THE Resolution_Context SHALL be constructed once per program and reused across all method-level checks within that program.
3. THE Resolution_Context SHALL be immutable after construction; modifications SHALL raise a runtime error.
4. IF the Ground_Truth_Registry is unavailable for a program, THEN THE Service_Generator SHALL construct a Resolution_Context with empty ctx_methods, log a warning, and proceed in degraded mode.
5. THE Resolution_Context SHALL include framework methods loaded from the Framework_Contract configuration file (not hardcoded in source).

> **Implementation Note (Task 2.1.a):** The `entity_catalog` has two shapes in the codebase — blueprint entities (key `name`, fields with key `name`) and prompt-enrichment catalog (key `entity_class`, fields with key `java_name`). No per-entity Lombok metadata exists; all entities are treated as Lombok-annotated (safe direction — non-standard accessors pass through unchecked). The `_derive_entity_methods` function handles both shapes and unconditionally derives getter/setter methods from fields.

### Requirement 2: Parse Generated Method Code to AST

**User Story:** As a conversion pipeline operator, I want generated Java method code parsed into a scope-aware AST rather than checked with regex, so that nested calls, lambdas, and method references are handled correctly.

#### Acceptance Criteria

1. WHEN the Symbol_Resolution_Checker receives a Java method code string, THE Symbol_Resolution_Checker SHALL parse the code using Java_AST_Service, which selects JavaParser or tree-sitter per its existing selection logic.
2. IF the primary AST parse fails, THEN THE Symbol_Resolution_Checker SHALL increment a `parse_failure_count` metric, log the failure at WARNING level, and return an empty list of issues rather than raising an exception.
3. THE Symbol_Resolution_Checker SHALL support parsing method-level code snippets that are not wrapped in a full class declaration by wrapping the snippet in a synthetic class before parsing.
4. WHEN `parse_failure_count` exceeds 10 per program, THE Symbol_Resolution_Checker SHALL log at ERROR level and record the condition in the conversion report so silent disablement is visible to operators.

### Requirement 3: Walk AST and Accumulate Local Scope

**User Story:** As a conversion pipeline operator, I want the checker to track all locally declared variables as it walks the AST, so that legitimate local names are not flagged as unresolved.

#### Acceptance Criteria

1. WHEN the Symbol_Resolution_Checker walks the AST, THE Symbol_Resolution_Checker SHALL add each local variable declaration to the current scope with its declared type.
2. WHEN the Symbol_Resolution_Checker encounters a lambda parameter, for-each variable, catch clause variable, or try-with-resources variable, THE Symbol_Resolution_Checker SHALL add that variable to the scope for the duration of its enclosing block.
3. WHEN the Symbol_Resolution_Checker exits a block scope, THE Symbol_Resolution_Checker SHALL remove variables declared within that block from the active scope.
4. WHEN a variable is reassigned within a scope, THE Symbol_Resolution_Checker SHALL treat the reassignment as keeping the same declared type (Java assignments cannot change declared type).

### Requirement 4: Resolve Name Expressions Against Scope

**User Story:** As a conversion pipeline operator, I want every name reference in the generated code checked against the accumulated scope, so that hallucinated variable names are caught before Gate D.

#### Acceptance Criteria

1. WHEN the Symbol_Resolution_Checker encounters a name reference in the AST, THE Symbol_Resolution_Checker SHALL check whether the name resolves as: a class field in the Resolution_Context, a method parameter, a local variable in the accumulated scope, a known type, or a static member qualifier.
2. IF a name reference does not resolve in any scope, THEN THE Symbol_Resolution_Checker SHALL create an Unresolved_Symbol_Issue with the symbol name, the AST node location (line and column), and the list of scopes that were searched.
3. THE Symbol_Resolution_Checker SHALL treat as implicitly resolved all identifiers present in the Standard_Classes_Allowlist imported from `java_compilation_validator._STANDARD_CLASSES` — this is the single source of truth and SHALL NOT be duplicated in this module.
4. THE Symbol_Resolution_Checker SHALL treat Java language keywords (`this`, `super`, `null`, `true`, `false`, `new`, etc.) as implicitly resolved.

### Requirement 5: Resolve Method Invocations Against Known Contracts

**User Story:** As a conversion pipeline operator, I want method calls on ctx, static types, callee services, and typed locals validated against known method sets, so that hallucinated method names are caught.

#### Acceptance Criteria

1. WHEN the Symbol_Resolution_Checker encounters a method invocation on the ctx parameter, THE Symbol_Resolution_Checker SHALL verify the method name exists in the Resolution_Context ctx_methods set.
2. WHEN the Symbol_Resolution_Checker encounters a static method invocation (e.g., `BigDecimal.valueOf`), THE Symbol_Resolution_Checker SHALL verify the type exists in known_types or the Standard_Classes_Allowlist, AND the method exists in the static_members mapping for that type.
3. WHEN the Symbol_Resolution_Checker encounters a method invocation on a callee service field, THE Symbol_Resolution_Checker SHALL verify the field name exists in the Resolution_Context callee_services mapping.
4. WHEN the Symbol_Resolution_Checker encounters a method invocation on a local variable or lambda parameter WHOSE TYPE CAN BE STATICALLY INFERRED (e.g., `Optional<X> opt` → `opt.get()`, `repo.findAll().stream()` where repo's entity type is known from the entity catalog), THE Symbol_Resolution_Checker SHALL verify the method exists on that inferred type.
5. WHEN the Symbol_Resolution_Checker encounters a method invocation on a local variable or lambda parameter WHOSE TYPE CANNOT BE STATICALLY INFERRED, THE Symbol_Resolution_Checker SHALL treat the invocation as resolved and log the uninferred case at DEBUG level.
6. IF a method invocation cannot be resolved against its known-type contract, THEN THE Symbol_Resolution_Checker SHALL create an Unresolved_Symbol_Issue with the qualifier, method name, and the set of valid methods for that qualifier.

### Requirement 6: Generate Specific Corrective Hints

**User Story:** As a conversion pipeline operator, I want each unresolved symbol issue to include a specific hint suggesting the closest valid alternative, so that the Phase-2 correction prompt can guide the LLM toward a correct fix.

#### Acceptance Criteria

1. WHEN an Unresolved_Symbol_Issue is created, THE Symbol_Resolution_Checker SHALL compute similarity candidates using the existing `_find_similar_methods` helper in `ground_truth_registry.py` (reused, not reimplemented).
2. THE similarity computation SHALL return at most 5 candidates, ranked by similarity score, with a minimum similarity threshold of 0.5.
3. WHEN an Unresolved_Symbol_Issue is created for a field reference, THE hint SHALL include the list of available fields from the Resolution_Context and identify the closest match.
4. WHEN an Unresolved_Symbol_Issue is created for a ctx method call, THE hint SHALL include the closest matching valid ctx method name from the Ground_Truth_Registry.
5. WHEN an Unresolved_Symbol_Issue is created for a static member reference, THE hint SHALL include the list of valid static members for the referenced type.
6. THE Symbol_Resolution_Checker SHALL format each hint as a multi-line string containing: the issue description, the scopes searched with their contents, and a suggested correction.

### Requirement 7: Wire Symbol Resolution Check into Validate Code

**User Story:** As a conversion pipeline operator, I want the symbol resolution check integrated into the existing validation pipeline, so that it runs automatically during Phase-2 self-correction without requiring separate invocation.

#### Acceptance Criteria

1. THE Two_Phase_Generator SHALL accept a Resolution_Context as an optional constructor parameter.
2. WHEN `_validate_code()` runs and a Resolution_Context is available, THE Two_Phase_Generator SHALL invoke the Symbol_Resolution_Checker and append any Unresolved_Symbol_Issue items to the issues list.
3. IF no Resolution_Context is provided to the Two_Phase_Generator, THEN THE Two_Phase_Generator SHALL skip the symbol resolution check and log a debug message.
4. THE symbol resolution check SHALL execute as the FINAL check in `_validate_code()`, after all existing checks complete. (Rationale: it is the most expensive and most sensitive to false positives; running last ensures cheaper checks filter first.)

### Requirement 8: Extend Correction Prompt with Unresolved Symbols Section

**User Story:** As a conversion pipeline operator, I want the Phase-2 correction prompt to include a dedicated section for unresolved symbol issues with their hints, so that the LLM receives targeted guidance for fixing hallucinated references.

#### Acceptance Criteria

1. WHEN the Two_Phase_Generator builds a correction prompt and unresolved symbol issues are present, THE Two_Phase_Generator SHALL include an "UNRESOLVED SYMBOLS" section in the prompt containing each issue description and its corrective hint.
2. THE "UNRESOLVED SYMBOLS" section SHALL appear after the existing "ERRORS FOUND" section and before the "VALID METHODS" section in the correction prompt.
3. WHEN no unresolved symbol issues are present, THE Two_Phase_Generator SHALL omit the "UNRESOLVED SYMBOLS" section from the correction prompt.

### Requirement 9: Correction Loop Convergence on New Hallucinations

**User Story:** As a conversion pipeline operator, I want the correction loop to make forward progress even when the LLM introduces new hallucinations while fixing old ones, so that iteration does not oscillate indefinitely.

#### Acceptance Criteria

1. WHEN a correction iteration resolves some unresolved symbols but introduces new ones, THE Two_Phase_Generator SHALL treat this as progress and continue iterating up to the configured `max_iterations`, PROVIDED the total unresolved count is strictly decreasing.
2. IF the total unresolved count is not strictly decreasing across two consecutive iterations (i.e., stays the same or increases), THEN THE Two_Phase_Generator SHALL log an oscillation warning and exit the correction loop, leaving remaining issues for Gate D.
3. WHEN oscillation is detected, THE Two_Phase_Generator SHALL record both the resolved-then-reintroduced symbols and the net-new hallucinated symbols in the conversion report for triage.

### Requirement 10: Report Symbol Resolution Metrics

**User Story:** As a conversion pipeline operator, I want symbol resolution statistics recorded in the conversion report, so that I can track how often the LLM hallucinates symbols and whether the checker is reducing Gate D failures.

#### Acceptance Criteria

1. WHEN a program completes Gate B generation, THE Service_Generator SHALL record under a `gate_b_symbol_resolution` key in the conversion report: the total number of unresolved symbol issues detected across all methods, the number of issues resolved after Phase-2 correction iterations, the number of issues remaining after all iterations, and the `parse_failure_count`.
2. WHEN severity mode is `soft_fail` or `hard_fail`, THE metrics SHALL include a per-method breakdown listing each method name with its unresolved count before correction, after the final iteration, and the number of issues resolved.
3. WHEN severity mode is `warn`, THE per-method breakdown SHALL be recorded but marked as advisory (i.e., `mode: "warn"` included in the report) so operators can distinguish observational data from enforced data.

### Requirement 11: Gradual Enforcement via Severity Levels

**User Story:** As a conversion pipeline operator, I want the symbol resolution checker to support configurable severity levels, so that the feature can be rolled out gradually from warn-only to hard-fail.

#### Acceptance Criteria

1. THE Symbol_Resolution_Checker SHALL support three severity modes:
   - **warn**: All unresolved symbols are logged at WARNING level; no issues are added to the Validate_Code issues list; correction loop is not triggered by symbol-resolution issues.
   - **soft_fail**: Unresolved repository fields and unresolved ctx method calls ARE added to the issues list (triggering correction); all other unresolved symbols (locals, statics on unknown types) are logged at WARNING level but NOT added to the issues list.
   - **hard_fail**: All unresolved symbol issues are added to the issues list and trigger correction.
2. WHEN severity mode is `warn`, THE Symbol_Resolution_Checker SHALL still record all detected issues in the metrics report — observation without enforcement.
3. THE severity mode SHALL be configurable via `generation_config.yaml` under a `symbol_resolution` section with a `severity` key, defaulting to `warn`.
4. THE severity mode SHALL be overrideable via the environment variable `SYMBOL_RESOLUTION_SEVERITY` for operational testing.

### Requirement 12: Gate B.8 Interaction

**User Story:** As a conversion pipeline operator, I want the symbol resolution check to account for code modifications made by Gate_B_8_Sanitizers, so that the final code committed to disk has verified symbol resolution.

#### Acceptance Criteria

1. THE Symbol_Resolution_Checker SHALL run during `_validate_code()` which executes before Gate_B_8_Sanitizers.
2. WHEN Gate_B_8_Sanitizers modify code after Phase-2 completes, THE Service_Generator SHALL re-run the Symbol_Resolution_Checker on the post-B.8 code ONCE as a final advisory check, logging any newly-introduced unresolved symbols at WARNING level.
3. THE post-B.8 advisory check SHALL NOT trigger further correction iterations (Phase 2 is closed by that point) but SHALL be recorded in the metrics report under a `post_b8_symbol_drift` key for triage.

## Non-Functional Requirements

### NFR-1: Regression Catch Rate
On a regression corpus of 5 previously-failing programs (including ORDINV), the Symbol_Resolution_Checker SHALL catch at least 80% of symbol-resolution errors before Gate D, measured by comparing pre-Gate-D-error counts to baseline runs without the checker enabled.

### NFR-2: False Positive Rate
On a regression corpus of 10 previously-passing programs, the Symbol_Resolution_Checker in `hard_fail` mode SHALL produce a false-positive rate of no more than 2%, measured as (programs newly failing) / (programs previously passing).

### NFR-3: Performance Budget
Added latency per method SHALL be no more than 150ms at the 95th percentile, measured as the time from `_validate_code()` entry to exit with the checker enabled, compared to without.

### NFR-4: Memory Budget
Memory overhead of the Resolution_Context SHALL be no more than 5MB per program, measured by object graph size immediately after construction.

### NFR-5: Configuration-Driven Framework Methods
The list of framework ctx methods SHALL live in `config/framework_contract.yaml` (or equivalent) and SHALL be modifiable without source code changes. Changes to this file SHALL NOT require redeployment.

### NFR-6: Feature Flag Kill Switch
The symbol resolution check SHALL be disableable via `generation_config.yaml` under `symbol_resolution.enabled` (default `true`). When `false`, the entire check is skipped even if a ResolutionContext is provided. This serves as the production rollback escape hatch — no code change needed to disable, just a config flip.

## Out of Scope

The following are explicitly not part of this feature and SHALL be addressed by separate work:

1. Full Java type inference across all expression positions (only the narrow cases in R5.4 are supported).
2. Cross-method symbol resolution (each method is checked in isolation).
3. Generic type parameter resolution beyond the simple `Optional<X>` and `Collection<X>` cases listed in R5.4.
4. Reflection-based method calls (`Method.invoke()` and friends) — treated as resolved without verification.
5. Annotation-processed methods that exist at runtime but not in source (Lombok `@Data` getters — these are already surfaced via Ground_Truth_Registry which understands Lombok).

## Rollout Plan

1. **Week 1**: Implement checker + ResolutionContext builder. Deploy in `warn` mode. Collect metrics on a random sample of 20 programs.
2. **Week 2**: Review metrics. Tune Standard_Classes_Allowlist and framework contract based on observed false positives. Fix any parser regressions.
3. **Week 3**: Promote to `soft_fail` mode. Monitor Gate D healing iteration count — expect 20–40% reduction.
4. **Week 4**: Promote to `hard_fail` mode for all new conversion runs. Existing in-flight conversions continue in soft_fail.

## Open Design Questions

1. Should the checker be invoked on the Phase-1 output (before any correction) or only on iteration-N output? Current spec says both implicitly (via `_validate_code` being called at the start of each iteration). Confirm this is desired.
2. How does the checker interact with the existing `reviewer_agent` validation path (Gate B.2 Reviewer Agent)? Does symbol resolution run there too, or only in the TwoPhaseGenerator path? Decision needed before implementation.
3. For programs where the Ground_Truth_Registry is unavailable (R1.4 degraded mode), should severity automatically drop to `warn` regardless of configured mode? Recommended yes, but needs sign-off.

---

**Document Owner**: Architecture / Conversion Engine team
**Implementation Owner**: TBD
**Review Status**: Ready for review