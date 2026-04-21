# COBOL to Java Conversion Engine - High-Level Design (HLD) v2.2

## Document History

| Version | Date | Changes |
|---------|------|---------|
| 1.0 | Jan 2026 | Initial architecture |
| 2.0 | Jan 31, 2026 | Added Pattern Library, Two-Phase Generation integration, updated flow diagrams |
| 2.1 | Jan 31, 2026 | Added Stage 5 Reviewer Agent, SQL Variable Mapping, Resource-Aware Processing |
| 2.2 | Feb 24, 2026 | Phase 0 IR Deduplication; Gate B.8 Guaranteed Post-LLM Validation; Phase 7 Post-Generation Type Consistency; Healing hardening (circuit breaker, max iterations, post-healing cleanup); Structural repair (java_structural_repair); DB2 host variable type table & healing hints; Testing report persistence |

---

## 1. System Overview

The Conversion Engine transforms COBOL programs into modern Spring Boot Java applications. It takes intermediate representation (IR) artifacts from the Analysis Engine and generates a complete, compilable multi-module Maven project.

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                        COBOL TO JAVA CONVERSION PIPELINE                     │
└─────────────────────────────────────────────────────────────────────────────┘

  ┌──────────────┐      ┌──────────────────┐      ┌───────────────────────┐
  │   ANALYSIS   │      │    CONVERSION    │      │   SPRING BOOT APP     │
  │    ENGINE    │ ───► │      ENGINE      │ ───► │   (Multi-Module)      │
  │              │      │                  │      │                       │
  │ • COBOL AST  │      │ • Code Gen       │      │ • main-module         │
  │ • IR.json    │      │ • LLM Assist     │      │ • shared-module       │
  │ • Blueprint  │      │ • Validation     │      │ • util-module         │
  └──────────────┘      └──────────────────┘      └───────────────────────┘
```

---

## 2. Input/Output Flow

### 2.1 Inputs (from Analysis Engine)

```
/input_artifacts/
├── unified/
│   ├── enriched_manifest.json    # Complete conversion blueprint
│   ├── generation_manifest.json  # Generation instructions
│   └── unified_architecture.json # Target architecture
├── analysis/
│   └── batch_{PROGRAM}/
│       └── ir/
│           └── IR.json           # Intermediate Representation
└── sources/
    └── *.cbl, *.cpy              # Original COBOL source
```

### 2.2 Outputs (Generated Spring Boot Project)

```
/output/{project}_converted/
├── pom.xml                       # Parent POM
├── compilation.log               # Maven build output
├── testing_report.json           # Gate D test results (v2.2)
├── main-module/
│   ├── pom.xml
│   └── src/main/java/.../
│       ├── MainApplication.java
│       └── service/
│           └── {Program}Service.java
├── shared-module/
│   ├── pom.xml
│   └── src/main/java/.../
│       ├── dto/
│       │   └── {Program}ProgramContext.java
│       ├── model/
│       │   └── {Entity}.java
│       ├── repository/
│       │   └── {Entity}Repository.java
│       └── exception/
│           └── *.java
└── util-module/
    ├── pom.xml
    └── src/main/java/.../
        └── math/
            └── CobolMath.java
```

---

## 3. Complete Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                              API LAYER (FastAPI)                                 │
│                              api/app.py                                          │
└─────────────────────────────────┬───────────────────────────────────────────────┘
                                  │
                                  ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│                           ORCHESTRATION LAYER                                    │
│  ┌─────────────────┐  ┌─────────────────┐  ┌─────────────────────────────────┐ │
│  │  core/runner.py │  │ core/generator  │  │ core/architecture_orchestrator  │ │
│  │                 │──│      .py        │──│            .py                  │ │
│  │ Entry Point     │  │ ConversionEngine│  │ Coordinates new architecture   │ │
│  └─────────────────┘  └────────┬────────┘  └─────────────────────────────────┘ │
└────────────────────────────────┼────────────────────────────────────────────────┘
                                 │
          ┌──────────────────────┼──────────────────────┐
          ▼                      ▼                      ▼
┌─────────────────┐  ┌─────────────────────┐  ┌─────────────────────┐
│  PHASE 1-4      │  │     PHASE 5         │  │    PHASE 6          │
│  DETERMINISTIC  │  │   LLM-ASSISTED      │  │   VALIDATION        │
│  GENERATORS     │  │   + TWO-PHASE       │  │   & HEALING         │
└────────┬────────┘  └──────────┬──────────┘  └──────────┬──────────┘
         │                      │                        │
         │                      ▼                        │
         │          ┌───────────────────────┐           │
         │          │  NEW ARCHITECTURE     │           │
         │          │  COMPONENTS           │           │
         │          │                       │           │
         │          │ • Ground Truth        │           │
         │          │ • Type Contract       │           │
         │          │ • Two-Phase Gen       │           │
         │          │ • Pattern Library     │           │
         │          │ • Confidence Scorer   │           │
         │          │ • Semantic Validator  │           │
         │          └───────────────────────┘           │
         │                      │                       │
         ▼                      ▼                       ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│                            UTILITY LAYER                                         │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐│
│  │ TypeMapper   │  │ NamingUtils  │  │ ConfigLoader │  │ PromptBuilder        ││
│  │              │  │              │  │              │  │                      ││
│  │type_mappings │  │ COBOL→Java   │  │ generation_  │  │ LLM prompt           ││
│  │.json         │  │ naming       │  │ config.yaml  │  │ construction         ││
│  └──────────────┘  └──────────────┘  └──────────────┘  └──────────────────────┘│
└─────────────────────────────────────────────────────────────────────────────────┘
                                 │
                                 ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│                           TEMPLATE LAYER (Jinja2)                                │
│                              templates/                                          │
│  ┌────────┐ ┌────────┐ ┌────────┐ ┌────────┐ ┌────────┐ ┌────────────────────┐ │
│  │DTO     │ │Entity  │ │Repo    │ │Service │ │POM     │ │Exception           │ │
│  │.j2     │ │.j2     │ │.j2     │ │.j2     │ │.j2     │ │.j2                 │ │
│  └────────┘ └────────┘ └────────┘ └────────┘ └────────┘ └────────────────────┘ │
└─────────────────────────────────────────────────────────────────────────────────┘
```

---

## 4. Generation Phases (Gate System)

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                          CONVERSION GATE PIPELINE v2.2                           │
└─────────────────────────────────────────────────────────────────────────────────┘

  PHASE 0       GATE A         GATE B.0      GATE B.1      GATE B.2    GATE B.8   GATE B.3
  (Optional)    (Setup)       (Registry)   (Structure)   (Business)  (Guaranteed)(Reviewer)
    │               │             │             │             │            │            │
    ▼               ▼             ▼             ▼             ▼            ▼            ▼
