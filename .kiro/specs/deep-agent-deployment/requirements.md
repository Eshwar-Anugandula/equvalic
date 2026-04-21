# Requirements Document — Deep Agent Deployment
## COBOL-to-Java Conversion Engine

**Version:** 1.2  
**Date:** March 2026  
**Status:** Validated  
**Changelog from v1.1:**

- Fix 9 (Significant): AC 2.2 — SYNTAX_ERROR designated as the explicit catch-all
  for any `javac` error not matching the six specific patterns; Pattern column added
  to the classification table so implementers can match errors by compiler message
  text rather than judgment; evaluation order rule added (specific types first,
  SYNTAX_ERROR last); examples of catch-all errors listed (missing return statement,
  unreachable statement, illegal start of expression, etc.)

**Changelog from v1.0→v1.1:**
- Fix 1 (Critical): AC 1.2–1.4 — Tier classification rewritten as priority-ordered,
  mutually exclusive, exhaustive rules; eliminated unclassified-program gap and
  STANDARD/COMPLEX overlap caused by incorrect OR condition
- Fix 2 (Critical): AC 3.6 — "six tools" corrected to "seven tools"
- Fix 3 (Critical): AC 2.2 — Generic UNDECLARED_VARIABLE replaced with the seven
  Gate B–specific error types and their designated correction strategies
- Fix 4 (Significant): AC 2.5 — SIMPLE tier compile timeout (5,000ms) added
- Fix 5 (Significant): AC 3.0 (new) — Snapshot creation timing specified before
  any act step in each iteration
- Fix 6 (Significant): AC 5.9 (new) — Graceful fallback for malformed JSON
  response from Documentation Agent
- Fix 7 (Minor): AC 8.4 — stub_budget added to gate_b_agent configuration section
- Fix 8 (Minor): AC 7.7 — JavaAstService thread-safety requirement clarified:
  shared language definition, one parser instance per worker thread

---

## Introduction

This document specifies the requirements for five deep agents to be deployed into
the COBOL-to-Java conversion engine pipeline. The agents target three quality
dimensions: functional accuracy (semantic correctness), idiomatic accuracy (Spring
Boot Java 17 patterns), and readability (business rule documentation). The current
architecture produces code that compiles reliably but has gaps in semantic
correctness (~85–90%), idiomatic quality (~50–60%), and readability (~60–65%).
These five agents close those gaps while maintaining or improving pipeline
throughput.

The agents are: (1) Gate B Deep Agent — compiler-feedback loop replacing the
static Reviewer Agent, (2) Gate D Deep Agent — observe→plan→act loop replacing
the 4-phase LLM Governor, (3) Idiomatic Refactoring Agent — deterministic
AST-based transformations at zero LLM cost, (4) Business Rule Documentation Agent
— async enrichment of blueprints with Javadoc plans and naming hints, and (5)
Cross-Program Consistency Agent — post-wave cohort-scoped consistency enforcement.

---

## Glossary

- **Gate_B_Deep_Agent**: Compiler-feedback loop agent at Phase 5 B.2 that runs
  real `javac` compilation, classifies errors, generates targeted correction
  prompts, and recompiles. Replaces the static Reviewer Agent.
- **Gate_D_Deep_Agent**: Tool-equipped observe→plan→act loop agent at Phase 9
  that cross-references COBOL IR ground truth for semantic correctness. Replaces
  the 4-phase LLM Governor.
- **Idiomatic_Agent**: Deterministic AST-based refactoring agent at Phase 5.5
  that applies seven transformations (T1–T7) to convert COBOL-literal Java into
  idiomatic Spring Boot Java 17 patterns. Zero LLM cost.
- **Documentation_Agent**: Async agent at Phase 4.5 that enriches blueprints with
  method-level Javadoc plans, naming hints, and inline comment anchors before B.1
  generation.
- **Consistency_Agent**: Post-wave agent that scans sub-wave cohorts for field
  naming, business rule, transaction boundary, and error handling inconsistencies
  across programs sharing entities or copybooks.
- **Conversion_Engine**: The main COBOL-to-Java conversion pipeline
  (`core/generator.py`) that orchestrates Phases 0–9 and all gates.
