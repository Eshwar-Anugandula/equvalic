# Tasks: Semantic Validation Gate (Gate D.5)

## Task 1: Core Data Models and Enums
- [x] Create `core/structural_completeness_checker.py` with `StatementBucket`, `DefectType`, `Verdict` enums
- [x] DefectType SHALL include: MISSING_BRANCH, MISSING_SQL_CALL, MISSING_PERFORM_LOOP, MISSING_PERFORM_CONTENT, MISSING_ERROR_HANDLER, MISSING_CICS_HANDLER, MISSING_CICS_DATA_CALL, LOW_COMPUTE_RATIO, LOW_IF_RATIO, PARSE_FAILURE
- [x] Implement `StructuralDefect` dataclass with fields: defect_type, statement_type, cobol_count, java_count, expected_ratio, actual_ratio, source_paragraphs, method_name, missing_items (List[str] -- human-readable description of missing constructs used by repair prompt builder)
- [x] Implement `StructuralCheckResult` dataclass with fields: defects, passed, parse_failed, cursor_collapsed, perform_inlined
- [x] Add unit tests for dataclass construction and field defaults
- Requirements: REQ-6.3, REQ-6.4, REQ-14.1, REQ-14.2, REQ-14.3, REQ-14.4

## Task 2: Statement Classifier
- [x] Implement `classify_cobol_statements(ir_program: dict) -> Dict[str, StatementBucket]` that reads IR procedure-division statements and assigns buckets
- [x] Map EVALUATE → EXACT_MATCH, EXEC SQL (non-cursor) → EXACT_MATCH, PERFORM UNTIL/TIMES/VARYING (loop forms only) → EXACT_MATCH, error handlers (ON SIZE ERROR, AT END, INVALID KEY) → EXACT_MATCH
- [x] Map EXEC CICS (non-RETURN) as two independent EXACT_MATCH checks: (a) data-access repository/service call (1:1) producing MISSING_CICS_DATA_CALL if absent, (b) switch(resp) error handler block (1:1) producing MISSING_CICS_HANDLER if absent. Each maps to a distinct DefectType for prompt builder dispatch
- [x] Map COMPUTE → RATIO_BOUNDED (threshold 0.8), IF → RATIO_BOUNDED (threshold 0.9)
- [x] Map MOVE, DISPLAY, STOP RUN, GOBACK, EXIT, ACCEPT, PERFORM THRU → IGNORE. PERFORM THRU executes paragraphs sequentially (not a loop) and maps to sequential method calls -- not a countable node type
- [x] Return per-statement-type counts grouped by bucket
- [x] Add unit tests: verify each COBOL statement type maps to correct bucket; PERFORM THRU → IGNORE not EXACT_MATCH; PERFORM UNTIL → EXACT_MATCH; EXEC CICS produces two checks
- Requirements: REQ-1.1, REQ-1.2, REQ-1.3, REQ-1.4, REQ-1.5, REQ-1.6, REQ-1.7

## Task 3: Depth-Limited Java AST Extraction
- [x] Implement `_count_branches(method_body_node) -> int` as entry point summing if-chain count + switch-case count from direct children of method body block
- [x] Implement `_count_if_chain(if_node) -> int` recursively walking if/else-if/else chains via the `alternative` field. A single if_statement direct child may represent a 3-branch chain (if/else-if/else) -- the chain must be walked recursively. Returns total branch count for the chain
- [x] Implement `_count_switch_cases(switch_node) -> int` counting `switch_block_statement_group` child nodes (or `switch_rule` for switch expressions). A switch with 4 cases returns 4, not 1
- [x] Implement `_count_loops(method_body_node) -> int` counting only direct children (while_statement, for_statement, do_statement, enhanced_for_statement)
- [x] Implement `_count_repo_calls(parse_result) -> int` using two-step Python approach: (a) collect repo field names from parse_result.repo_fields(), (b) filter invocations by object_name membership
- [x] Implement `_count_error_handlers(method_body_node) -> int` counting four patterns independently: (a) catch_clause within try_statement blocks — empty catch or log-only catch with no rethrow NOT counted (swallowed handler exclusion), (b) throw_statement as direct child of method body, (c) Optional guard isEmpty()/isPresent() check in if_statement, (d) CICS switch(resp) counted separately via _count_cics_handlers() (Design S6.4)
- [x] Implement `_count_cics_handlers(method_body_node) -> int` counting switch statements whose condition is the identifier `resp`. This counts switch(resp) error handler blocks -- NOT CICS service invocations (those are counted by _count_repo_calls)
- [x] Handle parse failure: if tree-sitter returns has_errors=True with no usable AST, set parse_failed=True
- [x] Add unit tests: if/else-if/else chain → 3 branches not 1; switch with 4 cases → 4 not 1; nested for inside while → count=1 not 2; repo call counting with multiple repo fields; switch(resp) counted, non-resp switch excluded; error handler tests: empty catch not counted (REQ-16.1), log-only catch not counted (REQ-16.2), catch with rethrow counted, catch with recovery logic counted (REQ-16.3), throw as direct child counted, Optional guard isEmpty()/isPresent() counted, combined patterns, switch(resp) not counted here (separate via _count_cics_handlers)
- Requirements: REQ-2.1, REQ-2.2, REQ-2.3, REQ-2.4, REQ-2.5, REQ-2.6, REQ-3.1, REQ-16.1, REQ-16.2, REQ-16.3