┌────────┐   ┌────────┐   ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐
│ IR     │   │ POM    │   │ Ground   │  │ Context  │  │ Service  │  │ 5 Critical│  │ Reviewer │
│ Dedup  │──►│ Config │──►│ Truth    │─►│ Entity   │─►│ Two-Phase│─►│Sanitizers│─►│ Agent    │
│        │   │ Utils  │   │ Type     │  │ Repo     │  │ Generator│  │ (always) │  │ Validate │
└────────┘   └────────┘   │ Contract │  │ Exception│  │ Patterns │  └──────────┘  └──────────┘
                          └──────────┘  └──────────┘  └──────────┘       │            │
                                                                          │            ▼
  PHASE 7          Gate C (Compile & Healing)                        Gate D (Test)
  (Type Consist)         │
    │                    ▼
    │              ┌──────────┐     ┌─────────────────────┐
    └─────────────►│ Maven    │────►│ Post-Healing        │
                   │ Compile  │     │ Cleanup (structural) │
                   │ Healing  │     │ Circuit breaker      │
                   │ (max 20) │     │ testing_report.json  │
                   └──────────┘     └─────────────────────┘

  NEW in v2.2:
  • Phase 0: IR deduplication (multi-program)
  • Gate B.8: Guaranteed post-LLM validation (5 sanitizers)
  • Phase 7: Post-generation type consistency (oscillation-safe)
  • Healing: circuit breaker, post-healing structural cleanup
  • DB2: host variable type table, healing hints
```

### Gate Details

| Gate / Phase | Name | Purpose | Components |
|--------------|------|---------|------------|
| **Phase 0** | IR Deduplication | Merge duplicate entities across programs (optional) | `ir_deduplication.py` (NEW v2.2) |
| **A** | Setup | Project structure & configuration | `PomGenerator`, `ConfigGenerator`, `UtilGenerator` |
| **B.0** | Registry | Build Ground Truth & Type Contract | `GroundTruthRegistry`, `TypeContract`, `ArchitectureOrchestrator` |
| **B.1** | Structure | Deterministic code generation | `ContextGenerator`, `EntityGenerator`, `RepositoryGenerator`, `ExceptionGenerator` |
| **B.2** | Business Logic | Two-Phase LLM generation | `TwoPhaseGenerator`, `ServiceGenerator`, `PatternLibrary` |
| **B.8** | Guaranteed Post-LLM Validation | Always-on 5 critical sanitizers after every method path | `GuaranteedPostLLMValidation` (NEW v2.2) |
| **B.3** | Reviewer Agent | Method-level validation & correction | `ReviewerAgent`, `IntentValidator`, `CorrectionCycleManager` |
| **Phase 7** | Post-Generation Type Consistency | Type fixes on written Java, convergence + oscillation check | `post_generation_type_consistency.py` (NEW v2.2) |
| **C** | Compile & Healing | Maven compile, healing (max 20 attempts), circuit breaker, post-healing cleanup | `JavaCompilationValidator`, `PostCompilationHealing`, `java_structural_repair` (NEW v2.2) |
| **D** | Test | Execute tests, write `testing_report.json` | `TestingOrchestrator` |

### 4.1 Phase 0: IR Deduplication (NEW v2.2)

Runs before Gate A when multiple programs or repo-level conversion is used. Merges duplicate entity/copybook definitions across programs so the same logical record is not generated twice.

- **File:** `core/ir_deduplication.py`
- **Config:** `generation.ir_deduplication.enabled` (default `false`), `min_programs` (e.g. 2)
- **Trigger:** At start of `generate_all()` when enabled and `len(ir_files) >= min_programs`

### 4.2 Gate B.8: Guaranteed Post-LLM Validation (NEW v2.2)

A single, always-on step that runs after every path that produces final method code (LLM + Pattern Library + post-processing). Applies 5 critical sanitizers; never skipped.

- **File:** `core/guaranteed_post_llm_validation.py`
- **Sanitizers:** (1) Invalid BigDecimal constructors, (2) Duplicate Optional blocks, (3) StringBuilder fixes, (4) Undeclared CICS/repository vars (heuristic), (5) Intra-class method arity (stub)
- **Integration:** `ServiceGenerator._apply_gate_b8()` after every `_post_process_llm_code` return path
- **Config:** `generation.gate_b8.enabled`, `generation.gate_b8.sanitizers`

### 4.3 Phase 7: Post-Generation Type Consistency (NEW v2.2)

Runs after all Java files are written and before Gate C (compile). Scans generated Java, applies deterministic type fixes (e.g. `BigDecimal.zero` → `BigDecimal.ZERO`), with max iterations and oscillation detection to avoid infinite loops.

- **File:** `core/post_generation_type_consistency.py`
- **Config:** `generation.type_consistency_phase.enabled`, `max_iterations`, `oscillation_check`

### 4.4 Healing Hardening & Structural Repair (NEW v2.2)

- **Circuit breaker:** After N consecutive healing attempts with no error-count reduction, healing stops (`generation.compilation.healing_circuit_breaker_failures`).
- **Max iterations:** Configurable `max_healing_attempts` (default 20).
- **Post-healing cleanup:** After each successful healing step, `java_structural_repair.post_healing_ast_cleanup()` runs on all Java files to remove garbage fragments and truncated-duplicate blocks (with safety guard so getters/setters are not removed).
- **File:** `core/java_structural_repair.py` — `post_healing_ast_cleanup()`, `remove_garbage_fragments()`, `remove_truncated_duplicates(safety_guard=True)`.
- **Config:** `generation.compilation.post_healing_cleanup`, `use_tree_sitter_cleanup` (reserved).

---

## 5. Stage 5: Reviewer Agent (NEW in v2.1)

### 5.1 Reviewer Agent Overview

The Reviewer Agent is a Python-based validation layer (Gate B.3) that sits between Phase 2 (Business Logic Generation) and Gate C (Compilation). It provides method-level validation with multi-pass correction cycles.

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                        STAGE 5: REVIEWER AGENT (v2.1)                            │
│                    backend_conversion_engine/reviewer_agent/                     │
└─────────────────────────────────────────────────────────────────────────────────┘

  Gate B.2 Output                   Gate B.3                       Gate C Input
  (Generated Java)                (Validation)                   (Validated Java)
        │                              │                               │
        ▼                              ▼                               ▼
  ┌─────────────┐    ┌───────────────────────────────────┐    ┌─────────────┐
  │ Service     │    │        REVIEWER AGENT              │    │ Maven       │
  │ Methods     │───►│                                    │───►│ Compilation │
  │ (LLM Gen)   │    │  ┌─────────────────────────────┐  │    │             │
  └─────────────┘    │  │   VALIDATION ENGINES        │  │    └─────────────┘
                     │  │                             │  │
                     │  │ • IntentValidator           │  │
                     │  │ • CompilationValidator      │  │
                     │  │ • RegistryValidator         │  │
                     │  │ • ImportManager             │  │
                     │  └─────────────────────────────┘  │
                     │                                    │
                     │  ┌─────────────────────────────┐  │
                     │  │   CORRECTION CYCLES         │  │
                     │  │   (max 5 iterations)        │  │
                     │  └─────────────────────────────┘  │
                     │                                    │
                     │  ┌─────────────────────────────┐  │
                     │  │   PERFORMANCE MANAGEMENT    │  │
                     │  │                             │  │
                     │  │ • ResourceManager           │  │
                     │  │ • ConcurrentProcessor       │  │
                     │  │ • MetricsCollector          │  │
                     │  └─────────────────────────────┘  │
                     └───────────────────────────────────┘
```

