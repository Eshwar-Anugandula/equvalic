# Implementation Plan: Conversion Engine HLD v7.0 Alignment

## Overview

Align the existing `backend_conversion_engine` codebase with HLD v7.0 by implementing missing components and extending existing ones. Tasks reference sandbox code at `c:\code_converter\code-converter-cobol-java-re-sandbox\backend_engine_cbl_java\core\` where applicable — adapt rather than rewrite. Target workspace: `code-converter-cobol-java/backend_conversion_engine/`.

## Tasks

- [x] 1. Phase 0 — SharedCopybookDetector (NEW)
  - [x] 1.1 Create `core/shared_copybook_detector.py` with `SharedCopybookDetector` class and `SharedCopybookResult` dataclass
    - Implement `detect(provenance_maps, ir_programs)` method that builds copybook→programs index, identifies copybooks referenced by 2+ programs, annotates IR fields with `source_copybook` and `is_shared_copybook`, and returns `SharedCopybookResult`
    - Handle absent provenance maps gracefully: log warning, return empty result
    - Reference sandbox c:\\code_converter\\...\\parsers\\copybook_resolver.py for copybook resolution patterns and c:\\code_converter\\...\\cobol_preprocessor.py for COPY statement preprocessing logic
    - _Requirements: 14.1, 14.2, 14.3, 14.5, 14.6_

  - [x] 1.2 Wire `SharedCopybookDetector` into `core/generator.py` `_execute_phase_0()`
    - Call after `ir_dedup_service.deduplicate()` and before Phase 3 shared DTO generation
    - Store `self.shared_copybooks` and update `self.ir_programs` with annotated IRs
    - Skip gracefully when `self.copybook_provenance_maps` is absent
    - _Requirements: 14.7, 14.4_

  - [x] 1.3 Write unit tests for `SharedCopybookDetector`
    - Test: single program produces no shared copybooks
    - Test: two programs sharing a copybook produces shared detection
    - Test: absent provenance maps result in graceful skip with empty result
    - _Requirements: 21.1_

- [x] 2. Gate B.7 — CobolMath Arity Fix (NEW)
  - [x] 2.1 Create `core/gate_b_cobolmath_arity_fix.py` with `apply_cobolmath_arity_fixes()` function
    - Reuse `find_balanced_parentheses()` from `core/gate_c/engine.py` (already in workspace)
    - Also reference sandbox `c:\code_converter\...\core\gate_c\engine.py` for the balanced-paren scanner and `c:\code_converter\...\utils\robust_regex_utils.py` for regex utility patterns
    - Implement `_count_top_level_args()` helper for comma counting at depth 0
    - Define `COBOLMATH_METHODS` arity table: add(2), subtract(2), multiply(2), divide(2), addRounded(2), divideRounded(2)
    - Flag mismatches via logging only — NEVER modify code (flags for B.8)
    - _Requirements: 5.4, 5.5, 12.10_

  - [x] 2.2 Wire Gate B.7 into `core/generator.py` Phase 5 service generation pipeline
    - Insert `apply_cobolmath_arity_fixes(service_code)` call after B.3 regex sanitization and before B.8 guaranteed validation
    - Ensure sub-gate order is B.1→B.2→B.3→B.7→B.8
    - _Requirements: 5.6_

  - [x] 2.3 Write unit tests for Gate B.7 arity fix
    - Test: correct arity (2 args) produces no warning
    - Test: wrong arity (3 args) produces a logged warning flag
    - Test: nested expressions with inner parentheses are handled correctly by balanced-paren scanning
    - Test: empty args string returns arity 0
    - _Requirements: 21.3_

  - [x] 2.4 Write property tests for Gate B.7 (CP-14 arity detection, CP-15 non-modification)
    - **Property: For any CobolMath method call string with exactly 2 top-level comma-separated arguments, `apply_cobolmath_arity_fixes` produces no warning log entries**
    - **Validates: Requirements 5.4, 5.5**

- [x] 3. Checkpoint — Phase 0 and Gate B.7
  - Ensure all tests pass, ask the user if questions arise.

- [x] 4. JCL Dialect Plugin (NEW)
  - [x] 4.1 Create `core/dialect/jcl_plugin.py` implementing `DialectPlugin` interface
    - Adapt plugin structure from sandbox `c:\code_converter\...\core\dialect\plugin.py` and `cics_plugin.py` for interface patterns
    - Set capabilities: DETECT | PARSE | BLUEPRINT | TEMPLATE (no GATE_C_FIX or GATE_D_HINT)
    - Implement `detect()` to identify JCL files by `//JOB` card pattern
    - Enforce wave_type check: raise error if called outside `JCL_CONVERSION` wave
    - _Requirements: 7.1, 7.11_

  - [x] 4.2 Implement 5-phase JCL parser in `jcl_plugin.py`
    - Phase 1: Line Classification — regex for JOB, EXEC, DD, IF, INCLUDE, comment lines
    - Phase 2: Continuation Assembly — merge lines ending before col 72
    - Phase 3: Operand Parsing — comma-delimited KEY=VALUE with quoted-string awareness
    - Phase 4: PROC Resolution — read PROC members, inline `&PARAM → value` substitution
    - Phase 5: Semantic Analysis — resolve PGM= to converted Java class names from wave_plan.json
    - This is NEW code — no parser exists for JCL in sandbox or workspace; ProLeap/tree-sitter do NOT support JCL
    - _Requirements: 7.2, 7.3_

  - [x] 4.3 Implement JCL→Spring Batch artifact generation in `jcl_plugin.py`
    - Define `JclJob`, `JclStep`, `JclDD` dataclasses for parse model
    - Map JOB cards → `{Job}JobConfiguration.java` with `@Configuration` + `@EnableBatchProcessing`
    - Map EXEC PGM= → Spring Batch Step beans calling converted service classes
    - Map DD DSN= DISP=SHR → `FlatFileItemReader` with `@Value` paths
    - Map DD DSN= DISP=(NEW,CATLG) → `FlatFileItemWriter` with `@Value` paths
    - Map COND= → `.on("FAILED")` flow conditions with inverted logic
    - Map PARM= → `@Value("${...}")` entries in application.yml
    - Generate TODO markers for non-automatable constructs (SYSOUT, SPACE, STORCLAS, REGION)
    - On parse failure: log error, generate TODO marker, continue remaining statements
    - _Requirements: 7.4, 7.5, 7.6, 7.7, 7.8, 7.9, 7.10, 7.12_

  - [x] 4.4 Register `JclDialectPlugin` in `core/dialect/registry.py`
    - Add JCL to auto-registration alongside CICS and DB2
    - Adapt registration pattern from sandbox `c:\code_converter\...\core\dialect\registry.py`
    - _Requirements: 10.2_

  - [x] 4.5 Write unit tests for JCL plugin
    - Test: `detect()` with valid JOB card returns True
    - Test: `detect()` with COBOL source returns False
    - Test: `parse()` with simple JOB+EXEC+DD
    - Test: `parse()` with continuation lines
    - Test: `parse()` with PROC resolution and symbolic variables
    - Test: `generate_artifacts()` with COND= inversion and SYSOUT→TODO markers
    - Test: parse failure logs error and continues
    - _Requirements: 21.2_