- **JavaAstService**: Existing tree-sitter-based Java AST parsing and mutation
  service shared across Gate C, Gate D, and the Idiomatic Agent. The tree-sitter
  language definition is shared; one parser instance per worker thread is required
  for thread safety.
- **PostCompilationHealingModule**: Existing module with 18+ specialized
  deterministic healers for mechanical compilation errors (missing imports,
  duplicate variables, etc.).
- **EnhancedVariableRegistry**: Registry providing authoritative Java type mappings
  for COBOL field names, constructed from IR.json during engine initialization.
- **Complexity_Tier**: Classification of a COBOL program as SIMPLE, STANDARD, or
  COMPLEX, computed from the IR before generation using a priority-ordered
  evaluation: COMPLEX is evaluated first (cyclomatic complexity > 15 OR paragraph
  count > 100), then SIMPLE (complexity < 5 AND paragraphs < 20 AND not COMPLEX),
  then STANDARD (all remaining). See Requirement 1 for the full specification.
- **Cohort**: A group of programs sharing at least one JPA entity, shared copybook,
  or dependency edge in `wave_plan.json`. The unit of analysis for the Consistency
  Agent.
- **MethodCompileCache**: Data structure tracking which methods have passed `javac`
  and excluding them from subsequent recompilation cycles.
- **DocumentationPlan**: Structured output of the Documentation Agent containing
  method Javadoc, inline comments, and naming hints per program.
- **IdiomaticTransformation**: Protocol interface for AST-based transformations
  that parse source into a tree-sitter AST, mutate relevant nodes, and return
  updated source.
- **BatchConversionOrchestrator**: Existing orchestrator using ThreadPoolExecutor
  with 1–16 workers for parallel program conversion within a wave.
- **Self_Learning_Bypass**: Mechanism that skips B.1 generation and the Gate B
  Deep Agent entirely when a program's self-learning pattern score is >= 0.6.
- **CompileResult**: Structured result from `javac` or `mvn compile` containing
  file path, line number, error type, and error message for each compilation error.

---

## Requirements

### Requirement 1: Complexity Tiering and Self-Learning Bypass

**User Story:** As a conversion engineer, I want every program to be classified
into a complexity tier before agent execution, so that agent depth is proportional
to program complexity and simple programs are not over-processed.

#### Acceptance Criteria

1. WHEN a program enters Phase 5, THE Conversion_Engine SHALL compute the
   Complexity_Tier (SIMPLE, STANDARD, or COMPLEX) from the IR using cyclomatic
   complexity and paragraph count.

2. THE Conversion_Engine SHALL evaluate the Complexity_Tier using the following
   priority-ordered, mutually exclusive, exhaustive rules applied in this sequence:

   **Step 1 — COMPLEX (evaluated first):**
   THE Conversion_Engine SHALL classify a program as COMPLEX if its cyclomatic
   complexity exceeds 15 OR its paragraph count exceeds 100. A program matching
   either condition is COMPLEX regardless of the other metric.

   **Step 2 — SIMPLE (evaluated only if not COMPLEX):**
   THE Conversion_Engine SHALL classify a program as SIMPLE if it was not
   classified as COMPLEX AND its cyclomatic complexity is below 5 AND its
   paragraph count is below 20. Both conditions must be satisfied.

   **Step 3 — STANDARD (all remaining):**
   THE Conversion_Engine SHALL classify all programs not classified as COMPLEX
   or SIMPLE as STANDARD. This tier is the catch-all for programs in the middle
   range and requires no additional condition check.

   > Rationale: Evaluating COMPLEX first and STANDARD last ensures every program
   > lands in exactly one tier. The OR in the COMPLEX rule correctly captures that
   > either dimension alone (very high complexity, or very many paragraphs) is
   > sufficient to warrant full-depth agent processing and extended timeouts.

3. WHEN a program's self-learning pattern score is >= 0.6, THE Conversion_Engine
   SHALL use the cached pattern and skip B.1 generation and the Gate_B_Deep_Agent
   entirely.

4. THE Conversion_Engine SHALL pass the computed Complexity_Tier to all five
   agents so each agent can adjust its behaviour per tier.

---

### Requirement 2: Gate B Deep Agent — Compiler-Feedback Loop