### 5.2 Reviewer Agent Component Structure

```
reviewer_agent/
├── core/
│   ├── reviewer_agent.py          # Main orchestrator (ReviewerAgent class)
│   ├── validation_manager.py      # Coordinates validation engines
│   └── correction_cycle_manager.py # Multi-pass correction loops
│
├── validation/
│   ├── intent_validator.py        # COBOL IR vs Java implementation
│   ├── compilation_validator.py   # Syntax, imports, constructors
│   ├── registry_validator.py      # Field naming, types
│   └── import_manager.py          # Import resolution, shadowing prevention
│
├── performance/
│   ├── resource_manager.py        # Memory/CPU monitoring
│   ├── concurrent_processor.py    # Parallel validation with adaptive concurrency
│   ├── metrics_collector.py       # Performance metrics
│   └── performance_monitor.py     # Real-time monitoring
│
├── error/
│   ├── error_handler.py           # Retry logic with exponential backoff
│   ├── circuit_breaker.py         # Failure protection
│   └── notification_system.py     # Operator alerts
│
├── feedback/
│   └── feedback_generator.py      # Generates correction feedback
│
├── models/
│   ├── validation_models.py       # ValidationResult, ValidationIssue
│   ├── cobol_models.py            # COBOL-specific data models
│   └── error_models.py            # Error classification models
│
└── pipeline/
    ├── pipeline_orchestrator.py   # Full pipeline integration
    └── pipeline_config.py         # Pipeline configuration
```

### 5.3 Validation Engines

| Engine | Purpose | Checks |
|--------|---------|--------|
| **IntentValidator** | COBOL-Java semantic equivalence | IR statements mapped, operation coverage |
| **CompilationValidator** | Pre-compilation readiness | Syntax, balanced braces, valid imports |
| **RegistryValidator** | Ground truth compliance | Field names, method signatures, types |
| **ImportManager** | Import resolution | Missing imports, shadowing conflicts |

### 5.4 Resource-Aware Processing

The Reviewer Agent includes adaptive resource management to prevent system overload:

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ ResourceManager (resource_manager.py)                                         │
│                                                                               │
│  Thresholds:                                                                  │
│  ├─ Memory Warning:    85% (triggers scale down)                             │
│  ├─ Memory Recovery:   65% (allows scale up)                                 │
│  ├─ CPU High:          85% (triggers scale down)                             │
│  └─ CPU Recovery:      65% (allows scale up)                                 │
│                                                                               │
│  Behavior:                                                                    │
│  • Hysteresis buffer zone (65-85%) prevents oscillation                      │
│  • 10-second cooldown between adjustments                                    │
│  • Tasks re-queued (NOT skipped) when resources constrained                  │
└──────────────────────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────────────────────┐
│ ConcurrentProcessor (concurrent_processor.py)                                 │
│                                                                               │
│  Processing Strategies:                                                       │
│  ├─ FIXED_CONCURRENCY:    Static worker count                                │
│  ├─ ADAPTIVE_CONCURRENCY: Adjusts based on throughput                        │
│  └─ RESOURCE_AWARE:       Adjusts based on CPU/memory (default)              │
│                                                                               │
│  Concurrency: min=1, max=16, auto-scales based on cpu_cores                  │
└──────────────────────────────────────────────────────────────────────────────┘
```

### 5.5 Correction Cycle Flow

```
  Generated Method
        │
        ▼
  ┌─────────────┐     ┌─────────────┐     ┌─────────────┐
  │  Intent     │────►│ Compilation │────►│  Registry   │
  │  Validator  │     │  Validator  │     │  Validator  │
  └─────────────┘     └─────────────┘     └─────────────┘
        │                   │                   │
        └───────────────────┴───────────────────┘
                            │
                      [Issues Found?]
                            │
              ┌─────────────┴─────────────┐
              │                           │
            NO ▼                        YES ▼
       ┌───────────┐              ┌───────────────┐
       │ Pass to   │              │ Generate      │
       │ Gate C    │              │ Feedback JSON │
       └───────────┘              └───────┬───────┘
                                          │
                                          ▼
                                  ┌───────────────┐
                                  │ LLM Correction│
                                  │ (self-heal)   │
                                  └───────┬───────┘
                                          │
                                    [iteration++]
                                          │
                                   (repeat if < 5)
```

### 5.6 Integration Point

The Reviewer Agent integrates via `core/reviewer_agent_integration.py`:

```python
# Integration API
from core.reviewer_agent_integration import ReviewerAgentIntegration

integration = ReviewerAgentIntegration()
validated_code, feedback = await integration.validate_method(
    java_code=generated_method,
    cobol_ir=paragraph_ir,
    context=generation_context
)
```

---

## 6. SQL Variable Mapping Enhancement (NEW in v2.1)

### 6.1 Problem Solved

The LLM was confusing SQLCODE with host variables (e.g., HCUSTID) because SQL-related fields were missing from the variable mapping sent to the LLM.

### 6.2 Solution

The `ServiceGenerator._build_variable_mapping()` method now explicitly includes:

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                    SQL VARIABLE MAPPING (service_generator.py)                   │
└─────────────────────────────────────────────────────────────────────────────────┘

┌────────────────────────┬──────────────────┬─────────────────────────────────────┐
│ COBOL Field            │ Java Field       │ Type                                │
├────────────────────────┼──────────────────┼─────────────────────────────────────┤
│ SQLCODE                │ sqlCode          │ Integer                             │
│ SQLERRMC               │ sqlerrmc         │ String                              │
│ C1-RESULTS             │ customerRows     │ java.util.List<CustomerResult>      │
│ {CURSOR}-RESULTS       │ {cursor}Rows     │ java.util.List<{CursorDTO}>         │
└────────────────────────┴──────────────────┴─────────────────────────────────────┘
```

### 6.3 SQL-Specific LLM Guidance

The `PromptBuilder` now includes dedicated SQL guidance section:

```
╔═══════════════════════════════════════════════════════════════╗
║  SQL-SPECIFIC FIELDS (CRITICAL FOR DATABASE PROGRAMS!)        ║
╚═══════════════════════════════════════════════════════════════╝

⚠️ SQLCODE HANDLING (MUST USE THESE EXACT METHODS!):
  COBOL: IF SQLCODE = ZERO          → Java: if (ctx.getSqlCode() == null || ctx.getSqlCode() == 0)
  COBOL: IF SQLCODE NOT = ZERO      → Java: if (ctx.getSqlCode() != null && ctx.getSqlCode() != 0)
  COBOL: IF SQLCODE = 100           → Java: if (ctx.getSqlCode() != null && ctx.getSqlCode() == 100)
  
  ✅ CORRECT: ctx.getSqlCode(), ctx.setSqlCode(0)
  ❌ WRONG:   ctx.getHcustid() for SQLCODE (HCUSTID is a different field!)

📋 CURSOR RESULT HANDLING:
  COBOL: DECLARE C1 CURSOR...       → Java: ctx.getCustomerRows() returns List<CustomerResult>
  COBOL: FETCH C1 INTO :HCUSTID...  → Java: for (CustomerResult row : ctx.getCustomerRows())
```

### 6.4 DB2 Host Variable Type Table (NEW v2.2)

Config-driven mapping of COBOL host variable name suffixes to Java types, included in SQL-related prompts via `PromptBuilder._build_sql_host_variable_type_table()`.

- **Config:** `generation.sql_host_variable_types` (e.g. `-AMT` → `java.math.BigDecimal`, `-ID` → `java.lang.Long`, `-DATE` → `java.time.LocalDate`).
- **Use:** Ensures LLM uses correct types for DB2 host variables in generated code.

### 6.5 DB2 Hints in Post-Compilation Healing (NEW v2.2)

When a compilation error message suggests SQLCODE, SQLCA, or host variable issues, the healing module attaches a DB2-specific hint (logged and available for future healer steps).

- **File:** `core/post_compilation_healing_module.py` — `_get_db2_hint(message)`.
- **Examples:** “Use ctx.getSqlCode() / ctx.setSqlCode() for SQLCODE”; “DB2 host variable: ensure type matches (*-AMT→BigDecimal, *-ID→Long).”

---

## 7. Core Architecture Components (v2.0)

### 7.1 Component Overview

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                    NEW ARCHITECTURE COMPONENTS (v2.0)                            │
│                              core/                                               │
└─────────────────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────────────────┐
│                          ARCHITECTURE ORCHESTRATOR                               │
│                       core/architecture_orchestrator.py                          │
│                                                                                  │
│  Central coordinator for all new architecture components                         │
│  • Initializes components per program                                            │
│  • Provides unified API for validation                                           │
│  • Generates comprehensive reports                                               │
└──────────────────────────────────┬──────────────────────────────────────────────┘
                                   │
        ┌──────────────────────────┼──────────────────────────┐
        │                          │                          │
        ▼                          ▼                          ▼
┌───────────────────┐  ┌───────────────────┐  ┌───────────────────┐
│ GROUND TRUTH      │  │   TYPE CONTRACT   │  │ TWO-PHASE         │
│ REGISTRY          │  │                   │  │ GENERATOR         │
│                   │  │                   │  │                   │
│ ground_truth_     │  │ type_contract.py  │  │ two_phase_        │
│ registry.py       │  │                   │  │ generator.py      │
│                   │  │                   │  │                   │
│ • Valid getters   │  │ • Frozen types    │  │ • Phase 1: Gen    │
│ • Valid setters   │  │ • PIC→Java map    │  │ • Phase 2: Verify │
│ • Entity methods  │  │ • Type checks     │  │ • Self-correct    │
│ • Repo methods    │  │ • Consistency     │  │ • Max 3 iters     │
└───────────────────┘  └───────────────────┘  └───────────────────┘
        │                          │                          │
        └──────────────────────────┼──────────────────────────┘
                                   │
        ┌──────────────────────────┼──────────────────────────┐
        │                          │                          │
        ▼                          ▼                          ▼
┌───────────────────┐  ┌───────────────────┐  ┌───────────────────┐
│ PATTERN LIBRARY   │  │ CONFIDENCE        │  │ SEMANTIC          │
│                   │  │ SCORER            │  │ VALIDATOR         │
│ pattern_library   │  │                   │  │                   │
│ .py               │  │ confidence_       │  │ semantic_         │
│                   │  │ scorer.py         │  │ equivalence_      │
│ • 30+ patterns    │  │                   │  │ validator.py      │
│ • Context fixes   │  │ • Complexity      │  │                   │
│ • Entity fixes    │  │   analysis        │  │ • IR coverage     │
│ • Type fixes      │  │ • Risk scoring    │  │ • Statement map   │
│ • Syntax fixes    │  │ • Auto-approve    │  │ • Missing ops     │
└───────────────────┘  └───────────────────┘  └───────────────────┘
```

### 7.2 Ground Truth Registry

**File:** `core/ground_truth_registry.py`

Pre-computes and freezes all valid code elements at Gate B.0:

```
┌─────────────────────────────────────────────────────────────────┐
│                    GROUND TRUTH REGISTRY                         │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  Context Methods:                                                │
│  ┌─────────────────────────────────────────────────────────────┐│
│  │ getWorkTransDate()  setWorkTransDate()                      ││
│  │ getWorkTransTime()  setWorkTransTime()                      ││
│  │ getCurrentDate()    setCurrentDate()                        ││
│  │ getWorkBalance()    setWorkBalance()                        ││
│  └─────────────────────────────────────────────────────────────┘│
│                                                                  │
│  Entity Methods:                                                 │
│  ┌─────────────────────────────────────────────────────────────┐│
│  │ TransactionRecord: getTransAccountNumber(), getTransAmount()││
│  │ AccountRecord: getAccountNumber(), getAccountBalance()      ││
│  └─────────────────────────────────────────────────────────────┘│
│                                                                  │
│  Repository Methods:                                             │
│  ┌─────────────────────────────────────────────────────────────┐│
│  │ findById(), save(), findAll(), deleteById()                 ││
│  │ findByAccountNumber() (custom)                              ││
│  └─────────────────────────────────────────────────────────────┘│
│                                                                  │
│  Status: FROZEN (immutable after Gate B.0)                       │
└─────────────────────────────────────────────────────────────────┘
```

**Key API:**
- `validate_method_call(code)` - Check if method exists
- `auto_correct_code(code)` - Fix invalid method calls
- `get_correct_method(abbrev)` - Get correct name for abbreviation

### 7.3 Type Contract

**File:** `core/type_contract.py`

Immutable type mappings built once at Gate B.0:

```
┌─────────────────────────────────────────────────────────────────┐
│                      TYPE CONTRACT                               │
│                   (Generated at Gate B.0)                        │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  COBOL Field           │  Java Type   │  Source (PIC)           │
│  ──────────────────────┼──────────────┼─────────────────────    │
│  WS-ACCOUNT-NUMBER     │  Long        │  PIC 9(10)              │
│  WS-BALANCE            │  BigDecimal  │  PIC 9(10)V99           │
│  WS-NAME               │  String      │  PIC X(30)              │
│  WS-QUANTITY           │  Integer     │  PIC 9(5)               │
│  CURRENT-DATE          │  Integer     │  PIC 9(8)               │
│                                                                  │
├─────────────────────────────────────────────────────────────────┤
│  Status: FROZEN (immutable after Gate B.0)                       │
│                                                                  │
│  Consumers:                                                      │
│    ✓ ContextGenerator                                           │
│    ✓ ServiceGenerator                                           │
│    ✓ EntityGenerator                                            │
│    ✓ TwoPhaseGenerator                                          │
│    ✓ PatternLibrary                                             │
└─────────────────────────────────────────────────────────────────┘
```

**Key API:**
- `get_type(field_name)` - Get Java type for any field
- `get_substring_fix(field)` - Get conversion for substring on non-String
- `validate_assignment(target, source)` - Check type compatibility

### 7.4 Two-Phase Generator

**File:** `core/two_phase_generator.py`

**Status: Integrated into ServiceGenerator (v2.0)**

```
┌─────────────────────────────────────────────────────────────────┐
│                     TWO-PHASE GENERATION                         │
└─────────────────────────────────────────────────────────────────┘

                         ┌─────────────────────┐
                         │  ServiceGenerator   │
                         │  requests method    │
                         └──────────┬──────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────┐
