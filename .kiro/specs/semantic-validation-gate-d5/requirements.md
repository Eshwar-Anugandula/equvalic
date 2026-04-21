# Requirements: Semantic Validation Gate (Gate D.5)

## Introduction

Gate D currently fires only on Maven compilation failures, meaning structural logic omissions that compile successfully pass through undetected. Gate D.5 is a semantic validation gate that runs after Gate C and D Pass 1 produce Maven exit 0, but before Phase 5.5 IdiomaticAgent transforms. It classifies COBOL procedure-division statements into three buckets (Exact Match, Ratio Bounded, Ignore), extracts corresponding Java AST counts via tree-sitter, computes coverage ratios, and triggers targeted structural-diff LLM repair prompts for any shortfall -- without blind regeneration.

## Glossary

- Structural_Completeness_Checker: New module (structural_completeness_checker.py) orchestrating classification, AST extraction, ratio computation, and verdict generation.
- Statement_Bucket: EXACT_MATCH, RATIO_BOUNDED, or IGNORE.
- Coverage_Ratio: java_count / cobol_count for a statement type within a program.
- Structural_Verdict: Per-program result: PASS, FAIL, or SKIP.
- Shortfall_Record: Structured record of a coverage failure.
- SQL_Cursor_Collapse: Multiple COBOL EXEC SQL CURSOR ops mapping to single Java repository call.
- PERFORM_Inlining: Single-statement paragraph inlined into calling method rather than emitted as loop/call.

## Requirements

### REQ-1: Statement Classification (Design S3.1)

- REQ-1.1: The system SHALL classify each COBOL procedure-division statement from IR into exactly one bucket: EXACT_MATCH, RATIO_BOUNDED, or IGNORE.
- REQ-1.2: EVALUATE, EXEC SQL (non-cursor), PERFORM UNTIL/TIMES/VARYING (loop forms only), ON SIZE ERROR, AT END, and INVALID KEY SHALL be EXACT_MATCH (ratio 1.0).
- REQ-1.3: EXEC CICS (non-RETURN) SHALL produce two independent EXACT_MATCH checks: (a) data-access repository/service call (1:1) producing MISSING_CICS_DATA_CALL if absent, and (b) switch(resp) error handler block (1:1) producing MISSING_CICS_HANDLER if absent. Each maps to a distinct DefectType for prompt builder dispatch.
- REQ-1.4: COMPUTE SHALL be RATIO_BOUNDED with configurable threshold defaulting to >= 0.8.
- REQ-1.5: IF SHALL be RATIO_BOUNDED with configurable threshold defaulting to >= 0.9.
- REQ-1.6: MOVE, DISPLAY, STOP RUN, GOBACK, EXIT, ACCEPT, and PERFORM THRU SHALL be IGNORE. PERFORM THRU executes a range of paragraphs sequentially and maps to sequential method calls -- not a structurally distinct countable node type.
- REQ-1.7: Classification SHALL be driven by IR statement types, not raw COBOL text parsing.

### REQ-2: Java AST Extraction -- Depth-Limited Traversal (Design S6)

- REQ-2.1: The system SHALL use tree-sitter via existing JavaAstService to parse generated Java source files.
- REQ-2.2: Branch counting SHALL use three methods: (a) `_count_branches()` as entry point summing if-chain + switch-case counts from direct children, (b) `_count_if_chain()` recursively walking if/else-if/else chains via the `alternative` field, (c) `_count_switch_cases()` counting `switch_block_statement_group` nodes. A 3-branch if/else-if/else chain SHALL return 3, not 1. A switch with 4 cases SHALL return 4, not 1 (Design S6.1).
- REQ-2.3: Loop counting SHALL count only direct children of method body block (while_statement, for_statement, do_statement, enhanced_for_statement) -- nested loops excluded (Design S6.3).
- REQ-2.4: Repository call counting SHALL be two Python operations: (a) collect repo field names from parse_result.repo_fields(), (b) filter invocations by object_name membership. No dynamic tree-sitter variable injection (Design S6.2).
- REQ-2.5: Error handler counting SHALL detect four patterns: (a) catch_clause within try_statement blocks (empty catch or log-only catch with no rethrow NOT counted), (b) throw_statement as direct child of method body, (c) Optional guard isEmpty()/isPresent() check in if_statement, (d) CICS switch(resp) counted separately via _count_cics_handlers() (Design S6.4).
- REQ-2.6: CICS handler counting SHALL use `_count_cics_handlers()` counting switch statements whose condition is the identifier `resp`. This counts switch(resp) error handler blocks -- NOT CICS service invocations (which are already counted by repository call counting) (Design S6.5).

### REQ-3: Parse Failure Handling (Design S5.1, S10)

- REQ-3.1: If tree-sitter cannot parse the Java file, StructuralCheckResult SHALL set parse_failed=True.
- REQ-3.2: run_semantic_validation() SHALL treat parse_failed=True as PARSE_FAILURE log + skip -- NOT as a pass.
- REQ-3.3: DefectType enum SHALL include PARSE_FAILURE.