**User Story:** As a conversion engineer, I want the Gate B agent to run real
`javac` compilation against generated service classes and use actual compiler
errors to drive targeted corrections, so that every method exiting Gate B either
compiles cleanly or is safely stubbed.

#### Acceptance Criteria

1. WHEN B.1 assembles a complete service class, THE Gate_B_Deep_Agent SHALL run
   `javac` against the service file using Phase 2–4 compiled classes and stub
   repository interfaces as the classpath.

2. WHEN `javac` reports compilation errors, THE Gate_B_Deep_Agent SHALL classify
   each error using the following seven types, and SHALL apply the designated
   correction strategy for each:

   | Error Type | Pattern | Correction Strategy |
   |---|---|---|
   | WRONG_ENTITY_GETTER | `cannot find symbol` on a method call whose receiver is a `@Entity` class | Inject the actual entity field list into the correction prompt so the LLM uses the correct getter name |
   | WRONG_CTX_GETTER | `cannot find symbol` on a method call whose receiver is a `ProgramContext` DTO | Inject a reminder of the ctx.getXxx()/setXxx() contract into the correction prompt |
   | TYPE_MISMATCH | `incompatible types` or `method not applicable` | Inject the FIELD_TYPES authority for the specific field from the EnhancedVariableRegistry |
   | MISSING_IMPORT | `cannot find symbol` on a class name (not a method call) | Handle deterministically via B.8 without making an LLM call |
   | WRONG_SIGNATURE | `method does not override` or `method not applicable` on a declared `@Override` method | Inject the correct method signature from the blueprint into the correction prompt |
   | SCOPE_ERROR | `variable X might not have been initialized` | Move the variable declaration before the enclosing try block |
   | SYNTAX_ERROR | **Catch-all** — any `javac` error that does not match the specific patterns above, including but not limited to: `missing return statement`, `unreachable statement`, `';' expected`, `illegal start of expression`, `reached end of file while parsing` | Re-generate the failing method from COBOL IR ground truth |

   IF a `javac` error does not match the specific patterns for
   WRONG_ENTITY_GETTER, WRONG_CTX_GETTER, TYPE_MISMATCH, MISSING_IMPORT,
   WRONG_SIGNATURE, or SCOPE_ERROR, THE Gate_B_Deep_Agent SHALL classify it as
   SYNTAX_ERROR and apply the catch-all strategy: re-generate the failing method
   from COBOL IR ground truth. SYNTAX_ERROR is the exhaustive default; no `javac`
   error may go unclassified.

   THE Gate_B_Deep_Agent SHALL evaluate error types in the order listed in the
   table above — SYNTAX_ERROR last — so that specific patterns are matched before
   the catch-all is applied.

   THE Gate_B_Deep_Agent SHALL generate a targeted correction prompt per failing
   method based on the classified error type. Each specific error type maps to
   exactly one targeted strategy; the agent SHALL NOT use a generic correction
   prompt in place of a specific strategy when a specific pattern matches.

3. WHEN a correction is applied, THE Gate_B_Deep_Agent SHALL recompile the patched
   file to verify the fix resolved the error.

4. IF the same error appears twice on the same method across iterations, THEN THE
   Gate_B_Deep_Agent SHALL stub the failing method with `UnsupportedOperationException`
   and continue to the next method.

5. WHILE the Complexity_Tier is SIMPLE, THE Gate_B_Deep_Agent SHALL perform a
   single compile check with a compile timeout of 5,000ms, with no correction loop,
   and stub any failing methods immediately.

6. WHILE the Complexity_Tier is STANDARD, THE Gate_B_Deep_Agent SHALL allow up to
   3 correction iterations with a compile timeout of 10,000ms.

7. WHILE the Complexity_Tier is COMPLEX, THE Gate_B_Deep_Agent SHALL allow up to
   3 correction iterations with a compile timeout of 20,000ms.

8. WHEN iteration 2 or later begins, THE Gate_B_Deep_Agent SHALL use incremental
   compilation (single changed file only) instead of full module compilation.

9. WHILE the service class contains more than 200 methods, THE Gate_B_Deep_Agent
   SHALL use the MethodCompileCache to track methods that have passed `javac` and
   exclude them from subsequent recompilation cycles.

