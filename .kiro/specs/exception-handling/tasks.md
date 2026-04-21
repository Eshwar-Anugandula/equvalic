# Implementation Plan: Exception Handling

## Overview

Add semantically correct Java exception handling to the COBOL-to-Java conversion pipeline. The implementation proceeds bottom-up: taxonomy data model → mappers → IR schema extensions → IR parser AST traversal → Gate B prompt injection → Gate D detection and correction → integration wiring. Each task builds on the previous, and tests are co-located with the code they validate.

## Tasks

- [x] 1. Create exception taxonomy data model and mapper classes
  - [x] 1.1 Create `JavaExceptionSpec` dataclass and 21 taxonomy spec instances (5 abstract + 16 leaf) in `backend_conversion_engine/core/exception_mapping.py`
    - Define `JavaExceptionSpec` with fields: `class_name`, `parent_class`, `package`, `is_abstract`, `extra_fields` (list of tuples), `constructors`
    - Instantiate all 21 specs matching the hierarchy: `CobolRuntimeException` (abstract root), 4 abstract intermediates, 16 leaf classes
    - Include `TAXONOMY_SPECS: Dict[str, JavaExceptionSpec]` lookup dict keyed by class name
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8_

  - [x] 1.2 Implement `SqlcodeMapper` class with YAML externalization in `backend_conversion_engine/core/exception_mapping.py`
    - Static `SQLCODE_GROUPS` dict mapping SQLCODE integers to taxonomy class names (built-in defaults)
    - Implement YAML load-and-merge logic per Design §3.2: load `sqlcode_groups.yaml` at module import, merge with built-in groups (YAML overrides take precedence), cache in module-level dict
    - Static method `to_exception(sql_code: int) -> Optional[str]` returning `None` for 0, specific leaf for mapped codes, `CobolSqlGenericException` for other negatives
    - If YAML file is missing or malformed, fall back to hardcoded defaults and log a warning
    - _Requirements: 5.1, 5.2, 5.3_

  - [x] 1.3 Implement `CicsRespMapper` class with YAML externalization in `backend_conversion_engine/core/exception_mapping.py`
    - Static `RESP_GROUPS` dict mapping RESP integers to taxonomy class names (built-in defaults)
    - Implement YAML load-and-merge logic per Design §3.2: load `cics_resp_groups.yaml` at module import, merge with built-in groups (YAML overrides take precedence), cache in module-level dict
    - Static method `to_exception(resp: int, resp2: int = 0) -> Optional[str]` returning `None` for RESP=0, specific leaf for mapped codes, `CobolCicsGenericException` for other non-zero
    - If YAML file is missing or malformed, fall back to hardcoded defaults and log a warning
    - _Requirements: 6.1, 6.2, 6.3_

  - [x] 1.4 Write property tests for SqlcodeMapper deterministic mapping
    - **Property 4: SqlcodeMapper deterministic mapping**
    - **Validates: Requirements 5.1**
    - File: `tests/test_exception_mapping_properties.py`
    - Use `hypothesis` with `st.integers()` strategy biased toward mapped SQLCODE values
    - Assert: SQLCODE 0 → None, mapped codes → specific leaf, other negatives → `CobolSqlGenericException`
    - Include test that verifies a YAML override supersedes a built-in entry (AC 5.3)

  - [x] 1.5 Write property tests for CicsRespMapper deterministic mapping
    - **Property 5: CicsRespMapper deterministic mapping**
    - **Validates: Requirements 6.1**
    - File: `tests/test_exception_mapping_properties.py`
    - Use `hypothesis` with `st.integers()` strategy for resp/resp2
    - Assert: RESP=0 → None, mapped RESP → specific leaf, other non-zero → `CobolCicsGenericException`
    - Include test that verifies a YAML override supersedes a built-in entry (AC 6.3)

  - [x] 1.6 Write unit tests for taxonomy hierarchy validation
    - **Property 1: Leaf classes extend intermediate parents only**
    - **Property 2: Taxonomy classes are non-final**
    - **Validates: Requirements 1.4, 1.8, 1.9**
    - File: `tests/test_taxonomy_hierarchy.py`
    - Verify all 21 specs (5 abstract + 16 leaf) have correct parent relationships, no leaf extends root directly, no class is marked final
    - Verify constructor signatures and extra fields (sqlCode, resp/resp2, fileStatus) per Req 1.5, 1.6, 1.7
    - Verify instanceof chain for all 16 leaf classes: each leaf instanceof its abstract parent, each abstract parent instanceof CobolRuntimeException, root instanceof RuntimeException (AC 1.9)

  - [x] 1.7 Implement exception taxonomy Java scaffolding generation in `backend_conversion_engine/core/generator.py`
    - `generate_exceptions()` already exists in `ConversionEngine` (line ~683) and currently generates `BusinessException` (in `{group_id}.shared.exception`) and CICS-specific exceptions via `CicsCodeGenerator` (in `{group_id}.shared.exception` — classes: `CicsOperationException`, `CicsFileNotFoundException`, `CicsProgramException`, `CicsTerminalException`, `CicsTransactionException`, `CicsResponseCodes`). The new taxonomy classes use different names (`CobolCicsException`, `CobolCicsNotFoundException`, etc.) and a different package (`com.migration.runtime.exception`), so there are no name collisions. The two hierarchies coexist: the existing CICS exceptions remain for backward compatibility with already-generated code, while the new taxonomy classes are used by Gate B prompt injection and Gate D detection going forward
    - Add a new block within `generate_exceptions()` (or a dedicated helper called from it) to emit the 21 taxonomy `.java` source files (5 abstract + 16 leaf) into the output Maven project's `src/main/java/com/migration/runtime/exception/` directory
    - Use `TAXONOMY_SPECS` from `exception_mapping.py` to drive generation: for each spec, render a Java class with the correct extends clause, constructors, extra fields, and getters
    - Gate on `exception_hierarchy_enabled` feature flag — when disabled, skip taxonomy generation entirely
    - Abstract classes (`CobolRuntimeException`, `CobolFileException`, `CobolArithmeticException`, `CobolSqlException`, `CobolCicsException`) must be emitted with the `abstract` modifier — the compiler needs the full hierarchy on disk, not just leaf classes
    - Files are written once per project during scaffolding (Phase 1/Phase 2), not once per program. Add a guard: if the files already exist in the target directory, skip writing them to avoid overwriting on pipeline re-runs against partially converted projects
    - Without these files on disk, any `catch(CobolAtEndException)` emitted by Gate B will fail javac immediately
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8_

  - [x] 1.8 Write unit tests for taxonomy Java scaffolding generation
    - File: `tests/test_taxonomy_scaffolding.py`
    - Verify all 21 `.java` files are generated with correct class names, extends clauses, and package declarations
    - Verify abstract classes have `abstract` modifier, leaf classes do not
    - Verify SQL classes have `sqlCode` field and getter, CICS classes have `resp`/`resp2` fields and getters
    - Verify generation is skipped when `exception_hierarchy_enabled` is false
    - Verify idempotency: re-running scaffolding does not overwrite existing files
    - _Requirements: 1.1, 1.8, 7.1_