- [x] 5. IMS Dialect Plugin Placeholder (NEW)
  - [x] 5.1 Create `core/dialect/ims_plugin.py` with `ImsDialectPlugin`
    - Set `capabilities = DialectCapability(0)` and `detect()` returning False
    - Register in `core/dialect/registry.py` alongside CICS, DB2, JCL
    - _Requirements: 10.8_

- [x] 6. Checkpoint — Dialect Plugins
  - Ensure all tests pass, ask the user if questions arise.

- [x] 7. AWS Bedrock LLM Provider (NEW)
  - [x] 7.1 Add Bedrock provider branch to `core/llm_client.py`
    - Add `_call_llm_bedrock(prompt, model_id)` method using `boto3.client('bedrock-runtime')` with `invoke_model()` API and Messages API format mapping
    - Add `bedrock` case to provider dispatch in `_call_llm()` — raise `ConfigurationError` for unknown providers
    - Record token usage via `_record_usage()` for input/output tokens
    - Implement retry logic: 3 retries with backoff on timeout/empty response, raise `LLMProviderError` on exhaustion
    - Reference sandbox `c:\code_converter\...\core\llm_client.py` for existing OpenAI/Azure patterns, `c:\code_converter\...\utils\llm_logging.py` and `c:\code_converter\...\utils\llm_observability.py` for LLM observability patterns
    - _Requirements: 8.3, 8.4, 8.5, 8.6, 8.8_

  - [x] 7.2 Add Bedrock environment variable validation to startup sequence in `core/generator.py`
    - Validate `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_DEFAULT_REGION` when provider is `bedrock`
    - Raise `ConfigurationError` with actionable message if any are missing
    - _Requirements: 16.10_

  - [x] 7.3 Write unit tests for Bedrock provider
    - Test: successful `invoke_model` call returns completion text (mock boto3)
    - Test: boto3 error raises `LLMProviderError`
    - Test: token usage is recorded after successful call
    - Test: timeout triggers retry, 3 failures raises `LLMProviderError`
    - _Requirements: 21.6_