10. WHEN a method passes `javac` in any iteration, THE MethodCompileCache SHALL
    mark the method as clean and THE Gate_B_Deep_Agent SHALL exclude the clean
    method from all subsequent compile cycles.

---

### Requirement 3: Gate D Deep Agent — Semantic Healing with IR Ground Truth

**User Story:** As a conversion engineer, I want the Gate D agent to
cross-reference COBOL IR ground truth when fixing semantic errors, so that the
generated Java code preserves the original COBOL business logic rather than just
patching compilation symptoms.

#### Acceptance Criteria

1. WHEN each observe→plan→act iteration begins, THE Gate_D_Deep_Agent SHALL
   snapshot the current state of every file in the project that may be modified
   in that iteration, before any act step executes, so that `rollback_file` can
   restore each file to its state at the start of that specific iteration and not
   to any earlier state.

   > Rationale: Snapshots must be taken per-iteration, not once at agent startup.
   > If an agent takes the snapshot once at startup and makes multiple ACT steps
   > before recompiling, a rollback would restore the original B.1 output rather
   > than the last known-good state, discarding all successfully applied fixes.

2. THE Gate_D_Deep_Agent SHALL implement an observe→plan→act loop: observe (run
   `mvn compile`, parse structured error list), plan (classify error,
   cross-reference IR), act (apply fix or regenerate method).

3. WHEN a compilation error is classified as mechanical (MISSING_IMPORT,
   DUPLICATE_VARIABLE, or other deterministic pattern), THE Gate_D_Deep_Agent
   SHALL delegate to the PostCompilationHealingModule via the
   `apply_deterministic_healer` tool without making an LLM call.

4. WHEN a compilation error is classified as semantic (wrong business logic,
   missing CICS operation, wrong transaction boundary), THE Gate_D_Deep_Agent
   SHALL retrieve the original COBOL IR paragraph via the `read_ir_for_method`
   tool and regenerate the failing method with a targeted prompt including the
   exact error and IR ground truth.

5. WHEN regenerating a method from IR ground truth, THE Gate_D_Deep_Agent SHALL
   query the EnhancedVariableRegistry via the `query_variable_registry` tool for
   each field referenced in the IR statements and inject the authoritative Java
   type into the regeneration prompt.

6. IF the `query_variable_registry` tool returns None for a field name, THEN THE
   Gate_D_Deep_Agent SHALL preserve the existing type in the code rather than
   guessing a replacement.

7. THE Gate_D_Deep_Agent SHALL provide seven tools: `compile_module`,
   `read_java_file`, `write_java_file`, `rollback_file`, `read_ir_for_method`,
   `query_variable_registry`, and `apply_deterministic_healer`.

8. WHEN a fix introduces a new error, THE Gate_D_Deep_Agent SHALL rollback the
   file to its state at the start of the current iteration via the `rollback_file`
   tool.

9. IF the same error appears twice on the same method, THEN THE Gate_D_Deep_Agent
   SHALL create a stub class via PostCompilationHealingModule, flag the method for
   MANUAL_REVIEW, and continue to the next error.

10. THE Gate_D_Deep_Agent SHALL write patched files atomically (write to temp file,
    then rename) via the `write_java_file` tool.

---

### Requirement 4: Idiomatic Refactoring Agent — AST-Based Transformations

**User Story:** As a conversion engineer, I want a deterministic refactoring agent
that transforms COBOL-literal Java patterns into idiomatic Spring Boot Java 17
patterns using AST rewrites, so that the generated code reads like Java written by
a Java developer rather than COBOL translated word-for-word.

#### Acceptance Criteria

1. THE Idiomatic_Agent SHALL run after Gate B exits clean and before Gate C, at
   Phase 5.5 in the pipeline.

2. THE Idiomatic_Agent SHALL implement seven transformations:
   - **T1** — CobolMath → BigDecimal fluent API
   - **T2** — EVALUATE if/else chains → Java 17 switch expressions
   - **T3** — String flag comparisons → boolean extraction
   - **T4** — Repeated ctx.get/set → local variable extraction
   - **T5** — Flag-based PERFORM loops → while with clear conditions
   - **T6** — Optional isPresent/get → map/orElse chaining
   - **T7** — @Transactional scope tightening from class to method level

