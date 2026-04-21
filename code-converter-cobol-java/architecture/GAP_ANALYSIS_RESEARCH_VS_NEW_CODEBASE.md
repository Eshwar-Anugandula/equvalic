# Gap Analysis: Research Branch vs New Codebase
**Research Branch:** `C:\code_converter\code-converter-cobol-java-re-sandbox\backend_engine_cbl_java`  
**New Codebase:** `backend_conversion_engine/`  
**Analysis Date:** March 2026

---

## Executive Summary

| Category | Research Branch | New Codebase | Status |
|---|---|---|---|
| Core IR Pipeline | Full COBOL→IR→Java pipeline | Partial — IR builder absent | CRITICAL GAP |
| Gate D (Compilation Healing) | 8-component full pipeline | Basic healing only | HIGH GAP |
| COBOL-Specific Generators | CICS, REDEFINES, ALTER, JPA, Transactional | None active | HIGH GAP |
| LLM Governance | Governor + RCA resolver + Field discovery | Not present | HIGH GAP |
| Batch/Parallel Conversion | Full async batch orchestrator | Not present | MEDIUM GAP |
| Hierarchical Project Analysis | Full 5-layer analyzer + context manager | Not present | MEDIUM GAP |
| Validation & Type System | Full typed IR + pipeline contracts | Partial (staged, not wired) | MEDIUM GAP |
| Reviewer Agent | Full module (35 files) | Staged, not wired | MEDIUM GAP |
| Testing Pipeline | Full test gen/exec/validate | Staged, not wired | LOW GAP |

**Overall:** ~35% of research branch capabilities are active in the new codebase. ~40% are staged in `augmentation_files_to_copy/` (copied but not integrated). ~25% are entirely absent.

---

## Section 1: CRITICAL GAPS — Pipeline Cannot Function Without These

### 1.1 `core/ir_conversion.py` — COBOL AST → IR Builder

**What it does in research:**
- The foundational pipeline step: converts parsed COBOL AST into a typed Intermediate Representation (IR)
- `CobolIrBuilder` class with `build_ir_from_ast()` — walks the AST and produces `IRProgram` objects
- Self-learning pattern classification system: classifies COBOL constructs as KNOWN/SIMILAR with confidence scoring; learns from previous conversions via a pattern library
- Dialect plugin registry: plugs in CICS, DB2, IMS dialect enrichers that annotate IR nodes with dialect-specific metadata
- Dependency graph construction: builds `IRDependencyGraph` tracking which programs CALL which
- CICS pipeline integration: detects CICS commands in the AST and routes them to `cics_pipeline_integration.py`

**What new codebase has instead:**
- No active COBOL→IR builder in `backend_conversion_engine/core/`
- The `augmentation_files_to_copy/optional_supplementary/` has `java_ir_builder.py` and `java_ir_conversion.py` — but these are Java→IR parsers (for reviewing generated Java), NOT COBOL→IR
- The pipeline in `generator.py` appears to rely on LLM-based analysis services (`cobol_script_analysis_service`, `cobol_block_analysis_service`) rather than a structured IR

**Impact: CRITICAL**
Without a structured COBOL→IR builder, the pipeline has no typed intermediate representation. Every downstream component (type mapper, variable registry, design agent, code generator) must work from raw LLM analysis output (unstructured dicts) instead of a validated IR. This means:
- No 88-level condition tracking
- No working storage / file section / linkage section separation
- No dependency graph for multi-program COBOL systems
- No dialect detection (CICS/DB2 programs processed as plain COBOL)
- Self-learning pattern system is absent — every conversion starts from scratch

---

### 1.2 `core/ir_model_v2.py` — Typed IR Data Model

**What it does in research:**
- Defines the typed IR schema: `IRProgram`, `IRRecord`, `IRField`, `IRFieldGroup`, `IRCondition`, `IRDependencyGraph`
- Full serialization/deserialization (`to_dict()` / `from_dict()`) for persistence and cross-stage passing
- `IRFieldType` enum covering all COBOL data types (ALPHANUMERIC, NUMERIC, PACKED_DECIMAL, BINARY, etc.)
- 88-level condition tracking with `conditions_by_field` index for fast lookup
- Separate section containers: working_storage, file_section, linkage_section, local_storage
- `IRFieldGroup` for REDEFINES and group-level fields

