# Conversion Engine — High-Level Design (HLD)

**Version:** 4.0  
**Date:** April 11, 2026  
**Engine:** COBOL-to-Java Conversion Engine (Port 8001)  
**Root:** `code-converter-cobol-java/backend_conversion_engine/`  
**Aligned to:** HLD v7.0 Specification

---

## 1. System Overview

The Conversion Engine transforms COBOL programs into production-ready Java 17 + Spring Boot 3.x multi-module Maven projects. It consumes analysis artifacts (IR, manifests, summaries, wave plans) produced by the Analysis Engine and generates complete, compilable Java code through a 9-phase pipeline combining deterministic Jinja2 templates for structural code and LLM calls for business logic translation.

The engine implements a four-gate quality model (Gate A through Gate D), wave-based batch conversion with dependency ordering, a pluggable dialect architecture (CICS, DB2, JCL, IMS), a self-learning pattern system with SQLite-backed storage, deterministic seed generation for CICS/COMPUTE paragraphs, deep agent deployment (5 specialized agents), exception taxonomy mapping, and defense-in-depth error prevention across 8 independent layers.

```
┌──────────────────────────────────────────────────────────────────────────┐
│                      CONVERSION ENGINE (Port 8001)                       │
├──────────────────────────────────────────────────────────────────────────┤
│                                                                          │
│  ┌──────────────┐   ┌──────────────┐   ┌──────────────┐                │
│  │  Analysis     │   │  Conversion  │   │  Spring Boot │                │
│  │  Artifacts    │──►│  Pipeline    │──►│  Maven       │                │
│  │  (IR, Manifest│   │  (9 Phases + │   │  Project     │                │
│  │   Wave Plan)  │   │   4 Gates)   │   │  (Java 17)   │                │
│  └──────────────┘   └──────────────┘   └──────────────┘                │
│                                                                          │
│  ┌──────────────────────────────────────────────────────────────────┐   │
│  │                    Four-Gate Quality Pipeline                      │   │
│  │  Gate A         Gate B              Gate C         Gate D         │   │
│  │  Template  →  Seed+B.1→B.2→B.3→    7-Pass    → Deep Agent       │   │
│  │  Generation   B.7→B.8→Phase 5.5   Structural    OPA Loop        │   │
│  └──────────────────────────────────────────────────────────────────┘   │
│                                                                          │
│  ┌──────────────────────────────────────────────────────────────────┐   │
│  │  Dialect Plugins: CICS │ DB2 │ JCL │ IMS (placeholder)          │   │
│  │  Self-Learning: 32-dim vectors │ SQLite │ Pattern Lifecycle      │   │
│  │  Deterministic Seeds: CICS→JPA │ COMPUTE→CobolMath │ Seed Cache │   │
│  │  Deep Agents: Gate B │ Gate D │ Idiomatic │ Documentation │      │   │
│  │               Consistency                                         │   │
│  │  Exception Taxonomy: SQLCODE→Java │ CICS RESP→Java │ Hierarchy  │   │
│  │  LLM Providers: OpenAI │ Azure OpenAI │ AWS Bedrock              │   │
│  └──────────────────────────────────────────────────────────────────┘   │
└──────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Architecture Principles

- **Ground truth from IR**: `IR.json` is the authoritative source for all code generation decisions
- **Hybrid generation**: Templates for structural code (POMs, configs, DTOs) + LLM for business logic (services)
- **Deterministic seed injection**: CICS and COMPUTE paragraphs receive a known-good reference implementation before LLM generation, reducing hallucination and compilation errors
- **Four-gate quality model**: Gate A (deterministic templates), Gate B (seed + LLM + 5 sub-gates + idiomatic refactoring), Gate C (light Phase 8 pass + full compile-driven engine in `gate_c/`, usually via Gate D integration), Gate D (deep agent OPA loop with 4-phase governor)
- **Deep agent deployment**: 5 specialized agents (Gate B, Gate D, Idiomatic, Documentation, Consistency) with complexity-tier-aware configuration
- **Exception taxonomy**: Hierarchical COBOL exception mapping (SQLCODE→Java, CICS RESP→Java) with anti-pattern detection
- **Defense-in-depth**: 8 independent error prevention layers targeting 100% compilation success
- **Self-learning**: Pattern library captures successful conversion patterns for reuse via cosine similarity matching
- **Wave-aware batch processing**: Converts programs in dependency-ordered waves with file-lock coordination and BLOCKED cascade
- **Pluggable dialect architecture**: CICS, DB2, JCL, and IMS plugins through a standard interface with 7 capability flags
- **Two-tier error handling**: Required layers halt on failure; optional layers degrade gracefully
- **Startup validation**: Ordered checks before any conversion work begins

### 2.1 Cross-artifact enrichment (2026)

| Concern | Source | Module / behavior |
|--------|--------|-------------------|
| **IR semantic tags** | `shared/semantic_tags.py` | After IR load: `enrich_ir_fields_inplace`; EVR `apply_semantic_tags_from_ir` in service generation. |
| **Stage 6.8 consolidation** | `analysis/unified/consolidation_rules.json` | `shared/consolidation_rules.apply_consolidation_rules_to_ir` after inference. |
| **Stage 6.9 duplicate logic** | `analysis/unified/shared_util_candidates.json` | Loaded; clusters logged (advisory — no automatic shared Util codegen). |
| **Planning phase** | `generation.planning_phase` | Optional LLM: `planning/planning_phase.md` + JSON before service generation. |
| **Scaffold dry-run** | `run_conversion(..., dry_run_scaffold=True)` or `POST /scaffold-preview` | `java_scaffold_preview.json` only (FQNs + collisions). |

---

## 3. Nine-Phase Pipeline

Each phase has a strict dependency on prior phases completing successfully. No phase may execute out of order.

| Phase | Name | Gate | Key Outputs |
|-------|------|------|-------------|
| 0 | IR Dedup + Shared Copybook Detection | Pre-Gate A | Deduplicated IR, `source_copybook` annotations, shared copybook list, complexity tier classification |
| 1 | Maven Project Structure | Gate A | Parent POM, main-module, shared-module, util-module POMs |
| 2 | Exception Hierarchy + Utilities | Gate A | `CobolMath.java`, `CobolFileException` hierarchy, exception taxonomy classes |
| 3 | DTOs, Contexts, Shared Copybook Classes | Gate A | ProgramContext DTOs, BMS DTOs, shared copybook DTOs |
| 4 | JPA Entities | Gate A | `@Entity` classes from FILE SECTION + DB2 DDL |
| 4.5 | Blueprint Architecture Planning | Gate A.5 | Per-program blueprint JSON (entities, services, CICS metadata, consolidation) |
| 5 | Services — LLM Business Logic | Gate B | Service classes via Seed→B.1→B.2→B.3→B.7→B.8→Phase 5.5 pipeline |
| 6 | Spring Data JPA Repositories | Gate A | `JpaRepository` interfaces with three-tier SQL strategy |
| 7 | Configuration, Batch Jobs, JCL Runners | Gate A | `MainApplication.java`, `application.yml`, `BatchConfiguration.java`, JCL runners |
| 8 | Type Consistency — Gate C | Gate C | Repaired Java source (7 structural passes + convergence loop) |
| 9 | Compilation + Semantic Healing — Gate D | Gate D | Compilable Java + `compilation.log` |
| Post | Testing — Gate E | Gate E | `testing_report.json` (generated JUnit tests + Maven test execution) |

```
Phase 0 → Phase 1 → Phase 2 → Phase 3 → Phase 4 → Phase 4.5 → Phase 5 → Phase 6 → Phase 7 → Phase 8 → Phase 9 → Post
IR Dedup   Maven     Except    DTOs      Entities  Blueprint   Services  Repos     Config    Gate C    Gate D    Gate E
+ Shared   Structure + Utils   + Shared            Planning    Seed+     + SQL     + Batch   7-Pass    Deep Agent Testing
Copybook             + Taxon   Copybooks                       Gate B              + JCL     Repair    OPA Loop
+ Tier                                                         + 5.5
```


### 3.1 Phase 0 — IR Deduplication and Shared Copybook Detection

Phase 0 collapses duplicate IR fragments across all programs in the current wave and detects shared copybooks using provenance maps from the `CopybookAwarePreprocessor`.

**SharedCopybookDetector** (`core/shared_copybook_detector.py`):
- Accepts `provenance_maps` (program -> {field -> copybook}) and `ir_programs` (program -> IR dict)
- Builds a copybook -> programs index from all provenance maps
- Identifies shared copybooks: any copybook referenced by 2+ programs
- Annotates IR fields with `source_copybook` and `is_shared_copybook` flags
- Returns `SharedCopybookResult` for use in Phase 3 shared DTO generation
- Gracefully skips if provenance maps are absent (logs warning)

> **CRITICAL:** `CopybookAwarePreprocessor` MUST run before ProLeap COPY statement inlining. ProLeap dissolves copybook boundaries, making all provenance maps empty if the order is reversed.

### 3.2 Phase 5 — Gate B Sub-Gate Pipeline

Phase 5 generates business logic services using deterministic seed injection + LLM with 7 sub-gates in strict order:

| Sub-Gate | Name | Mechanism | Fail Mode |
|----------|------|-----------|-----------|
| Seed | Deterministic Seed Generation | `DeterministicSeedGenerator` produces reference implementation for CICS/COMPUTE paragraphs; injected into LLM prompt as `reference_implementation` section | Optional -- disabled by config flag; graceful fallback to LLM-from-scratch |
| B.1 | LLM Generation | LLMClient + FIELD_TYPES instruction from Variable Registry + optional seed reference + ProgramContext ownership constraint (Rule 14) | `LLMProviderError` raised |
| B.1.1 | ProgramContext Type Alignment | Deterministic regex scan: rejects services referencing foreign `*ProgramContext` types; coerces to correct type via `_coerce_service_program_context_type` | Auto-coercion -- no LLM call |
| B.1.5 | Spec-Checker | IR vs Java drift detection + LLM repair | Max iterations -> continue |
| B.2 | Deep Agent | Compile→classify→correct loop with Maven; pre-flight validates ProgramContext files exist and no foreign context types (LLM regeneration on violation) | Max loops exceeded -> continue |
| B.3 | Regex Sanitization | try/except regex block | Silent fail -- logged only |
| B.5 | API Contract Validation | Deterministic check: verifies generated service methods match Blueprint's API surface (method names, entry-point existence, no duplicates) | Warnings logged -- never blocks pipeline |
| B.6 | Import Sanitizer | Deterministic: removes unused imports, adds missing ones based on code usage patterns | Silent fix -- logged only |
| B.7 | CobolMath Arity Fix | Balanced-paren scanning, flags only -- no code modification | Mismatch flagged for B.8 |
| B.8 | Guaranteed Validation | 5 critical sanitizers that always run | Never fails silently |

> **B.4 — Retired (no planned function)**
>
> B.4 was reserved in the original spec but never assigned a purpose. It has been retired.
> Sub-gate numbers are historical and reflect implementation order, not execution order.

**Deterministic Seed Integration:** Before B.1, the `DeterministicSeedGenerator` inspects each paragraph for CICS commands and COMPUTE statements. For CICS, it resolves repository/entity/finder method from the Blueprint and generates JPA code (14 commands supported). For COMPUTE, it traverses the `_ast_node` ANTLR expression tree and generates CobolMath call chains with correct scale/rounding from IR. The resulting snippet is injected into the LLM prompt as a `reference_implementation` section, and cached in the `Seed_Cache` (keyed by Java method name) for use by Gate B.2 during correction loops.

**Self-Learning Integration:** When the Self-Learning System finds a matching pattern with `combined_score >= 0.6`, Gate B.1 skips the LLM call and uses the matched pattern instead. After LLM generation, the COBOL paragraph and generated Java code are passed to the Self-Learning System for pattern capture.

### 3.2.1 Phase 5.5 — Idiomatic Refactoring Agent

Phase 5.5 runs inside Phase 5 after Gate B.8 (Guaranteed Validation) and before the service file is written. It applies deterministic AST-level transforms to make the generated Java code more idiomatic — zero LLM calls. Skipped when self-learning bypass is active (i.e., the service was generated from a cached pattern).

| Transform | ID | What It Does |
|-----------|----|-------------|
| CobolMath → BigDecimal | T1 | Replaces verbose `CobolMath.add/subtract/multiply/divide` chains with direct `BigDecimal` arithmetic where safe |
| EVALUATE → switch | T2 | Converts cascading if-else chains (from COBOL EVALUATE) into Java `switch` expressions |
| String Flag → boolean | T3 | Replaces `"Y"/"N"` string flag comparisons with `boolean` fields |
| Context → local variable | T4 | Inlines single-use `ProgramContext` field accesses into local variables |
| Flag PERFORM → while | T5 | Converts flag-controlled `do { ... } while(flag)` loops into idiomatic `while` loops |
| Optional chaining | T6 | Wraps nullable dereference chains in `Optional.ofNullable()` |
| @Transactional scope | T7 | Adds `@Transactional` annotations to methods containing multiple repository calls |

Each transform is applied independently. Transforms that would break compilation are rolled back. The agent is complexity-tier-aware — higher tiers enable more aggressive transforms.

**Config flag:** `config['generation']['idiomatic_agent']['enabled']` (default: False).

### 3.3 Phase 7 — Configuration, Batch Jobs, and JCL Runners

Phase 7 generates:
- `MainApplication.java` with `@SpringBootApplication`
- `application.yml` from program metadata (datasource, JPA config, server port)
- Spring Batch configuration for batch programs (detected via PERFORM...UNTIL)
- CICS transaction controllers for CICS-linked programs
- JCL job runners via the JCL dialect plugin (final wave only)

---

## 4. Four-Gate Quality Model

| Gate | Name | Mechanism | Success Rate |
|------|------|-----------|-------------|
| Gate A | Template Generation | Deterministic Jinja2 -- no LLM (Phases 0-4, 6-7) | 100% -- fully deterministic |
| Gate B | Logic Generation | Seed injection + LLM + 5 sub-gates Seed->B.1->B.2->B.3->B.7->B.8 (Phase 5) | 95-98% after sub-gates |
| Gate C | Type Consistency | Light Phase 8 pass + full `ensure_compilation_success` (configurable; default heavy path in Gate D integration) | 98-99% after Gate B |
| Gate D | Semantic Healing | LLM-assisted healing with 4-phase governor (Phase 9) | 99-100% overall |

### 4.1 Gate B — Deterministic Seed Generation

The `DeterministicSeedGenerator` produces structurally correct Java reference implementations from IR and Blueprint data without LLM involvement. It operates at two integration points:

**Gate B Seed Injection (pre-B.1):** For each paragraph containing CICS commands or COMPUTE statements, the generator produces a reference snippet that is injected into the LLM prompt. The LLM refines this known-good starting point instead of generating from scratch.

**Gate B.2 Correction Assist:** During compile-error healing, the `GateBDeepAgent` retrieves cached seed snippets from the `Seed_Cache` and appends them as "KNOWN-GOOD REFERENCE" to correction prompts for CICS-related methods.

**CICS Command Support Matrix (14 commands):**

| CICS Command | JPA Translation |
|-------------|----------------|
| READ | `repo.findByXxx(key)` -> Optional handling |
| WRITE | `repo.save(entity)` |
| REWRITE | `repo.findByXxx(key)` -> update -> `repo.save()` |
| DELETE | `repo.findByXxx(key)` -> `repo.delete()` |
| SEND / RECEIVE | Terminal I/O comment + logger |
| LINK | `this.linkedService.execute(commarea)` |
| XCTL | `this.linkedService.execute(commarea)` + return |
| SYNCPOINT | Comment (Spring @Transactional) |
| ROLLBACK | `throw new CobolCicsGenericException(...)` |
| RETURN | `return;` |
| STARTBR / READNEXT / ENDBR | Browse cursor comments (JPA query lifecycle) |

**COMPUTE Translation:** Traverses `_ast_node` ANTLR expression trees to produce CobolMath call chains (`add`, `subtract`, `multiply`, `divide`) with `setScale()` applied to the ROOT expression only. Scale and rounding mode are read from IR (Authoritative Type Resolution), not parsed from PIC clauses.

**Seed_Cache:** Keyed by Java method name (from Blueprint), not raw COBOL paragraph name. Cleared per program. Passed explicitly from `ServiceGenerator` to `GateBDeepAgent` constructor.

**Config flag:** `config['generation']['deterministic_seed']['enabled']` (default: False).

### 4.2 Gate C — 7-Pass Structural Repair Pipeline

Gate C executes 7 ordered structural repair passes after all code generation phases complete:

| Pass | Name | Method | Purpose |
|------|------|--------|---------|
| 0 | AST Garbage Removal | `_remove_garbage_via_ast()` | Remove tree-sitter ERROR nodes |
| 0a | Block Comment Closure | `_close_unclosed_block_comments()` | Close unclosed `/* ... */` |
| 0b | Bare Semicolons | `_remove_bare_semicolons_and_orphaned_annotations()` | Remove orphaned `;` and `@` |
| 0c | Truncated Duplicates | `_remove_truncated_duplicates()` | Remove duplicate lines with 35-keyword ambiguous lead token guard |
| 0d | Multiline Truncated | `_remove_multiline_truncated_blocks()` | Remove multiline truncated blocks |
| 1 | FIXME Javadoc | `_unwrap_fixme_javadoc()` | Unwrap FIXME javadoc comments |
| 2 | Missing Braces | `_insert_missing_method_braces()` | Insert missing method braces with depth tracking |
| 3 | Excess Braces | `_fix_excess_closing_braces()` | Fix excess closing braces |

The convergence loop runs up to 20 iterations with oscillation detection, rollback-on-regression, and LLM root cause analysis when stagnation is detected.

### 4.3 Gate D — 9-Component Semantic Healing

Gate D implements 9 components for LLM-assisted semantic healing after Gate C:

| # | Component | Purpose |
|---|-----------|---------|
| 1 | Error-to-Action Mapping | Routes each error type to the correct healer |
| 2 | Multi-Iteration Convergence | Circuit breaker -- aborts when same error appears twice |
| 3 | Contextual Fix Injection | Applies targeted healing with program-specific context |
| 4 | Semantic Validation | Verifies fix correctness after application |
| 5 | LLM Error Resolver | LLM-powered root cause analysis for complex errors |
| 6 | Semantic Logic Healer | Fixes math and logic operation errors |
| 7 | LLM Field Discovery | Resolves undeclared variables by discovering their correct type |
| 8 | LLM Governor | 4-phase budget control (see below) |
| 9 | Post-Healing AST Cleanup | tree-sitter garbage removal after each LLM healing step |

**LLM Governor 4-Phase Budget:**

| Phase | Iterations | Behavior |
|-------|-----------|----------|
| DETERMINISTIC_ONLY | 1-2 | Only deterministic fixes allowed, no LLM calls |
| SELECTIVE_LLM | 3-4 | LLM allowed for complex errors only; ledger override permits re-attempts when 3+ errors of the same family remain |
| FINAL_REFACTORING | 5 | Full LLM access for remaining errors; same ledger override logic |
| MANUAL_REVIEW | Abort | Same fix applied twice -> flag file for human review, halt healing |

**Pre-compilation dependency check:** Before entering the heal loop, Gate D runs `mvn dependency:resolve -pl {program}-module -am` to verify all POM dependencies are resolvable. If a sibling module JAR is missing from `~/.m2`, logs a clear error identifying it as a build-order issue (not a code defect). This prevents the 35-error oscillation cascade where every symbol from the missing module triggers method stubbing.

### 4.4 Gate E — Post-Pipeline Testing

`_run_testing_phase()` runs after Gate D as the final step in `generate_all()`. It is controlled by `config['generation']['testing']['enabled']` (default: `True`).

**Flow:**
1. Gather all generated `*Service.java` files from `writer.files_written`
2. Delegate to `TestingOrchestrator.run_tests(output_dir, service_files)` which generates JUnit tests and executes them via Maven
3. Log generated test count and test result (success/return_code)
4. Write `testing_report.json` to the output directory

**Skip conditions:** Disabled via config, or no service files detected.

**Output:** `testing_report.json` containing `generated_tests[]` and `test_result{success, return_code}`.

---

## 5. Defense-in-Depth — Eleven Layers

| # | Layer | Mechanism | Errors Prevented |
|---|-------|-----------|-----------------|
| 1 | Blueprint-Driven -- Gate A | All structure from COBOL AST, no hardcoded assumptions | Wrong class structure, missing methods |
| 2 | Deterministic Seeds -- Gate B (pre-B.1) | CICS->JPA and COMPUTE->CobolMath reference implementations from IR+Blueprint | Wrong repository calls, incorrect finder methods, bad BigDecimal scale/rounding |
| 3 | Type-Aware Prompts -- Gate B.1 | FIELD_TYPES instruction with exact Java types from Variable Registry + ProgramContext ownership constraint (Rule 14) | Type mismatches, wrong getters, foreign context type references |
| 4 | ProgramContext Type Alignment -- Gate B.1.1 | Deterministic regex scan rejects foreign `*ProgramContext` types; auto-coerces to correct type | Cross-program context type confusion in multi-wave builds |
| 5 | Post-LLM Sanitize -- Gate B.3 | Regex-based post-LLM sanitization (may fail silently) | BigDecimal constructors, StringBuilder errors |
| 6 | Guaranteed Validation -- Gate B.8 | 5 critical sanitizers that always run | Undeclared vars, duplicate blocks, arity errors |
| 7 | Type Consistency -- Gate C | Full engine: structural repair + convergence (`generation.gate_c.max_fix_iterations`) | Type mismatches, garbage fragments, broken braces |
| 8 | Dependency Resolution Guard -- Gate D | Pre-compilation `mvn dependency:resolve` check; fails fast on missing sibling JARs | 35-error oscillation cascade from missing module dependencies |
| 9 | Semantic Healing -- Gate D | LLM healing with 4-phase governor + ledger override for high-error families | Symbol resolution, semantic errors |
| 10 | Stop-Ship Validation | 4 runtime checks + 2 reserved extension points (see §6.4) | DAO/repo gaps, compilation errors, unsupported features |
| 11 | Post-Pipeline Testing -- Gate E | JUnit test generation + Maven execution via TestingOrchestrator | Untested service logic, runtime failures |

---

## 6. Wave-Based Batch Conversion

### 6.1 Wave Execution Model

The `WavePlanConsumer` reads `wave_plan.json` and coordinates wave-by-wave conversion in dependency order. The `BatchConversionOrchestrator` manages parallel worker execution (1-16 workers) within each wave.

**Post-conversion module install:** After each program is successfully converted, the wave runner executes `mvn install -pl {program}-module -am -DskipTests` to install the module JAR to the local `~/.m2` repository. This ensures downstream waves can resolve sibling module dependencies without requiring the full reactor to be built. Uses `resolve_maven_command()` for cross-platform Maven discovery (handles `mvn.cmd` on Windows).

**Two-phase architecture:** Each wave executes Phase A (shared module generation, once per wave) followed by Phase B (per-program conversion). Phase A generates shared artifacts (DTOs, entities, repositories) for ALL programs in scope. Phase B converts each program individually, skipping shared phases (1-4, 6) when the shared module is frozen.

**Scoped parent POM:** During Phase B, `_generate_program_module_pom_only` writes a parent POM listing only modules that have a `pom.xml` on disk (shared-module + prior-wave modules + current program module). This ensures Maven's `-am` flag can resolve transitive sibling dependencies while excluding modules that don't exist yet.

**Scoped Maven compilation:** All Maven compile invocations in Phase B use `-pl {program}-module -am` (not the full reactor). Maven's `-am` flag transitively builds shared-module and any sibling program modules declared as dependencies. This prevents compilation failures from unrelated modules in the reactor.

### 6.2 File-Lock Coordination

All reads and writes to `wave_plan.json` use `FileLock` with exponential backoff delays of [1, 2, 4] seconds.

### 6.3 BLOCKED Cascade

When a program fails Stop-Ship validation, the `BatchConversionOrchestrator` recursively cascades BLOCKED status to all dependent programs in subsequent waves.

### 6.4 Stop-Ship Validation Criteria

The `BatchConversionOrchestrator._check_stop_ship_issues()` evaluates 4 runtime checks against the generated Java output, Gate C results, and generation warnings. Two additional enum values (`SECURITY_VIOLATION`, `DATA_INTEGRITY_RISK`) are defined in `StopShipReason` but not yet evaluated by any check — they exist as extension points.

| # | StopShipReason Enum | Check | Severity | Source |
|---|---------------------|-------|----------|--------|
| 1 | `REPOSITORY_MISSING` | `@Autowired` + `Repository` in service but no matching `*Repository.java` file on disk | critical | `rglob("*Service.java")` scan |
| 2 | `CRITICAL_COMPILATION_ERROR` | Gate C compilation errors matching `cannot find symbol.*(Repository\|Service\|Entity)` or `package .* does not exist` | critical | `gate_c_result['compilation_errors']` |
| 3 | `DAO_MISSING` | Any `.java` file containing `TODO: Add repository` or `TODO: Implement DAO` | critical | `rglob("*.java")` scan |
| 4 | `UNSUPPORTED_FEATURE` | Generation warnings matching `unsupported.*statement`, `cannot convert.*feature`, or `skipped.*not supported` | high | `generation_result['warnings']` |
| 5 | `SECURITY_VIOLATION` | Not yet evaluated — reserved extension point | — | — |
| 6 | `DATA_INTEGRITY_RISK` | Not yet evaluated — reserved extension point | — | — |

Additionally, `GateBDeepAgent` sets `stop_ship=True` on `GateBResult` when `len(stubbed_methods) >= stub_budget` (default 3). This flag is logged at Gate B.2 but does not currently trigger the `_check_stop_ship_issues()` path — it is an independent signal that the service has too many unresolvable methods.

### 6.5 Stop-Ship Cascade Flow

When `_check_stop_ship_issues()` returns a non-empty list:
1. The program's `ConversionStatus` is set to `STOP_SHIP`
2. `_execute_stop_ship_cascade()` marks the program as `FAILED` in the wave plan
3. `_cascade_blocked_status()` recursively marks all transitive dependents as `BLOCKED`
4. Programs in circular dependency cycles are set to `SKIPPED` and surfaced in the stop-ship report

---

## 7. Pluggable Dialect Architecture

### 7.1 Registered Plugins

| Plugin | Capabilities | Status |
|--------|-------------|--------|
| CICS | DETECT, PARSE, ENRICH_IR, BLUEPRINT, TEMPLATE, GATE_C_FIX, GATE_D_HINT | Implemented |
| DB2 | DETECT, PARSE, ENRICH_IR, BLUEPRINT, TEMPLATE, GATE_C_FIX, GATE_D_HINT | Implemented |
| JCL | DETECT, PARSE, BLUEPRINT, TEMPLATE | Implemented |
| IMS | None (capabilities=0, detect->False) | Placeholder |

### 7.2 JCL Dialect Plugin

5-phase handwritten parser (Line Classification -> Continuation Assembly -> Operand Parsing -> PROC Resolution -> Semantic Analysis). Executes only in the final wave (`wave_type: JCL_CONVERSION`).

### 7.3 DB2 Plugin

Two-tier parsing: Regex extraction (always) + SQLGlot enrichment (in-process **sqlglot** via pip, optional). Three-tier SQL-to-JPA mapping for repositories.

---

## 8. Self-Learning Pattern System

### 8.1 Feature Vector (32 dimensions)

| Dims | Feature | Encoding |
|------|---------|----------|
| 0-2 | statement_count, nesting_depth, complexity_score | `log1p` transform |
| 3-6 | has_loops, has_conditionals, has_file_io, has_db_operations | Boolean flags |
| 7-10 | control_flow_shape | `zlib.adler32` hash -- 4 buckets |
| 11-30 | node_types bag | Binary presence of 20 COBOL node types |
| 31 | data_dependencies | `log1p` of dependency count |

### 8.2 Pattern Lifecycle

| State | Confidence | Searchable | Requirements |
|-------|-----------|------------|-------------|
| CANDIDATE | 0.5 | No | Initial state |
| VALIDATED | >= 0.8 | Yes | >= 3 distinct source programs |
| ACTIVE | >= 0.8 | Yes | >= 5 distinct source programs, >= 10 uses |
| DEPRECATED | < 0.4 | No | Confidence dropped below threshold |

Minimum `combined_score` of 0.6 required before using a matched pattern. Storage: SQLite-backed `PatternLibrary`.

---

## 9. LLM Provider Support

The `LLMClient` supports three LLM providers, selected via `generation_config.yaml`:

| Provider | API | Credentials |
|----------|-----|-------------|
| OpenAI | OpenAI API (direct) | `OPENAI_API_KEY` |
| Azure OpenAI | Azure OpenAI endpoint + deployment | `AZURE_OPENAI_KEY`, `AZURE_OPENAI_ENDPOINT` |
| AWS Bedrock | `boto3.client('bedrock-runtime')` with `invoke_model()` API | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_DEFAULT_REGION` |