3. THE Idiomatic_Agent SHALL perform all structural transformations using
   tree-sitter ASTs via the shared JavaAstService instance, and SHALL NOT use
   regex on Java source text directly.

4. WHEN applying T1, THE Idiomatic_Agent SHALL replace only `CobolMath.add`,
   `CobolMath.subtract`, `CobolMath.multiply`, and `CobolMath.divide` calls with
   BigDecimal fluent equivalents, and SHALL preserve `CobolMath.divideRounded` and
   other ROUNDED variants unchanged.

5. WHEN applying T1 to nested CobolMath calls, THE Idiomatic_Agent SHALL process
   nodes depth-first (innermost first) so that inner calls are converted before
   outer calls, producing a fluent chain.

6. WHEN applying T2, THE Idiomatic_Agent SHALL verify the switch expression is
   exhaustive (has a default arm or covers all cases) before applying the
   transformation, and SHALL skip the transformation when exhaustiveness cannot be
   verified.

7. WHEN applying any transformation, THE Idiomatic_Agent SHALL compile the
   transformed source against the same classpath used by Gate B and SHALL discard
   the transformation (reverting to the pre-transformation source) when compilation
   fails.

8. THE Idiomatic_Agent SHALL apply transformations in the order: T4, T3, T1, T5,
   T2, T6, T7 — with pure readability transforms first and transforms requiring
   cross-checks last.

9. WHILE the Complexity_Tier is SIMPLE, THE Idiomatic_Agent SHALL apply only T4,
   T3, T1, and T5 (safe, high-confidence transforms).

10. WHILE the Complexity_Tier is COMPLEX, THE Idiomatic_Agent SHALL apply only T4,
    T3, and T1 (restricted set to reduce risk on large methods).

11. WHILE the service class contains more than 200 methods, THE Idiomatic_Agent
    SHALL apply each transformation in chunks of 20 methods, compiling after each
    chunk, and rolling back only the failing chunk when compilation fails.

12. WHEN a method's cyclomatic complexity exceeds the configured
    complexity_threshold (default 15), THE Idiomatic_Agent SHALL skip
    transformations T2, T6, and T7 for that method.

13. THE Idiomatic_Agent SHALL make zero LLM calls — all transformations are
    deterministic AST rewrites verified by the compiler.

14. THE Idiomatic_Agent SHALL return an IdiomaticRefactoringResult containing the
    final source, the list of transformations applied, and a compile_verified flag
    that is always True.

---

### Requirement 5: Business Rule Documentation Agent — Async Blueprint Enrichment

**User Story:** As a conversion engineer, I want business rule descriptions from
`program_summary.json` to flow into method-level Javadoc, inline comments, and
naming hints in the generated code, so that Java developers can understand the
business intent of each method without consulting external documentation.

#### Acceptance Criteria

1. THE Documentation_Agent SHALL run at Phase 4.5, after `BlueprintPlanner.plan()`
   completes and before B.1 generation begins.

2. THE Documentation_Agent SHALL produce a DocumentationPlan per program
   containing: class-level Javadoc, and for each method: a complete Javadoc block,
   inline comment anchors keyed by IR statement index, and naming hints mapping
   ctx getter names to suggested local variable names.

3. WHEN building method Javadoc, THE Documentation_Agent SHALL include the business
   rule description from `program_summary.json`, a `@param ctx` tag, and a
   `@throws CobolStopRunException` tag when the paragraph contains STOP RUN or
   CICS RETURN.

4. WHEN building naming hints, THE Documentation_Agent SHALL strip WS- and WS_
   prefixes from COBOL field names, convert to camelCase, and map each ctx getter
   to a meaningful local variable name.

5. WHEN building inline comments, THE Documentation_Agent SHALL generate one-line
   comments for major IR statement blocks (EXEC CICS, EVALUATE, PERFORM UNTIL)
   explaining the business step.

6. THE Documentation_Agent SHALL attach the DocumentationPlan to the blueprint so
   that the B.1 generation prompt includes method Javadoc, naming hints, and inline
   comment anchors.

7. THE Documentation_Agent SHALL execute asynchronously using a single batched LLM
   call per program that covers all methods, returning a Future that B.1 generation
   does not wait for.