## Task 4: Coverage Computation and Verdict
- [x] Implement `compute_coverage(cobol_counts: dict, java_counts: dict, thresholds: dict) -> List[StructuralDefect]` comparing counts per statement type
- [x] For EXACT_MATCH: require java_count >= cobol_count
- [x] For RATIO_BOUNDED: require java_count / cobol_count >= threshold
- [x] Skip statement types where cobol_count == 0
- [x] Generate StructuralDefect for each failing type, including missing_items field
- [x] Implement `generate_verdict(defects, parse_failed) -> Verdict` returning PASS/FAIL/SKIP
- [x] Add unit tests: exact match pass/fail, ratio bounded edge cases, zero cobol count skip (no division error), parse failure → SKIP, over-generation (java_count > cobol_count for EXACT_MATCH → no defect)
- Requirements: REQ-4.1, REQ-4.2, REQ-4.3, REQ-4.4, REQ-4.5, REQ-4.6, REQ-8.1, REQ-8.2, REQ-8.3

## Task 5: PERFORM Inlining Detection
- [x] Implement `_check_perform_inlining(ir_paragraph, java_method_body, calling_method_name) -> Tuple[bool, str]` returning (is_inlined, defect_type_if_not)
- [x] Step 0: If paragraph has > 3 IR statements → return (False, MISSING_PERFORM_LOOP) immediately
- [x] Steps 1-2: Extract IR statement signatures for paragraphs with ≤ 3 statements
- [x] Step 3: For MOVE statements, derive specific setter name from COBOL target field (camelCase rule) and search Java AST for that exact setter
- [x] Step 4: If all signatures found → return (True, None) and add to perform_inlined list
- [x] Step 5: If partial → return (False, MISSING_PERFORM_CONTENT)
- [x] EXEC CICS inline restriction: paragraphs containing EXEC CICS commands SHALL never be accepted as inlined, regardless of statement count. Always flag as MISSING_PERFORM_LOOP if method call is absent (Design S4.4)
- [x] Add unit tests: 1-statement paragraph inlined, 4-statement paragraph flagged, partial inlining detected, EXEC CICS paragraph never inlined
- Requirements: REQ-5.1, REQ-5.2, REQ-5.3, REQ-5.4, REQ-5.5, REQ-6.1, REQ-6.2

## Task 6: SQL Cursor Collapse Detection
- [x] Implement `_detect_cursor_collapse(ir_statements) -> bool` requiring full DECLARE/OPEN/FETCH/CLOSE sequence for the same cursor name. Incomplete sequences (e.g., OPEN/FETCH/CLOSE without DECLARE) return False
- [x] Implement `_is_fetch_body_simple(ir_statements) -> bool` checking that the FETCH loop body contains only MOVE assignments besides cursor ops. Returns False if EVALUATE, PERFORM, IF, EXEC CICS, or non-cursor EXEC SQL are present
- [x] Implement `_find_fetch_paragraph_stmts(ir_data) -> Dict[str, list]` to locate paragraph-level statements for each cursor's FETCH operation
- [x] When detected, adjust expected SQL call count via `adjust_sql_count_for_cursor_collapse()` which validates both complete sequence AND simple FETCH body before collapsing. Set cursor_collapsed=True
- [x] Do not flag cursor collapse as a defect
- [x] Add unit tests: full 4-op sequence detected, incomplete sequence rejected, missing FETCH rejected, complex FETCH body (EVALUATE/PERFORM/IF/EXEC CICS) prevents collapse, simple MOVE-only body allows collapse, empty body allows collapse, non-cursor SQL still 1:1
- Requirements: REQ-7.1, REQ-7.2, REQ-7.3, REQ-7.4, REQ-7.5