All providers implement retry with exponential backoff (3 retries, delays [1, 2, 4] seconds) on timeout or empty response. `LLMProviderError` is raised after all retries are exhausted. Token usage and estimated cost are recorded per program conversion, targeting < $1.00 per program under standard configuration.

Unknown provider values raise `ConfigurationError` at startup.

---

## 10. Startup Validation Sequence

The engine performs an ordered validation sequence before any conversion work begins:

```
1. Load generation_config.yaml
2. Validate base_package ≠ "com.company.cobol" (reject default → ConfigurationError)
3. Validate LLM env vars per provider (OpenAI/Azure/Bedrock)
4. Initialise DialectRegistry (auto-register CICS, DB2, JCL, IMS placeholder)
5. Log SQLGlot (**pip**) availability (`import sqlglot`)
   → not installed: log warning, DB2 enrichment uses regex-only extraction
   → installed: AST enrichment available in `Db2SqlExtractor`
6. Initialise SelfLearningSystem singleton
7. Confirm wave_plan.json readable
   → not readable: RuntimeError, halt
   → readable: continue
8. Start FastAPI :8001 (workers=1)
```

> **CONSTRAINT:** The API layer SHALL NOT be deployed with more than one Uvicorn worker process. SSE event queues (`_event_queues`) and WebSocket client lists (`_clients`) are in-memory and not shared across processes.

