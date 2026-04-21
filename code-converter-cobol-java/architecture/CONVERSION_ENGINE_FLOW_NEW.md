# Conversion Engine — Complete Execution Flow

This document traces the end-to-end execution flow of the COBOL-to-Java Conversion Engine, from API entry point through all 9 phases to final output.

---

## 1. Entry Points

### 1.1 Single-Program Conversion (REST API)

```
POST /convert
  ├── Form fields: artifacts_dir, output_dir, config_path
  ├── OR: artifacts_zip (uploaded ZIP), folder_files
  └── Returns: { job_id, status: "queued", output_dir }

POST /scaffold-preview
  ├── Form fields: artifacts_dir, optional output_dir, config_path
  └── Runs `run_conversion(..., dry_run_scaffold=True)` — writes `java_scaffold_preview.json` only (no full codegen)
```

The `/convert` endpoint resolves artifact paths, creates a job record, and spawns an async task (`_run_job`) that instantiates `ConversionEngine(artifacts_dir, output_dir, config_path)` and calls `engine.generate_all()`.

### 1.2 Wave-Based Batch Conversion (REST API)

```
POST /batch/wave/convert       → Convert one wave
POST /batch/wave/convert-all   → Convert all waves sequentially
```

These endpoints instantiate `WavePlanConsumer`, which:
1. Loads `wave_plan.json` (produced by the Analysis Engine's wave planner)
2. Resolves per-program artifact directories via `PathResolver`
3. Skips UTILITY programs, marks others as IN_FLIGHT
4. Converts programs in parallel using `ThreadPoolExecutor`
5. Each program gets its own `ConversionEngine` instance via `run_conversion()`
6. Post-wave: runs `ConsistencyAgent` for cross-program structural scans
7. Updates wave plan statuses (CONVERTED / FAILED / BLOCKED / SKIPPED)
8. Emits SSE events: `program_start`, `program_complete`, `wave_summary`

---

## 2. ConversionEngine Initialization (`__init__`)

When `ConversionEngine(artifacts_dir, output_dir, config_path)` is constructed, the following happens in order:

### 2.1 Configuration & Component Init
- Load `generation_config.yaml` (or provided config_path)
- Validate agent configuration (Gate B, Gate D, Idiomatic, Documentation, Consistency agents)
- Initialize: `TemplateRenderer`, `FileWriter`, `SemanticValidator`, `TypeConsistencyEngine`
- Initialize: `ReviewerAgentIntegration`, `TestingOrchestrator`, `MavenDependencyManager`
- Initialize: `JavaCompilationValidator`, `PostCompilationHealingModule`
- Initialize: `SpringAnnotationValidator`, `ParentFieldValidator`, `MethodNamingEnforcer`
- Initialize: `CicsCodeGenerator`, `RedefinesCodeGenerator`, `JpaSpringDataIntegrator`
- Initialize: `SemanticLogicHealer`, `NamingUtils`
- Initialize LLM client (OpenAI/Bedrock — optional, degrades gracefully)

### 2.2 Generator Init
- `PomGenerator`, `ExceptionGenerator`, `ContextGenerator`, `UtilGenerator`
- `EntityGenerator`, `ConfigGenerator`, `ServiceGenerator`, `RepositoryGenerator`
- `SQLAnalyzer`, `DtoGenerator`, `RowMapperGenerator`

### 2.3 Artifact Loading (from Analysis Engine output)
| Artifact | Loader Method | Required |
|---|---|---|
| Enriched Manifest | `load_enriched_manifest()` | Yes |
| Unified Architecture | `load_unified_architecture()` | Yes |
| IR Files (per program) | `load_ir_files()` | Yes |
| AST Files | `load_ast_files()` | Optional |
| Program Summaries | `load_program_summaries()` | Yes |
| CICS Resources | `load_cics_resources()` | Optional |
| BMS Maps | `load_bms_maps()` | Optional |
| Batch Schedule | `load_batch_schedule()` | Optional |
| DB2 DDL | `load_db2_ddl()` | Optional |
| JCL Metadata | `load_jcl_metadata()` | Optional |
| Classification Report | `load_classification_report()` | Optional |
| Project DNA | `load_project_dna()` | Optional |
| Consolidation rules (Analysis 6.8) | `load_consolidation_rules()` | Optional |
| Shared Util candidates (Analysis 6.9) | `load_shared_util_candidates()` | Optional |

After IR load, the engine applies **semantic tag** inference and optional **consolidation_rules** merges to each program IR before later phases.

### 2.4 Gate D Init (conditional)
If `generation.gate_d.enabled = true`:
- Deserializes EVR from first program's IR data
- Creates `GateDIntegration` with EVR, LLM client, config, IR data

### 2.5 Phase 0 — Pre-Generation Processing (runs in `__init__`)
1. **Startup Validation Sequence**: base_package, LLM env vars, DialectRegistry, Docker check, SelfLearning, wave_plan readability
2. **Gate B.8 Init**: `GuaranteedPostLLMValidation` (14 sanitizers)
3. **AST Sanitizer Init**: tree-sitter based (optional)
4. **IR Deduplication**: removes duplicate paragraphs/fields across programs
5. **Shared Copybook Detection**: identifies copybooks shared across programs
6. **Type Consistency Enforcement**: normalizes field types across IR files
7. **Enhanced Variable Registry (EVR)**: built per program from IR data, finalized (immutable)
8. **Complexity Tier Classification**: per program (SIMPLE / STANDARD / COMPLEX)
9. **Architecture Orchestrator Init**: Ground Truth Registry + Type Contract per program
10. **Blueprint Planner Init**: deterministic IR → Java blueprint mapper

---

## 3. `generate_all()` — The 9-Phase Pipeline

> **Gate label convention:** Gate A covers all **deterministic code generation** — phases that produce output purely from IR data and templates with no LLM involvement (Maven structure, exceptions, contexts, entities, repositories, configuration). Gate B covers **LLM-driven generation** (service methods). Gate C covers **type consistency repair**. Gate D covers **compilation healing**. Phases 6 and 7 are labelled Gate A even though they run after Gate B because their output is fully deterministic.

### Phase 1: Maven Project Structure (Gate A)
```
generate_maven_structure()
```
- Generates parent POM, module POMs, directory structure
- Uses `PomGenerator` with Jinja2 templates (`parent_pom.xml.j2`, etc.)

### Phase 2: Exception Hierarchy + Utilities (Gate A)
```
generate_exceptions()
generate_cobol_math_utility()
```
- Generates taxonomy exception classes (`CobolCicsException`, `CobolFileStatusException`, etc.)
- Generates `CobolMath.java` utility (ADD, SUBTRACT, MULTIPLY, DIVIDE with ROUNDED support)

### Dialect Detection (between Phase 2 and 3)
- Runs all registered dialect plugins (JCL, CICS, etc.)
- Capability-gated: DETECT → PARSE → ENRICH_IR
- Enriches IR data before Phase 3 generation

### Phase 3: DTOs, Contexts, Shared Copybook Classes (Gate A)
```
generate_program_contexts()
generate_shared_copybook_dtos()
generate_bms_dtos()
```
- `ProgramContext` classes: working storage fields as typed Java fields with getters/setters
- Shared copybook DTOs: cross-program shared data structures
- BMS map DTOs: screen map data transfer objects

### Phase 4: JPA Entities (Gate A)
```
generate_entities()
generate_sql_entities()
generate_dtos()
```
- FILE SECTION records → JPA `@Entity` classes
- SQL-derived entities from DB2 DDL
- Cursor result set DTOs

### Phase 4.5: Blueprint Planning (Gate A.5)
```
generate_blueprints()
```
`BlueprintPlanner.plan()` is a pure deterministic mapper (no LLM):
1. Detect artifact type (ONLINE_CICS / BATCH / SERVICE)
2. Analyze COBOL patterns (lookups, enums, batch loops)
3. Map IR → blueprint skeleton (entities, services, methods, CICS metadata)
4. Compute entity persistence (JPA vs transient)
5. Build file→entity mapping
6. Attach business keys
7. Enrich methods with CICS operation semantics
8. Rewrite consolidated references
9. Populate consolidation map
10. Stamp schema version

Output: Blueprint JSON per program with `entities`, `services`, `methods`, `cics_metadata`, `consolidation_map`.

### Phase 4.5b: Documentation Agent Enrichment (conditional)
If `documentation_agent.enabled = true`:
- Per program: `DocumentationAgent.enrich(blueprint, ir_data, program_summary)`
- COMPLEX tier → synchronous, SIMPLE/STANDARD → async Future
- Produces `DocumentationPlan` with Javadoc, param tags, naming hints per method

---

### Phase 5: Services — Gate B Pipeline

**Planning phase (optional):** If `generation.planning_phase.enabled` is true, `generate_services()` begins with a single LLM call that writes `planning/planning_phase.md` and optional JSON under the output directory (conversion intent; does not change IR).

This is the core LLM-driven generation phase. For each COBOL program:

#### Gate B.1: LLM Generation
```
ServiceGenerator.generate_service(program_name, program_summary, ir_data, ...)
```

**Self-Learning Bypass**: If `learning_system.convert_with_learning()` returns confidence ≥ 0.6, skip LLM entirely and use cached pattern.

**Per-paragraph method generation** (`_generate_method_from_paragraph`):
1. Detect business logic patterns (EVALUATE, COMPUTE)
2. Calculate complexity, determine tier
3. Build method context:
   - IR statements, variable mapping, entities, repositories
   - Blueprint data (entities, methods, CICS intent, consolidation map)
   - Documentation Agent plan (Javadoc, param tags)
   - Gate A Bridge context (program artifacts, signatures)
   - Enhanced type constraints from EVR
4. **Deterministic Seed Generation** (if enabled):
   - `DeterministicSeedGenerator.generate_seed(paragraph)` → reference implementation snippet
   - Injected into LLM context as `reference_implementation`
5. **Exception Template Selection** (if `exception_hierarchy_enabled` and IR schema ≥ 2.2)
6. Build prompt via `PromptBuilder.build_prompt()`
7. **Two-Phase Generation** (if enabled):
   - Phase 1: LLM generates code
   - Phase 2: Ground Truth verification → self-correction loop
8. **Standard Generation** (fallback):
   - LLM call with retry (max 2 attempts)
   - Business logic validation for critical patterns
   - Prompt enhancement with validation feedback on retry
9. Post-processing: `_post_process_llm_code()` (pattern library, regex fixes, context hallucination fixes)
10. **Gate B.8**: `GuaranteedPostLLMValidation.validate_and_fix()` (always runs)

Final output: Jinja2 template render of `service/service.java.j2` with all generated methods.

#### Gate B.2: Reviewer Agent Validation
Two paths:
- **Gate B Deep Agent** (if `gate_b_agent.enabled`): compile → classify → correct → recompile loop with stub budget
- **Static Reviewer Agent** (fallback): multi-agent validation with correction cycles

#### Gate B.3: Regex Sanitization
- Method naming enforcement
- ALTER statement handling

#### Gate B.7: CobolMath Arity Fix
- Flags arity mismatches (never modifies code, feeds B.8)

#### Gate B.8: Guaranteed Post-LLM Validation (never skipped)
14 sanitizers in order:
1. `_fix_unclosed_block_comments`
2. `_fix_invalid_bigdecimal_constructors`
3. `_fix_undeclared_cics_repository_vars`
4. `_fix_undeclared_logic_variables`
5. `_fix_intra_class_method_calls`
6. `_fix_duplicate_cics_repository_blocks`
7. `_fix_optional_variable_scoping`
8. `_fix_placeholder_conditions`
9. `_fix_broken_ternary_expressions`
10. `_fix_broken_multiline_setter`
11. `_fix_missing_field_declarations` *(detects `this.field = param` in constructors where field is undeclared; inserts `private final <type> <field>;`)*
12. `_fix_string_relational_operators`
13. `_fix_unbalanced_parentheses` *(per-line parenthesis balancing)*
14. `_fix_cobol_field_javadoc_leak` *(strips prompt-leaked COBOL field Javadoc)*

#### AST Sanitizer (optional)
- tree-sitter based structural repair

#### File Write
- `FileWriter.write_java_class(package, class_name, service_code, module)`
- Also generates CICS service class if program has CICS commands

---

### Phase 6: Spring Data JPA Repositories (Gate A)
```
generate_repositories()
generate_sql_repositories()
```
- FILE SECTION entity repositories
- SQL-derived entity repositories with custom query methods

### Phase 7: Configuration, Batch Jobs, JCL Runners (Gate A)
```
generate_configuration()
```
- Spring Boot configuration classes
- Batch job definitions (from JCL metadata)
- JCL runner classes

### Resolution Metrics
- Per-program `resolution_metrics.json` with EVR rederivation counts

---

### Phase 8: Type Consistency — Gate C

```
_run_type_consistency_phase()
```

**Always:** a **light pass** (`run_post_generation_type_consistency`) — regex-style deterministic fixes with oscillation detection. This is **not** the full compile loop.

**Optional:** when `generation.gate_c.full_engine_in_phase8` is `true`, the same **full Gate C engine** as Gate D integration runs: `AutomaticTypeConsistencyEngine.ensure_compilation_success()` (see table below). Default is `false` (full engine runs later inside **GateDIntegration**, not duplicated in Phase 8).

**Configuration:** `generation.gate_c.max_fix_iterations` (default 5), `maven_preference` (omit to inherit `generation.compilation.maven_preference`). **JDK note:** fast `javac` uses PATH; authoritative Maven uses the POM — align `JAVA_HOME` or use `docker_first` when the host JDK does not match `java.version`.

Full engine steps (`ensure_compilation_success`):

| Step | Description |
|---|---|
| 1 | Build EVR from IR (if needed) |
| 2 | PIC X → String enforcement |
| 3 | Registry-based type fixes |
| 3.1 | Self-contained compatibility fixes |
| 4 | EBCDIC & defensive programming |
| 5 | toString methods |
| 6 | Structural issues (brace balance, logger class names) |
| 6.5 | Pre-loop BigDecimal sanitizer |
| 6.6 | Pre-loop unclosed comment fix |
| 7 | Initial compilation (fast javac if available) |
| 8 | **Multi-Iteration Convergence Loop** |
| 8.5 | Post-healing import sanitizer |
| 8.6 | BigDecimal double-wrapping sanitizer |
| 9 | Final Maven validation (authoritative) |

**Convergence Loop** (Step 8):
- Max iterations configurable (`generation.gate_c.max_fix_iterations`)
- Phase-based fix strategy (focus changes per iteration)
- LLM Root Cause Analysis triggered on first no-progress event
- Oscillation detection: two-cycle error-state loop OR repeated fix fingerprint
- Stagnation + oscillation feed a unified no-progress counter
- Rollback to best snapshot on regression
- Hard stop at stagnation ≥ 2 cycles

---

### Phase 9: Compilation & Semantic Healing — Gate D

```
_run_compilation_healing_pipeline()
```

Pre-Gate D steps:
1. Static compilation validation
2. Spring annotation validation and auto-fix
3. Structural filter validation
4. Semantic healing for COMPUTE/ROUNDED mismatches

Then one of two paths:

#### Path A: Gate D Deep Agent (LangGraph-based — target architecture)

> **Note:** Path A is the intended long-term path. Path B (Legacy GateDIntegration) is currently the **active production path** and has received all recent fixes (stagnation-driven escalation, per-iteration snapshots, halt flag). Path A will replace Path B once it reaches feature parity.

`GateDDeepAgent.run()` implements an **OBSERVE → PLAN → ACT** loop:

**OBSERVE** (`_observe`):
- Compile project via Maven
- Parse and normalize errors
- Compute error fingerprint and cluster
- Check halt conditions (zero errors, max iterations, oscillation)

**PLAN** (`_plan`):
- Classify each error: mechanical vs semantic (family-based)
- Phase-based LLM escalation (**stagnation-driven**, not fixed iteration boundaries):
  - `DETERMINISTIC_ONLY` (`stagnation_count == 0`): all errors treated as mechanical; runs until delta = 0
  - `SELECTIVE_LLM` (`stagnation_count == 1`): LLM only for CONTRACT_MISMATCH, TYPE_DRIFT, CONSTRUCTOR families; runs until delta = 0 again
  - `FINAL_REFACTORING` (`stagnation_count >= 2`): broader LLM usage; further stagnation triggers oscillation circuit breaker (no Phase 4 exists)
  - `MANUAL_REVIEW`: flagged when errors remain after all iterations exhaust
- For semantic errors: cross-reference IR, variable registry, blueprint, AST, Java method AST

**ACT** (`_act`):
- Per-iteration snapshot (rollback target)
- For each planned action:
  - Same error seen twice → stub method + MANUAL_REVIEW
  - Mechanical → `apply_deterministic_healer()` (no LLM)
  - Semantic → `_regenerate_from_ir()` (LLM with ground truth context)
  - Post-fix regression check → rollback if new errors increased
- Post-fix: recompile, update best snapshot, oscillation detection, telemetry

**Loop Control** (`_should_continue`):
- Continue if: errors > 0, iteration < max, no halt, no oscillation (≥2 events)
- Rollback to best snapshot on oscillation halt

**Output**: `GateDResult` with success, iterations, errors_fixed, manual_review_methods, oscillation info, telemetry.

#### Path B: Legacy GateDIntegration (4-phase LLM Governor)

`GateDIntegration.integrate_with_conversion_pipeline()`:

| Phase | Description |
|---|---|
| 1 | Pre-Compilation Analysis: blueprint catalog, field discovery, semantic logic, LLM Governor init |
| 2 | Compilation and Error Detection: Maven compile, error classification. **File paths normalised at parse time** (`/C:/path` → `C:/path`) to handle Maven's Unix-style path output on Windows (`[Errno 22]` without this fix). |
| 3 | Gate D Healing Pipeline: iterative healing loop (max 20 iterations, 300s timeout) |
| 4 | Post-Healing AST Cleanup: dead imports, unused variables, structural garbage |
| 5 | Post-Healing Validation: final Maven compile |
| 6 | Integration Summary |

**Healing Loop** (Phase 3):
- Circuit breaker: skip error after 3 failed attempts
- Oscillation tracking with `OscillationTracker`
- Per-iteration snapshot + rollback on regression
- Stagnation-driven phase escalation via `get_llm_phase()`
- Components used per iteration:
  - `PostCompilationHealingModule` (18+ deterministic healers)
  - `LLMFieldDiscovery` (undeclared variable resolution)
  - `SemanticLogicHealer` (math/logic operations)
  - `LLMErrorResolver` (root cause analysis)
  - `GateDLLMGovernor` (strategic LLM usage control)

#### Post-Gate D Steps
- **Phase 5a: Idiomatic Refactoring Agent** — deterministic AST transforms (T1-T7), zero LLM calls. Each transform is compile-verified before being kept; discarded if it breaks compilation.
- **Phase 5b: Gate D.5 Structural Completeness Check** — coverage verification, correction loop with LLM if FAIL

> **⚠️ Ordering constraint:** Phase 5a **must complete fully** before Phase 5b begins. Gate D.5 counts COBOL IR statements against generated Java. If the Idiomatic Agent runs after Gate D.5, it transforms already-validated Java and invalidates the structural counts without triggering a recheck.

---

### Post-Pipeline: Testing
```
_run_testing_phase()
```
- `TestingOrchestrator` runs configured test suites

---

## 3.5 Known Open Issues (All Resolved)

The following bugs were identified and have been fixed.

### ~~`_ctx_setter` / `_ctx_getter` — Missing method definitions (`service_generator.py`)~~ ✅ FIXED
Added `_ctx_getter()` and `_ctx_setter()` methods to `ServiceGenerator`.

### ~~`two_phase_generator` not reset between programs (`service_generator.py`)~~ ✅ FIXED
Added `self.two_phase_generator = None` reset at the start of `generate_service()`.

### ~~Reviewer Agent disabled on multi-core Windows (`resource_manager.py`)~~ ✅ FIXED
CPU percentage is now normalised by `os.cpu_count()` in `get_current_usage()`.

---



```
Analysis Engine Output
    ├── enriched_manifest.json
    ├── unified_architecture.json
    ├── ir_programs/ (IR.json per program)
    ├── ast_files/ (optional)
    ├── program_summaries.json
    ├── wave_plan.json
    └── Optional: cics_resources, bms_maps, db2_ddl, jcl_metadata
         │
         ▼
┌─────────────────────────────────────────────────┐
│              ConversionEngine.__init__           │
│  Phase 0: IR Dedup → Copybook Detection →       │
│           Type Consistency → EVR Build →         │
│           Complexity Tier → Architecture Init    │
└─────────────────┬───────────────────────────────┘
                  │
                  ▼
┌─────────────────────────────────────────────────┐
│              generate_all()                      │
│                                                  │
│  Phase 1 (Gate A)  → Maven structure             │
│  Phase 2 (Gate A)  → Exceptions + CobolMath      │
│  Dialect Detection → IR enrichment               │
│  Phase 3 (Gate A)  → DTOs + Contexts             │
│  Phase 4 (Gate A)  → JPA Entities                │
│  Phase 4.5 (A.5)  → Blueprint Planning           │
│  Phase 4.5b       → Documentation Agent          │
│  Phase 5 (Gate B)  → Services (LLM generation)   │
│    B.1 → B.2 → B.3 → B.7 → B.8                 │
│  Phase 6 (Gate A)  → Repositories                │
│  Phase 7 (Gate A)  → Configuration + Batch       │
│  Phase 8 (Gate C)  → Type Consistency (light; opt. full) │
│  Phase 9 (Gate D)  → Compilation Healing          │
│    Deep Agent OR Legacy Governor                  │
│  Post: Idiomatic → D.5 Completeness → Testing   │
└─────────────────┬───────────────────────────────┘
                  │
                  ▼
         Generated Java Project
         (Spring Boot + Maven)
```

---

## 5. Key Source Files

| File | Responsibility |
|---|---|
| `core/generator.py` | Main orchestrator (`ConversionEngine`, `generate_all`) |
| `generators/service_generator.py` | Gate B.1 LLM generation per paragraph |
| `utils/prompt_builder.py` | LLM prompt construction |
| `core/guaranteed_post_llm_validation.py` | Gate B.8 (14 sanitizers) |
| `core/gate_c/engine.py` | Gate C full engine (`ensure_compilation_success`, convergence) |
| `core/gate_d_integration.py` | Gate D legacy LLM Governor path |
| `core/gate_d_deep_agent.py` | Gate D Deep Agent (LangGraph OBSERVE→PLAN→ACT) |
| `core/post_compilation_healing_module.py` | Gate D deterministic healers (18+) |
| `core/blueprint_planner.py` | Phase 4.5 deterministic blueprint mapper |
| `core/enhanced_variable_registry.py` | EVR — authoritative type registry |
| `core/wave_plan_consumer.py` | Wave-based batch orchestration |
| `api/app.py` | FastAPI REST endpoints |
| `core/gate_b_deep_agent.py` | Gate B.2 Deep Agent (compile→classify→correct) |
| `core/documentation_agent.py` | Phase 4.5b Javadoc enrichment |
| `core/idiomatic_agent.py` | Phase 5a deterministic AST transforms |
| `core/structural_completeness_checker.py` | Gate D.5 coverage verification |
| `core/complexity_tier_classifier.py` | SIMPLE / STANDARD / COMPLEX classification |
| `core/deterministic_seed_generator.py` | Reference implementation seed for LLM |
| `core/exception_mapping.py` | Exception taxonomy definitions |