### REQ-4: Coverage Computation (Design S3.3)

- REQ-4.1: For EXACT_MATCH types, require java_count >= cobol_count (ratio >= 1.0).
- REQ-4.2: For RATIO_BOUNDED types, require java_count / cobol_count >= configured_threshold.
- REQ-4.3: IGNORE statements SHALL NOT be included in coverage computation.
- REQ-4.4: If cobol_count == 0 for a type, skip it (no division by zero). Zero guard is mandatory — this is the normal path for utility paragraphs, not an edge case.
- REQ-4.5: Produce StructuralDefect record for each failing type with: defect_type, statement_type, cobol_count, java_count, expected_ratio, actual_ratio, source_paragraphs, method_name, missing_items.
- REQ-4.6: Over-generation (java_count > cobol_count for EXACT_MATCH) SHALL NOT be flagged as a defect. Gate D.5 detects under-generation only (Design S3.3).

### REQ-5: PERFORM Inlining Detection (Design S4.3)

- REQ-5.1: If PERFORM target paragraph has > 3 IR statements, flag as MISSING_PERFORM_LOOP immediately (step 0 -- 3-statement limit).
- REQ-5.2: If <= 3 IR statements, search calling Java method AST for specific content signatures.
- REQ-5.3: For MOVE statements, check for specific setter name derived from COBOL target field via camelCase rule (e.g., MOVE WS-FIELD-A TO WS-FIELD-B -> ctx.setWsFieldB(...)). Generic "any setter exists" check SHALL NOT be used.
- REQ-5.4: If all signatures found, classify as perform_inlined (not a defect).
- REQ-5.5: If partially missing, classify as MISSING_PERFORM_CONTENT (distinct from MISSING_PERFORM_LOOP).
- REQ-5.6: Paragraphs containing EXEC CICS commands SHALL never be accepted as inlined, regardless of statement count. Always flag as MISSING_PERFORM_LOOP if method call is absent (Design S4.4).

### REQ-6: Defect Type Separation (Design S4.1)

- REQ-6.1: MISSING_PERFORM_LOOP = loop node completely absent.
- REQ-6.2: MISSING_PERFORM_CONTENT = loop/inlining attempted but content signatures not found.
- REQ-6.3: Each defect type SHALL map to a distinct repair prompt template.
- REQ-6.4: DefectType enum SHALL include: MISSING_BRANCH, MISSING_SQL_CALL, MISSING_PERFORM_LOOP, MISSING_PERFORM_CONTENT, MISSING_ERROR_HANDLER, MISSING_CICS_HANDLER, MISSING_CICS_DATA_CALL, LOW_COMPUTE_RATIO, LOW_IF_RATIO, PARSE_FAILURE.

### REQ-7: SQL Cursor Collapse (Design S3.3, S13 Decision 3)

- REQ-7.1: Detect when multiple COBOL EXEC SQL CURSOR operations (DECLARE, OPEN, FETCH, CLOSE) for the same cursor name map to single Java repository call. All four operations must be present for the same cursor name to qualify for collapse.
- REQ-7.2: Set cursor_collapsed=True and adjust expected ratio accordingly.
- REQ-7.3: Cursor collapse SHALL NOT be flagged as a defect.
- REQ-7.4: Cursor-collapse detection SHALL be applied globally across all programs -- it is a universal Java framework idiom (DECLARE/OPEN/FETCH/CLOSE collapsing to single Spring Data JPA call), not program-specific.
- REQ-7.5: Cursor collapse SHALL only apply when the FETCH loop body contains no statements beyond MOVE assignments. If the FETCH body contains EVALUATE, PERFORM, IF, or EXEC CICS, collapse SHALL NOT apply -- each SQL statement counts independently.

### REQ-8: Verdict Generation (Design S4.2, S5.1)

- REQ-8.1: Per-program verdict: PASS (all checks met), FAIL (one or more shortfalls), or SKIP (no checkable statements or parse failure).
- REQ-8.2: FAIL verdicts SHALL include list of StructuralDefect records.
- REQ-8.3: StructuralCheckResult SHALL include: defects, passed, parse_failed, cursor_collapsed, perform_inlined.

### REQ-9: Correction Loop (Design S3.4, S5.2, S13 Decision 2)

- REQ-9.1: On FAIL, build targeted repair prompt with shortfall details, COBOL IR context, and current Java method source.
- REQ-9.2: Prompt SHALL request addition of ONLY missing structural elements -- not full method regeneration.
- REQ-9.3: Max max_correction_rounds iterations (configurable, default 3).
- REQ-9.4: SHALL NOT re-compile between rounds. Gate C and D Pass 2 catches both Phase 5.5 and correction-round errors (documented limitation).
- REQ-9.5: If parse_failed=True, skip correction loop.
- REQ-9.6: Gate D.5 SHALL track LLM token usage separately (gate_d5_tokens_used vs gate_d_tokens_used). D.5 prompts contain structural diffs and IR context distinct from compilation error prompts -- separate tracking is essential for ROI measurement. Note: Design S13 Open Question 2 asks whether the correction loop should have a separate LLM budget -- if resolved to "no", token tracking still applies for observability but budget enforcement is shared.