---

## 11. Error Handling Strategy

### 11.1 Two-Tier Strategy

| Tier | Layers | Behavior |
|------|--------|----------|
| Required | LLM API, Maven compile, file I/O, data contract loading | Surface errors immediately with actionable messages, halt pipeline |
| Optional | Self-learning pattern matching, SQLGlot enrichment, Gate B.7 arity detection, deterministic seed generation | Degrade gracefully, log warnings, continue without blocking |

### 11.2 Error Handling by Scenario

| Scenario | Handling |
|----------|----------|
| LLM API timeout / empty response | Retry 3× with backoff → `LLMProviderError` → halt Gate B |
| Maven compilation failure (Gate C) | Up to 20 convergence iterations with oscillation detection → escalate to Gate D |
| Same fix applied twice (Gate D) | MANUAL_REVIEW status → halt healing for that file |
| SQLite error in Pattern Library | Log warning → continue without pattern matching |
| JCL statement parse failure | Log error, generate TODO marker → continue parsing remaining statements |
| Circular dependency in wave plan | Skip program → surface in stop-ship report for human review |
| Missing input artifact at startup | `ConfigurationError` with actionable message identifying missing artifact |
| `base_package` set to default | `ConfigurationError` requiring project-specific package name |
| File-lock exhausted (3 attempts) | `RuntimeError` indicating stale locks or slow concurrent processes |
| Seed generator: blueprint missing entities/repos | Return partial CicsContext with None fields; log WARNING; snippet includes TODO comment |
| Seed generator: `_ast_node` absent on COMPUTE | Skip that COMPUTE statement; log WARNING; return None for compute portion if all skipped |
| Seed generator: exception during paragraph seed | Catch, log ERROR, return SeedResult with status="none" for that paragraph; continue with next |
| Seed generator constructor failure | Log ERROR; set seed_generator=None; proceed without seeds (LLM generates from scratch) |

