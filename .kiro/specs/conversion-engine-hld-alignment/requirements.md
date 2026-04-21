# Requirements Document

## Introduction

This document specifies the requirements for aligning the existing COBOL-to-Java Conversion Engine codebase (`code-converter-cobol-java/backend_conversion_engine/`) with the Conversion Engine HLD v7.0 specification. The HLD v7.0 defines a comprehensive 9-phase pipeline, four-gate quality model, wave-based batch conversion, pluggable dialect architecture, self-learning pattern system, defense-in-depth error prevention, and a FastAPI-based API surface. The existing codebase has partial implementations of many of these components but requires structural alignment, missing component implementation, and integration refinement to match the HLD v7.0 target state.

## Glossary

- **Conversion_Engine**: The main `ConversionEngine` class in `core/generator.py` that orchestrates the 9-phase conversion pipeline
- **Pipeline**: The ordered sequence of 9 phases (Phase 0–9) that transforms COBOL analysis artifacts into a compilable Java Maven project
- **Gate_A**: Template Generation gate — deterministic Jinja2-based code generation for structural artifacts (Phases 0–4, 6–7)
- **Gate_B**: Logic Generation gate — LLM-powered business logic translation with sanitizers (Phase 5)
- **Gate_C**: Type Consistency gate — deterministic 7-pass structural repair pipeline using tree-sitter AST (Phase 8)
- **Gate_D**: Semantic Healing gate — LLM-assisted compilation healing with 9 components and 4-phase governor (Phase 9)
- **IR**: Intermediate Representation — the `IR.json` per-program ground truth produced by the Analysis Engine
- **Wave_Plan**: The `wave_plan.json` file containing dependency-ordered conversion waves produced by Tarjan SCC analysis
- **Wave_Plan_Consumer**: The `WavePlanConsumer` class that reads wave plans and coordinates wave-by-wave conversion
- **Batch_Orchestrator**: The `BatchConversionOrchestrator` class that manages parallel worker execution within a wave
- **Dialect_Registry**: The `DialectRegistry` class that auto-discovers and manages dialect plugins
- **Dialect_Plugin**: Abstract base class (`DialectPlugin`) defining the standard interface for CICS, DB2, JCL, and IMS dialect extensions
- **CICS_Plugin**: The `CicsDialectPlugin` implementing CICS transaction management conversion
- **DB2_Plugin**: The `Db2DialectPlugin` implementing DB2 embedded SQL conversion
- **JCL_Plugin**: The planned `JclDialectPlugin` for JCL job orchestration conversion (not yet implemented)
- **Self_Learning_System**: The `SelfLearningSystem` singleton managing pattern capture, matching, and reinforcement
- **Pattern_Library**: SQLite-backed storage for conversion patterns with lifecycle management
- **Reviewer_Agent**: The Gate B.2 multi-agent subsystem that validates generated code for intent, compilation readiness, and registry alignment
- **LLM_Client**: The `LLMClient` class providing LLM API access for business logic generation and healing
- **LLM_Governor**: The Gate D component that controls LLM usage across 4 phases (DETERMINISTIC_ONLY → SELECTIVE_LLM → FINAL_REFACTORING → MANUAL_REVIEW)
- **Variable_Registry**: The registry mapping COBOL field names to canonical Java types
- **Stop_Ship_Validation**: Post-wave validation that blocks programs with critical issues from proceeding
- **File_Lock**: Coordination mechanism for concurrent `wave_plan.json` access using the `filelock` library (`FileLock`) with exponential backoff delays of [1, 2, 4] seconds
- **SharedCopybookDetector**: The class in `core/shared_copybook_detector.py` that detects copybooks referenced by 2+ programs in a wave using provenance maps and IR data
- **SharedCopybookResult**: Dataclass returned by SharedCopybookDetector containing `shared_copybooks` (copybook_name → [program_names]) and `annotated_irs` (program_name → IR with source_copybook)
- **CobolMath_Arity_Table**: The fixed arity specification for CobolMath methods — add(2), subtract(2), multiply(2), divide(2), addRounded(2), divideRounded(2)
- **CopybookAwarePreprocessor**: The preprocessor that captures field-to-copybook provenance maps; MUST execute before ProLeap COPY statement inlining

## Requirements

### Requirement 1: 9-Phase Pipeline Alignment

**User Story:** As a platform engineer, I want the Conversion_Engine pipeline to execute exactly 9 ordered phases matching the HLD v7.0 specification, so that code generation follows the correct dependency order and all artifact types are produced.

#### Acceptance Criteria