│ PHASE 1: Initial Generation                                     │
│                                                                  │
│  Prompt:                                                         │
│  ┌─────────────────────────────────────────────────────────────┐│
│  │ "Generate Java method for PERFORM-CALCULATION paragraph"    ││
│  │                                                              ││
│  │ Context: [variable mapping, entities, repositories]         ││
│  └─────────────────────────────────────────────────────────────┘│
│                              │                                   │
│                              ▼                                   │
│                    [LLM generates code]                          │
│                              │                                   │
└──────────────────────────────┼──────────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────────┐
│ PHASE 2: Validation & Self-Correction (max 3 iterations)        │
│                                                                  │
│  ┌─────────────────────────────────────────────────────────────┐│
│  │ Validate against Ground Truth Registry:                      ││
│  │  • Check all method calls exist                              ││
│  │  • Check type compatibility                                  ││
│  │  • Check field references                                    ││
│  └─────────────────────────────────────────────────────────────┘│
│                              │                                   │
│                    ┌─────────┴─────────┐                        │
│                    │                   │                        │
│               [No Issues]         [Issues Found]                │
│                    │                   │                        │
│                    ▼                   ▼                        │
│              Return Code      ┌────────────────────┐            │
│                               │ Correction Prompt  │            │
│                               │                    │            │
│                               │ "Here are ONLY     │            │
│                               │  valid methods:    │            │
│                               │  [list]            │            │
│                               │  Fix these issues" │            │
│                               └────────┬───────────┘            │
│                                        │                        │
│                                        ▼                        │
│                              [LLM self-corrects]                │
│                                        │                        │
│                                  (repeat if needed)             │
└──────────────────────────────────────────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────────┐
│ POST-PROCESSING: Pattern Library + Fixes                         │
│                                                                  │
│  Apply Pattern Library (30+ patterns)                            │
│  Apply post-processing fixes                                     │
│  Return final validated code                                     │
└─────────────────────────────────────────────────────────────────┘
```

### 7.5 Pattern Library

**File:** `core/pattern_library.py`

**Status: NEW in v2.0**

Centralized library of 30+ patterns for fixing LLM-generated code:

```
┌─────────────────────────────────────────────────────────────────┐
│                      PATTERN LIBRARY                             │
│                   core/pattern_library.py                        │
└─────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────┐
│  Category                    │ Patterns │ Purpose               │
│  ────────────────────────────┼──────────┼─────────────────────  │
│  context_method_fixes        │    5     │ Fix wrong ctx methods │
│  setter_getter_confusion     │    5     │ Fix setter as getter  │
│  entity_method_fixes         │    7     │ Fix shortened names   │
│  type_conversion_fixes       │    1     │ Integer.substring()   │
│  syntax_fixes                │    3     │ BigDecimal.ZERO       │
│  date_time_fixes             │    6     │ Substring→Integer     │
│  general_fixes               │    4     │ Empty setters         │
│  ────────────────────────────┼──────────┼─────────────────────  │
│  TOTAL                       │   31     │                       │
└─────────────────────────────────────────────────────────────────┘

Example Patterns:
┌─────────────────────────────────────────────────────────────────┐
│  Pattern: getTransAmount_to_getCurrentDate                       │
│  ─────────────────────────────────────────                      │
│  Before: ctx.getTransAmount()                                    │
│  After:  ctx.getCurrentDate()                                    │
│                                                                  │
│  Pattern: transaction_getAccountNumber                           │
│  ─────────────────────────────────────────                      │
│  Before: transaction.getAccountNumber()                          │
│  After:  transaction.getTransAccountNumber()                     │
│                                                                  │
│  Pattern: bigdecimal_zero                                        │
│  ─────────────────────────────────────────                      │
│  Before: BigDecimal.zero                                         │
│  After:  BigDecimal.ZERO                                         │
└─────────────────────────────────────────────────────────────────┘
```

**Key API:**
- `apply_all_fixes(code)` - Apply all patterns, return (fixed_code, applied_fixes)
- `apply_category(code, category)` - Apply patterns from specific category
- `get_pattern_count()` - Get total number of patterns

### 7.6 Confidence Scorer

**File:** `core/confidence_scorer.py`

Scores paragraph complexity to prioritize review:

```
┌─────────────────────────────────────────────────────────────────┐
│                   CONFIDENCE SCORING                             │
└─────────────────────────────────────────────────────────────────┘

┌──────────────────────────────┬───────────────┬──────────────────┐
│  Complexity Indicator        │  Confidence   │  Action          │
├──────────────────────────────┼───────────────┼──────────────────┤
│  Simple MOVE/IF statements   │  HIGH (90%+)  │  Auto-approve    │
│  COMPUTE with formulas       │  MEDIUM (70%) │  Standard review │
│  PERFORM with loops          │  MEDIUM (60%) │  Enhanced review │
│  SQL operations (EXEC SQL)   │  LOW (40%)    │  Human review    │
│  File I/O (OPEN/READ/WRITE)  │  LOW (30%)    │  Human review    │
│  Nested PERFORM loops        │  LOW (50%)    │  Enhanced review │
│  CALL to subprograms         │  LOW (40%)    │  Human review    │
└──────────────────────────────┴───────────────┴──────────────────┘
```

### 7.7 Semantic Equivalence Validator

**File:** `core/semantic_equivalence_validator.py`

Validates generated code covers all IR statements:

```
┌─────────────────────────────────────────────────────────────────┐
│                 SEMANTIC EQUIVALENCE VALIDATOR                   │
└─────────────────────────────────────────────────────────────────┘