- [x] 8. File-Lock with Exponential Backoff
  - [x] 8.1 Extend `core/wave_plan_consumer.py` with `FileLock` coordination
    - Add `_load_wave_plan_locked(path)` and `_save_wave_plan_locked(path, data)` methods
    - Use `filelock.FileLock` with same lock file `{path}.lock` for both load and save
    - Implement exponential backoff delays [1, 2, 4] seconds on `Timeout`
    - Raise `RuntimeError` with actionable message after 3 exhausted attempts
    - Replace all direct `wave_plan.json` reads/writes with locked versions
    - Adapt from sandbox `c:\code_converter\...\core\wave_plan_consumer.py` if file-lock patterns exist there; otherwise implement per design §3.6
    - _Requirements: 6.3, 6.4, 16.8_

  - [x] 8.2 Write unit tests for file-lock backoff
    - Test: lock acquired on first try succeeds
    - Test: timeout triggers retry with correct delay sequence
    - Test: all 3 retries exhausted raises `RuntimeError` with actionable message
    - _Requirements: 21.4_

  - [x] 8.3 Write property test for file-lock retry sequence
    - **Property: For any sequence of lock attempts, the total wait time before RuntimeError is exactly sum([1,2,4]) = 7 seconds**
    - **Validates: Requirements 6.3, 6.4**

- [x] 9. BLOCKED Cascade in BatchConversionOrchestrator
  - [x] 9.1 Add `_cascade_blocked_status()` to `core/batch_conversion_orchestrator.py`
    - Implement recursive transitive cascade: when a program fails stop-ship, all dependents in subsequent waves are set to BLOCKED
    - Set `blocked_reason` referencing the original failed dependency
    - If a BLOCKED program has its own dependents, cascade recursively
    - Adapt from sandbox `c:\code_converter\...\core\batch_conversion_orchestrator.py` for orchestrator patterns
    - _Requirements: 6.8_

  - [x] 9.2 Wire BLOCKED cascade into stop-ship validation flow
    - After `_execute_stop_ship_validation()` marks a program FAILED, call `_cascade_blocked_status()`
    - Handle `StopShipReason` for missing Repository/DAO and critical compilation errors
    - Add circular dependency recognition: skip `circular_dependencies` programs, surface in stop-ship report
    - _Requirements: 6.5, 6.6, 6.7, 6.9_

  - [x] 9.3 Write unit tests for BLOCKED cascade
    - Test: single dependency failure produces BLOCKED on direct dependent
    - Test: transitive chain (A→B→C) produces all BLOCKED when A fails
    - Test: CONVERTED programs remain unchanged during cascade
    - Test: circular dependency programs are skipped and surfaced
    - _Requirements: 21.5_

  - [x] 9.4 Write property test for BLOCKED cascade transitivity
    - **Property: For any dependency graph and any failed program, every program reachable from the failed program via dependency edges in subsequent waves has status BLOCKED**
    - **Validates: Requirements 6.8**

- [x] 10. Checkpoint — Infrastructure Extensions
  - Ensure all tests pass, ask the user if questions arise.