1. THE Conversion_Engine SHALL execute Phase 0 (IR Deduplication and Shared Copybook Detection) before any code generation phase begins.
2. THE Conversion_Engine SHALL execute Phase 1 (Maven Project Structure) to create parent POM, main-module POM, shared-module POM, and util-module POM before any Java file generation.
3. THE Conversion_Engine SHALL execute Phase 2 (Exception Hierarchy and Utilities) to generate CobolMath.java and the file exception hierarchy before service generation.
4. THE Conversion_Engine SHALL execute Phase 3 (DTOs, Program Contexts, and Shared Copybook Classes) to generate ProgramContext DTOs, BMS DTOs, and shared copybook DTOs before entity generation.
5. THE Conversion_Engine SHALL execute Phase 4 (JPA Entities) to generate @Entity classes from FILE SECTION records and DB2 DDL before repository generation.
6. THE Conversion_Engine SHALL execute Phase 5 (Services) to generate LLM-powered business logic with Gate B.1, B.2, B.3, B.7, and B.8 sub-gates.
7. THE Conversion_Engine SHALL execute Phase 6 (Spring Data JPA Repositories) to generate JpaRepository interfaces after entities and service skeletons exist.
8. THE Conversion_Engine SHALL execute Phase 7 (Configuration, Batch Jobs, and JCL Runners) to generate MainApplication.java, application.yml, Spring Batch configuration, and CICS transaction controllers.
9. THE Conversion_Engine SHALL execute Phase 8 (Type Consistency — Gate C) as a 7-pass structural repair pipeline after all code generation phases complete.
10. THE Conversion_Engine SHALL execute Phase 9 (Compilation and Semantic Healing — Gate D) with 9 components after Gate C completes.

### Requirement 2: Gate C — 7-Pass Structural Repair Pipeline

**User Story:** As a platform engineer, I want Gate C to execute exactly 7 ordered structural repair passes as specified in the HLD v7.0, so that LLM-generated code is deterministically repaired before Maven compilation.

#### Acceptance Criteria

1. THE Gate_C SHALL execute Pass 0 (AST) to remove garbage via tree-sitter ERROR node detection using `_remove_garbage_via_ast()`.
2. THE Gate_C SHALL execute Pass 0a to close unclosed block comments using `_close_unclosed_block_comments()`.
3. THE Gate_C SHALL execute Pass 0b to remove bare semicolons and orphaned annotations using `_remove_bare_semicolons_and_orphaned_annotations()`.
4. THE Gate_C SHALL execute Pass 0c to remove truncated duplicates using `_remove_truncated_duplicates()` with the `_AMBIGUOUS_LEAD_TOKENS` safety guard containing 35 Java keywords.
5. WHEN the leading token in Pass 0c is ambiguous, THE Gate_C SHALL require the second AND third tokens to also match before treating a line as a duplicate.
6. THE Gate_C SHALL execute Pass 0d to remove multiline truncated blocks using `_remove_multiline_truncated_blocks()`.
7. THE Gate_C SHALL execute Pass 1 to unwrap FIXME javadoc using `_unwrap_fixme_javadoc()`.
8. THE Gate_C SHALL execute Pass 2 to insert missing method braces using `_insert_missing_method_braces()` with brace depth tracking.
9. THE Gate_C SHALL execute Pass 3 to fix excess closing braces using `_fix_excess_closing_braces()`.

### Requirement 3: Gate C Sub-Module Architecture

**User Story:** As a platform engineer, I want Gate C to be organized into 8 sub-modules with clear separation of concerns, so that each error category is handled by a dedicated module.

#### Acceptance Criteria

1. THE Gate_C SHALL include an `error_classifier` module that performs Maven compilation, error parsing, and classification by ErrorType.
2. THE Gate_C SHALL include a `type_fixers` module that handles BigDecimal-to-String conversions, PIC X enforcement, and registry-based type fixes.
3. THE Gate_C SHALL include a `structural_fixers` module that handles missing imports, packages, classes, DAO stubs, and tree-sitter AST garbage removal.
4. THE Gate_C SHALL include a `cics_fixers` module that handles CICS-specific repository error fixes.
5. THE Gate_C SHALL include a `db2_fixers` module that handles DB2 SQL type mismatches and SQLCA/SQLCODE references mapped to Spring DataAccessException.
6. THE Gate_C SHALL include a `convergence` module that implements multi-iteration convergence strategy with LLM root cause analysis and a maximum of 20 iterations.
7. THE Gate_C SHALL include a `compatibility_fixers` module that handles Spring, EBCDIC, toString, and defensive programming fixes.
8. THE Gate_C SHALL expose remaining fix methods through a `_method_library` fallback accessed via `__getattr__` on the Gate_C class.

### Requirement 4: Gate D — 9-Component Semantic Healing

**User Story:** As a platform engineer, I want Gate D to implement all 9 components specified in the HLD v7.0, so that semantic errors requiring LLM understanding are resolved after Gate C.