Step 1: Parse IR.json paragraph statements
Step 2: Parse generated Java method
Step 3: Map COBOL operations to Java patterns
Step 4: Report coverage

┌─────────────────────────────────────────────────────────────────┐
│  IR.json Statement       │  Generated Java           │  Status  │
│  ────────────────────────┼───────────────────────────┼────────  │
│  MOVE A TO B             │  ctx.setB(ctx.getA())     │  ✓ Match │
│  ADD C TO D              │  d = d.add(ctx.getC())    │  ✓ Match │
│  IF E > 100              │  if (e.compareTo(...))    │  ✓ Match │
│  PERFORM CALC-TAX        │  calcTax(ctx)             │  ✓ Match │
│  WRITE OUTPUT-REC        │  repository.save(...)     │  ✓ Match │
└─────────────────────────────────────────────────────────────────┘

Coverage Score: 5/5 (100%)
```

---

## 8. Service Generator Flow (v2.0)

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                    SERVICE GENERATOR FLOW (v2.0)                                 │
│                  generators/service_generator.py                                 │
└─────────────────────────────────────────────────────────────────────────────────┘

  IR.json (Paragraphs)
         │
         ▼
┌─────────────────────┐
│ For each paragraph  │
└──────────┬──────────┘
           │
           ▼
    ┌──────────────┐         ┌──────────────────────┐
    │ Deterministic│   YES   │ Simple Control Flow? │
    │ Generation   │◄────────│ (MOVE, IF, PERFORM)  │
    └──────┬───────┘         └──────────────────────┘
           │                            │ NO
           │                            ▼
           │                 ┌──────────────────────┐
           │                 │   PromptBuilder      │
           │                 │   Build LLM prompt   │
           │                 └──────────┬───────────┘
           │                            │
           │                            ▼
           │       ┌────────────────────────────────────────────┐
           │       │     TWO-PHASE GENERATION (if enabled)      │
           │       │                                            │
           │       │  ┌────────────────────────────────────┐   │
           │       │  │ Phase 1: LLM generates initial code│   │
           │       │  └──────────────────┬─────────────────┘   │
           │       │                     │                      │
           │       │  ┌──────────────────▼─────────────────┐   │
           │       │  │ Phase 2: Validate vs Ground Truth  │   │
           │       │  │ Self-correct if issues (max 3x)    │   │
           │       │  └──────────────────┬─────────────────┘   │
           │       │                     │                      │
           │       └─────────────────────┼──────────────────────┘
           │                             │
           │                             ▼
           │                 ┌──────────────────────┐
           │                 │   PATTERN LIBRARY    │
           │                 │   Apply 30+ patterns │
           │                 │   to fix LLM errors  │
           │                 └──────────┬───────────┘
           │                            │
           │                            ▼
           │                 ┌──────────────────────┐
           │                 │   POST-PROCESSING    │
           │                 │                      │
           │                 │ • Fix abbreviations  │
           │                 │ • Fix type mismatches│
           │                 │ • Fix nested methods │
           │                 │ • Fix COBOL syntax   │
           │                 │ • Fix entity methods │
           │                 │ • Fix variable casing│
           │                 └──────────┬───────────┘
           │                            │
           └────────────────────────────┤
                                        ▼
                             ┌──────────────────────┐
                             │  Combine Methods     │
                             │  into Service Class  │
                             └──────────────────────┘
```

---

## 9. Post-Processing Pipeline (v2.0)

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                     POST-PROCESSING PIPELINE (v2.0)                              │
│              (9 Specialized Fix Methods + Pattern Library)                       │
└─────────────────────────────────────────────────────────────────────────────────┘

  LLM Generated Code
         │
         ▼
  ┌──────────────────────────────────────────────────────────────────────────────┐
  │ 1. PATTERN LIBRARY (31 patterns)                                              │
  │    • Context method fixes (5)                                                 │
  │    • Setter/getter confusion (5)                                              │
  │    • Entity method fixes (7)                                                  │
  │    • Type conversion fixes (1)                                                │
  │    • Syntax fixes (3)                                                         │
  │    • Date/time fixes (6)                                                      │
  │    • General fixes (4)                                                        │
  └──────────────────────────────────────────────────────────────────────────────┘
         │
         ▼
  ┌──────────────────────────────────────────────────────────────────────────────┐
  │ 2. FIX CONTEXT METHOD HALLUCINATIONS                                          │
  │    ctx.getTransAmount()  ───────►  ctx.getCurrentDate()                       │
  │    ctx.setWorkTransAmount(date)  ─►  ctx.setCurrentDate(date)                 │
  └──────────────────────────────────────────────────────────────────────────────┘
         │
         ▼
  ┌──────────────────────────────────────────────────────────────────────────────┐
  │ 3. FIX ENTITY METHOD NAMES                                                    │
  │    trans.getAccountNumber()  ───────►  trans.getTransAccountNumber()          │
  │    trans.getAmount()  ───────►  trans.getTransAmount()                        │
  └──────────────────────────────────────────────────────────────────────────────┘
         │
         ▼
  ┌──────────────────────────────────────────────────────────────────────────────┐
  │ 4. FIX VARIABLE CASING                                                        │
  │    inputaccountnumber → inputAccountNumber (match declaration)                │
  └──────────────────────────────────────────────────────────────────────────────┘
         │
         ▼
  ┌──────────────────────────────────────────────────────────────────────────────┐
  │ 5. FIX INTEGER SUBSTRING                                                      │
  │    ctx.getYear().substring(...)  ───────►  String.valueOf(ctx.getYear())...   │
  └──────────────────────────────────────────────────────────────────────────────┘
         │
         ▼
  ┌──────────────────────────────────────────────────────────────────────────────┐
  │ 6. FIX SUBSTRING TO INTEGER SETTER                                            │
  │    ctx.setDisplayMonth(str.substring())  ───────►                             │
  │    ctx.setDisplayMonth(Integer.parseInt(str.substring()))                     │
  └──────────────────────────────────────────────────────────────────────────────┘
         │
         ▼
  ┌──────────────────────────────────────────────────────────────────────────────┐
  │ 7. FIX TYPE MISMATCHES                                                        │
  │    Integer accountNum = ...  ───────►  Long accountNum = ...                  │
  │    ctx.setTransDeposit(intVal)  ───────►  ctx.setTransDeposit(String.valueOf) │
  └──────────────────────────────────────────────────────────────────────────────┘
         │
         ▼
  ┌──────────────────────────────────────────────────────────────────────────────┐
  │ 8. FIX ABBREVIATED METHOD NAMES                                               │
  │    ctx.getTransDate()  ───────►  ctx.getWorkTransDate()                       │
  └──────────────────────────────────────────────────────────────────────────────┘
         │
         ▼
  ┌──────────────────────────────────────────────────────────────────────────────┐
  │ 9. FIX NESTED METHOD DEFINITIONS                                              │
  │    Remove helper methods defined inside other methods (invalid Java)          │
  └──────────────────────────────────────────────────────────────────────────────┘
         │
         ▼
  Validated Code