**What new codebase has instead:**
- Plain Python dicts passed between pipeline stages
- No typed IR model in `backend_conversion_engine/core/`
- The staged `augmentation_files_to_copy/optional_supplementary/java_ir_models.py` is for Java IR (not COBOL IR)

**Impact: CRITICAL**
Without a typed IR model, there is no compile-time validation of IR structure. Missing fields become silent `KeyError` failures downstream. 88-level conditions (COBOL boolean flags) cannot be properly tracked or converted to Java enums/constants. REDEFINES groups have no structured representation.

---

### 1.3 `core/java_code_generator.py` — LLM-Driven Java Code Generator

**What it does in research:**
- `JavaCodeGenerator` class: the primary LLM-driven code generation engine
- Consumes the typed IR + Enhanced Variable Registry to generate Java class bodies
- Gate B.8.1: intra-class method call argument fixer — detects when a generated method call has wrong argument count and fixes it
- Gate B.8.2: undeclared `rounded` variable fixer — handles COBOL ROUNDED attribute that LLMs often forget to declare
- Spring Batch generation: generates `ItemReader`, `ItemWriter`, `ItemProcessor` for batch COBOL programs
- Indexed file CRUD: generates READ/WRITE/REWRITE/DELETE methods with INVALID KEY → JPA exception translation
- COBOL ALTER statement integration: calls `alter_statement_handler.py` for dynamic GO TO conversion

**What new codebase has instead:**
- `core/generator.py` — a pipeline orchestrator, not a code generator
- `core/two_phase_generator.py` — two-phase LLM generation approach
- `generators/` directory with template-based generators
- Missing: Gate B.8.1/B.8.2 fixers, Spring Batch generation, indexed file CRUD, ALTER integration

**Impact: CRITICAL**
The LLM-driven generation with COBOL-specific post-processing gates (B.8.1, B.8.2) is absent. Generated Java code will have:
- Wrong argument counts in intra-class method calls (silent logic errors)
- Missing `rounded` variable declarations (compilation failures)
- No Spring Batch scaffolding for batch programs
- No INVALID KEY → JPA exception translation for indexed file operations

---

### 1.4 `core/java_design_agent.py` — LLM Blueprint Designer

**What it does in research:**
- `JavaDesignAgent` class: uses LLM to design the Java class blueprint before code generation
- Hard validation: requires Enhanced Variable Registry from Stage 3 IR metadata (4 strict checks — fails fast if registry is missing)
- CICS operation semantics enrichment: maps CICS BROWSE/READ/WRITE operations to Spring Data derived query method names
- `design_java_blueprint()` wrapper with AST-based fallback rebuild if LLM output is malformed
- Produces a structured blueprint dict consumed by `java_code_generator.py`

**What new codebase has instead:**
- `core/architecture_orchestrator.py` — a different orchestrator that coordinates pipeline stages
- No LLM-driven blueprint design step with CICS semantic enrichment
- No hard registry validation before generation

**Impact: HIGH**
Without the design agent, the code generator works without a pre-validated blueprint. CICS programs will not have their operations mapped to Spring Data query semantics. The hard registry validation gate is absent, meaning generation can proceed with incomplete variable metadata and produce structurally incorrect Java.

---

## Section 2: HIGH GAPS — Significant Functionality Missing

### 2.1 `core/gate_d_integration.py` — Full 8-Component Gate D Pipeline

**What it does in research:**
- `GateDIntegration` class orchestrating 8 sub-components:
  1. Error family classifier (9 families: CONSTRUCTOR, ARITHMETIC, CONTRACT_MISMATCH, IMPORT_POISON, TYPE_DRIFT, ANNOTATION, STUB_COLLISION, SYNTAX, OTHER)
  2. Error clustering by root-cause family
  3. Oscillation detection using SHA1 fingerprinting of error sets and fix sets
  4. Tier verification (Tier 1/2/3 stop-ship checks)
  5. LLM Error Resolver (triggers on iteration 3+)
  6. LLM Field Discovery (handles "cannot find symbol" errors)
  7. LLM Governor (controls token usage, prevents infinite loops)
  8. Transactional code generation (atomic writes with rollback)