---

## 12. API Surface

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/` | Engine info |
| GET | `/health` | Health check |
| POST | `/convert` | Convert single program (async job) |
| GET | `/jobs/{job_id}` | Get job status |
| GET | `/jobs` | List all jobs |
| GET | `/jobs/{job_id}/download` | Download converted output |
| POST | `/analyze-artifacts` | Analyze artifact structure |
| POST | `/convert-wave` | Convert single wave |
| POST | `/convert-all-waves` | Convert all waves sequentially |
| GET | `/wave-plan-info` | Get wave plan metadata |
| GET | `/conversion-structure/{job_id}` | Get generated file structure |
| GET | `/learning/status` | Self-learning pattern stats |
| POST | `/learning/maintenance` | Run pattern library maintenance (deprecation, pruning, decay, archiving) |
| POST | `/learning/extract-patterns` | Extract patterns from history |
| GET | `/dialects` | List registered dialect plugins and capabilities |
| POST | `/batch/convert` | Start async batch conversion job |
| GET | `/batch/{id}/status` | Poll batch job status |
| POST | `/batch/{id}/cancel` | Cancel running batch job |

---

## 13. Data Contract -- Input Artifacts

Six artifacts are consumed per conversion run. All are required; missing artifacts raise `ConfigurationError` at startup.

| Artifact | Purpose |
|----------|---------|
| `enriched_manifest.json` | Complete class structure blueprint |
| `unified_architecture.json` | Module organization decisions |
| `IR.json` (per program) | Ground truth intermediate representation |
| `program_summary.json` (per program) | Human-readable summaries and business rule descriptions |
| `wave_plan.json` | Dependency-ordered conversion waves with program statuses |
| `generation_config.yaml` | Project settings, package naming, generation phases, LLM provider config |

---

## 14. Output Structure

```
output/{project_name}/
+-- pom.xml                                    # Parent POM (Spring Boot 3.x, Java 17)
+-- compilation.log                            # Gate D Maven build output
+-- testing_report.json                        # Test execution results
+-- main-module/
|   +-- src/main/java/{base_package}/main/
|       +-- MainApplication.java               # @SpringBootApplication
|       +-- service/                           # Converted COBOL services
|       +-- batch/                             # Spring Batch configs + JCL runners
|       +-- controller/                        # CICS transaction controllers
+-- shared-module/
|   +-- src/main/java/{base_package}/shared/
|       +-- model/                             # JPA entities (@Entity, @Column, Lombok)
|       +-- repository/                        # Spring Data JPA repositories
|       +-- dto/                               # ProgramContext, BMS, shared copybook DTOs
|       +-- exception/                         # COBOL file exception hierarchy
+-- util-module/
    +-- src/main/java/{base_package}/util/
        +-- CobolMath.java                     # Arithmetic utility (6 methods, all arity 2)
