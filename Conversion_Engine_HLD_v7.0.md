# COBOL-to-Java Conversion Engine — High-Level Design

**Version:** 7.0  
**Date:** March 2026  
**Status:** Production Ready  
**Merged from:** Conversion Engine HLD v1.0 + Architecture HLD v6.2.0

---

## Key Metrics

| Metric | Value | Note |
|--------|-------|------|
| Compilation Success Rate | **100%** | CICS programs |
| Average Conversion Time | 3–4 minutes / program | Including all gates |
| LLM Cost | $0.30–$0.40 / program | 10–15 methods average |
| Parallel Workers | 1–16 configurable | ~6–7× speedup at 8 workers |
| Supported Dialects | CICS, DB2, Batch/JCL | IMS placeholder |
| Target Framework | Spring Boot 3.x + JPA | Java 17, Maven multi-module |

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Architecture Principles](#2-architecture-principles)
3. [System Context and Data Contract](#3-system-context-and-data-contract)
4. [High-Level Component Architecture](#4-high-level-component-architecture)
5. [Conversion Pipeline — Complete Artifact Inventory](#5-conversion-pipeline--complete-artifact-inventory)
6. [Wave-Based Batch Conversion](#6-wave-based-batch-conversion)
7. [Pluggable Dialect Architecture](#7-pluggable-dialect-architecture)
8. [JCL Conversion Strategy](#8-jcl-conversion-strategy)
9. [Self-Learning Pattern System](#9-self-learning-pattern-system)
10. [Defense-in-Depth Error Prevention](#10-defense-in-depth-error-prevention)
11. [LLM Integration](#11-llm-integration)
12. [API Surface](#12-api-surface)
13. [Known Limitations](#13-known-limitations)
14. [Performance Characteristics](#14-performance-characteristics)
15. [External Dependencies](#15-external-dependencies)
16. [Configuration Reference](#16-configuration-reference)
17. [Roadmap](#17-roadmap)

---

## 1. Executive Summary

The COBOL-to-Java Conversion Engine is an AI-powered platform that automatically translates legacy COBOL programs into production-ready Java 17 + Spring Boot 3.x microservices. It consumes structured analysis artifacts produced by the Analysis Engine and generates complete, compilable Java code through a four-gate pipeline combining deterministic Jinja2 templates for structural code generation and LLM calls for business logic translation.

The engine achieves 100% compilation success for CICS programs through a defense-in-depth architecture with five independent quality gates. It is the only platform in the market that combines wave-based dependency-ordered conversion, behavioral equivalence verification, and a self-learning pattern library that improves with every conversion run.

---

## 2. Architecture Principles

Six principles govern every design decision in the engine:

- **Ground truth from IR** — `IR.json` is the authoritative source for all code generation decisions. No hardcoded assumptions about program structure are permitted.
- **Hybrid generation** — Jinja2 templates handle structural code (POMs, configs, DTOs, entities). LLM handles business logic translation (services). These concerns are deliberately separated.
- **Defense-in-depth quality** — Five independent gates catch different failure classes. A failure that passes Gate B is caught by Gate C. A failure that passes Gate C is caught by Gate D.
- **Wave-aware batch processing** — Programs are converted in dependency-ordered waves derived from Tarjan's SCC analysis. No program converts before its dependencies.
- **Pluggable dialect architecture** — CICS, DB2, and JCL are handled by dialect plugins that implement a standard interface. Adding a new mainframe dialect requires no changes to core pipeline code.
- **Self-learning from outcomes** — A pattern library built on vector cosine similarity captures successful conversion patterns and applies them to structurally similar future programs, reducing LLM dependency over time.

---

## 3. System Context and Data Contract

The Conversion Engine sits at the transformation layer of the platform. It receives structured artifacts from the Analysis Engine and produces a complete Maven project. Both engines communicate through a **shared filesystem** — no code or binary data is transmitted over HTTP.

### 3.1 Analysis Engine → Conversion Engine Input Artifacts

| Artifact | Format | Purpose |
|----------|--------|---------|
| `enriched_manifest.json` | JSON | Complete class structure blueprint — entities, repositories, services, CICS/DB2 metadata |
| `unified_architecture.json` | JSON | Module organisation — which classes go into main-module, shared-module, util-module |
| `IR.json` (per program) | JSON | Intermediate representation — paragraphs, statements, types, COBOL metadata. **Ground truth.** |
| `program_summary.json` (per program) | JSON | Human-readable program summaries and business rule descriptions |
| `wave_plan.json` | JSON | Dependency-ordered conversion waves with program statuses. **Shared mutable file.** |
| `generation_config.yaml` | YAML | Project settings, package naming, generation phases, LLM provider config |

> ⚠️ **CRITICAL:** `wave_plan.json` is the only artifact written by both engines concurrently. All reads and writes must use file-lock coordination with exponential backoff. Failure to lock will cause JSON corruption under concurrent wave processing.

### 3.2 Conversion Engine Output

The engine produces a complete Maven multi-module project structure for each COBOL project:

```
{project}_converted/
├── pom.xml                        # Parent POM (Spring Boot 3.x, Java 17)
├── compilation.log                # Gate D Maven build output
├── testing_report.json            # Test execution results
├── main-module/                   # Business logic
│   └── src/main/java/com/company/
│       ├── service/               # Converted COBOL program services
│       ├── batch/                 # Spring Batch jobs (from batch programs)
│       └── config/                # ApplicationConfig, MainApplication.java
├── shared-module/                 # Cross-program shared artifacts
│   └── src/main/java/com/company/
│       ├── entity/                # JPA entities (FILE SECTION + DB2 tables)
│       ├── repository/            # Spring Data JPA interfaces
│       ├── dto/                   # ProgramContext DTOs, copybook DTOs, BMS DTOs
│       └── exception/             # COBOL file exception hierarchy
└── util-module/                   # Shared utilities
    └── src/main/java/com/company/
        └── util/                  # CobolMath, type converters
```

---

## 4. High-Level Component Architecture

The engine is organised into five layers. Dependencies flow downward — upper layers call lower layers, never the reverse.

| Layer | Components |
|-------|-----------|
| **API Layer** | FastAPI REST server (Port 8001) — `/convert`, `/convert-all-waves`, `/health`, `/wave-plan-info`, `/learning/status`, `/dialects`, `/batch/*` |
| **Orchestration** | `ConversionEngine` (9-phase pipeline) • `BatchConversionOrchestrator` (parallel workers) • `WavePlanConsumer` (wave bridge to Analysis Engine) |
| **Generators** | `POMGenerator` • `EntityGenerator` • `DTOGenerator` • `ServiceGenerator` • `RepositoryGenerator` • `ConfigGenerator` • `ContextGenerator` • `ExceptionGenerator` • `UtilGenerator` • `SQLAnalyzer` |
| **Quality Gates** | Gate B.2 (Reviewer Agent) • Gate B.8 (Post-LLM sanitization) • Gate C (Type Consistency, 8 sub-modules) • Gate D (Semantic Healing, 9 components) |
| **Core / Shared** | `ManifestLoader` • `LLMClient` • `FileWriter` • `TemplateRenderer` • `TypeMapper` • `VariableRegistry` • `PatternLibrary` • `SelfLearningEngine` |
| **Dialect Plugins** | `CicsDialectPlugin` • `Db2DialectPlugin` • `JclDialectPlugin` • `DialectRegistry` (auto-registration) |

---

## 5. Conversion Pipeline — Complete Artifact Inventory

The pipeline is conceptually a four-gate model (A→B→C→D) but internally executes nine ordered phases. Understanding both views matters: the gate model describes quality controls; the phase model describes what gets built and in what order.

### 5.1 Four-Gate Quality Model

| Gate | Name | Mechanism | Success Rate |
|------|------|-----------|-------------|
| **Gate A** | Template Generation | Deterministic Jinja2 | **100%** — fully deterministic |
| **Gate B** | Logic Generation | LLM + 3 sanitizers | 95–98% (LLM-dependent) |
| **Gate C** | Type Consistency | Deterministic + tree-sitter AST | 98–99% after Gate B |
| **Gate D** | Semantic Healing | LLM-assisted, 4 healers | 99–100% overall |

### 5.2 Nine-Phase Execution Sequence

---

#### Phase 0: IR Deduplication and Shared Copybook Detection

**Why this phase exists:** Multiple COBOL programs frequently `COPY` the same copybook (e.g., `CUSTMAST` used by 40 programs). Without deduplication, the same JPA entity would be generated 40 times with potential type drift between copies. This phase identifies shared structures and ensures they are generated once in `shared-module`.

- Collapse duplicate IR fragments across all programs in the wave
- Detect shared copybooks via `CopybookAwarePreprocessor` provenance map
- Mark shared fields with `source_copybook` annotation in IR
- Identify copybooks referenced by 2+ programs → flagged for shared DTO generation

> **NOTE:** ProLeap inlines `COPY` statements during preprocessing. The `CopybookAwarePreprocessor` must run **before** ProLeap to capture field→copybook provenance before the boundary is dissolved.

---

#### Phase 1: Maven Project Structure

**Why this phase exists:** All subsequent phases write Java files into a Maven project. The project structure must exist before any generator runs.

- Generate `parent pom.xml` — Spring Boot 3.x BOM, Java 17, dependency management
- Generate `main-module/pom.xml` — business logic module
- Generate `shared-module/pom.xml` — entities, DTOs, exceptions (referenced by main-module)
- Generate `util-module/pom.xml` — CobolMath, type converters
- Create `src/main/java` and `src/test/java` directory trees for all modules

---

#### Phase 2: Exception Hierarchy and Utilities

**Why this phase exists:** COBOL has rich file-status error handling. Java needs a corresponding exception hierarchy before service code can reference it. `CobolMath` must exist before any service generator uses it for arithmetic.

- Generate `CobolMath.java` — BigDecimal-based arithmetic (ADD, SUBTRACT, MULTIPLY, DIVIDE with ROUNDED support)
- Generate file exception hierarchy — `CobolFileException` → `FileNotFoundException`, `RecordNotFoundException`, etc.
- Generate EBCDIC utility classes if required by program metadata

---

#### Phase 3: DTOs, Program Contexts, and Shared Copybook Classes

**Why this phase exists:** `WORKING-STORAGE` fields become Java class fields. CICS BMS screen fields become BMS DTOs. Shared copybooks become shared Java classes in `shared-module` that all programs reference.

- Generate `ProgramContext` DTOs from `WORKING-STORAGE` section of each program
- Generate BMS DTOs from CICS BMS map definitions (`CicsDialectPlugin`)
- Generate shared copybook DTOs — one Java class per shared copybook, placed in `shared-module`
- Each shared copybook class includes all field definitions with correct Java types from Variable Registry

---

#### Phase 4: JPA Entities

**Why this phase exists:** `FILE SECTION` records and DB2 table definitions become JPA `@Entity` classes. These must exist before repositories (Phase 6) can reference them.

- Generate `@Entity` classes from `FILE SECTION` record definitions (COBOL flat files → JPA)
- Generate `@Entity` classes from DB2 DDL via `Db2DialectPlugin` — fields inferred from host variable naming heuristics
- Each entity includes `@Column`, `@Id`, `@Table` annotations and Lombok `@Data`, `@NoArgsConstructor`, `@AllArgsConstructor`
- Entity fields typed from Variable Registry — no type guessing

---

#### Phase 5: Services — LLM-Powered Business Logic (Gates B.1, B.2, B.8)

**Why this phase exists:** Business logic in COBOL procedure paragraphs has no deterministic mapping to Java. LLM is required to understand the intent of each paragraph and produce idiomatic Java code.

- **Gate B.1** — LLM generates method implementations for each COBOL paragraph
- LLM prompt includes exact Java types from Variable Registry (`FIELD_TYPES` instruction)
- LLM prompt includes domain object access patterns from `parent_record` mapping
- Self-learning: `PatternMatcher` checks for similar paragraphs before LLM call — matched patterns skip LLM entirely
- **Gate B.2 (Reviewer Agent)** — A dedicated multi-agent subsystem that validates the generated code for intent, compilation readiness, and registry alignment, executing up to 3 correction loops before passing it forward
- **Gate B.3 (Regex Sanitization)** — Regex-based post-LLM sanitization (runs in try/except, may fail silently) to catch basic string manipulation errors before the heavy validation
- **Gate B.7** — CobolMath arity fixes (balanced-paren scanning for nested expressions)
- **Gate B.8** — Guaranteed post-LLM validation — 5 critical sanitizers that always run:
  - `_fix_invalid_bigdecimal_constructors` — balanced-paren scanning
  - `_fix_undeclared_cics_repository_vars` — entity type inference
  - `_fix_undeclared_logic_variables` — for-loop and if-condition vars
  - `_fix_intra_class_method_calls` — method arity fixes from template signatures
  - `_fix_duplicate_cics_repository_blocks` — duplicate `Optional.empty()` removal

---

#### Phase 6: Spring Data JPA Repositories

**Why this phase exists:** COBOL file I/O operations and DB2 SQL queries map to Spring Data JPA repository methods. Repositories must be generated after entities (Phase 4) and after service skeletons exist to inform query method naming.

- Generate `JpaRepository` interfaces from CICS file mappings
- Generate repository methods from DB2 SQL analysis — three-tier strategy:
  - **Tier 1** (1–3 WHERE columns) → derived query methods: `findByCustomerIdAndAccountType()`
  - **Tier 2** (4+ WHERE columns) → `@Query` with JPQL
  - **Tier 3** (native SQL edge cases) → `@Query(nativeQuery = true)`
  - **Cursors** → `Page<Entity> findAll(Pageable pageable)`

---

#### Phase 7: Configuration, Batch Jobs, and JCL Runners

**Why this phase exists:** Spring Boot requires application configuration. COBOL batch programs require Spring Batch wiring. JCL job definitions require Java orchestration equivalents. These are all generated deterministically from blueprint metadata.

- Generate `MainApplication.java` with `@SpringBootApplication`
- Generate `application.yml` from program metadata — datasource, JPA config, server port
- Generate Spring Batch configuration for COBOL batch programs (`PERFORM...UNTIL` detection):
  - `BatchConfiguration.java` — `@EnableBatchProcessing`, Job, Step wiring
  - `{Program}ItemProcessor.java` — processor class (driver→processor paragraph mapping)
  - `FlatFileItemReader` / `FlatFileItemWriter` wired from `OPEN INPUT/OUTPUT` analysis
- Generate JCL job runners from JCL dialect plugin — see [Section 8](#8-jcl-conversion-strategy) for full JCL conversion strategy
- Generate CICS transaction controllers for CICS-linked programs

---

#### Phase 8: Type Consistency (Gate C)

**Why this phase exists:** LLM-generated service code introduces type mismatches. Gate C applies deterministic fixes before attempting Maven compilation. It must run after all code has been generated (Phases 1–7).

Gate C is a **7-pass structural repair pipeline**, not a simple convergence loop:

```
Pass 0 (AST):  _remove_garbage_via_ast()           — tree-sitter ERROR node detection
Pass 0a:       _close_unclosed_block_comments()
Pass 0b:       _remove_bare_semicolons_and_orphaned_annotations()
Pass 0c:       _remove_truncated_duplicates()       — with _AMBIGUOUS_LEAD_TOKENS safety guard
Pass 0d:       _remove_multiline_truncated_blocks()
Pass 1:        _unwrap_fixme_javadoc()
Pass 2:        _insert_missing_method_braces()      — brace depth tracking
Pass 3:        _fix_excess_closing_braces()         — trailing brace cleanup
```

**Truncated Duplicate Safety Guard:** Pass 0c uses `_AMBIGUOUS_LEAD_TOKENS` (35 Java keywords). When the leading token is ambiguous, the second AND third tokens must also match before a line is treated as a duplicate. This prevents getter/setter stripping in domain classes.

Gate C sub-module architecture:

| Module | Responsibility |
|--------|---------------|
| `error_classifier` | Maven compilation, error parsing and classification by `ErrorType` |
| `type_fixers` | `BigDecimal`↔`String`, `PIC X` enforcement, registry-based type fixes |
| `structural_fixers` | Missing imports/packages/classes, DAO stubs, tree-sitter AST garbage removal |
| `cics_fixers` | CICS-specific repository error fixes |
| `db2_fixers` | DB2 SQL type mismatches, `SQLCA`/`SQLCODE` references → Spring `DataAccessException` |
| `convergence` | Multi-iteration convergence strategy and LLM root cause analysis (max 20 iterations) |
| `compatibility_fixers` | Spring, EBCDIC, toString, defensive programming fixes |
| `_method_library` | Remaining fix methods, accessed via `__getattr__` |

---

#### Phase 9: Compilation and Semantic Healing (Gate D)

**Why this phase exists:** Gate C handles deterministic type errors. Some errors require understanding the semantic intent of the code — undeclared variables, wrong method routing, complex type chains. Gate D uses LLM-assisted healing for these cases.

Gate D has 9 components:

| # | Component | Purpose |
|---|-----------|---------|
| 1 | Error-to-Action Mapping | Route each error type to the correct healer |
| 2 | Multi-Iteration Convergence | Convergence loop with circuit breaker — abort if same error appears twice |
| 3 | Contextual Fix Injection | Targeted healing with program-specific context |
| 4 | Semantic Validation | Verify fix correctness after application |
| 5 | LLM Error Resolver | LLM-powered root cause analysis for complex errors |
| 6 | Semantic Logic Healer | Math and logic operation fixes |
| 7 | LLM Field Discovery | Resolve undeclared variables by discovering their correct type |
| 8 | LLM Governor | 4-phase strategy: `DETERMINISTIC_ONLY` → `SELECTIVE_LLM` → `FINAL_REFACTORING` → `MANUAL_REVIEW` |
| 9 | Post-Healing AST Cleanup | tree-sitter garbage removal after each LLM healing step |

**Gate D Persistent Storage:** LLM usage history is saved to JSON between sessions. This prevents repeated token consumption on the same files after crashes or restarts. Manual review flags persist across sessions.

**LLM Governor Phases:**

| Phase | Iterations | Strategy |
|-------|-----------|----------|
| `DETERMINISTIC_ONLY` | 1–2 | Regex/registry fixes only, no LLM |
| `SELECTIVE_LLM` | 3–4 | LLM for complex errors only |
| `FINAL_REFACTORING` | 5 | Comprehensive LLM analysis |
| `MANUAL_REVIEW` | Abort | Same incorrect fix twice → flag for human review |

---

## 6. Wave-Based Batch Conversion

Wave-based conversion is a **first-class architectural decision**, not an implementation detail. It is what allows the engine to convert entire COBOL repositories safely, in the correct order, with rollback capability at any point.

### 6.1 Why Waves Are Necessary

COBOL programs call each other (`CALL` verb), link to each other (`CICS LINK`), share copybooks, and share DB2 tables. If `PROGRAM-B` calls `PROGRAM-A`, then `PROGRAM-A` must be converted and its Java interface defined before `PROGRAM-B` can be converted. Failing to enforce this order produces programs that cannot compile because they reference Java classes that do not yet exist.

### 6.2 Wave Plan Construction

The Analysis Engine constructs the wave plan using Tarjan's Strongly Connected Components algorithm on the call graph:

```
Analysis Engine produces:
  SystemDependencyGraph
    ├── programs: Dict[str, ProgramNode]
    │   ├── copybooks, called_programs, db2_tables
    │   ├── files_accessed, cics_linked_programs
    ├── edges: CALLS | COPYBOOK | DB2_TABLE | FILE_IO | CICS_LINK
    └── conversion_order (topological sort via Tarjan SCC)

Result: wave_plan.json
  wave_1: [independent programs — no dependencies]
  wave_2: [programs that depend only on wave_1 programs]
  wave_N: [JCL jobs — always last, after all COBOL programs]
```

**Circular dependencies:** Tarjan's SCC detects cycles in the call graph. Programs in a cycle are flagged as `circular_dependencies` and require human review before conversion. The wave plan will not deadlock — it will flag and skip the cycle.

### 6.3 Wave Execution

```
WavePlanConsumer reads wave_plan.json
    ↓
For each wave (in dependency order):
    Extract programs with status NOT_STARTED
    ↓
    BatchConversionOrchestrator converts in parallel (1–16 workers)
    Each worker: 9-phase pipeline → Gate A → B → C → D
    ↓
    Update wave_plan.json status: CONVERTED | FAILED
    (file-locked write — exponential backoff 1s/2s/4s)
    ↓
Analysis Engine dashboard reflects progress in real time
```

### 6.4 Stop-Ship Validation

After each wave, before the next wave begins, Stop-Ship validation blocks programs with critical issues:

- Missing Repository or DAO for database operations
- Critical compilation errors — cannot find symbol for core classes
- Incomplete DAO implementations (TODO markers in generated code)
- Unsupported COBOL features that were not converted
- Security violations in generated code
- Data integrity risks

A program that fails Stop-Ship validation is marked `FAILED` in `wave_plan.json` with a specific `StopShipReason`. Dependent programs in subsequent waves are automatically flagged `BLOCKED`.

---

## 7. Pluggable Dialect Architecture

The dialect plugin system is one of the platform's most important architectural decisions. Without it, CICS, DB2, and JCL handling would be scattered throughout the pipeline as special cases. With it, each dialect is a self-contained module with a standard interface and zero coupling to other dialects.

### 7.1 Why a Plugin Architecture

COBOL programs in production environments use different mainframe extensions. IBM CICS adds transaction management commands (`EXEC CICS`). IBM DB2 adds embedded SQL (`EXEC SQL`). JCL adds job orchestration. Each extension requires a different approach at every stage — detection, parsing, IR enrichment, blueprint generation, template generation, and error fixing.

Without plugins, each new dialect requires modifying core pipeline code. With plugins, adding IMS or Natural support requires only implementing the `DialectPlugin` interface.

### 7.2 Dialect Capability Flags

Each plugin declares its capabilities via a `Flag` enum. The `DialectRegistry` only calls plugin methods for capabilities the plugin has declared:

```python
class DialectCapability(Flag):
    DETECT     = auto()   # Can detect dialect in COBOL source
    PARSE      = auto()   # Can parse dialect-specific constructs
    ENRICH_IR  = auto()   # Can enrich IR with dialect data
    BLUEPRINT  = auto()   # Can enrich blueprint
    TEMPLATE   = auto()   # Can generate code artifacts
    GATE_C_FIX = auto()   # Provides Gate C type fixers
    GATE_D_HINT= auto()   # Provides Gate D healing hints
```

### 7.3 Currently Integrated Dialects

| Dialect | Status | Key Capabilities | Generated Artifacts |
|---------|--------|-----------------|---------------------|
| **CICS** | ✅ Integrated | `EXEC CICS` parsing, file mappings, `LINK`/`XCTL` stubs, Gate C fixers, Gate D hints | Linked service stubs, CICS transaction controllers, BMS DTOs |
| **DB2 / SQL** | ✅ Integrated | In-process **SQLGlot** (pip) parsing, 3-tier SQL→JPA mapping, SQLCA error handling, Gate C + D | JPA `@Entity` classes, `JpaRepository` interfaces |
| **JCL** | 🔶 Planned | `JOB`/`EXEC`/`DD` parsing, `COND=` conversion, `PROC` resolution, dataset binding | Spring Batch `JobConfiguration`, `application.yml` bindings, TODO report |
| **IMS** | ⬜ Placeholder | Registered but not implemented | — |

### 7.4 DB2 Dialect — Two-Tier Parsing Strategy

```
COBOL source with EXEC SQL blocks
    ↓
Db2SqlExtractor
    ├── Step 1: Regex extraction (always runs)
    │   └── Classifies statement types, extracts host variables,
    │       table names from FROM/INTO/UPDATE/JOIN
    │
    └── Step 2: SQLGlot enrichment (if `sqlglot` package installed via pip)
        └── In-process parse (`db2` / `postgres` / `ansi` dialect fallbacks)
        └── Returns: columns, joins, WHERE clause, aggregations,
                     subqueries, cursor info
        └── Host vars: `:WS-ACCT-ID` neutralized for parse (e.g. `__HV_...__`)
```

**Host variable type mapping:**

| COBOL Pattern | Java Type | Rationale |
|--------------|-----------|-----------|
| `*-AMT`, `*-BAL`, `*-RATE`, `*-PRICE` | `BigDecimal` | Financial amounts |
| `*-CNT`, `*-NUM`, `*-NBR`, `*-ID`, `*-CODE` | `Long` | Numeric identifiers |
| `*-DATE`, `*-DT` | `java.time.LocalDate` | Date fields |
| `*-TIME`, `*-TM`, `*-TIMESTAMP` | `java.time.LocalDateTime` | Timestamp fields |
| Default | `String` | Safe fallback |

---

## 8. JCL Conversion Strategy

JCL is not a programming language — it is an orchestration and resource-binding language. It answers three questions: **WHAT** runs (`JOB`/`EXEC`), **WITH WHAT** resources (`DD` statements), and **UNDER WHAT** conditions (`COND=`/`IF-THEN-ELSE`). These map to different Java concepts and must be treated separately.

> ⚠️ **PARSER NOTE:** ProLeap cannot parse JCL — it is a COBOL grammar. Tree-sitter has no JCL grammar in its ecosystem. JCL requires a purpose-built handwritten parser (`JclParser`) in the Analysis Engine `parsers/` directory. See Section 8.2.

### 8.1 JCL → Java Mapping

| JCL Construct | Java Equivalent | Mechanism |
|--------------|----------------|-----------|
| `//JOB card` | `{Job}JobConfiguration.java` | `@Configuration @EnableBatchProcessing` |
| `//STEP EXEC PGM=` | Spring Batch `Step` bean | Calls converted Java service class |
| `//STEP EXEC PROC=` | `@Component` proc class | Reusable step fragment — PROC inlined at parse time |
| `//DD DSN= DISP=SHR` | `FlatFileItemReader` bean | Path from `application.yml` `@Value` placeholder |
| `//DD DSN= DISP=(NEW,CATLG)` | `FlatFileItemWriter` bean | Path from `application.yml` `@Value` placeholder |
| `//DD SYSOUT=A` | `logger.info()` | + TODO comment for human review |
| `COND=(0,NE,STEP01)` | Spring Batch flow `.on("FAILED")` | COND logic is inverted — translate carefully |
| `IF/THEN/ELSE/ENDIF` | Spring Batch flow conditions | Modern JCL syntax — direct mapping |
| `PARM=` | `@Value("${...}")` | Parameters become `application.yml` entries |

### 8.2 JCL Parser Design

JCL has a small, regular grammar suitable for a handwritten parser. ANTLR is not required. The parser operates in five phases:

1. **Line classification** — regex identification of `JOB`, `EXEC`, `DD`, `IF`, `INCLUDE`, comment lines
2. **Continuation assembly** — JCL operands can span multiple lines (ending before col 72). Assemble before parsing operands.
3. **Operand parsing** — comma-delimited with quoted string awareness (`'O''BRIEN,JOHN'` is one value)
4. **PROC resolution** — read PROC members from PROCLIB, inline symbolic substitution (`&PARAM → value`)
5. **Semantic analysis** — resolve `PGM=` references to converted Java class names from `wave_plan.json`

> **CRITICAL:** JCL conversion must happen **after** all referenced COBOL programs are converted. It is always the final wave in `wave_plan.json` (`wave_type: JCL_CONVERSION`). `PGM=` resolution requires the converted Java class names to already exist.

### 8.3 What Cannot Be Automated

| JCL Construct | Reason | Generated Output |
|--------------|--------|-----------------|
| `SYSOUT=A` (print spool) | No mainframe spool in Linux | `logger.info()` + TODO comment |
| `SPACE=(TRK,(100,50))` | OS-level — cloud storage is elastic | Removed with comment |
| `STORCLAS=` SMS classes | Infrastructure concern | Removed with comment |
| `DISP=(NEW,CATLG,DELETE)` | Mainframe VSAM catalog management | Generated as TODO comment |
| `REGION=` memory | JVM manages memory | Removed with comment |

All unresolvable constructs generate explicit TODO markers:

```java
// TODO: JCL-SYSOUT — STEP01 DD SYSOUT=A mapped to logger.
// Original intent: Print report to mainframe spool class A.
// Action required: Configure report destination (file, email, API).
logger.info("REPORT OUTPUT: {}", reportData);
```

---

## 9. Self-Learning Pattern System

The self-learning engine captures successful conversion patterns and applies them to structurally similar future programs. Over time it reduces LLM dependency, improves consistency across similar programs, and provides measurable evidence that the platform improves with use.

### 9.1 Pattern Lifecycle — Learn Before Activate

Patterns must prove themselves on multiple distinct COBOL programs before they are trusted. This prevents a bad conversion from poisoning future conversions:

```
Data Collection (any run)
    ↓
Clustering (requires ≥3 examples from ≥3 distinct COBOL programs)
    ↓
CANDIDATE  — confidence 0.5, NOT searchable
    ↓  (≥3 distinct source_programs, confidence ≥0.8)
VALIDATED  — searchable, used in matching
    ↓  (≥5 distinct source_programs, ≥10 uses)
ACTIVE     — full production use
    ↓  (confidence drops below 0.4)
DEPRECATED → ARCHIVED
```

### 9.2 Feature Vector (32 Dimensions)

Each COBOL paragraph is encoded as a 32-dimensional feature vector for cosine similarity matching:

- **3 continuous:** `log1p(statement_count)`, `log1p(nesting_depth)`, `log1p(complexity_score)`
- **4 boolean flags:** `has_loops`, `has_conditionals`, `has_file_io`, `has_db_operations`
- **4 control-flow buckets:** `zlib.adler32` hash of shape tokens across 4 floats (cross-process reproducible)
- **20 node-type bag:** binary presence of `MOVE`, `IF`, `PERFORM`, `COMPUTE`, `ADD`, `SUBTRACT`, `MULTIPLY`, `DIVIDE`, `EVALUATE`, `WHEN`, `READ`, `WRITE`, `OPEN`, `CLOSE`, `DISPLAY`, `ACCEPT`, `STRING`, `UNSTRING`, `CALL`, `STOP`
- **1 dependency count:** `log1p(len(data_dependencies))`

**Minimum match score:** 0.6 (`combined_score = similarity × confidence`). Only `VALIDATED` and `ACTIVE` patterns are searched. `CANDIDATE` patterns are never used even if similarity is high.

### 9.3 Module Architecture

| Module | Class | Purpose |
|--------|-------|---------|
| `pattern_library.py` | `PatternLibrary` | SQLite persistent storage (`.pattern_library/patterns.db`) |
| `pattern_extractor.py` | `PatternExtractor` | Extracts structural signatures from COBOL AST |
| `pattern_matcher.py` | `PatternMatcher` | Vector cosine similarity matching |
| `adaptive_converter.py` | `AdaptiveConverter` | Applies learned patterns with adaptation |
| `data_collector.py` | `ConversionDataCollector` | Captures training data from conversions |
| `reinforcement.py` | `PatternReinforcement` | Updates confidence based on outcomes |
| `learning_metrics.py` | `LearningMetrics` | Analytics, snapshots, dashboard |
| `integration.py` | `SelfLearningSystem` | Orchestrator singleton |

---

## 10. Defense-in-Depth Error Prevention

The 100% compilation success rate is not achieved by a single quality gate — it is achieved by **eight independent layers**, each catching errors that previous layers missed. This is the core architectural insight of the engine.

| # | Layer | Mechanism | Errors Prevented |
|---|-------|-----------|-----------------|
| 1 | Blueprint-Driven (Gate A) | All structure from COBOL AST — no hardcoded assumptions | Wrong class structure, missing methods |
| 2 | Type-Aware Prompts (Gate B.1) | `FIELD_TYPES` instruction — exact Java types in LLM prompt | Type mismatches, wrong getters |
| 3 | Reviewer Agent (Gate B.2) | Multi-agent intent + compilation readiness validation, up to 3 correction loops | Semantic intent errors, registry misalignment |
| 4 | Regex Sanitization (Gate B.3) | Regex-based common fixes (may fail silently) | BigDecimal constructors, StringBuilder |
| 5 | Guaranteed Validation (Gate B.8) | 5 sanitizers — always runs, prevents 22 Maven errors | Undeclared vars, duplicate blocks, arity errors |
| 5 | Type Consistency (Gate C) | 7-pass structural repair + convergence loop | Type mismatches, garbage fragments, broken braces |
| 6 | Semantic Healing (Gate D) | LLM-assisted healing with 4-phase governor | Complex symbol resolution, semantic errors |
| 7 | Stop-Ship Validation | Critical issue blocking before next wave | Missing repositories, security violations |

---

## 11. LLM Integration

### 11.1 Provider Support

| Provider | Models | Use Case |
|----------|--------|----------|
| OpenAI Direct | GPT-4o, GPT-5.2 | Default — standard deployments |
| Azure OpenAI | GPT-4o, GPT-5 | Enterprise — data residency requirements |
| AWS Bedrock | Claude 3 Sonnet/Haiku/Opus, Llama 3, Titan | AWS-native clients — code stays in their cloud |

> **DATA RESIDENCY:** For clients with regulatory requirements, Azure OpenAI or AWS Bedrock options ensure COBOL source code never leaves the client's own cloud tenant. The LLM sees code, not production data.

### 11.2 Cost Profile

- Model: GPT-4 Turbo / GPT-5.2 (128k context window)
- Tokens per method: 2,000–4,000 input + 500–1,000 output
- Cost per method: $0.02–$0.04
- Cost per program: $0.30–$0.40 (10–15 methods average)
- Self-learning impact: methods matched from pattern library skip LLM — cost approaches zero for repeated patterns

---

## 12. API Surface

The Conversion Engine exposes a FastAPI REST server on **Port 8001**.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/` | Engine info and version |
| GET | `/health` | Health check — returns engine status and uptime |
| POST | `/convert` | Convert single program (async job) |
| GET | `/jobs/{job_id}` | Get job status |
| GET | `/jobs` | List all conversion jobs |
| GET | `/jobs/{job_id}/download` | Download converted project as ZIP |
| GET | `/analyze-artifacts` | Analyze artifact structure |
| POST | `/convert-wave` | Convert single wave from `wave_plan.json` |
| POST | `/convert-all-waves` | Convert all waves sequentially — primary integration endpoint |
| GET | `/wave-plan-info` | Get wave plan metadata and current statuses |
| GET | `/conversion-structure/{job_id}` | Get generated file structure |
| GET | `/learning/status` | Self-learning pattern library statistics |
| POST | `/learning/maintenance` | Run pattern library maintenance (deprecation, archiving) |
| POST | `/learning/extract-patterns` | Extract patterns from conversion history |
| POST | `/batch/convert` | Start async batch repository conversion |
| GET | `/batch/{id}/status` | Get batch job status |
| POST | `/batch/{id}/cancel` | Cancel running batch job |
| GET | `/dialects` | List available dialect plugins and their capabilities |

---

## 13. Known Limitations

These are documented, understood limitations — not unknown risks. Each has a defined handling strategy.

| Limitation | Detail | Handling |
|-----------|--------|---------|
| **DAO Stubs** | `loadFromBytes()` and `toCobolBytes()` throw `UnsupportedOperationException` | By design — byte-level COBOL conversion requires manual implementation |
| **CICS LINK/XCTL Stubs** | Linked service stubs have empty `execute()` methods | By design — linked program logic lives in a separate COBOL program |
| **SEND/RECEIVE Terminal I/O** | CICS 3270 terminal I/O becomes log-only stubs | Expected — no Spring Boot equivalent. Replace with REST/UI layer. |
| **DB2 Entity Field Inference** | Entity fields inferred from host variable naming heuristics | Complex DB2 schemas may need manual entity refinement after conversion |
| **Self-Learning Activation** | Patterns require ≥3 distinct COBOL programs before becoming searchable | By design — learn-before-activate prevents bad patterns corrupting future runs |
| **JCL Sysout / Catalog** | `SYSOUT`, `SPACE`, `STORCLAS`, `DISP` catalog constructs have no Java equivalent | Generated as TODO comments with explicit action required notes |
| **Circular Dependencies** | Programs with circular `CALL` relationships cannot be automatically ordered | Flagged by Tarjan SCC. Requires human review and architectural decision. |
| **Single Worker Constraint** | FastAPI must run as a single Uvicorn worker | In-memory SSE queues and WebSocket client lists are process-local. Redis required for multi-worker. |

---

## 14. Performance Characteristics

### 14.1 Single Program Conversion Time

| Stage | Time | Note |
|-------|------|------|
| Parsing (ProLeap + IR + dialect detection) | 10–20 sec | Includes DB2 SQLGlot if applicable |
| Gate A (template generation) | 5–10 sec | Includes DB2 artifact generation |
| Gate B (LLM method generation) | 2–3 min | Dominant cost — skipped per-method by self-learning |
| Gate C (type consistency) | 10–30 sec | Deterministic |
| Gate D (semantic healing) | 0–60 sec | Only runs if Gate C fails |
| **TOTAL** | **3–4 min** | End-to-end per program |

### 14.2 Batch Scaling

- 4 workers: ~4× speedup over sequential
- 8 workers: ~6–7× speedup (LLM rate limit ceiling)
- 16 workers: diminishing returns — LLM provider rate limits become the bottleneck
- Shared LLM cache across workers: eliminates duplicate API calls for similar programs
- Memory: 2–4 GB per active conversion (AST + IR + LLM context)
- Disk: 10–50 MB per conversion output

### 14.3 Gate-by-Gate Success Rates

| Gate | Success Rate |
|------|-------------|
| Gate A | 100% (fully deterministic) |
| Gate B | 95–98% (LLM-dependent) |
| Gate C | 98–99% after Gate B |
| Gate D | 99–100% overall |
| End-to-end | **100%** for CICS programs |

---

## 15. External Dependencies

| Dependency | Version | Purpose |
|-----------|---------|---------|
| OpenAI / Azure OpenAI / AWS Bedrock | Configurable | LLM for business logic generation, semantic healing, root cause analysis |
| Apache Maven | 3.9+ | Compilation validation in Gate C and Gate D |
| ProLeap COBOL Parser | 4.0.0 | COBOL → AST + ASG. Handles `COPY` statement inlining. |
| Jinja2 | 3.x | Template rendering for all structural code generation |
| tree-sitter (Java grammar) | Latest | Java AST parsing for garbage detection in Gates B, C, D |
| SQLGlot (Python package) | `pip install sqlglot` | DB2 SQL parsing with full AST in-process — falls back to regex if not installed |
| SQLite | 3.x | Self-learning pattern library persistent storage |
| filelock | Latest | `wave_plan.json` concurrent access coordination |
| FastAPI + Uvicorn | Latest | HTTP server — **must run as single worker** |

> ⚠️ **DEPLOYMENT CONSTRAINT:** FastAPI must run as a single Uvicorn worker. The SSE event queues (`_event_queues`) and WebSocket client lists (`_clients`) are in-memory Python dicts. Multiple workers on separate processes cannot share these structures. Redis pub/sub is required if multi-worker deployment becomes necessary.

> ⚠️ **PARSER CONSTRAINT:** ProLeap handles COBOL and inlines `COPY` statements — it does **not** parse JCL. Tree-sitter is used exclusively as a Java AST parser (Gates B/C/D) — it does **not** parse COBOL or JCL. JCL requires `JclParser` (handwritten). Copybook provenance requires `CopybookAwarePreprocessor` running before ProLeap.

---

## 16. Configuration Reference

| File | Purpose |
|------|---------|
| `config/generation_config.yaml` | Project settings, package naming, enabled phases, LLM model selection |
| `config/type_mappings.json` | COBOL `PIC` clause → Java type mappings (`PIC 9` → `Long`, `PIC X` → `String`, etc.) |
| `platform_config.json` | Platform-level config — Conversion Engine URL, file-lock timeouts, retry settings |
| `.env` | API keys — `OPENAI_API_KEY`, `AZURE_OPENAI_KEY`, AWS credentials |

> ⚠️ **IMPORTANT:** `generation_config.yaml` must have `base_package` set to a real company package name (e.g., `com.acme.payroll`). The default `com.company.cobol` must be rejected at startup. Using the default in production causes naming conflicts across multi-project deployments.

---

## 17. Roadmap

### Short Term (Q1 2026)

- JCL dialect plugin — full implementation (`JclParser` + `JclDialectPlugin`)
- Shared copybook DTO generation — `CopybookAwarePreprocessor` before ProLeap
- `REWRITE` field copy logic — explicit field-copy code instead of generic stubs
- CICS `LINK` business logic — cross-service method calls instead of empty stubs

### Medium Term (Q2 2026)

- IMS dialect plugin — full implementation
- Enhanced DB2 schema inference from DDL files
- Exotic CICS command support (`ASKTIME` → `LocalDateTime.now()`, etc.)
- Behavioral equivalence verification — parallel COBOL/Java execution comparison

### Long Term (Q3–Q4 2026)

- Multi-target framework support — Quarkus, Micronaut alongside Spring Boot
- Cross-program optimisation — inline CICS LINK calls where programs are co-located
- Business rule extraction layer — extract and document business rules from IR as standalone artifacts
- Continuous refactoring engine — post-migration code quality improvement as a subscription service

---

*COBOL-to-Java Conversion Engine  •  HLD v7.0  •  March 2026*  
*Merged from Conversion Engine HLD v1.0 + Architecture HLD v6.2.0*