#### Acceptance Criteria

1. THE Gate_D SHALL include an Error-to-Action Mapping component that routes each error type to the correct healer.
2. THE Gate_D SHALL include a Multi-Iteration Convergence component with a circuit breaker that aborts when the same error appears twice.
3. THE Gate_D SHALL include a Contextual Fix Injection component that applies targeted healing with program-specific context.
4. THE Gate_D SHALL include a Semantic Validation component that verifies fix correctness after application.
5. THE Gate_D SHALL include an LLM Error Resolver component that performs LLM-powered root cause analysis for complex errors.
6. THE Gate_D SHALL include a Semantic Logic Healer component that fixes math and logic operation errors.
7. THE Gate_D SHALL include an LLM Field Discovery component that resolves undeclared variables by discovering their correct type.
8. THE Gate_D SHALL include an LLM Governor component implementing 4 phases: DETERMINISTIC_ONLY (iterations 1–2), SELECTIVE_LLM (iterations 3–4), FINAL_REFACTORING (iteration 5), and MANUAL_REVIEW (abort).
9. THE Gate_D SHALL include a Post-Healing AST Cleanup component that performs tree-sitter garbage removal after each LLM healing step.
10. THE Gate_D SHALL persist LLM usage history to JSON between sessions to prevent repeated token consumption on the same files after crashes or restarts.
11. WHEN the LLM Governor reaches MANUAL_REVIEW phase because the same incorrect fix was applied twice, THE Gate_D SHALL flag the file for human review and abort healing for that file.

### Requirement 5: Gate B — LLM-Powered Service Generation with Sub-Gates

**User Story:** As a platform engineer, I want Gate B to implement all sub-gates (B.1, B.2, B.3, B.7, B.8) for service generation, so that LLM-generated business logic is validated and sanitized through multiple independent layers.

#### Acceptance Criteria

1. THE Gate_B SHALL execute Gate B.1 to generate method implementations for each COBOL paragraph using the LLM_Client with exact Java types from the Variable_Registry in the FIELD_TYPES instruction.
2. THE Gate_B SHALL execute Gate B.2 (Reviewer_Agent) to validate generated code for intent, compilation readiness, and registry alignment, executing up to 3 correction loops.
3. THE Gate_B SHALL execute Gate B.3 (Regex Sanitization) as a regex-based post-LLM sanitization step that runs in try/except and may fail silently.
4. THE Gate_B SHALL execute Gate B.7 to apply CobolMath arity fixes using balanced-paren scanning for nested expressions, enforcing the CobolMath_Arity_Table where all 6 methods (add, subtract, multiply, divide, addRounded, divideRounded) require exactly 2 arguments.
5. WHEN Gate B.7 detects an arity mismatch in a CobolMath method call, THE Gate_B SHALL flag the mismatch for Gate B.8 without modifying the code, and log the method name, expected arity, and actual arity.
6. THE Gate_B SHALL execute sub-gates in the strict order B.1→B.2→B.3→B.7→B.8 during Phase 5 service generation.
7. THE Gate_B SHALL execute Gate B.8 (Guaranteed Post-LLM Validation) with 5 critical sanitizers that always run: `_fix_invalid_bigdecimal_constructors`, `_fix_undeclared_cics_repository_vars`, `_fix_undeclared_logic_variables`, `_fix_intra_class_method_calls`, and `_fix_duplicate_cics_repository_blocks`.
8. Gate B sub-gates B.4, B.5, and B.6 are reserved and not currently implemented.
9. WHEN the Self_Learning_System finds a matching pattern for a COBOL paragraph with combined_score >= 0.6, THE Gate_B SHALL skip the LLM call and use the matched pattern instead.
10. AFTER Gate B.1 completes an LLM-generated conversion, THE Gate_B SHALL pass the COBOL paragraph and generated Java code to the Self_Learning_System for pattern capture and training.

### Requirement 6: Wave-Based Batch Conversion

**User Story:** As a platform engineer, I want the engine to support wave-based batch conversion with dependency ordering and parallel workers, so that entire COBOL repositories are converted safely in the correct order.

#### Acceptance Criteria