- [x] 11. base_package Validation and Startup Sequence
  - [x] 11.1 Add `_validate_generation_config()` to `core/generator.py`
    - Reject `base_package == 'com.company.cobol'` or empty with `ConfigurationError`
    - Validate required LLM env vars per provider: `OPENAI_API_KEY` for OpenAI, `AZURE_OPENAI_KEY` + `AZURE_OPENAI_ENDPOINT` for Azure, `AWS_ACCESS_KEY_ID` + `AWS_SECRET_ACCESS_KEY` + `AWS_DEFAULT_REGION` for Bedrock
    - Validate all 6 input artifacts exist at startup, raise `ConfigurationError` with actionable message for missing ones
    - _Requirements: 16.7, 16.9, 16.10_

  - [x] 11.2 Formalize startup validation sequence in `core/generator.py`
    - Execute in order: load generation_config.yaml → validate base_package → validate LLM env vars → initialise DialectRegistry (CICS, DB2, JCL, IMS) → log SQLGlot pip availability (warn if `sqlglot` not installed) → initialise SelfLearningSystem → confirm wave_plan.json readable (RuntimeError if not) → start FastAPI :8001 workers=1
    - Missing `sqlglot` logs warning, does not halt
    - wave_plan.json unreadable raises RuntimeError and halts
    - Reference sandbox c:\\code_converter\\...\\utils\\docker_check.py for Docker availability check pattern and c:\\code_converter\\...\\config\\config_loader.py + config.yaml for config loading patterns
    - _Requirements: 19.1, 19.2, 19.3_

  - [x] 11.3 Write unit tests for startup validation
    - Test: default base_package raises ConfigurationError
    - Test: missing LLM env vars for each provider raises ConfigurationError
    - Test: missing input artifact raises ConfigurationError with artifact name
    - Test: SQLGlot status logged (missing package warns but continues)
    - Test: wave_plan.json unreadable raises RuntimeError
    - _Requirements: 16.7, 19.1, 19.2, 19.3_