- `integrate_gate_d_with_conversion_service()` wrapper used by `cobol_conversion_service.py`

**What new codebase has instead:**
- `core/post_compilation_healing_module.py` — staged in `augmentation_files_to_copy/priority_1_critical/` but not yet wired into the active pipeline
- `core/type_consistency_engine.py` — handles type-level fixes only
- No error family routing, no oscillation detection, no LLM governor

**Impact: HIGH**
The new codebase's `cobol_conversion_service.py` explicitly imports `GateDIntegration` — this is a hard dependency. Without the full Gate D pipeline, compilation failures after generation are not systematically resolved. Oscillation (the same wrong fix applied repeatedly) will cause infinite loops or silent failures. The 9-family error classifier means errors are not routed to the right fixer.

---

### 2.2 `core/gate_d_llm_governor.py` — LLM Token Usage Governor

**What it does in research:**
- Strategic LLM usage control: iterations 1-2 use deterministic fixes only; iterations 3-4 trigger selective LLM; iteration 5 is a final refactoring pass; abort condition triggers manual review flag
- Persistent storage: saves LLM usage history to JSON so previous attempts survive crashes/restarts
- Loop detection: SHA1 fingerprinting of error+fix pairs; same incorrect fix twice → manual review flag
- `LLMTriggerPhase` enum: DETERMINISTIC_ONLY, SELECTIVE_LLM, FINAL_REFACTORING, MANUAL_REVIEW
- `ErrorComplexity` enum: SIMPLE, MODERATE, COMPLEX, CRITICAL — drives LLM triggering decisions
- Convergence metrics tracking

**What new codebase has instead:**
- Nothing equivalent. LLM calls in the new codebase are not governed by iteration count or error complexity.

**Impact: HIGH**
Without the governor, Gate D will either: (a) call LLM on every iteration wasting tokens, or (b) never call LLM and fail to resolve complex errors. The persistent storage means the new codebase cannot resume a failed conversion — it restarts from scratch every time.

---

### 2.3 `core/llm_error_resolver_gate_d.py` — RCA-Based Error Resolver

**What it does in research:**
- Triggers when compilation errors persist after iteration 2
- Builds high-context prompts including: failing code snippet (10 lines above/below), full compiler error trace with line/column, semantic source of truth (IR.json + Variable Registry entries), strict constraints (no field renaming, no class structure changes)
- `LLMErrorContext` and `LLMResolutionResult` dataclasses for structured I/O
- Hallucination prevention: constraints prevent LLM from inventing new fields or restructuring classes

**What new codebase has instead:**
- Basic error pattern matching in `post_compilation_healing_module.py` (staged, not active)
- No RCA-based LLM prompting with semantic source of truth

**Impact: HIGH**
Complex compilation errors (type mismatches, missing symbols, contract violations) that cannot be fixed by regex patterns will remain unresolved. LLM-based fixes without the constraint system will hallucinate new fields or restructure classes, making things worse.

---

### 2.4 `core/llm_field_discovery_gate_d.py` — "Undeclared Intent" Field Discovery

**What it does in research:**
- Handles "cannot find symbol" compilation errors where LLM wrote logic for variables it assumed exist
- LLM-driven field classification: determines if a missing variable is a COBOL Working-Storage field (→ add to Domain class) or a local temporary variable (→ declare locally)
- `FieldType` enum: WORKING_STORAGE, LOCAL_TEMPORARY, UNKNOWN
- Automatic Domain class template updates when Working-Storage fields are discovered
- Automatic DAO template updates
- Re-compilation workflow integration

**What new codebase has instead:**
- Nothing equivalent. "Cannot find symbol" errors are not intelligently resolved.