8. WHEN B.1 reaches a paragraph before the Documentation_Agent Future resolves,
   THE Conversion_Engine SHALL generate that paragraph without documentation hints
   (graceful fallback).

9. WHEN the Documentation_Agent Future resolves with a response that cannot be
   parsed as valid JSON, THE Conversion_Engine SHALL treat the result as equivalent
   to an unresolved Future: generate all affected paragraphs without documentation
   hints, and log the parse failure with the program name and raw response for
   diagnostic purposes.

   > Rationale: A single batched call covering 50–100 methods will occasionally
   > produce partial or malformed JSON. Without this criterion, a parse exception
   > on the Future result propagates as an unhandled error in the worker thread,
   > silently dropping documentation for the entire program or, worse, crashing
   > the worker. The graceful fallback keeps the pipeline moving; the log entry
   > ensures the failure is visible.

10. WHILE the Complexity_Tier is COMPLEX, THE Documentation_Agent SHALL execute
    synchronously on the critical path (not async) because complex programs benefit
    most from intent context in the B.1 prompt.

11. THE Documentation_Agent SHALL use a single batched LLM prompt requesting a
    structured JSON response covering all methods, with temperature 0.2 and
    max_tokens 2000.

---

### Requirement 6: Cross-Program Consistency Agent — Post-Wave Cohort Scanning

**User Story:** As a conversion engineer, I want cross-program consistency
enforcement after each wave completes, so that programs sharing entities and
copybooks use consistent field naming, business rule implementations, transaction
boundaries, and error handling patterns.

#### Acceptance Criteria

1. THE Consistency_Agent SHALL run after Gate D completes for all programs in a
   wave, as a post-wave step in the BatchConversionOrchestrator.

2. THE Consistency_Agent SHALL group programs into cohorts based on shared JPA
   entities, shared copybooks (annotated via `is_shared_copybook`), and dependency
   edges in `wave_plan.json`, using connected component analysis on the sharing
   graph.

3. THE Consistency_Agent SHALL enforce a maximum cohort size of 30 programs
   (configurable via `max_cohort_size`), splitting larger cohorts by
   entity-sharing density.

4. THE Consistency_Agent SHALL skip singleton programs (cohort size < 2) because
   they have no peers to compare against.

5. THE Consistency_Agent SHALL NOT run on the full wave — the Consistency_Agent
   SHALL operate only on individual cohorts.

6. THE Consistency_Agent SHALL perform four scan phases per cohort: field naming
   scan (same COBOL field mapped to different Java names), shared business rule
   scan (paragraphs with >0.9 structural similarity but different method bodies),
   transaction boundary scan (programs writing to the same entity without
   consistent @Transactional), and error handling pattern scan (mixture of
   exception throws and error flag returns).

7. THE Consistency_Agent SHALL produce a `consistency_report.json` per wave
   listing all findings from all cohorts.

8. WHEN a fixable inconsistency is identified (field naming, error handling), THE
   Consistency_Agent SHALL generate targeted patch prompts and apply them to the
   relevant files.

9. WHEN applying patches that touch public method signatures, shared DTO fields,
   or shared entity field names, THE Consistency_Agent SHALL compile the entire
   module containing all cohort programs (`mvn compile -pl <module>`) rather than
   individual files, to catch cross-program API contract violations.

   > Rationale: A single-file compile after a shared-surface patch is dangerous.
   > If PROGRAM-A's method signature is renamed, a file-level compile of
   > PROGRAM-A alone will succeed even if PROGRAM-B (in the same cohort) calls
   > that method and is now broken. Module-level compile surfaces the breakage in
   > PROGRAM-B even though it was not patched.

10. WHEN applying patches that touch only local variables inside method bodies or
    add method-level annotations, THE Consistency_Agent SHALL use file-level
    `javac` compilation for verification.

11. IF a module-level or file-level compile fails after patching, THEN THE
    Consistency_Agent SHALL rollback ALL patched files in the patch set to their
    pre-patch snapshots, ensuring no partial rename is left across programs.

12. THE Consistency_Agent SHALL snapshot all files in a patch set before applying
    any patches, so rollback is always possible.

---

### Requirement 7: Pipeline Integration and Orchestration