```

---

## 10. Healing Layer

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                        POST-COMPILATION HEALING                                  │
│                  core/post_compilation_healing_module.py                         │
└─────────────────────────────────────────────────────────────────────────────────┘

  Maven Compilation Error
         │
         ▼
  ┌──────────────────────────────────────────────────────────────────────────────┐
  │                     ERROR PATTERN RECOGNITION                                 │
  └──────────────────────────────────────────────────────────────────────────────┘
         │
         ├──► "package X does not exist"  ──────►  Generate stub class
         │
         ├──► "cannot find symbol: class X" ────►  Generate stub class
         │
         ├──► "cannot find symbol: method X" ───►  Add method stub
         │
         └──► "incompatible types" ─────────────►  Add type conversion
         
  ┌──────────────────────────────────────────────────────────────────────────────┐
  │                     MODULE-AWARE HEALING                                      │
  │                                                                              │
  │  Detects target module from error path and generates stubs in correct        │
  │  location: main-module/, shared-module/, or util-module/                     │
  └──────────────────────────────────────────────────────────────────────────────┘
```

---

## 11. Configuration System

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                        CONFIGURATION SYSTEM (v2.0)                               │
└─────────────────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────────────────┐
│                            ConfigLoader                                          │
│                         utils/config_loader.py                                   │
│                           (Singleton)                                            │
└───────────────────────────────────┬─────────────────────────────────────────────┘
                                    │
                ┌───────────────────┼───────────────────┬───────────────────┐
                ▼                   ▼                   ▼                   ▼
    ┌───────────────────┐ ┌───────────────────┐ ┌───────────────────┐ ┌─────────┐
    │ generation_config │ │ type_mappings     │ │ architecture:     │ │ .env    │
    │ .yaml             │ │ .json             │ │ (in config.yaml)  │ │         │
    │                   │ │                   │ │                   │ │ API Keys│
    │ • Packages        │ │ • PIC → Java Type │ │ • enable_ground_  │ │ LLM Cfg │
    │ • Modules         │ │ • Special types   │ │   truth: true     │ │         │
    │ • Patterns        │ │ • Customizations  │ │ • enable_two_     │ │         │
    │ • SQL Reserved    │ │                   │ │   phase: true     │ │         │
    │                   │ │                   │ │ • max_iterations  │ │         │
    └───────────────────┘ └───────────────────┘ └───────────────────┘ └─────────┘
```

### Architecture Configuration

```yaml
# generation_config.yaml
architecture:
  enable_ground_truth: true
  enable_type_contract: true
  enable_two_phase_generation: true
  max_two_phase_iterations: 3
  confidence_threshold: 0.6
  enable_semantic_validation: true
```

### New Configuration (v2.2)

```yaml
# Phase 0: IR deduplication (multi-program)
generation.ir_deduplication:
  enabled: false
  min_programs: 2

# Gate B.8: Guaranteed post-LLM validation
generation.gate_b8:
  enabled: true
  sanitizers: [bigdecimal_constructors, duplicate_optional_blocks, ...]

# Phase 7: Post-generation type consistency
generation.type_consistency_phase:
  enabled: true
  max_iterations: 5
  oscillation_check: true

# Compilation & healing hardening
generation.compilation:
  max_healing_attempts: 20
  healing_circuit_breaker_failures: 3
  post_healing_cleanup: true
  use_tree_sitter_cleanup: false

# DB2 host variable types (suffix → Java type)
generation.sql_host_variable_types:
  "-AMT": "java.math.BigDecimal"
  "-ID": "java.lang.Long"
  "-DATE": "java.time.LocalDate"
  # ...

# Testing
generation.testing.include_math_validation: true
```

---

## 12. File Structure (v2.2)

```
backend_conversion_engine/
├── api/
│   └── app.py                           # FastAPI endpoints + loguru config
├── config/
│   ├── generation_config.yaml           # Package, module, pattern, architecture config
│   └── type_mappings.json               # COBOL to Java type rules
├── core/
│   ├── generator.py                     # Main ConversionEngine orchestrator
│   ├── runner.py                        # Entry point
│   ├── llm_client.py                    # LLM API wrapper
│   ├── file_writer.py                   # Output file management
│   ├── java_compilation_validator.py
│   ├── post_compilation_healing_module.py  # + DB2 hints (v2.2)
│   ├── reviewer_agent_integration.py    # Stage 5 integration (v2.1)
│   ├── ir_deduplication.py              # Phase 0 (NEW v2.2)
│   ├── guaranteed_post_llm_validation.py # Gate B.8 (NEW v2.2)
│   ├── post_generation_type_consistency.py # Phase 7 (NEW v2.2)
│   ├── java_structural_repair.py        # Post-healing cleanup (NEW v2.2)
│   │
│   # ARCHITECTURE COMPONENTS (v2.0)
│   ├── architecture_orchestrator.py     # Central coordinator
│   ├── ground_truth_registry.py         # Valid methods registry
│   ├── type_contract.py                 # Immutable type mappings
│   ├── two_phase_generator.py           # Generate → Verify → Fix
│   ├── pattern_library.py               # 31 fix patterns
│   ├── confidence_scorer.py             # Paragraph complexity scoring
│   └── semantic_equivalence_validator.py # IR coverage check
│
├── generators/
│   ├── context_generator.py             # ProgramContext DTO (+ SQL fields)
│   ├── entity_generator.py              # JPA Entities
│   ├── repository_generator.py          # Spring Data Repos
│   ├── service_generator.py             # Business Logic (+ SQL var mapping v2.1)
│   ├── pom_generator.py                 # Maven POMs
│   └── exception_generator.py           # Custom Exceptions
│
├── reviewer_agent/                      # STAGE 5 - NEW in v2.1
│   ├── __init__.py                      # Package exports
│   ├── core/
│   │   ├── reviewer_agent.py            # Main orchestrator
│   │   ├── validation_manager.py        # Validation coordination
│   │   └── correction_cycle_manager.py  # Multi-pass correction
│   ├── validation/
│   │   ├── intent_validator.py          # IR ↔ Java semantic check
│   │   ├── compilation_validator.py     # Syntax validation
│   │   ├── registry_validator.py        # Field/method validation
│   │   └── import_manager.py            # Import resolution
│   ├── performance/
│   │   ├── resource_manager.py          # Memory/CPU monitoring
│   │   ├── concurrent_processor.py      # Adaptive concurrency
│   │   ├── metrics_collector.py         # Performance metrics
│   │   └── performance_monitor.py       # Real-time monitoring
│   ├── error/
│   │   ├── error_handler.py             # Retry logic
│   │   ├── circuit_breaker.py           # Failure protection
│   │   └── notification_system.py       # Operator alerts
│   ├── feedback/
│   │   └── feedback_generator.py        # Correction feedback
│   ├── models/
│   │   ├── validation_models.py         # Data models
│   │   └── error_models.py              # Error classification
│   └── pipeline/
│       ├── pipeline_orchestrator.py     # Full pipeline integration
│       └── pipeline_config.py           # Configuration
│
├── templates/                           # Jinja2 templates
│   ├── dto/
│   ├── entity/
│   ├── repository/
│   ├── service/
│   └── pom/
├── utils/
│   ├── type_mapper.py                   # Centralized type mapping
│   ├── config_loader.py                 # Config singleton
│   ├── naming_utils.py                  # COBOL→Java naming
│   └── prompt_builder.py                # LLM prompt (+ SQL guidance, host-var table v2.2)
└── architecture/                        # HLD and strategy docs (this repo)
    ├── ARCHITECTURE_HLD_v2.md           # This document
    ├── ARCHITECTURE_COMPARISON_RAGHAV_VS_RAJESH.md
    └── IMPLEMENTATION_STRATEGY_RAGHAV_RAJESH.md