- [x] 12. API Surface — Missing Batch Endpoints
  - [x] 12.1 Add `/batch/convert`, `/batch/{id}/status`, `/batch/{id}/cancel` endpoints to `api/app.py`
    - `POST /batch/convert` — start async batch job, return job ID
    - `GET /batch/{id}/status` — poll batch job status
    - `POST /batch/{id}/cancel` — cancel running batch job
    - Add single-worker constraint comment/documentation: SSE `_event_queues` and WebSocket `_clients` are in-memory, not shared across processes
    - Adapt from sandbox `c:\code_converter\...\api\routers\batch_conversion.py` for batch conversion router patterns, `c:\code_converter\...\api\models\schemas.py` for request/response models, and `c:\code_converter\...\api\middleware\` for rate limiting and validation middleware
    - _Requirements: 11.8, 11.9_

  - [x] 12.2 Write unit tests for batch endpoints
    - Test: POST `/batch/convert` returns job ID
    - Test: GET `/batch/{id}/status` returns correct status
    - Test: POST `/batch/{id}/cancel` cancels running job
    - _Requirements: 11.8_

- [x] 13. Error Handling Tiered Strategy (Cross-Cutting)
  - [x] 13.1 Formalize two-tier error handling across all components
    - Required layers (LLM API, Maven compile, file I/O, data contract loading): surface errors immediately with actionable messages, halt pipeline
    - Optional layers (self-learning pattern matching, SQLGlot enrichment, Gate B.7 arity detection): degrade gracefully, log warnings, continue
    - Audit existing try/except blocks in `core/llm_client.py`, `core/gate_c/convergence.py`, `core/gate_d_integration.py`, `core/self_learning/`, `core/dialect/db2_plugin.py`
    - Ensure Gate B.7 arity mismatches pass to B.8 without blocking
    - Ensure SQLite errors in Pattern_Library log warning and continue
    - Ensure JCL parse failures log error, generate TODO, continue
    - Reference sandbox c:\\code_converter\\...\\services\\conversion_quality_evaluator.py and c:\\code_converter\\...\\services\\service_layer_validator.py for quality/validation patterns
    - _Requirements: 12.9, 20.1, 20.2, 20.3, 20.4, 20.5, 20.6_

  - [x] 13.2 Add LLM retry logic with backoff to `core/llm_client.py` (if not already present)
    - 3 retries with backoff on timeout or empty response
    - Raise `LLMProviderError` after all retries exhausted
    - Applies to all providers (OpenAI, Azure, Bedrock)
    - _Requirements: 8.8, 20.1_

  - [x] 13.3 Verify Gate D MANUAL_REVIEW abort and JSON persistence
    - Confirm `core/gate_d_llm_governor.py` implements 4-phase governor: DETERMINISTIC_ONLY (iter 1-2), SELECTIVE_LLM (iter 3-4), FINAL_REFACTORING (iter 5), MANUAL_REVIEW (abort)
    - Confirm same-fix-twice detection triggers MANUAL_REVIEW and flags file for human review
    - Confirm LLM usage history persists to JSON between sessions for crash recovery
    - Adapt/verify against sandbox `c:\code_converter\...\core\gate_d_llm_governor.py`
    - _Requirements: 4.8, 4.10, 4.11, 20.3_

- [x] 14. Checkpoint — Cross-Cutting Concerns
  - Ensure all tests pass, ask the user if questions arise.

- [x] 15. Integration Wiring and Pipeline Alignment
  - [x] 15.1 Verify 9-phase execution order in `core/generator.py`
    - Confirm phases execute in strict order: P0→P1→P2→P3→P4→P5→P6→P7→P8→P9
    - Confirm Phase 0 includes IR dedup + SharedCopybookDetector before any code generation
    - Confirm Phase 5 executes Gate B sub-gates in order B.1→B.2→B.3→B.7→B.8
    - Confirm Phase 8 executes Gate C 7-pass pipeline
    - Confirm Phase 9 executes Gate D 9-component healing
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 1.10_

  - [x] 15.2 Wire JCL plugin into Phase 7 configuration generation
    - When JCL job definitions are present in the wave, invoke `JclDialectPlugin` for Spring Batch artifact generation
    - Ensure JCL conversion only executes in final wave (`wave_type: JCL_CONVERSION`)
    - _Requirements: 15.5, 7.11_

  - [x] 15.3 Wire DialectRegistry capability-gated calls throughout pipeline
    - Ensure `DialectRegistry` only calls plugin methods for declared capabilities
    - Verify CICS, DB2, JCL, IMS plugins are auto-registered at startup
    - Verify IMS placeholder never has methods called (capabilities=0, detect=False)
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5, 10.6, 10.7, 10.8, 10.9_

  - [x] 15.4 Ensure self-learning system integration in Gate B
    - Verify: when `combined_score >= 0.6`, Gate B skips LLM call and uses matched pattern
    - Verify: after B.1 LLM generation, COBOL paragraph + Java code passed to self-learning for capture
    - Reference sandbox `c:\code_converter\...\core\self_learning\` for integration patterns and `c:\code_converter\...\stage-5-reviewer-agent-python\src\` for Python reviewer agent (Gate B.2) patterns
    - _Requirements: 5.9, 5.10, 9.1, 9.2, 9.3, 9.4, 9.5, 9.6_

- [x] 16. Checkpoint — Integration Wiring
  - Ensure all tests pass, ask the user if questions arise.

- [x] 17. Integration Tests
  - [x] 17.1 Write integration test: Phase 0 shared copybooks through Phase 3 shared DTO generation
    - End-to-end: provenance maps → SharedCopybookDetector → annotated IRs → Phase 3 generates shared DTOs
    - **Validates: Requirements 14.1, 14.2, 14.3, 14.7**

  - [x] 17.2 Write integration test: Gate B sub-gate sequence B.1→B.2→B.3→B.7→B.8
    - Verify execution order and data flow between sub-gates
    - Verify B.7 flags pass to B.8 without code modification
    - **Validates: Requirements 5.6, 21.7**

  - [x] 17.3 Write integration test: JCL wave end-to-end
    - Detection → 5-phase parse → Spring Batch artifact generation
    - Verify wave_type enforcement
    - **Validates: Requirements 7.1, 7.2, 7.11, 21.7**

  - [x] 17.4 Write integration test: wave stop-ship cascade
    - Program failure → stop-ship → BLOCKED cascade → transitive BLOCKED
    - **Validates: Requirements 6.5, 6.8, 21.7**

  - [x] 17.5 Write integration test: Gate D MANUAL_REVIEW abort on repeated fix
    - Same fix applied twice → MANUAL_REVIEW → file flagged → healing aborted
    - **Validates: Requirements 4.11, 21.7**

  - [x] 17.6 Verify existing Gate C test suite passes without regression after B.7 wiring
    - Run existing Gate C tests to confirm no regression from B.7 integration
    - **Validates: Requirements 21.8**


- [x] 17.7 Write remaining property-based tests for correctness properties
  - [x] 17.7.1 CP-1 Phase Monotonicity — `test_pipeline_properties.py`: Generate random phase execution sequences; assert only monotonic order accepted
  - [x] 17.7.2 CP-2 Phase 0 Precedes Code Generation — `test_pipeline_properties.py`: Assert shared_copybooks populated (or empty with warning) before Phase 1 entry
  - [x] 17.7.3 CP-3 Gate B Sub-Gate Order — `test_gate_b_properties.py`: Instrument sub-gate calls; assert call order B.1→B.2→B.3→B.7→B.8
  - [x] 17.7.4 CP-4 Pass Order Preservation — `test_gate_c_properties.py`: Generate random permutations of 8 passes; assert only monotonic order accepted
  - [x] 17.7.5 CP-5 Ambiguous Lead Token Safety — `test_gate_c_properties.py`: Generate lines with ambiguous tokens; assert removal only if tokens 2 and 3 also match
  - [x] 17.7.6 CP-6 Convergence Termination — `test_gate_c_properties.py`: Generate error sets with repeats; assert loop exits within 20 iterations
  - [x] 17.7.7 CP-7 Governor Phase Progression — `test_gate_d_properties.py`: Assert phase transitions are strictly forward
  - [x] 17.7.8 CP-8 Same-Fix Abort — `test_gate_d_properties.py`: Apply identical fix twice; assert MANUAL_REVIEW and healing abort
  - [x] 17.7.9 CP-9 Post-Healing AST Cleanup — `test_gate_d_properties.py`: Inject garbage after LLM step; assert cleanup removes it
  - [x] 17.7.10 CP-10 Wave Dependency Order — `test_wave_cascade_properties.py`: Generate random multi-wave plans; assert no wave N+1 starts while wave N has NOT_STARTED
  - [x] 17.7.11 CP-13 Circular Dependency Skip — `test_wave_cascade_properties.py`: Generate graphs with cycles; assert circular programs never converted
  - [x] 17.7.12 CP-16 Shared Detection Threshold — `test_shared_copybook_properties.py`: Generate random provenance maps; assert shared iff >= 2 programs
  - [x] 17.7.13 CP-17 Annotation Completeness — `test_shared_copybook_properties.py`: Generate IRs with shared copybooks; assert all shared fields annotated
  - [x] 17.7.14 CP-18 JCL Wave Constraint — `test_jcl_properties.py`: Call plugin with various wave_types; assert error raised for non-JCL_CONVERSION
  - [x] 17.7.15 CP-19 JCL Parse Resilience — `test_jcl_properties.py`: Inject bad statements among good ones; assert N-1 parsed + 1 TODO
  - [x] 17.7.16 CP-20 base_package Rejection — `test_generator_properties.py`: Generate random package strings; assert only com.company.cobol raises
  - [x] 17.7.17 CP-21 Startup Validation Order — `test_startup_properties.py`: Fail each step randomly; assert subsequent steps did not execute
  - [x] 17.7.18 CP-22 Provider Dispatch — `test_llm_client_properties.py`: Generate random provider strings; assert correct dispatch or ConfigurationError
  - [x] 17.7.19 CP-23 Self-Learning Skip — `test_self_learning_properties.py`: Generate random scores [0.0, 1.0]; assert skip iff >= 0.6
  - Note: CP-11 (file-lock) covered by Task 8.3, CP-12 (BLOCKED cascade) by Task 9.4, CP-14 and CP-15 (arity detection + non-modification) by Task 2.4


- [x] 18. Final Checkpoint — All Tests Pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Sandbox root: `c:\code_converter\code-converter-cobol-java-re-sandbox\`
- Sandbox backend: `...\backend_engine_cbl_java\` (core/, api/, services/, utils/, parsers/, config/, modules/, tests/)
- Sandbox reviewer agent: `...\stage-5-reviewer-agent-python\` (Gate B.2 Python implementation)
- Target workspace: `code-converter-cobol-java/backend_conversion_engine/`
- Components already complete (no implementation work): Gate A templates, Gate C 8 sub-modules, Self-Learning System, Defense-in-Depth layers 1-8 structure
- New components (write fresh): SharedCopybookDetector, Gate B.7, JCL plugin + parser, IMS placeholder
- Extend existing: LLM Client (Bedrock), wave_plan_consumer (file-lock), batch_orchestrator (BLOCKED cascade), generator.py (base_package + startup), api/app.py (batch endpoints)
- All code is Python — no language selection needed