```

Package path is derived from `base_package` in `generation_config.yaml`, never hardcoded.

---

## 15. External Dependencies

| Dependency | Purpose |
|-----------|---------|
| OpenAI / Azure OpenAI / AWS Bedrock (boto3) | LLM for business logic generation, healing, review |
| Maven | Compilation validation (Gate C and Gate D) |
| Jinja2 | Template rendering for structural code |
| tree-sitter | Java AST parsing for sanitization and garbage removal |
| SQLite | Self-learning pattern library storage |
| filelock | Concurrent wave_plan.json access with exponential backoff |
| FastAPI + Uvicorn | HTTP server (single worker) |
| zlib | adler32 hash for cross-process reproducible feature vectors |

---

## 16. Configuration

| File | Purpose |
|------|---------|
| `config/generation_config.yaml` | Project settings, package naming, LLM provider, generation phases, feature flags |
| `config/schema_versions.py` | Artifact schema version constants |
| `config/type_mappings.json` | COBOL PIC -> Java type mappings |
| `.env` | API keys (OPENAI_API_KEY, AZURE_OPENAI_KEY, AWS credentials) |

### 16.1 Feature Flags

Feature flags follow a nested pattern under `config['generation']`:

| Flag Path | Default | Purpose |
|-----------|---------|---------|
| `generation.deterministic_seed.enabled` | `False` | Enable deterministic seed injection for CICS/COMPUTE paragraphs at Gate B |
| `generation.gate_b_agent.enabled` | `True` | Enable Gate B.2 Reviewer Agent |
| `generation.gate_d.enabled` | `True` | Enable Gate D semantic healing |
| `generation.idiomatic_agent.enabled` | `True` | Enable idiomatic Java agent |

---

## 17. Correctness Properties and Testing

The engine is validated against 53 formal correctness properties using property-based testing (Hypothesis framework). The test suite contains ~414 tests covering unit, integration, and property-based tests across ~36 test files.

### 17.1 Correctness Properties

| ID | Property | Component |
|----|----------|-----------|
| CP-1 | Phase Monotonicity -- phases execute in strictly increasing order | Pipeline |
| CP-2 | Phase 0 Precedes Code Gen -- shared copybook detection before any code generation | Pipeline |
| CP-3 | Gate B Sub-Gate Order -- B.1->B.2->B.3->B.7->B.8 strict sequence | Gate B |
| CP-4 | Gate C Pass Order -- 7 passes execute in correct order | Gate C |
| CP-5 | Ambiguous Lead Token -- 3-token match required for ambiguous keywords | Gate C |
| CP-6 | Convergence Termination -- Gate C always terminates within max iterations | Gate C |
| CP-7 | Governor Phase Progression -- DETERMINISTIC->SELECTIVE->FINAL->MANUAL | Gate D |
| CP-8 | Same-Fix Abort -- repeated fix triggers MANUAL_REVIEW | Gate D |
| CP-9 | Post-Healing AST Cleanup -- tree-sitter cleanup after each LLM healing step | Gate D |
| CP-10 | Wave Dependency Order -- waves execute in dependency order | Wave Cascade |
| CP-13 | Circular Dependency Skip -- circular deps skipped, not converted | Wave Cascade |
| CP-16 | Shared Detection Threshold -- copybooks shared by 2+ programs detected | SharedCopybookDetector |
| CP-17 | Annotation Completeness -- all shared fields annotated with source_copybook | SharedCopybookDetector || CP-18 | JCL Wave Constraint -- JCL plugin executes only in final wave | JCL Plugin |
| CP-19 | JCL PGM Resolution -- PGM= references resolve to converted Java class names | JCL Plugin |
| CP-20 | Template Determinism -- same IR input produces identical template output | Generators |
| CP-21 | Startup Validation Order -- validation checks execute in specified order | Startup |
| CP-22 | LLM Retry Exhaustion -- 3 retries with backoff before LLMProviderError | LLM Client |
| CP-23 | Pattern Lifecycle Transitions -- CANDIDATE->VALIDATED->ACTIVE->DEPRECATED | Self-Learning |
| CP-24 | Blueprint Schema Version Stamp -- every blueprint has version field | BlueprintPlanner |
| CP-25 | Entity Consolidation Threshold -- simple records consolidated at threshold | BlueprintPlanner |
| CP-26 | Persistence Chain First-Match-Wins -- 5-step chain stops at first match | BlueprintPlanner |
| CP-27 | CICS Metadata Extraction -- uses_cics flag matches IR CICS presence | BlueprintPlanner |
| CP-28 | Method CICS Enrichment -- methods with CICS ops get cics_intent list | BlueprintPlanner |
| CP-29 | Consolidation Reference Rewrite -- old record names rewritten to WorkingStorage | BlueprintPlanner |
| CP-30 | File Entity Map Sources -- FD, SELECT, CICS sources correctly mapped | BlueprintPlanner |
| CP-31 | Business Key Attachment -- RECORD KEY, ALTERNATE KEY, CICS RIDFLD attached | BlueprintPlanner |
| CP-32 | Excluded Paragraph Filtering -- EXIT, GOBACK, SECTION_TERMINUS, DECLARATIVE filtered | BlueprintPlanner || CP-33 | Seed Deterministic Output -- same IR+Blueprint produces byte-identical seed output | DeterministicSeedGenerator |
| CP-34 | CICS Non-Empty Snippet -- CICS paragraphs with resolvable files produce non-empty JPA snippets | DeterministicSeedGenerator |
| CP-35 | COMPUTE CobolMath Chains -- AST traversal produces correct CobolMath wrapper calls | DeterministicSeedGenerator |
| CP-36 | COMPUTE Scale from IR -- java_scale and rounding_mode read from IR, applied at root only | DeterministicSeedGenerator |
| CP-37 | COMPUTE Variable Resolution -- COBOL identifiers resolved to Java getter forms | DeterministicSeedGenerator |
| CP-38 | Partial CICS Context -- missing blueprint data returns partial CicsContext without exception | DeterministicSeedGenerator |
| CP-39 | Seed Injection When Enabled -- non-None snippet injected into prompt context when enabled | ServiceGenerator + Seed |
| CP-40 | No Seed When Disabled -- no reference_implementation in context when disabled or snippet is None | ServiceGenerator + Seed |
| CP-41 | Prompt Section Ordering -- reference implementation after content, before requirements | PromptBuilder + Seed |
| CP-42 | Prompt Omission -- no REFERENCE IMPLEMENTATION text when no seed present | PromptBuilder + Seed |
| CP-43 | Gate B.2 Seed for CICS Methods -- cached seed appended as KNOWN-GOOD REFERENCE for CICS methods | GateBDeepAgent + Seed |
| CP-44 | Gate B.2 Fallback on Cache Miss -- no KNOWN-GOOD REFERENCE when cache miss or non-CICS method | GateBDeepAgent + Seed |
| CP-45 | CICS Detection Accuracy -- CICS-related check true iff paragraph has CICS statements | GateBDeepAgent + Seed |
| CP-46 | Seed Cache Completeness -- every non-None snippet cached by Java method name | ServiceGenerator + Seed || CP-47 | Config Flag Consistency -- ServiceGenerator and GateBDeepAgent read same boolean from config | Configuration + Seed |
| CP-48 | CICS File-to-Repository Resolution -- file name with matching blueprint repo resolves correctly | DeterministicSeedGenerator |
| CP-49 | CICS RIDFLD-to-Getter Resolution -- RIDFLD parameter maps to Java getter from IR | DeterministicSeedGenerator |
| CP-50 | Independent Multi-Command Resolution -- N CICS commands with K files produce K distinct repo refs | DeterministicSeedGenerator |
| CP-51 | CICS INTO Variable Mapping -- INTO parameter maps to Java equivalent in result code | DeterministicSeedGenerator |
| CP-52 | Telemetry Counter Invariant -- complete + partial + none == total_paragraphs | ServiceGenerator + Seed |
| CP-53 | Seed Cache Cleared Per Program -- cache empty at start of each generate_service() call | ServiceGenerator + Seed |

### 17.2 Test Suite Summary

| Category | Files | Tests | Framework |
|----------|-------|-------|-----------|
| Property-based (CP-1 to CP-32) | 12 | ~120 | Hypothesis |
| Property-based (CP-33 to CP-53, seed) | 4 | ~46 | Hypothesis |
| Golden fixture (seed) | 1 | ~8 | pytest |
| Unit tests | ~10 | ~140 | pytest |
| Integration tests | ~9 | ~100 | pytest |
| **Total** | **~36** | **~414** | |

---

## 18. Known Limitations

- IMS dialect plugin is a placeholder (capabilities=0, detect returns False)
- Self-learning requires 3+ distinct source programs before patterns become searchable
- Gate D LLM Governor persistence is file-based JSON (not suitable for multi-process)
- Single Uvicorn worker constraint limits API throughput
- JCL parser is handwritten regex-based (no formal grammar parser available)
- Deterministic seed generation covers CICS (14 commands) and COMPUTE statements only; other COBOL constructs (PERFORM, EVALUATE, STRING/UNSTRING) are not seeded

---

## 21. Changelog from HLD v3.0 to v4.0

| Change | Description |
|--------|-------------|
| Gate B.1 Prompt Hardening | UPDATED -- Added Rule 14 (ProgramContext type ownership) to system prompt; dynamic `PROGRAMCONTEXT TYPE CONSTRAINT` section injected per-prompt with exact type name and forbidden sibling types |
| Gate B.1.1 Context Alignment | NEW -- Deterministic regex validator (`_validate_context_type_alignment`) rejects services referencing foreign `*ProgramContext` types; auto-coerces via `_coerce_service_program_context_type` |
| Gate B.2 Foreign Context Pre-flight | NEW -- `_validate_foreign_context_types` + `_regenerate_with_type_constraint` in GateBDeepAgent; one-shot LLM regeneration on violation before compile loop |
| Gate B.2 ProgramContext File Pre-flight | NEW -- `_ensure_program_context_files_exist` generates missing ProgramContext DTOs in shared-module before Maven compile |
| Gate B Sub-Gate Pipeline | EXPANDED -- 5 sub-gates to 7 sub-gates (added B.1.1 Context Alignment and B.2 pre-flight checks) |
| Wave Runner Module Install | NEW -- `_install_module_to_local_m2` runs `mvn install -pl {program}-module -am` after each successful conversion; uses `resolve_maven_command()` for cross-platform Maven discovery |
| Maven Reactor Scoping | UPDATED -- All Maven compile invocations in Phase B use `-pl {program}-module -am` (not hardcoded `shared-module`); `classpath_build_maven_args` prefers program modules over shared-module in fallback path |
| Parent POM Scoping | UPDATED -- `_generate_program_module_pom_only` discovers ALL `*-module` directories with `pom.xml` on disk; ensures prior-wave modules are in reactor for `-am` resolution |
| Module POM Dependency Filtering | NEW -- Program module POM dependencies filtered to only reference modules in the scoped parent POM; prevents "Could not find artifact" for unconverted callees |
| Gate D Dependency Resolution Guard | NEW -- `_validate_pom_deps_resolvable` runs `mvn dependency:resolve` before heal loop; logs clear error on missing sibling JARs |
| Gate D LLM Ledger Override | UPDATED -- SELECTIVE_LLM and FINAL_REFACTORING phases permit re-attempts when 3+ errors of the same family remain (prevents premature lockout) |
| Gate D SELECTIVE_LLM Logging | NEW -- Diagnostic logging in SELECTIVE_LLM branch: family, method, eligible, in_ledger visible per error |
| Gate D Deep Agent Scoped Compile | NEW -- `GateDTools.compile_module` uses `-pl {program}-module -am` via `_scoped_compile_args`; accepts `consolidated_program_name` parameter |
| Dependency Resolver Guard | UPDATED -- `DependencyResolver.ensure_pom_dependency` checks `_module_has_source` before adding POM dependencies; prevents adding deps on unconverted modules |
| Maven Module Validator | UPDATED -- `validate_maven_module_dependencies` step 2 removes dependencies on non-reactor modules; step 3 skips adding deps on modules without source |
| Defense-in-Depth | EXPANDED -- 9 layers to 11 layers (new Layer 4: ProgramContext Type Alignment, new Layer 8: Dependency Resolution Guard) |

---

## 22. Changelog from HLD v2.0 to v3.0

| Change | Description |
|--------|-------------|
| Deterministic Seed Generation | NEW -- DeterministicSeedGenerator produces CICS->JPA and COMPUTE->CobolMath reference implementations from IR+Blueprint |
| Gate B Pipeline | UPDATED -- Seed injection added as pre-B.1 step; Gate B.2 correction assist via Seed_Cache |
| Defense-in-Depth | EXPANDED -- 7 layers to 8 layers (new Layer 2: Deterministic Seeds) |
| Phase 5 Description | UPDATED -- Documents seed injection before LLM generation |
| Section 4.1 | NEW -- Gate B Deterministic Seed Generation with CICS command matrix and COMPUTE translation |
| Error Handling | UPDATED -- Added 4 seed generator error scenarios |
| Configuration | UPDATED -- Added `generation.deterministic_seed.enabled` feature flag |
| Correctness Properties | EXPANDED -- 32 properties to 53 properties (CP-33 through CP-53 for seed generation) |
| Test Suite | EXPANDED -- ~368 tests to ~414 tests across ~36 test files |
| Known Limitations | UPDATED -- Added seed generation scope limitation |
| Phase 5.5 | NEW -- Added §3.2.1 documenting the Idiomatic Refactoring Agent (7 deterministic AST transforms, zero LLM calls, complexity-tier-aware) |
| B.4/B.5/B.6 Roadmap | NEW -- Replaced "reserved" note with roadmap table (B.5 = API Contract Validation, B.6 = Import Sanitizer, B.4 = TBD) |
| §4.4 Gate E Testing | NEW -- Documented `_run_testing_phase()` as post-pipeline Gate E (TestingOrchestrator, testing_report.json) |
| §6.4 Stop-Ship Criteria | EXPANDED -- 6 criteria with enum values, check descriptions, severity, source columns; documented GateBResult.stop_ship flag; added §6.5 cascade flow |
| Defense-in-Depth | EXPANDED -- 8 layers to 9 layers (new Layer 9: Post-Pipeline Testing) |
| Phase Table | UPDATED -- Separated Gate D and Gate E into distinct rows; added Post-Pipeline testing phase |

---

## 23. Changelog from HLD v1.0 to v2.0

| Change | Description |
|--------|-------------|
| Phase 0 | NEW -- IR Deduplication + Shared Copybook Detection |
| Phase 4.5 | NEW -- Blueprint Architecture Planning (Gate A.5) |
| Gate B Sub-Gates | FORMALIZED -- B.1->B.2->B.3->B.7->B.8 pipeline with 5 sub-gates |
| Gate C | EXPANDED -- full engine in `gate_c/` (configurable `max_fix_iterations`); Phase 8 light pass by default |
| Gate D | EXPANDED -- 9-component semantic healing with 4-phase LLM governor |
| Wave-Based Conversion | NEW -- WavePlanConsumer + BatchConversionOrchestrator with BLOCKED cascade |
| Dialect Architecture | NEW -- DialectRegistry with CICS, DB2, JCL, IMS plugins |
| Self-Learning | NEW -- 32-dim feature vectors, SQLite pattern library, 4-state lifecycle |
| JCL Dialect Plugin | NEW -- 5-phase handwritten parser with Spring Batch artifact generation |
| IMS Dialect Plugin | NEW -- Placeholder with capabilities=0 |
| AWS Bedrock Provider | NEW -- boto3 invoke_model() with Messages API format mapping |
| File-Lock Backoff | UPDATED -- Exponential backoff [1, 2, 4] seconds on wave_plan.json |
| BLOCKED Cascade | NEW -- Recursive transitive cascade in BatchConversionOrchestrator |
| Batch Endpoints | NEW -- POST /batch/convert, GET /batch/{id}/status, POST /batch/{id}/cancel |
| Startup Validation | NEW -- Formalized ordered validation sequence |
| base_package Validation | NEW -- Reject default "com.company.cobol" at startup |
| Two-Tier Error Handling | FORMALIZED -- Required vs optional layer behavior documented |
| Correctness Properties | NEW -- 32 formal properties with property-based testing |
| Test Suite | EXPANDED -- ~368 tests across 32 test files |