### REQ-10: Repair Prompt Design (Design S7)

- REQ-10.1: Branch shortfall: specify missing count, COBOL EVALUATE source, "Do NOT remove existing branches". Use missing_items field for {missing_branch_details} (S7.1).
- REQ-10.2: CICS handler: extract actual resp variable from Java AST. If absent, instruct LLM to declare it (S7.2).
- REQ-10.3: SQL call shortfall: specify repo field name and missing operations. Use missing_items field for {missing_sql_details} (S7.3).
- REQ-10.4: PERFORM loop shortfall: specify paragraph name, condition, statement count (S7.4).
- REQ-10.5: PERFORM content shortfall: list missing content signatures, note <= 3 statement inlining (S7.5).
- REQ-10.6: All prompts SHALL include "Do NOT remove existing code" instruction.
- REQ-10.7: CICS data-access call shortfall: specify missing repository/service method invocation for the CICS command. Distinct from CICS handler prompt (REQ-10.2) — addresses the data-access call, not the switch(resp) block.
- REQ-10.8: All prompts SHALL begin with "Structural validation detected missing business logic" — never reference compilation status (e.g., "the code compiled successfully"). The compilation state is not part of the prompt context (Design S7).

### REQ-11: Pipeline Integration (Design S1.1, S8, S13 Decision 1)

- REQ-11.1: Gate D.5 SHALL run after Gate C and D Pass 1 produces Maven exit 0.
- REQ-11.2: Gate D.5 SHALL run before Phase 5.5 IdiomaticAgent transforms.
- REQ-11.3: Gate C and D Pass 2 SHALL run after both D.5 and Phase 5.5 -- Pass 2 is NOT optional.
- REQ-11.4: Configurable via generation.gate_d5.enabled.
- REQ-11.5: SHALL iterate over service files only -- NOT entity/DTO files. Entity/DTO files are deterministic data structures without procedural business logic; D.5 would generate pure noise.
- REQ-11.6: run_structural_completeness_check() SHALL return Dict[str, StructuralCheckResult] keyed by file path. SHALL NOT aggregate defects across files into a single object (Design S8.2 aggregation bug fix).
- REQ-11.7: Summary statistics (total_defects, programs_passed/failed/skipped, corrections_attempted/succeeded) SHALL be computed from the Dict at the call site for logging only -- NOT passed to the correction loop.
- REQ-11.8: generator.py SHALL call _run_structural_completeness_check() after Maven exit 0, before IdiomaticAgent.
- REQ-11.9: gate_d_integration.py SHALL expose run_structural_completeness_check() iterating service files.
- REQ-11.10: Programs with unresolved structural defects after all correction rounds SHALL be marked NEEDS_REVIEW via _mark_program_needs_review(). This sets ConversionResult.needs_review=True so the wave plan consumer can surface the program for manual inspection (Design S8.1).

### REQ-12: Configuration (Design S9)

- REQ-12.1: compute_ratio threshold configurable, default 0.8.
- REQ-12.2: if_ratio threshold configurable, default 0.9.
- REQ-12.3: max_correction_rounds configurable, default 3.
- REQ-12.4: skip_on_parse_failure configurable, default true.

### REQ-13: Error Handling (Design S10)

- REQ-13.1: Parse failure -> parse_failed=True and SKIP verdict, never false PASS.
- REQ-13.2: LLM timeout -> log warning, stop correction loop, proceed.
- REQ-13.3: Missing IR data -> SKIP verdict with logged warning.
- REQ-13.4: File I/O error during correction write -> halt loop, log error.

### REQ-14: Data Model Completeness (Design S4)

- REQ-14.1: StatementBucket enum: EXACT_MATCH, RATIO_BOUNDED, IGNORE.
- REQ-14.2: Verdict enum: PASS, FAIL, SKIP.
- REQ-14.3: StructuralDefect: defect_type, statement_type, cobol_count, java_count, expected_ratio, actual_ratio, source_paragraphs, method_name, missing_items.
- REQ-14.4: StructuralCheckResult: defects, passed, parse_failed (default False), cursor_collapsed (default False), perform_inlined (default empty).

### REQ-15: Checker Statelessness (Design S2.1)

- REQ-15.1: One StructuralCompletenessChecker instance SHALL correspond to exactly one program and one service Java file.
- REQ-15.2: The checker SHALL be stateless across programs — instantiate fresh per file.
- REQ-15.3: Iteration over service files SHALL happen in gate_d_integration.py, not inside the checker.

### REQ-16: Swallowed Handler Exclusion (Design S6.4)

- REQ-16.1: Empty catch blocks (catch clause with no statements) SHALL NOT be counted as error handlers.
- REQ-16.2: Log-only catch blocks (catch clause containing only a logging call with no rethrow) SHALL NOT be counted as error handlers.
- REQ-16.3: Only catch clauses that contain meaningful error handling (rethrow, recovery logic, or state mutation) SHALL be counted.