1. THE Wave_Plan_Consumer SHALL read wave_plan.json and extract programs with status NOT_STARTED for each wave in dependency order.
2. THE Batch_Orchestrator SHALL support configurable parallel workers from 1 to 16 for converting programs within a wave.
3. WHEN updating wave_plan.json status to CONVERTED or FAILED, THE Wave_Plan_Consumer SHALL use File_Lock coordination with exponential backoff delays of [1, 2, 4] seconds using the `filelock` library, with both load and save paths using the same lock file (`{path}.lock`) to ensure mutual exclusion between Analysis Engine and Conversion Engine workers.
4. IF all 3 File_Lock retry attempts are exhausted (1s, 2s, 4s), THEN THE Wave_Plan_Consumer SHALL raise a RuntimeError with an actionable message indicating stale locks or abnormally slow concurrent processes.
5. WHEN a wave completes, THE Batch_Orchestrator SHALL execute Stop_Ship_Validation before the next wave begins.
6. IF Stop_Ship_Validation detects a missing Repository or DAO for database operations, THEN THE Batch_Orchestrator SHALL mark the program as FAILED with a specific StopShipReason.
7. IF Stop_Ship_Validation detects critical compilation errors for core classes, THEN THE Batch_Orchestrator SHALL mark the program as FAILED.
8. IF a program fails Stop_Ship_Validation, THEN THE Batch_Orchestrator SHALL automatically flag dependent programs in subsequent waves as BLOCKED with a recursive transitive cascade — if a BLOCKED program has its own dependents, those dependents SHALL also be set to BLOCKED with a `blocked_reason` referencing the original failed dependency.
9. THE Wave_Plan_Consumer SHALL recognise programs flagged as `circular_dependencies` in wave_plan.json (detected by the Analysis Engine via Tarjan SCC), skip them during conversion, and surface them in the stop-ship report for human review.

### Requirement 7: JCL Dialect Plugin and Conversion Strategy

**User Story:** As a platform engineer, I want a JCL dialect plugin that converts JCL job definitions into Spring Batch configurations, so that batch job orchestration is preserved in the Java target.

#### Acceptance Criteria

1. THE JCL_Plugin SHALL implement the Dialect_Plugin interface with capabilities for DETECT, PARSE, BLUEPRINT, and TEMPLATE.
2. THE JCL_Plugin SHALL parse JCL source files using a handwritten 5-phase line-by-line parser: Phase 1 (Line Classification) using regex to identify JOB, EXEC, DD, IF, INCLUDE, and comment lines; Phase 2 (Continuation Assembly) merging lines ending before column 72 into parent statements; Phase 3 (Operand Parsing) performing comma-delimited KEY=VALUE extraction with quoted-string awareness; Phase 4 (PROC Resolution) reading PROC members and inlining symbolic substitution (`&PARAM → value`); Phase 5 (Semantic Analysis) resolving PGM= references to converted Java class names from wave_plan.json.
3. THE JCL_Plugin SHALL NOT reuse or adapt ProLeap or tree-sitter parsers for JCL parsing, as neither supports JCL grammar.
4. THE JCL_Plugin SHALL map JOB cards to `{Job}JobConfiguration.java` with `@Configuration` and `@EnableBatchProcessing` annotations.
5. THE JCL_Plugin SHALL map EXEC PGM= steps to Spring Batch Step beans that call converted Java service classes.
6. THE JCL_Plugin SHALL map DD DSN= DISP=SHR statements to FlatFileItemReader beans with paths from application.yml @Value placeholders.
7. THE JCL_Plugin SHALL map DD DSN= DISP=(NEW,CATLG) statements to FlatFileItemWriter beans with paths from application.yml @Value placeholders.
8. THE JCL_Plugin SHALL map COND= parameters to Spring Batch flow `.on("FAILED")` conditions with inverted logic.
9. THE JCL_Plugin SHALL map PARM= parameters to `@Value("${...}")` entries in application.yml.
10. WHEN a JCL construct cannot be automated (SYSOUT, SPACE, STORCLAS, DISP catalog management, REGION), THE JCL_Plugin SHALL generate explicit TODO markers with the original intent and required human action.
11. THE JCL_Plugin SHALL only execute in the final wave of wave_plan.json (wave_type: JCL_CONVERSION) after all referenced COBOL programs are converted, and SHALL raise an error if called in any other wave type.
12. IF a JCL statement fails to parse, THEN THE JCL_Plugin SHALL log the error for that statement, generate a TODO marker, and continue parsing remaining statements without blocking the pipeline.

### Requirement 8: LLM Provider Support

**User Story:** As a platform engineer, I want the LLM_Client to support multiple LLM providers (OpenAI, Azure OpenAI, AWS Bedrock), so that the engine can be deployed in different cloud environments with cost optimization.

#### Acceptance Criteria