```

**Output (v2.2):** `testing_report.json` is written in the project output directory after Gate D.

---

## 13. Key Design Decisions

| Decision | Rationale |
|----------|-----------|
| **Multi-Module Maven** | Separation of concerns: main (entry), shared (DTOs/entities), util (helpers) |
| **Deterministic + LLM Hybrid** | Simple code is generated deterministically; complex business logic uses LLM |
| **Gate-Based Pipeline** | Each gate validates before proceeding; enables rollback and debugging |
| **Centralized Type Mapping** | Single source of truth (`type_mappings.json`) ensures consistency |
| **Ground Truth Registry** | Pre-computed valid methods prevent hallucinations |
| **Type Contract** | Immutable types ensure consistency across generators |
| **Two-Phase Generation** | LLM self-correction reduces post-processing burden |
| **Pattern Library** | Centralized, maintainable patterns for common LLM mistakes |
| **Confidence Scoring** | Focus review effort on complex paragraphs |
| **Post-Processing Fixes** | 9 specialized methods catch LLM mistakes automatically |
| **Healing Layer** | Generates stub classes to fix missing dependencies |
| **Stage 5 Reviewer Agent** | Multi-pass validation catches issues before compilation (NEW v2.1) |
| **SQL Variable Mapping** | Explicit SQLCODE/cursor fields prevent LLM confusion (v2.1) |
| **Resource-Aware Processing** | Graceful degradation under load, no skipped tasks (v2.1) |
| **Phase 0 IR Deduplication** | Clean IR for multi-program; merge duplicate entities (NEW v2.2) |
| **Gate B.8** | Guaranteed post-LLM validation; 5 sanitizers always run (NEW v2.2) |
| **Phase 7 Type Consistency** | Post-file-writing type fixes with oscillation detection (NEW v2.2) |
| **Healing Hardening** | Circuit breaker, max 20 attempts, post-healing structural cleanup (NEW v2.2) |
| **DB2 Host Variable Table** | Config-driven suffix→type for prompts; healing hints for SQL errors (NEW v2.2) |

---

## 14. Implementation Status

| Component | Status | Integration |
|-----------|--------|-------------|
| Ground Truth Registry | ✅ Implemented | Orchestrator, Service Gen |
| Type Contract | ✅ Implemented | Orchestrator, Service Gen |
| Two-Phase Generator | ✅ Integrated | Service Generator main flow |
| Pattern Library | ✅ Implemented | Service Generator post-processing |
| Confidence Scorer | ✅ Implemented | Orchestrator |
| Semantic Validator | ✅ Implemented | Orchestrator |
| Architecture Orchestrator | ✅ Implemented | Generator (Gate B.0) |
| Stage 5 Reviewer Agent | ✅ Implemented | Gate B.3 |
| SQL Variable Mapping | ✅ Implemented | Service Gen, Prompt Builder |
| Resource-Aware Processing | ✅ Implemented | Reviewer Agent |
| **Phase 0 IR Deduplication** | ✅ Implemented | Generator (before Gate A) (NEW v2.2) |
| **Gate B.8 Guaranteed Validation** | ✅ Implemented | ServiceGenerator (all method paths) (NEW v2.2) |
| **Phase 7 Type Consistency** | ✅ Implemented | Generator (before Gate C) (NEW v2.2) |
| **Healing: Circuit Breaker & Max Iterations** | ✅ Implemented | Generator `_run_maven_compile_with_healing` (NEW v2.2) |
| **Post-Healing Structural Repair** | ✅ Implemented | `java_structural_repair.py`, Generator (NEW v2.2) |
| **DB2 Host Variable Types & Hints** | ✅ Implemented | Config, PromptBuilder, PostCompilationHealing (NEW v2.2) |
| **Testing Report Persistence** | ✅ Implemented | Generator writes `testing_report.json` (NEW v2.2) |
| Loguru Log Configuration | ✅ Implemented | API (INFO level, filters DEBUG) |

---

## 15. Technology Stack

| Component | Technology |
|-----------|------------|
| **API** | FastAPI (Python) |
| **LLM** | OpenAI GPT-5.2 / Anthropic Claude |
| **Templates** | Jinja2 |
| **Output** | Spring Boot 3.x (Java 17) |
| **Build** | Maven (multi-module) |
| **ORM** | Spring Data JPA |
| **Config** | YAML + JSON |
| **Logging** | Loguru (Python) - INFO level default |
| **Async** | asyncio (Python) for concurrent validation |

---

## 16. Success Metrics

| Metric | Target |
|--------|--------|
| First-pass compilation rate | 95% |
| Type mismatch errors | <1% |
| Missing method errors | <5% |
| Semantic coverage | >95% |
| Human review required | <15% |
| Average retry attempts | <1.5 |

---

*Document Version: 2.2*
*Last Updated: February 24, 2026*
*Based on: v2.1 + Phase 0, Gate B.8, Phase 7, Healing hardening, Structural repair, DB2 enhancements (see IMPLEMENTATION_STRATEGY_RAGHAV_RAJESH.md)*