## Task 7: Main Checker Orchestration (run_semantic_validation)
- [x] Implement `StructuralCompletenessChecker.__init__` accepting ir_data, java_ast_service, config
- [x] Implement `run_semantic_validation(program_name, java_file_path) -> StructuralCheckResult` orchestrating: parse → classify → extract → compute → verdict
- [x] Handle parse failure path: return StructuralCheckResult(parse_failed=True, passed=False)
- [x] Wire PERFORM inlining detection into the flow
- [x] Wire cursor collapse detection into the flow
- [x] Add integration test: known COBOL IR + Java source → expected verdict
- Requirements: REQ-3.2, REQ-3.3, REQ-8.1, REQ-13.1, REQ-13.3

## Task 8: Repair Prompt Builder
- [x] Implement `_build_repair_prompt(check_result, program_name, java_file_path) -> str` building targeted prompts per defect type
- [x] All prompts SHALL begin with "Structural validation detected missing business logic" — never reference compilation status (Design S7, REQ-10.8)
- [x] Branch shortfall prompt: include missing count, COBOL EVALUATE source, "Do NOT remove existing code". Use missing_items for {missing_branch_details}
- [x] CICS handler prompt (MISSING_CICS_HANDLER): extract actual resp variable from Java AST; if absent, instruct LLM to declare it
- [x] CICS data-access call prompt (MISSING_CICS_DATA_CALL): specify missing repository/service method invocation for the CICS command. Distinct from CICS handler prompt
- [x] SQL call prompt: include repo field name and missing operations. Use missing_items for {missing_sql_details}
- [x] PERFORM loop prompt: include paragraph name, condition, statement count
- [x] PERFORM content prompt (distinct from loop): include specific missing signatures
- [x] All prompts SHALL include "Do NOT remove existing code" instruction
- [x] Add unit tests: verify prompt contains required elements for each defect type; verify missing_items populates template variables; verify header starts with "Structural validation detected" for every defect type; verify no prompt references compilation status
- Requirements: REQ-10.1, REQ-10.2, REQ-10.3, REQ-10.4, REQ-10.5, REQ-10.6, REQ-10.8

## Task 9: Correction Loop
- [x] Implement `run_correction_loop(program_name, java_file_path, check_result, llm_client) -> StructuralCheckResult`
- [x] Loop up to max_correction_rounds (default 3)
- [x] Skip if parse_failed=True
- [x] Build prompt → LLM generate → write corrected method → re-check
- [x] No re-compilation between rounds (documented limitation)
- [x] Track gate_d5_tokens_used separately from gate_d_tokens_used for observability (REQ-9.6). Design S13 Open Question 2 (separate LLM budget) is unresolved — currently uses shared budget with TODO. Separate tracking is implemented regardless of budget decision
- [x] Return final StructuralCheckResult after all rounds
- [x] Add unit tests: mock LLM fixes defect in round 1, mock LLM fails all rounds, parse_failed skips loop, gate_d5_tokens_used increments after correction (verifies separate tracking — not budget enforcement), LLM timeout stops loop, file I/O error halts loop, no recompilation between rounds
- Requirements: REQ-9.1, REQ-9.2, REQ-9.3, REQ-9.4, REQ-9.5, REQ-9.6, REQ-13.2, REQ-13.4

## Task 10: Pipeline Integration (generator.py + gate_d_integration.py)
- [x] Add `_run_structural_completeness_check()` method to generator.py, called after Maven exit 0 and before IdiomaticAgent
- [x] Add `run_structural_completeness_check()` method to GateDIntegration iterating over service files only, returning `Dict[str, StructuralCheckResult]` keyed by file path (NOT an aggregated GateD5Report -- see Design S8.2 aggregation bug fix)
- [x] Correction loop receives per-file StructuralCheckResult only -- never cross-file defects
- [x] Compute summary statistics (total_defects, programs_passed/failed/skipped, corrections_attempted/succeeded) from the Dict at the call site for logging only
- [x] Trigger correction loop for FAIL verdicts
- [x] Add `gate_d5` config section support (enabled, compute_ratio, if_ratio, max_correction_rounds, skip_on_parse_failure)
- [x] Ensure Gate C & D Pass 2 runs after Gate D.5 + Phase 5.5
- [x] Implement `_mark_program_needs_review(program_name, reason)` in ConversionEngine setting ConversionResult.needs_review=True for programs with unresolved structural defects after all correction rounds (Design S8.1)
- [x] Add `needs_review` and `needs_review_reason` fields to ConversionResult
- [x] Add integration test: verify Gate D.5 is called in correct pipeline position; verify per-file isolation (no cross-file defect injection); verify NEEDS_REVIEW marking for still-failing programs
- Requirements: REQ-11.1, REQ-11.2, REQ-11.3, REQ-11.4, REQ-11.5, REQ-11.6, REQ-11.7, REQ-11.8, REQ-11.9, REQ-11.10, REQ-12.1, REQ-12.2, REQ-12.3, REQ-12.4