1. THE LLM_Client SHALL support OpenAI as an LLM provider using the OpenAI API.
2. THE LLM_Client SHALL support Azure OpenAI as an LLM provider using the Azure OpenAI API endpoint and deployment configuration.
3. THE LLM_Client SHALL support AWS Bedrock as an LLM provider using `boto3.client('bedrock-runtime')` with the `invoke_model()` API and Messages API format mapping.
4. WHEN the Bedrock provider is selected, THE LLM_Client SHALL source credentials from standard AWS environment variables: AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, and AWS_DEFAULT_REGION.
5. THE LLM_Client SHALL select the provider based on the `generation_config.yaml` LLM provider configuration, raising a ConfigurationError for unknown provider values.
6. THE LLM_Client SHALL record token usage and estimated cost per program conversion.
7. THE LLM_Client SHOULD target a per-program cost below $1.00 under standard configuration.
8. IF the LLM API times out or returns an empty response, THEN THE LLM_Client SHALL retry up to 3 times with backoff before raising an LLMProviderError.

### Requirement 9: Self-Learning Pattern System

**User Story:** As a platform engineer, I want the self-learning pattern system to capture, validate, and apply conversion patterns using vector cosine similarity, so that the engine improves with every conversion run and reduces LLM dependency over time.

#### Acceptance Criteria

1. THE Self_Learning_System SHALL encode each COBOL paragraph as a 32-dimensional feature vector for cosine similarity matching.
2. THE Self_Learning_System SHALL include 3 continuous features (log1p of statement_count, nesting_depth, complexity_score), 4 boolean flags, 4 control-flow buckets using zlib.adler32 hash for cross-process reproducibility, 20 node-type bag features, and 1 dependency count.
3. THE Pattern_Library SHALL implement a pattern lifecycle with states: CANDIDATE (confidence 0.5, not searchable), VALIDATED (searchable, requires >= 3 distinct source programs and confidence >= 0.8), ACTIVE (full production use, requires >= 5 distinct source programs and >= 10 uses), and DEPRECATED (confidence drops below 0.4).
4. THE Pattern_Library SHALL use SQLite for persistent pattern storage.
5. THE Self_Learning_System SHALL require a minimum combined_score of 0.6 (similarity × confidence) before using a matched pattern.
6. THE Self_Learning_System SHALL require >= 3 examples from >= 3 distinct COBOL programs before clustering creates a CANDIDATE pattern.

### Requirement 10: Pluggable Dialect Architecture

**User Story:** As a platform engineer, I want the dialect architecture to support CICS, DB2, JCL, and IMS plugins through a standard interface with capability flags, so that new mainframe dialects can be added without modifying core pipeline code.

#### Acceptance Criteria