**Impact: HIGH**
"Cannot find symbol" is one of the most common compilation errors in COBOL→Java conversion (LLMs frequently reference COBOL fields that weren't included in the template). Without this module, these errors require manual intervention.

---

### 2.5 `core/cics_code_generator.py` — CICS Command Code Generator

**What it does in research:**
- Generates Java Spring Boot code for CICS commands: READ, WRITE, SEND, RECEIVE, LINK
- Generates CICS exception class hierarchy: `CicsOperationException`, `CicsFileNotFoundException`, `CicsProgramException`, `CicsTerminalException`, `CicsTransactionException`
- `CicsResponseCodes` enum with all standard CICS response codes
- `CicsMessageService` for terminal I/O (SEND/RECEIVE MAP operations)
- Maps CICS file operations to JPA repository calls

**What new codebase has instead:**
- Nothing. CICS programs are processed as plain COBOL.

**Impact: HIGH**
CICS programs (common in mainframe banking/insurance systems) will generate Java code that compiles but is semantically wrong — CICS file operations will not be translated to JPA, terminal I/O will be missing, and CICS exception handling will be absent.

---

### 2.6 `core/alter_statement_handler.py` — COBOL ALTER Statement Handler

**What it does in research:**
- Handles COBOL ALTER statements (dynamic GO TO — changes the target of a GO TO at runtime)
- Three conversion strategies: `state_machine`, `flag_based`, `strategy_pattern`
- Auto-selects strategy based on complexity: ≤2 ALTER targets → `flag_based`; ≤5 → `state_machine`; >5 → `strategy_pattern`
- Generates Java state machine or strategy pattern classes to replicate ALTER behavior

**What new codebase has instead:**
- Nothing. ALTER statements are not handled.

**Impact: HIGH**
COBOL programs using ALTER (common in legacy batch programs) will generate Java code that silently ignores the dynamic GO TO behavior. The converted Java will have incorrect control flow — a correctness bug, not just a compilation error.

---

### 2.7 `core/redefines_code_generator.py` — COBOL REDEFINES Handler

**What it does in research:**
- Generates Java union-type classes for COBOL REDEFINES constructs (multiple data layouts over the same memory)
- `ValidationStrategy` enum: NONE, RUNTIME_CHECK, DISCRIMINATOR, BOUNDS_CHECK
- Generates type-safe accessor methods with runtime validation
- Uses `RedefinesIR`, `RedefinesGroup`, `RedefinedField`, `UnionType` from `advanced_ir_models.py`
- Handles memory layout alignment (COBOL REDEFINES is essentially a C union)

**What new codebase has instead:**
- Nothing. REDEFINES constructs are not handled.

**Impact: HIGH**
COBOL REDEFINES is extremely common (used for data format switching, packed/unpacked number formats, record type discrimination). Without this, REDEFINES fields will either be duplicated (wrong) or dropped (data loss).

---

### 2.8 `core/jpa_spring_data_integration.py` — JPA Entity & Repository Generator

**What it does in research:**
- Generates full JPA entity classes from COBOL file section definitions
- `JpaEntityField` with full annotation support: `@Entity`, `@Table`, `@Id`, `@GeneratedValue`, `@Column`, `@Temporal`, `@Lob`, relationship annotations (`@OneToMany`, `@ManyToOne`, etc.)
- `JpaDataType` enum covering all Java/JPA types
- Generates Spring Data repository interfaces with derived query methods
- Maps COBOL file record layouts to JPA entity fields with proper column constraints (nullable, unique, length, precision, scale)
- Validation annotations (`@NotNull`, `@Size`, `@Min`, `@Max`)

**What new codebase has instead:**
- Basic JPA generation in `generators/` but without the full annotation set, relationship mapping, or validation constraints

**Impact: HIGH**
Generated JPA entities will be missing relationship annotations, validation constraints, and proper column mappings. The resulting Spring Boot application will compile but have incorrect database schema generation and missing data validation.

---

### 2.9 `core/semantic_logic_healing_llm.py` — LLM Semantic Healing for COMPUTE

**What it does in research:**
- LLM-driven semantic healing specifically for COBOL COMPUTE statement mismatches
- Handles ROUNDED attribute preservation (COBOL COMPUTE X ROUNDED = Y + Z)
- BigDecimal precision management for financial calculations
- CobolMath integration for COBOL arithmetic semantics
- Generates structured prompts with COBOL business logic context for LLM

**What new codebase has instead:**
- Deterministic type fixes in `validation_service.py` (staged, not active)
- No LLM-driven semantic healing for complex COMPUTE expressions

**Impact: MEDIUM-HIGH**
Financial COBOL programs heavily use COMPUTE with ROUNDED. Without semantic healing, rounding behavior will be incorrect in the generated Java — a correctness bug in financial calculations.

---

## Section 3: MEDIUM GAPS — Important Features Missing

### 3.1 `core/batch_conversion_orchestrator.py` — Parallel Batch Conversion

**What it does in research:**
- Async parallel conversion of multiple COBOL programs from a repository
- `ThreadPoolExecutor` worker pool with configurable `max_workers` (default 4)
- Shared LLM response cache across all conversions (prevents duplicate LLM calls for similar patterns)
- Shared pattern library for self-learning (patterns learned from one program benefit all)
- `StopShipReason` enum: DAO_MISSING, REPOSITORY_MISSING, CRITICAL_COMPILATION_ERROR, SECURITY_VIOLATION, DATA_INTEGRITY_RISK, UNSUPPORTED_FEATURE, PARSE_FAILURE
- Consolidated progress tracking and reporting
- Integration with `SystemDependencyGraph` for cross-program dependency awareness

**What new codebase has instead:**
- Single-program conversion only via `cobol_conversion_service.py`
- No parallel processing, no shared cache, no stop-ship blocking

**Impact: MEDIUM**
For real-world COBOL repositories (hundreds of programs), sequential single-program conversion is 4-8x slower. The shared LLM cache is also a significant cost optimization — without it, similar COBOL patterns are sent to the LLM repeatedly.

---

### 3.2 `core/project_hierarchy_analyzer.py` + `core/hierarchical_global_context.py`

**What they do in research:**
- `ProjectHierarchyAnalyzer`: classifies COBOL files into 5 layers: LAYER_0_COPYBOOKS, LAYER_1_UTILITIES, LAYER_2_SUBROUTINES, LAYER_3_MAIN_PROGRAMS, LAYER_4_INTEGRATION
- `CobolFileType` enum: COPYBOOK, UTILITY, SUBROUTINE, MAIN_PROGRAM, BATCH_JOB
- Dependency analysis: builds `calls_made` / `called_by` graphs for each file
- `HierarchicalGlobalContext`: manages context across layers — each layer has access to all artifacts from previous layers
- `LayerContext` dataclass: converted_files, generated_classes, shared_components, variable_registry, service_registry, dependencies, provides
- `ContextScope` enum: PROJECT, LAYER, FILE, CROSS_REFERENCE

**What new codebase has instead:**
- Single-file conversion without project-level hierarchy awareness
- No layer classification, no cross-file context propagation

**Impact: MEDIUM**
Multi-program COBOL systems (the norm in enterprise mainframes) cannot be converted correctly without hierarchy analysis. Copybooks (shared data definitions) will be duplicated in every program instead of being extracted to shared Java classes. CALL dependencies will not be resolved to proper Java service interfaces.

---

### 3.3 `core/transactional_code_generator.py` — Atomic Code Generation

**What it does in research:**
- `CodeGenerationTransaction` context manager: generates all files to a temp directory first, validates them, then atomically moves to output directory
- Rollback on failure: if any file fails validation, the entire output is rolled back (no partial output)
- `TransactionError` exception for clean error propagation
- Prevents partial output states where some Java files are generated but others failed

**What new codebase has instead:**
- Files are written directly to output directory
- No transactional semantics — partial output is possible on failure

**Impact: MEDIUM**
Partial output (some Java files generated, others not) leaves the output directory in an inconsistent state. Re-running a conversion may produce different results depending on which files were already written.

---

### 3.4 `core/method_naming_enforcer.py` — Java Method Naming Conventions

**What it does in research:**
- Enforces camelCase conversion of COBOL paragraph names to Java method names
- Boolean getter enforcement: methods returning boolean must start with `is`
- Ambiguous name detection and correction (e.g., `processconversion` → `processConversion`)
- Pre-built mapping of common COBOL paragraph patterns to idiomatic Java method names

**What new codebase has instead:**
- Basic name conversion in generators but no systematic enforcement

**Impact: MEDIUM**
Generated Java code will have non-idiomatic method names (COBOL uses HYPHEN-CASE, Java uses camelCase). While not a compilation error, it produces unreadable Java code that violates Java conventions.

---

### 3.5 `modules/pipeline_contracts.py` — Stage Boundary Contracts

**What it does in research:**
- `StageContractError` exception for contract violations
- `PipelineSnapshotManager` for saving/loading pipeline state at each stage boundary
- Typed `_KeySpec` contracts defining required/optional keys for each stage output
- `validate_stage_output()` with strict/lenient modes — strict mode fails fast on missing required keys

**What new codebase has instead:**
- No pipeline contract validation
- Stage outputs are plain dicts with no schema enforcement

**Impact: MEDIUM**
Missing required keys in stage outputs become silent failures or cryptic `KeyError` exceptions deep in the pipeline. Without contracts, debugging pipeline failures requires tracing through multiple stages to find where data was lost.

---

### 3.6 `core/dependency_graph_utils.py` — Dependency Graph Pruning

**What it does in research:**
- `prune_dependency_graph()`: limits transitive dependencies by max-hops and max-programs
- `load_dependency_graph()` / `save_dependency_graph()`: persistence for large project graphs
- Prevents IR bloat in large multi-program COBOL systems

**What new codebase has instead:**
- No dependency graph pruning

**Impact: MEDIUM**
Large COBOL repositories with deep CALL chains will generate bloated IRs with all transitive dependencies included. This increases LLM token usage and can cause context window overflow.

---

### 3.7 `core/ir_based_code_reviewer.py` — IR-Diff Code Reviewer

**What it does in research:**
- LLM-powered code reviewer that uses IR comparison diff + structural filter reports
- Groups issues by file, proposes small localized fixes
- Uses `get_gpt5_client()` for LLM-based review
- Integrates with `ir_comparison_diff` and `structural_filter_report` outputs

**What new codebase has instead:**
- Staged in `augmentation_files_to_copy/optional_supplementary/` — copied but not integrated
- `reviewer_agent/` module is staged but not wired into the active pipeline

**Impact: MEDIUM**
Post-generation code review with IR-diff context is absent. Generated Java code is not reviewed against the original COBOL IR for semantic correctness.

---

## Section 4: LOW GAPS — Staged But Not Wired

These components exist in `augmentation_files_to_copy/` and have been copied from the research branch, but are not yet integrated into the active pipeline.

### 4.1 Reviewer Agent Module (35 files — Priority 2)
- `reviewer_agent/core/`, `reviewer_agent/models/`, `reviewer_agent/validation/`, `reviewer_agent/feedback/`, `reviewer_agent/error/`, `reviewer_agent/performance/`, `reviewer_agent/pipeline/`
- Integration files: `core/reviewer_agent_integration.py`, `core/java_code_generator_reviewer_patch.py`
- **Status:** Copied to `augmentation_files_to_copy/priority_2_reviewer_agent/` — NOT in active `backend_conversion_engine/`
- **Integration needed:** Wire into service generator flow at Gate B.2

### 4.2 Testing Pipeline (11 files — Priority 3)
- `modules/testing/` with `testing_orchestrator.py`, `test_generator_service.py`, `test_executor_service.py`, `test_validator_service.py`
- **Status:** Copied to `augmentation_files_to_copy/priority_3_testing/` — NOT active
- **Integration needed:** Add Phase 9 (Test Generation) to `generator.py`

### 4.3 Priority 1 Critical Files (16 files)
- Enhanced Variable Registry, Type Mapper, Validation Services, Compilation Validator, Post-Compilation Healing, Automatic Type Consistency Engine
- **Status:** Copied to `augmentation_files_to_copy/priority_1_critical/` — NOT in active `backend_conversion_engine/core/`
- **Integration needed:** Copy to `core/`, update imports, wire into `generator.py` phases 7 and 8

---

## Section 5: What IS Incorporated (Active in New Codebase)

| Component | Research File | New Codebase File | Notes |
|---|---|---|---|
| Variable Registry | `core/variable_registry.py` | `core/variable_registry.py` | Direct copy, active |
| Variable Registry Integration | `core/variable_registry_integration.py` | `core/variable_registry_integration.py` | Active |
| Enhanced Variable Registry | `core/enhanced_variable_registry.py` | `core/enhanced_variable_registry.py` | Active |
| Type Mapper | `core/type_mapper.py` | `core/type_mapper.py` | Active |
| Type Mapper Enhanced | `core/type_mapper_enhanced.py` | `core/type_mapper_enhanced.py` | Active |
| Java Syntax Validator | `core/java_syntax_validator.py` | `core/java_syntax_validator.py` | Active |
| Maven Dependency Manager | `core/maven_dependency_manager.py` | `core/maven_dependency_manager.py` | Active |
| Automatic Type Consistency Engine | `core/automatic_type_consistency_engine.py` | `core/automatic_type_consistency_engine.py` | Active |
| IR Deduplication | `modules/ir_deduplication_service.py` | `core/ir_deduplication.py` | Adapted, active |
| Reviewer Agent Integration | `core/reviewer_agent_integration.py` | `core/reviewer_agent_integration.py` | Active (wiring unclear) |
| Java Code Generator Reviewer Patch | `core/java_code_generator_reviewer_patch.py` | `core/java_code_generator_reviewer_patch.py` | Active |
| Post-Compilation Healing | `core/post_compilation_healing_module.py` | `core/post_compilation_healing_module.py` | Active |
| Java Compilation Validator | `core/java_compilation_validator.py` | `core/java_compilation_validator.py` | Active |
| Gate D Integration | `core/gate_d_integration.py` | Referenced in `cobol_conversion_service.py` | Import exists, full module unclear |

---

## Section 6: Entirely Absent (Not in Research Branch Either)

These are new components built specifically for the new codebase architecture:

- `core/architecture_orchestrator.py` — new pipeline orchestrator design
- `core/two_phase_generator.py` — two-phase LLM generation approach
- `core/confidence_scorer.py` — conversion confidence scoring
- `core/ground_truth_registry.py` — ground truth validation registry
- `core/semantic_equivalence_validator.py` — semantic equivalence checking
- `core/business_logic_detector.py` / `business_logic_validator.py` — business logic validation
- `generators/` directory — template-based generator approach

---

## Section 7: Integration Priority Recommendations

### Immediate (Unblock Pipeline)
1. Integrate `augmentation_files_to_copy/priority_1_critical/` files into active `core/` — these are already copied, just need to be moved and imports updated
2. Wire `post_compilation_healing_module.py` and `automatic_type_consistency_engine.py` into `generator.py` phases 7-8
3. Port or adapt `gate_d_integration.py` from research branch — `cobol_conversion_service.py` already imports it

### Short Term (Correctness)
4. Port `alter_statement_handler.py` — silent correctness bug for ALTER-using programs
5. Port `redefines_code_generator.py` — REDEFINES is ubiquitous in enterprise COBOL
6. Port `cics_code_generator.py` — required for any CICS program conversion
7. Wire `reviewer_agent/` module from `augmentation_files_to_copy/priority_2_reviewer_agent/`

### Medium Term (Quality & Scale)
8. Port `gate_d_llm_governor.py` + `llm_error_resolver_gate_d.py` + `llm_field_discovery_gate_d.py` — full Gate D LLM pipeline
9. Port `batch_conversion_orchestrator.py` — required for repository-scale conversions
10. Port `project_hierarchy_analyzer.py` + `hierarchical_global_context.py` — required for multi-program COBOL systems
11. Port `transactional_code_generator.py` — prevents partial output states

### Long Term (Robustness)
12. Port `ir_conversion.py` + `ir_model_v2.py` — typed IR foundation (large effort, high reward)
13. Port `jpa_spring_data_integration.py` — full JPA entity generation
14. Wire testing pipeline from `augmentation_files_to_copy/priority_3_testing/`
15. Port `pipeline_contracts.py` — stage boundary validation

---

*Report generated from direct code analysis of both branches. Research branch path: `C:\code_converter\code-converter-cobol-java-re-sandbox\backend_engine_cbl_java`. New codebase: `backend_conversion_engine/`.*