**User Story:** As a conversion engineer, I want all five agents integrated into
the existing conversion pipeline without changing the parallelism model, so that
the agents slot into the existing ThreadPoolExecutor worker model and the post-wave
validation step.

#### Acceptance Criteria

1. THE Conversion_Engine SHALL integrate the Gate_B_Deep_Agent at Phase 5 B.2,
   replacing the static Reviewer Agent.

2. THE Conversion_Engine SHALL integrate the Idiomatic_Agent at Phase 5.5, after
   Gate B exits clean and before Gate C.

3. THE Conversion_Engine SHALL integrate the Documentation_Agent at Phase 4.5,
   after BlueprintPlanner.plan() completes.

4. THE Conversion_Engine SHALL integrate the Gate_D_Deep_Agent at Phase 9,
   replacing the 4-phase LLM Governor.

5. THE Conversion_Engine SHALL integrate the Consistency_Agent as a post-wave step
   in the BatchConversionOrchestrator, after all per-program workers complete.

6. THE Conversion_Engine SHALL ensure per-program agents (Gate B, Idiomatic,
   Documentation, Gate D) run within each worker's thread with no cross-worker
   synchronization required.

7. THE Conversion_Engine SHALL share the tree-sitter language definition object
   (the compiled grammar artifact) across all worker threads, and SHALL initialize
   one JavaAstService parser instance per worker thread rather than sharing a
   single parser instance across threads, to ensure thread-safe AST parsing under
   the 1–16 worker ThreadPoolExecutor model.

   > Rationale: Tree-sitter parser instances are not thread-safe. Multiple workers
   > calling parse on the same Parser object concurrently corrupt internal parser
   > state, producing incorrect ASTs or crashes. The compiled language definition
   > (the `.so` grammar artifact) is immutable and safe to share; only the mutable
   > Parser object must be per-thread.

8. THE Conversion_Engine SHALL share the EnhancedVariableRegistry instance between
   B.1 generation and the Gate_D_Deep_Agent's `query_variable_registry` tool.

9. THE Conversion_Engine SHALL generate stub repositories once per wave (not per
   program) and share the compiled stub `.class` files across all workers via a
   shared temp directory.

10. WHEN Docker is available and `javac` is not on the PATH, THE Conversion_Engine
    SHALL use the existing `docker_maven.py` fallback for all compilation
    operations across all agents.

---

### Requirement 8: Configuration and Feature Gating

**User Story:** As a conversion engineer, I want each agent to be independently
configurable and disableable via `generation_config.yaml`, so that I can deploy
agents incrementally and tune their behaviour per environment.

#### Acceptance Criteria

1. THE Conversion_Engine SHALL support an `idiomatic_agent` configuration section
   in `generation_config.yaml` with toggles for each transformation (T1–T7),
   complexity_threshold, compile_timeout_ms, large_file_threshold, and chunk_size.

2. THE Conversion_Engine SHALL support a `consistency_agent` configuration section
   with max_cohort_size, min_cohort_size, per-scan-phase toggles, apply_patches
   toggle, and compile_timeout_ms.

3. WHEN an agent's `enabled` flag is set to false in configuration, THE
   Conversion_Engine SHALL skip that agent entirely and pass the input unchanged to
   the next pipeline stage.

4. THE Conversion_Engine SHALL support a `gate_b_agent` configuration section with
   the following keys:
   - Per-tier MAX_ITERATIONS overrides (simple_max_iterations, standard_max_iterations,
     complex_max_iterations)
   - Per-tier compile timeout overrides (simple_compile_timeout_ms,
     standard_compile_timeout_ms, complex_compile_timeout_ms)
   - `stub_budget` (default: 3) — the maximum number of methods in a single service
     class that may be replaced with `UnsupportedOperationException` stubs before
     the program is flagged for STOP_SHIP review. When the count of stubbed methods
     reaches stub_budget, the program is immediately forwarded to the stop-ship
     scanner without waiting for further Gate B iterations.

5. THE Conversion_Engine SHALL support a `gate_d_agent` configuration section with
   max_iterations budget and tool enablement flags.

6. THE Conversion_Engine SHALL support a `documentation_agent` configuration
   section with async/sync mode toggle and LLM parameters (temperature, max_tokens).