1. THE Dialect_Plugin interface SHALL define 7 capability flags: DETECT, PARSE, ENRICH_IR, BLUEPRINT, TEMPLATE, GATE_C_FIX, and GATE_D_HINT.
2. THE Dialect_Registry SHALL auto-register built-in plugins (CICS, DB2, JCL) at startup.
3. THE Dialect_Registry SHALL only call plugin methods for capabilities the plugin has declared.
4. THE CICS_Plugin SHALL provide EXEC CICS parsing, file mappings, LINK/XCTL stubs, Gate C fixers, and Gate D hints.
5. THE DB2_Plugin SHALL implement a two-tier parsing strategy: regex extraction (always runs) and SQLGlot enrichment (in-process when the **sqlglot** Python package is installed).
6. WHEN **sqlglot** is not installed or parsing fails, THE DB2_Plugin SHALL fall back to regex-only extraction and log a warning indicating that enriched SQL analysis was skipped or degraded.
7. THE DB2_Plugin SHALL map host variable types using naming heuristics: *-AMT/*-BAL/*-RATE/*-PRICE to BigDecimal, *-CNT/*-NUM/*-NBR/*-ID/*-CODE to Long, *-DATE/*-DT to LocalDate, *-TIME/*-TM/*-TIMESTAMP to LocalDateTime, and default to String.
8. THE Dialect_Registry SHALL include an IMS placeholder plugin registered with `capabilities = DialectCapability(0)` and `detect()` returning False, ensuring the DialectRegistry never calls any plugin methods on it.
9. THE DB2_Plugin SHALL generate repository methods using a three-tier strategy: Tier 1 (1–3 WHERE columns) as derived query methods, Tier 2 (4+ WHERE columns) as @Query with JPQL, and Tier 3 (native SQL edge cases) as @Query with nativeQuery=true.

### Requirement 11: API Surface Alignment

**User Story:** As a platform engineer, I want the FastAPI REST server to expose all endpoints specified in the HLD v7.0, so that the engine can be operated and monitored through a complete API.

#### Acceptance Criteria

1. THE API_Layer SHALL serve on port 8001 using FastAPI.
2. THE API_Layer SHALL expose a `/convert` endpoint for single-program conversion.
3. THE API_Layer SHALL expose a `/convert-all-waves` endpoint for full wave-based batch conversion.
4. THE API_Layer SHALL expose a `/health` endpoint for health checks.
5. THE API_Layer SHALL expose a `/wave-plan-info` endpoint for wave plan status queries.
6. THE API_Layer SHALL expose a `/learning/status` endpoint for self-learning system metrics.
7. THE API_Layer SHALL expose a `/dialects` endpoint listing registered dialect plugins and their capabilities.
8. THE API_Layer SHALL expose `POST /batch/convert` for starting async batch jobs, `GET /batch/{id}/status` for status polling, and `POST /batch/{id}/cancel` for batch cancellation.
9. THE API_Layer SHALL NOT be deployed with more than one Uvicorn worker process until SSE event queues (`_event_queues`) and WebSocket client lists (`_clients`) are migrated to a shared external store such as Redis pub/sub, as these are in-memory and not shared across processes.

### Requirement 12: Defense-in-Depth Error Prevention

**User Story:** As a platform engineer, I want the engine to implement 8 independent error prevention layers, so that 100% compilation success is achieved for CICS programs through defense-in-depth.

#### Acceptance Criteria

1. THE Conversion_Engine SHALL implement Layer 1 (Blueprint-Driven — Gate A) where all structure is derived from the COBOL AST with no hardcoded assumptions, preventing wrong class structure and missing methods.
2. THE Conversion_Engine SHALL implement Layer 2 (Type-Aware Prompts — Gate B.1) where FIELD_TYPES instructions in LLM prompts include exact Java types from the Variable_Registry, preventing type mismatches and wrong getters.
3. THE Conversion_Engine SHALL implement Layer 3 (Reviewer Agent — Gate B.2) for multi-agent intent and compilation readiness validation with up to 3 correction loops, preventing semantic intent errors and registry misalignment.
4. THE Conversion_Engine SHALL implement Layer 4 (Regex Sanitization — Gate B.3) as regex-based common fixes that may fail silently, preventing BigDecimal constructor and StringBuilder errors.
5. THE Conversion_Engine SHALL implement Layer 5 (Guaranteed Validation — Gate B.8) with 5 critical sanitizers that always run after LLM generation, preventing undeclared variables, duplicate blocks, and arity errors.
6. THE Conversion_Engine SHALL implement Layer 6 (Type Consistency — Gate C) as a 7-pass structural repair pipeline with convergence loop, preventing type mismatches, garbage fragments, and broken braces.
7. THE Conversion_Engine SHALL implement Layer 7 (Semantic Healing — Gate D) with LLM-assisted healing and 4-phase governor, preventing complex symbol resolution and semantic errors.
8. THE Conversion_Engine SHALL implement Layer 8 (Stop-Ship Validation) to block programs with critical issues before the next wave, preventing missing repositories and security violations.
9. THE Conversion_Engine SHALL implement a two-tier error handling strategy: required layers (LLM API, Maven compile, file I/O, data contract loading) SHALL surface errors immediately with actionable messages and halt the pipeline; optional layers (self-learning pattern matching, SQLGlot enrichment, Gate B.7 arity detection) SHALL degrade gracefully, log warnings, and continue without blocking the pipeline.
10. WHEN Gate B.7 detects an arity mismatch, THE Conversion_Engine SHALL pass the mismatch to Gate B.8 without modifying code and without blocking the pipeline.

### Requirement 13: Maven Multi-Module Output Structure

**User Story:** As a platform engineer, I want the engine to produce a complete Maven multi-module project structure matching the HLD v7.0 specification, so that the generated Java project is correctly organized and compilable.

#### Acceptance Criteria

1. THE Conversion_Engine SHALL generate a parent POM with Spring Boot 3.x BOM, Java 17, and dependency management.
2. THE Conversion_Engine SHALL generate a `main-module/` containing service classes, batch jobs, and configuration under the package path derived from `base_package` in `generation_config.yaml`.
3. THE Conversion_Engine SHALL generate a `shared-module/` containing JPA entities, Spring Data JPA repositories, DTOs (ProgramContext, copybook, BMS), and the COBOL file exception hierarchy.
4. THE Conversion_Engine SHALL generate a `util-module/` containing CobolMath and type converter utilities.
5. THE Conversion_Engine SHALL generate `compilation.log` with Gate D Maven build output at the project root.
6. THE Conversion_Engine SHALL generate `testing_report.json` with test execution results at the project root.

### Requirement 14: Phase 0 — IR Deduplication and Shared Copybook Detection

**User Story:** As a platform engineer, I want Phase 0 to deduplicate IR fragments and detect shared copybooks across programs in a wave, so that shared structures are generated once in shared-module without type drift.

#### Acceptance Criteria

1. THE Conversion_Engine SHALL collapse duplicate IR fragments across all programs in the current wave during Phase 0.
2. THE SharedCopybookDetector SHALL detect shared copybooks by accepting `provenance_maps` (Dict[str, Dict[str, str]] — program → {field → copybook}) and `ir_programs` (Dict[str, dict]) and identifying copybooks referenced by 2 or more programs.
3. THE SharedCopybookDetector SHALL return a SharedCopybookResult containing `shared_copybooks` (copybook_name → [program_names]) and `annotated_irs` (program_name → IR with `source_copybook` and `is_shared_copybook` annotations on each shared field).
4. WHEN the CopybookAwarePreprocessor provenance map is available, THE Conversion_Engine SHALL use it to detect shared copybooks via field-to-copybook provenance.
5. THE CopybookAwarePreprocessor SHALL execute before ProLeap COPY statement inlining to capture field-to-copybook provenance before copybook boundaries are dissolved; reversing this order causes all provenance maps to be empty.
6. WHEN provenance maps are absent (CopybookAwarePreprocessor was not run), THE SharedCopybookDetector SHALL skip shared copybook detection gracefully and log a warning.
7. THE Conversion_Engine SHALL wire SharedCopybookDetector into `_execute_phase_0()` after IR deduplication and before Phase 3 shared DTO generation.

### Requirement 15: Phase 7 — Configuration, Batch Jobs, and JCL Runners

**User Story:** As a platform engineer, I want Phase 7 to generate Spring Boot configuration, Spring Batch jobs for COBOL batch programs, and JCL job runners, so that all runtime infrastructure is produced deterministically.

#### Acceptance Criteria

1. THE Conversion_Engine SHALL generate `MainApplication.java` with `@SpringBootApplication` annotation.
2. THE Conversion_Engine SHALL generate `application.yml` from program metadata including datasource, JPA config, and server port.
3. WHEN a COBOL program is detected as a batch program (via PERFORM...UNTIL detection), THE Conversion_Engine SHALL generate Spring Batch configuration including `BatchConfiguration.java` with `@EnableBatchProcessing`, `{Program}ItemProcessor.java`, and FlatFileItemReader/FlatFileItemWriter beans.
4. THE Conversion_Engine SHALL generate CICS transaction controllers for CICS-linked programs.
5. WHEN JCL job definitions are present in the wave, THE Conversion_Engine SHALL generate JCL job runners using the JCL_Plugin.

### Requirement 16: Data Contract Compliance

**User Story:** As a platform engineer, I want the engine to consume all 6 input artifacts specified in the HLD v7.0 data contract, so that the conversion pipeline has complete information for code generation.

#### Acceptance Criteria

1. THE Conversion_Engine SHALL consume `enriched_manifest.json` as the complete class structure blueprint.
2. THE Conversion_Engine SHALL consume `unified_architecture.json` for module organization decisions.
3. THE Conversion_Engine SHALL consume `IR.json` per program as the ground truth intermediate representation.
4. THE Conversion_Engine SHALL consume `program_summary.json` per program for human-readable summaries and business rule descriptions.
5. THE Conversion_Engine SHALL consume `wave_plan.json` for dependency-ordered conversion waves with program statuses.
6. THE Conversion_Engine SHALL consume `generation_config.yaml` for project settings, package naming, generation phases, and LLM provider configuration.
7. THE Conversion_Engine SHALL reject `generation_config.yaml` at startup if `base_package` is set to the default value `com.company.cobol` and raise a ConfigurationError with a message requiring an explicit project-specific package name (e.g., `com.acme.payroll`).
8. WHEN reading or writing `wave_plan.json`, THE Conversion_Engine SHALL use file-lock coordination as specified in Requirement 6, AC3.
9. IF any of the 6 required input artifacts is missing at startup, THEN THE Conversion_Engine SHALL raise a ConfigurationError with an actionable message identifying the missing artifact.
10. THE Conversion_Engine SHALL validate required environment variables for the configured LLM provider at startup: OPENAI_API_KEY for OpenAI, AZURE_OPENAI_KEY and AZURE_OPENAI_ENDPOINT for Azure, and AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, and AWS_DEFAULT_REGION for Bedrock.

### Requirement 17: Repository Generation — Three-Tier SQL Strategy

**User Story:** As a platform engineer, I want repository generation to use a three-tier SQL-to-JPA mapping strategy, so that DB2 SQL queries are correctly translated to Spring Data JPA repository methods.

#### Acceptance Criteria

1. WHEN a DB2 query has 1–3 WHERE columns, THE Conversion_Engine SHALL generate derived query methods (e.g., `findByCustomerIdAndAccountType()`).
2. WHEN a DB2 query has 4 or more WHERE columns, THE Conversion_Engine SHALL generate `@Query` annotated methods with JPQL.
3. WHEN a DB2 query is a native SQL edge case, THE Conversion_Engine SHALL generate `@Query(nativeQuery = true)` annotated methods.
4. WHEN a DB2 query uses cursors, THE Conversion_Engine SHALL generate `Page<Entity> findAll(Pageable pageable)` methods.

### Requirement 18: Entity Generation with Annotations

**User Story:** As a platform engineer, I want JPA entity generation to include correct annotations and Lombok support, so that entities are production-ready and type-safe.

#### Acceptance Criteria

1. THE Conversion_Engine SHALL generate @Entity classes with @Column, @Id, and @Table annotations for each FILE SECTION record and DB2 table definition.
2. THE Conversion_Engine SHALL include Lombok @Data, @NoArgsConstructor, and @AllArgsConstructor annotations on generated entity classes.
3. THE Conversion_Engine SHALL type entity fields from the Variable_Registry with no type guessing.

### Requirement 19: Startup Validation Sequence

**User Story:** As a platform engineer, I want the engine to perform a defined startup validation sequence, so that configuration errors and missing dependencies are detected before any conversion work begins.

#### Acceptance Criteria

1. THE Conversion_Engine SHALL execute startup validation in the following order: load generation_config.yaml, validate base_package, initialise DialectRegistry (auto-register CICS, DB2, JCL, IMS placeholder), log SQLGlot (**pip**) availability, initialise SelfLearningSystem singleton, confirm wave_plan.json is readable, and start FastAPI on port 8001 with workers=1.
2. IF **sqlglot** is not installed during startup, THEN THE Conversion_Engine SHALL log a warning indicating DB2 SQL enrichment uses regex-only extraction and continue startup.
3. IF wave_plan.json is not readable during startup, THEN THE Conversion_Engine SHALL raise a RuntimeError and halt.

### Requirement 20: Error Handling Tiered Strategy

**User Story:** As a platform engineer, I want a comprehensive error handling strategy with defined behavior for each failure type, so that the pipeline handles errors predictably and provides actionable diagnostics.

#### Acceptance Criteria

1. WHEN the LLM API times out or returns an empty response, THE LLM_Client SHALL retry 3 times with backoff and raise LLMProviderError if all retries fail, halting Gate B.
2. WHEN Maven compilation fails during Gate C, THE Gate_C SHALL attempt up to 20 convergence iterations with a circuit breaker on repeated errors, then escalate to Gate D.
3. WHEN Maven compilation fails during Gate D and the same incorrect fix is applied twice, THE Gate_D SHALL set MANUAL_REVIEW status and halt healing for that file.
4. WHEN the Pattern_Library encounters a SQLite error, THE Self_Learning_System SHALL log a warning and continue without pattern matching.
5. WHEN a JCL statement fails to parse, THE JCL_Plugin SHALL log the error, generate a TODO marker for that statement, and continue parsing remaining statements.
6. WHEN a circular dependency is detected in wave_plan.json, THE Wave_Plan_Consumer SHALL skip the program and surface it in the stop-ship report for human review.

### Requirement 21: Testing Coverage for New Components

**User Story:** As a platform engineer, I want comprehensive unit and integration tests for all new components, so that gap closure changes are verified and existing functionality does not regress.

#### Acceptance Criteria

1. THE SharedCopybookDetector SHALL have unit tests covering: single program produces no shared copybooks, two programs sharing a copybook produces shared detection, and absent provenance maps result in graceful skip.
2. THE JCL_Plugin SHALL have unit tests covering: detect() with valid JOB card returns True, detect() with COBOL source returns False, parse() with simple JOB+EXEC+DD, parse() with continuation lines, parse() with PROC resolution and symbolic variables, and generate_artifacts() with COND= inversion and SYSOUT→TODO markers.
3. THE Gate B.7 arity fix SHALL have unit tests covering: correct arity produces no change, wrong arity produces a logged flag, and nested expressions are handled by balanced-paren scanning.
4. THE Wave_Plan_Consumer file-lock SHALL have unit tests covering: lock acquired on first try, timeout triggers retry, and all retries exhausted raises RuntimeError.
5. THE Batch_Orchestrator BLOCKED cascade SHALL have unit tests covering: single dependency produces BLOCKED, transitive chain produces all BLOCKED, and CONVERTED programs remain unchanged.
6. THE LLM_Client Bedrock provider SHALL have unit tests covering: successful invoke_model call, boto3 error raises LLMProviderError, and token usage is recorded.
7. THE test suite SHALL include integration tests for: full Phase 0 with shared copybooks through Phase 3 shared DTO generation, Gate B sub-gate sequence B.1→B.2→B.3→B.7→B.8 in correct order, JCL wave end-to-end from detection through Spring Batch output, wave stop-ship cascade from failure through transitive BLOCKED status, and Gate D MANUAL_REVIEW abort on repeated fix.
8. AFTER wiring Gate B.7 into the service generation pipeline, THE existing Gate C test suite SHALL continue to pass without regression.