- [x] 2. Checkpoint — Verify taxonomy and mapper foundation
  - Ensure all tests pass, ask the user if questions arise.

- [x] 3. Extend IR schema for error-handling fields
  - [x] 3.1 Add `EXEC_SQL` and `EXEC_CICS` to `IRStatementType` enum in `ir-schema/ir_schema/models.py`
    - Add two new enum members to the existing `IRStatementType` string enum
    - _Requirements: 2.3, 2.4_

  - [x] 3.2 Add `IRErrorHandler`, `IRSqlContext`, `IRCicsContext` dataclasses in `ir-schema/ir_schema/models.py`
    - `IRErrorHandler`: `handler_type: str`, `body: List[IRStatement]`
    - `IRSqlContext`: `whenever_not_found: Optional[str]`, `whenever_sqlerror: Optional[str]`, `whenever_sqlwarning: Optional[str]`, `host_variables: List[str]`, `cursor_name: Optional[str]` — three separate WHENEVER fields per Design §4.2/§4.3 (a COBOL program can simultaneously have `WHENEVER NOT FOUND CONTINUE` and `WHENEVER SQLERROR GOTO error-para`)
    - `IRCicsContext`: `resp_field: Optional[str]`, `resp2_field: Optional[str]`, `command: Optional[str]`, `resp_checks: List[Dict]` — resp_checks populated from ANTLR AST EXEC CICS child nodes, drives per-RESP-value ExceptionTemplate routing in task 6.1
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5_

  - [x] 3.3 Add `IRExecSqlStatement` and `IRExecCicsStatement` classes in `ir-schema/ir_schema/models.py`
    - `IRExecSqlStatement` extends `IRStatement` with `sql_text: str`, `sql_context: Optional[IRSqlContext]`
    - `IRExecCicsStatement` extends `IRStatement` with `command: str`, `cics_context: Optional[IRCicsContext]`
    - _Requirements: 2.3, 2.4_

  - [x] 3.4 Analysis engine prerequisite — `sql_context`, `cics_context`, and `error_handlers` fields in IR.json v2.2
    - **Architecture boundary**: The ANTLR AST exists only in the analysis engine (`Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/core/ir_parser.py`). The conversion engine reads IR.json from disk via `ManifestLoader` — there are no AST nodes in scope. All ANTLR traversal for error-handler extraction belongs in the analysis engine's IR generation step, not in the conversion engine
    - **Analysis engine work** (implemented in `ir_parser.py` in the analysis engine repo):
      - `_extract_phrase_handler(stmt_node, phrase_key)` — ANTLR AST child traversal for `atEndPhrase`, `invalidKeyPhrase`, etc.
      - `_build_sql_context()` — populates `IRSqlContext` from EXEC SQL AST nodes
      - `parse_exec_cics()` / `_extract_resp_checks()` — populates `IRCicsContext` from EXEC CICS AST nodes, including `resp_checks` list
      - WHENEVER state tracking — three separate instance variables (`_whenever_not_found`, `_whenever_sqlerror`, `_whenever_sqlwarning`) maintained during paragraph walk
      - `reset_program_state()` — resets all three WHENEVER variables to `'CONTINUE'` at program boundaries to prevent directive leakage in batch runs
    - **Conversion engine work** (this spec's scope): Verify that `ManifestLoader` deserialises v2.2 fields as raw dicts and passes `sql_context`, `cics_context`, and `error_handlers` through to `ir_data` without re-serialising through a typed model that would drop unknown keys. `ManifestLoader.load_ir_files()` calls `json.load()` and returns the raw dict, so no structural change is needed — but this pass-through behaviour must be explicitly tested (see task 3.7 round-trip tests with fixture IR containing these fields). Task 3.6 (validator) checks structural validity of the fields once present; this bullet covers the separate concern that the fields arrive at all
    - **Phase 0 enrichment audit** (completed): All six Phase 0 steps that touch `ir_data` were audited for the silent-drop risk. Results:
      - EVR construction (`ir_data[EVR_KEY] = evr.to_dict()`): SAFE — adds a new key, never replaces or removes existing keys
      - Complexity classification (`ir_data['_complexity_tier'] = tier_result`): SAFE — adds a new key only
      - GroundTruthRegistry / Architecture Orchestrator (`initialize_program()`): SAFE — reads `ir_data` to build registry, stores a reference in `ProgramContext`, never modifies the dict
      - BlueprintPlanner (`blueprint_planner.plan(ir_data, evr, summary)`): SAFE — reads `ir_data`, returns a new dict stored in `self.blueprints`, never modifies `ir_data`
      - IR Deduplication (`deduplicate_ir()`): SAFE — creates `{**ir_data, "data_model": data_model}` which shallow-copies all top-level keys including `control_flow` (where v2.2 fields live nested in `paragraphs[].statements[]`). The spread preserves the `control_flow` reference intact
      - Shared Copybook Detection (`SharedCopybookDetector.detect()`): SAFE — uses `copy.deepcopy(ir_data)` which preserves all keys at all nesting levels
    - **Regression test required**: Add `test_phase0_enrichment_preserves_v22_fields` to `tests/test_ir_error_handling_properties.py` before task 6.1 implementation begins. This test must construct a fixture IR dict with v2.2 fields (`sql_context` on a statement, `cics_context` on a statement, `error_handlers` on a statement with AT END), run each Phase 0 enrichment step (EVR construction, complexity classification, IR deduplication, shared copybook annotation), and assert the v2.2 fields survive at their original nested paths. This is the gate that catches any future Phase 0 refactoring that reintroduces the silent-drop risk
    - **Blocking condition**: This task is complete when a sample IR.json produced by the analysis engine v2.2 contains non-empty `sql_context` on at least one `IRExecSqlStatement` node, non-empty `cics_context` on at least one `IRExecCicsStatement` node, and non-empty `error_handlers` on at least one statement with an AT END or INVALID KEY phrase. Until this condition is met, tasks 6.1 onward can be unit-tested with hand-authored IR v2.2 fixture files but cannot be verified end-to-end against real COBOL programs
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5_

  - [x] 3.5 Bump IR schema version from 2.1 to 2.2 in `ir-schema/ir_schema/version.py`
    - Update `IR_SCHEMA_VERSION` constant to `"2.2"`
    - _Requirements: 2.6_

  - [x] 3.6 Add `validate_error_handling_fields()` to `ir-schema/ir_schema/validators.py`
    - Version-gate: only validate error-handling fields for IR 2.2+ documents
    - Validate `sql_context` and `cics_context` structure when present
    - Validate `error_handlers` entries have valid `handler_type` values
    - IR 2.1 documents pass through with missing fields treated as `None`
    - _Requirements: 2.6, 7.5_

  - [x] 3.7 Write property tests for IR error-handling field round-trip
    - **Property 3: IR error-handling field round-trip**
    - **Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5**
    - File: `tests/test_ir_error_handling_properties.py`
    - Use `hypothesis` to generate IR statement nodes with optional error-handling fields
    - Assert: serialize → deserialize produces equivalent node; missing fields default to `None`

  - [x] 3.8 Write property test for IR 2.1 backward compatibility
    - **Property 12: IR 2.1 backward compatibility**
    - **Validates: Requirements 7.5**
    - File: `tests/test_ir_error_handling_properties.py`
    - Assert: valid IR 2.1 documents accepted without error, missing error-handling fields treated as `None`

- [x] 4. Checkpoint — Verify IR schema extensions
  - Ensure all IR schema tests pass (models, validators, round-trip properties)
  - Verify ManifestLoader pass-through: load a hand-authored IR v2.2 fixture file containing `sql_context`, `cics_context`, and `error_handlers` fields via `ManifestLoader.load_ir_files()` and assert the fields are present and structurally intact in the returned `ir_data` dict. This is a separate concern from task 3.6 validation — the validator checks field structure, this check confirms the fields are not silently dropped by a typed deserialization step
  - Note: task 3.4 is an analysis engine prerequisite — the `reset_program_state()` fix and ANTLR traversal correctness are verified in the analysis engine's own test suite, not here
  - Ensure all tests pass, ask the user if questions arise.

- [x] 5. Add exception data models to Gate D
  - [x] 5.1 Add `ContractMismatchSubType` enum to `backend_conversion_engine/core/deep_agent_models.py`
    - 6 members matching requirements §6.2: `SWALLOWED_GENERIC`, `WRONG_SQL_TYPE`, `WRONG_CICS_TYPE`, `UNHANDLED_SQL`, `UNHANDLED_CICS`, `EXCEPTION_MISMATCH`
    - Note: EMPTY_CATCH and LOG_NO_RETHROW are sub-cases of SWALLOWED_GENERIC, detected via `_is_trivial_body()` helper — not separate enum members
    - Routes through existing `ErrorFamily.CONTRACT_MISMATCH` — no new routing logic needed
    - _Requirements: 4.1_

  - [x] 5.2 Add `ExceptionTelemetry` dataclass to `backend_conversion_engine/core/deep_agent_models.py`
    - Fields: `file_name: str`, `patterns_detected: Dict[str, int]` (keyed by pattern ID, 6 keys), `corrections_by_level: Dict[str, int]` (keyed by level L1–L4, 4 keys), `corrections_by_pattern: Dict[str, int]` (keyed by pattern ID, 6 keys), `manual_review_flags: List[Dict[str, str]]`
    - Two separate correction dicts so task 10.4 can assert both per-pattern and per-level counts
    - _Requirements: 4.4_

- [x] 6. Implement Gate B prompt builder exception injection
  - [x] 6.1 Define `ExceptionTemplate` dataclass and implement `_select_exception_templates(statements)` in `backend_conversion_engine/generators/service_generator.py`
    - Define `ExceptionTemplate` dataclass per Design §5.1 with fields: `cobol_condition: str`, `exception_spec: JavaExceptionSpec`, `handler_statements: List[str]`, `template_type: str`, `sql_context: Optional[IRSqlContext]`, `cics_context: Optional[IRCicsContext]`, `has_resp2: bool`
    - Implement `_select_exception_templates(statements)` as a method on `ServiceGenerator`: analyse IR error-handling fields on the current paragraph's statements before the LLM call per Design §5.1
    - Return `ExceptionTemplate` list containing only the exception classes applicable to conditions present in the current paragraph's IR
    - A paragraph with only AT END should produce only `CobolAtEndException` — not the full taxonomy
    - This method lives in `ServiceGenerator` because it is called at paragraph level in `_generate_method_from_paragraph()` before the `build_prompt()` call — `gate_b_deep_agent.py` is Gate B.2 (compiler feedback loop), not the initial LLM prompt construction path
    - _Requirements: 3.7, 3.8_

  - [x] 6.2 Implement `_build_exception_mappings_block(templates)` in `backend_conversion_engine/utils/prompt_builder.py`
    - Pre-implementation check confirmed: `build_prompt()` is in State B — `exception_templates` parameter exists with a full implementation. `_build_exception_mappings_block(templates)` is fully implemented and already called from `build_prompt()` via `self._build_exception_mappings_block(exception_templates or [])`. The call site in `service_generator.py` `_generate_method_from_paragraph()` passes `exception_templates=exception_templates` to `build_prompt()`. Task 6.3 scope is wiring confirmation only — no parameter addition or stub filling needed. Do not duplicate the parameter or overwrite the existing implementation
    - Receives the `ExceptionTemplate` list (pre-built by `ServiceGenerator._select_exception_templates()` in `service_generator.py`) as a parameter
    - Constructs an EXCEPTION_MAPPINGS instruction block containing only the exception class names and import statements for conditions present in the current paragraph's IR
    - Includes the prohibition statement against `RuntimeException`/`EOFException`/`Exception`
    - Includes one concrete correct/incorrect example per condition
    - Does NOT inject the full taxonomy or full SQLCODE/CICS tables — only the applicable subset
    - _Requirements: 3.4, 3.5, 3.6, 3.7, 3.8_

  - [x] 6.3 Wire `_build_exception_mappings_block()` into `build_prompt()` in `backend_conversion_engine/utils/prompt_builder.py`
    - Gate on `exception_hierarchy_enabled` feature flag from config
    - Call `ServiceGenerator._select_exception_templates(statements)` in `_generate_method_from_paragraph()` before the `build_prompt()` call, then pass the template list to `build_prompt()` which calls `_build_exception_mappings_block(templates)` only when templates is non-empty
    - Inject after existing `_build_error_handling_section()` call
    - Include instruction to emit `import com.migration.runtime.exception.*` statements
    - _Requirements: 3.6, 3.7, 3.8, 7.1_

  - [x] 6.4 Write property tests for prompt builder exception inclusion/exclusion
    - **Property 6: Prompt builder includes taxonomy when enabled**
    - **Property 7: Prompt builder excludes taxonomy when disabled**
    - **Validates: Requirements 3.7, 7.1**
    - File: `tests/test_prompt_builder_exception.py`
    - Assert: when flag=true, prompt contains only the taxonomy class names applicable to the paragraph's IR conditions (via `ServiceGenerator._select_exception_templates()`); when flag=false, prompt contains no taxonomy references

- [x] 7. Implement Gate B code generation support
  - [x] 7.1 Implement `_ensure_exception_imports()` as a module-level function in `backend_conversion_engine/core/exception_mapping.py`
    - Implement `_ensure_exception_imports(java_source: str, specs: List[JavaExceptionSpec]) -> str` as a module-level function in `exception_mapping.py` — this is the definitive location since it already contains `JavaExceptionSpec` and `TAXONOMY_SPECS` which the function depends on
    - Use the three-tier fallback per Design §7.2: (1) insert after the last existing import line; (2) if no imports exist, insert immediately after the package statement semicolon to avoid splitting Javadoc from its class declaration; (3) if no package statement exists, prepend to the file
    - Add `com.migration.runtime.exception` entries to import resolution for all 16 leaf classes and 5 abstract classes
    - Gate B path: called from `ServiceGenerator._post_process_llm_code()` in `service_generator.py` to inject imports immediately after the LLM returns code
    - Gate D path: imported directly in `gate_d_deep_agent.py` for the correction path, where the healer corrects a wrong catch type and needs to inject the corresponding import into the already-generated file (no `ServiceGenerator` instance available)
    - Gate on `exception_hierarchy_enabled` feature flag
    - _Requirements: 3.1, 3.2, 3.3, 3.6_

  - [x] 7.2 Add IR schema version check at the start of Gate B code generation
    - Confirmed key path: `ir_data['ir_schema_version']` — top-level field in the IR dict, set by the analysis engine in `ir_conversion.py` and validated by `ManifestLoader._validate_ir_version()`. The field is NOT nested under `metadata` or `control_flow`. Code comment documenting this path is present in `generate_service()` where the value is cached as `self._ir_schema_version`
    - Version check uses `packaging.version.Version` for type-safe semantic comparison (handles `2.10 > 2.2` correctly, unlike lexicographic string comparison). Three failure modes handled explicitly: field missing (`ir_data.get()` returns `None`) → log ERROR and skip exception generation; field present but unparseable (`InvalidVersion` caught) → log ERROR and skip; field present and `< Version("2.2")` → log ERROR and skip. In all skip cases, the wave continues normally for this program — only exception template selection is bypassed
    - Bug fix applied: the original implementation read `context.get('ir_schema_version', '2.1')` where `context` is the prompt context dict built in `_generate_method_from_paragraph()` — this dict does NOT contain `ir_schema_version`, so the check always got the default `'2.1'` and silently skipped exception generation every time. Fixed by caching `ir_data.get('ir_schema_version')` as `self._ir_schema_version` in `generate_service()` (where `ir_data` is in scope) and reading from `self._ir_schema_version` in the version check
    - If `exception_hierarchy_enabled=true` and `ir_schema_version < 2.2`, log at ERROR level and skip exception generation for this program (do not abort the full wave)
    - This prevents 2.1 IR documents from silently passing through Gate B with empty error-handling fields when the flag is true
    - _Requirements: 2.6, 7.5_

- [x] 8. Checkpoint — Verify Gate B integration
  - Ensure all tests pass, ask the user if questions arise.
  - Verify tasks 1.7 and 1.8 are complete before proceeding (these were added after checkpoint 2 was closed — without the taxonomy `.java` files on disk, Gate B tests that trigger javac will fail with missing class errors)
  - Tasks 6–7 can be verified with hand-authored IR v2.2 fixture files containing `sql_context`, `cics_context`, and `error_handlers` fields. Task 12.3 end-to-end tests require live analysis engine v2.2 output and may be deferred to checkpoint 13 if the analysis engine dependency (task 3.4) is not yet fulfilled

- [x] 9. Implement Gate D exception pattern detection
  - [x] 9.1 Implement `detect_exception_mismatches()` as a module-level function in `backend_conversion_engine/core/gate_d_deep_agent.py`
    - Detect exactly 6 anti-patterns matching requirements §6.2 using regex and IR cross-reference:
      - `SWALLOWED_GENERIC`: `catch\s*\(\s*RuntimeException` in files with IR error-handling nodes. Includes sub-detection via `_is_trivial_body()` helper for empty catch blocks and log-only-no-rethrow catch blocks (these are sub-cases, not separate pattern IDs)
      - `WRONG_SQL_TYPE`: For each `IRExecSqlStatement`, cross-reference its `sql_context` WHENEVER directives against the catch types in the corresponding generated Java method. Call `SqlcodeMapper.to_exception()` for each mapped SQLCODE; flag if the Java catch clause catches a different leaf class than the mapper returns
      - `WRONG_CICS_TYPE`: Iterate `ir_cics_context.resp_checks`, call `CicsRespMapper.to_exception(resp_value)` for each, and flag if the corresponding switch case in the generated Java throws a different class than the mapper returns
      - `UNHANDLED_SQL`: IR node has `sql_context` but generated Java has no corresponding try-catch. Before flagging, call `_is_trivial_body(body, ir_paragraph)` with IR cross-reference per Design §6.2 — if body contains a real handler matched via IR (e.g., `if(sqlCode != 0)` block that calls a method or sets a flag matching the IR handler statements), skip
      - `UNHANDLED_CICS`: IR node has `cics_context` but generated Java has no corresponding try-catch. Before flagging, call `_is_trivial_body(body, ir_paragraph)` with IR cross-reference per Design §6.2 — if body contains a real handler matched via IR (e.g., `if(resp != 0)` block with matching handler logic), skip
      - `EXCEPTION_MISMATCH`: For each Java file, for each statement whose IR has a non-empty `error_handlers` dict, extract catch clause types from the corresponding generated method via regex `catch\s*\((\w+)\s+\w+\)`, map each IR `handler_type` string to its expected `JavaExceptionSpec` via `TAXONOMY_SPECS`, and flag if the extracted catch type does not match the expected simple class name
    - Implement `_is_trivial_body()` helper to identify empty/log-only catch blocks as sub-cases of SWALLOWED_GENERIC
    - Return list of `(ContractMismatchSubType, location, details)` tuples
    - _Requirements: 4.1_

  - [x] 9.2 Wire detection into `_observe()` method of `GateDDeepAgent` in `backend_conversion_engine/core/gate_d_deep_agent.py`
    - This task covers the LangGraph architecture path (`GateDDeepAgent`). The legacy `GateDIntegration` path is covered by task 12.2
    - Call `detect_exception_mismatches()` when `exception_hierarchy_enabled` is true
    - Convert each `(ContractMismatchSubType, location, details)` tuple from `detect_exception_mismatches()` into a synthetic error dict with `error_family=ErrorFamily.CONTRACT_MISMATCH.value` and `sub_type=<ContractMismatchSubType member>` before appending to the `errors` list in observation state — this ensures `_plan()` classifies them via `classify_error()` into the existing `CONTRACT_MISMATCH` family and routes them through the standard healer path without custom routing logic
    - _Requirements: 4.1, 7.1_

  - [x] 9.3 Write property tests for Gate D anti-pattern detection completeness
    - **Property 8: Gate D anti-pattern detection completeness**
    - **Validates: Requirements 4.1**
    - File: `tests/test_gate_d_exception_detection.py`
    - Generate Java snippets containing exactly one anti-pattern; assert detector identifies correct `ContractMismatchSubType` member from the 6 defined patterns

- [x] 10. Implement Gate D exception correction
  - [x] 10.1 Implement `heal_exception_violation()` as a module-level function and `_heal_exception_violation()` instance method in `backend_conversion_engine/core/gate_d_deep_agent.py`
    - Extract the correction logic into a module-level function `heal_exception_violation(violation, java_source, ir_paragraph, config)` so that `GateDIntegration` can import and call it directly per Design §7.3. `GateDIntegration` has no `GateDDeepAgent` instance and no LLM client — the module-level function therefore handles L1, L2, and L4 only. L3 (LLM-assisted regeneration) requires the LLM client, phase tracker, and ledger and is scoped exclusively to the `GateDDeepAgent._heal_exception_violation()` instance method, which delegates to the module-level function for L1/L2/L4 and handles L3 itself. This means the legacy `GateDIntegration` path receives L1/L2/L4 corrections; L3 is available only on the LangGraph path. This is an explicit architectural decision — do not pass `llm_client` as an optional parameter to the module-level function
    - Have `GateDDeepAgent._heal_exception_violation()` call the module-level function first (L1/L2/L4); if the module-level function returns `None` (no correction found), attempt L3 LLM-assisted regeneration before falling through to L4
    - Apply 4-level correction hierarchy in priority order:
      - L1 (Deterministic): Pattern substitution — replace `RuntimeException` with correct taxonomy class based on violation type
      - L2 (IR-guided): Template reconstruction — reconstruct correct catch block from IR node's error-handling fields using `_build_typed_catch_from_ir(matched_catch, ir_paragraph)` helper
      - L3 (LLM-assisted — LangGraph path only): Regeneration via SELECTIVE_LLM phase gating — invoke LLM with targeted prompt containing only the violating method and its IR context
      - L4 (Stub + MANUAL_REVIEW): Insert a stub catch block with `// TODO: MANUAL_REVIEW — [anti-pattern description]` marker and set MANUAL_REVIEW flag in telemetry
    - Implement `_build_typed_catch_from_ir(matched_catch, ir_paragraph)` helper per Design §6.4: walk the IR paragraph's statements to find the first error handler condition (AT END → `CobolAtEndException`, INVALID KEY → `CobolInvalidKeyException`, ON SIZE ERROR → `CobolSizeOverflowException`), return a typed catch block string with the correct exception class, return `None` if no matching condition is found — a `None` return triggers L3 escalation on the LangGraph path or L4 on the legacy path
    - Cross-reference each correction against IR node's error-handling fields
    - After applying any L1, L2, or L3 correction, call `_ensure_exception_imports(corrected_source, [spec])` per Design §7.2 to inject the import statement for the corrected exception class into the Java file
    - _Requirements: 4.2, 4.3, 4.5_

  - [x] 10.2 Add telemetry emission for exception corrections in `backend_conversion_engine/core/gate_d_deep_agent.py`
    - Populate `ExceptionTelemetry` with file name, pattern counts, correction counts per level (L1–L4), manual review flags
    - Emit structured log entries for each correction (file name, anti-pattern type, original fragment, corrected fragment) per NFR-4
    - _Requirements: 4.4, NFR-4_

  - [x] 10.3 Write property tests for Gate D correction order and IR cross-reference
    - **Property 9: Gate D correction order and IR cross-reference**
    - **Validates: Requirements 4.2, 4.3**
    - File: `tests/test_gate_d_exception_detection.py`
    - Assert: corrections applied in L1→L2→L3→L4 order; corrected exception type matches IR node; violations use `ContractMismatchSubType` members
    - Assert: module-level `heal_exception_violation()` applies L1/L2/L4 only (no LLM call); instance method applies all four levels including L3

  - [x] 10.4 Write property tests for Gate D telemetry completeness
    - **Property 10: Gate D telemetry completeness**
    - **Validates: Requirements 4.4**
    - File: `tests/test_gate_d_exception_detection.py`
    - Assert: telemetry record contains file name, counts for all 6 `ContractMismatchSubType` members in `patterns_detected`, counts for all 4 correction levels (L1–L4) in `corrections_by_level`, and per-pattern correction counts in `corrections_by_pattern`

- [x] 11. Checkpoint — Verify Gate D detection and correction
  - Ensure all tests pass, ask the user if questions arise.

- [x] 12. Integration wiring and feature flags
  - [x] 12.1 Add `exception_handling` section to `generation_config.yaml`
    - Add `exception_hierarchy_enabled: true` (default on per AC 7.2)
    - Add `exception_detection.disabled_patterns: []`
    - _Requirements: 7.2_

  - [x] 12.2 Wire exception detection/correction into `_run_healing_iteration()` in `backend_conversion_engine/core/gate_d_integration.py`
    - This task covers the legacy `GateDIntegration` architecture path. The LangGraph `GateDDeepAgent` path is covered by task 9.2
    - Gate on `exception_hierarchy_enabled` feature flag
    - Call `detect_exception_mismatches()` and `heal_exception_violation()` (module-level functions imported from `gate_d_deep_agent`) within the healing loop
    - Call `detect_exception_mismatches()` after the existing mechanical healer pass and before the iteration's recompile step, so exception detection operates on stabilised Java output and `_ensure_exception_imports()` corrections are verified by the closing recompile
    - Note: the module-level `heal_exception_violation()` applies L1/L2/L4 corrections only on this path — L3 LLM-assisted regeneration is not available in `GateDIntegration` (no LLM client). Programs requiring L3 correction will receive an L4 stub with `MANUAL_REVIEW` marker
    - Aggregate `ExceptionTelemetry` into iteration telemetry
    - _Requirements: 4.1, 4.2, 7.1_

  - [x] 12.3 Write integration tests for end-to-end exception handling flows
    - File: `tests/test_exception_integration.py`
    - Test: COBOL AT END → IR → Gate B prompt → verify prompt contains `CobolAtEndException`
    - Test: COBOL EXEC SQL with WHENEVER SQLERROR GOTO → IR → Gate B prompt → verify prompt contains `CobolSqlGenericException` (WHENEVER SQLERROR is a catch-all directive with no specific SQLCODE), and does not contain unrelated taxonomy class names
    - Test: Gate D healing with `catch(RuntimeException)` for file I/O → verify replacement with `CobolAtEndException`
    - Test: full suite with `exception_hierarchy_enabled: false` → no taxonomy references in output
    - _Requirements: 3.1, 3.4, 4.1, 7.1, 7.4_

- [x] 13. Final checkpoint — Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.
  - Verify existing test suite still passes with `exception_hierarchy_enabled: false`
  - _Requirements: 7.4_

## Notes

- All tasks are required — no optional tasks remain in this plan
- Task 3.4 is an analysis engine prerequisite, not a conversion engine implementation task. The ANTLR AST traversal for `sql_context`, `cics_context`, and `error_handlers` extraction lives in `Code_converter_analysis/.../core/ir_parser.py`. The conversion engine reads these fields from IR.json via `ManifestLoader` — it never touches the ANTLR AST. Unit tests in this spec use synthetic IR dicts with the fields pre-populated, so they are not blocked by the analysis engine dependency. End-to-end testing against real COBOL programs requires the analysis engine to produce IR.json v2.2
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Property tests validate universal correctness properties from the design document
- All new conversion engine code lives in:
  - `backend_conversion_engine/core/exception_mapping.py` — taxonomy specs, mappers, `_ensure_exception_imports()`
  - `ir-schema/ir_schema/models.py` — IR schema extensions
  - `backend_conversion_engine/core/generator.py` — taxonomy Java scaffolding in `generate_exceptions()`
  - `backend_conversion_engine/generators/service_generator.py` — `ExceptionTemplate`, `_select_exception_templates()`
  - `backend_conversion_engine/utils/prompt_builder.py` — `_build_exception_mappings_block()`
  - `backend_conversion_engine/core/gate_d_deep_agent.py` — module-level `detect_exception_mismatches()`, `heal_exception_violation()`, `_build_typed_catch_from_ir()`
- Feature flag `exception_hierarchy_enabled` defaults to `true` per AC 7.2 — existing pipelines can opt out by setting to `false`
- L3 LLM-assisted correction is available on the LangGraph (`GateDDeepAgent`) path only. The legacy (`GateDIntegration`) path applies L1/L2/L4 — programs requiring L3 on the legacy path receive an L4 stub with `MANUAL_REVIEW` marker
