# Requirements Document

## Introduction

The Gate D deep agent (`gate_d_deep_agent.py`) currently uses a binary mechanical/semantic error classification via `_is_mechanical()` and applies all planned fixes in a single `_act()` pass. The sandbox codebase (`code-converter-cobol-java-re-sandbox/`) has proven six improvements that increase fix accuracy, reduce token burn, and prevent the "stale line number" bug. This spec integrates those improvements into the deep agent (preferred path) and the legacy `GateDIntegration` fallback, without introducing new files unless absolutely necessary.

## Glossary

- **Deep_Agent**: The `GateDDeepAgent` class in `gate_d_deep_agent.py` that runs the LangGraph observe→plan→act loop for compilation error healing.
- **Legacy_Integration**: The `GateDIntegration` class in `gate_d_integration.py` that serves as the fallback healing pipeline.
- **Error_Family**: One of nine root-cause categories: CONTRACT_MISMATCH, IMPORT_POISON, TYPE_DRIFT, STUB_COLLISION, ARITHMETIC, ANNOTATION, CONSTRUCTOR, SYNTAX, OTHER.
- **Error_Classifier**: A function that maps a javac error message string to exactly one Error_Family.
- **Error_Cluster**: A summary dict containing `total_errors`, `families` (counts per Error_Family), `top_family`, and `sample_errors` (up to 3 sample messages per family).
- **Error_Signature**: The error message text remaining after stripping the file path and line number prefix (everything before and including the "error:" keyword). Used as the deduplication key for error clustering.
- **Structural_Change**: A fix that inserts or deletes lines in a Java source file, shifting subsequent line numbers.
- **Error_Fingerprint**: A SHA-1 hash of the sorted error signatures for the current error set, used to detect oscillation.
- **Fix_Fingerprint**: A SHA-1 hash of the sorted fix descriptions applied in a single iteration.
- **Oscillation**: A state where the healing loop alternates between two error sets (A→B→A) or applies the same fixes repeatedly without reducing error count.
- **Best_Snapshot**: A copy of all Java file contents at the iteration with the fewest compilation errors seen so far.
- **LLM_Phase**: One of four escalation tiers controlling when LLM calls are permitted: DETERMINISTIC_ONLY (iterations 1–2), SELECTIVE_LLM (iterations 3–4), FINAL_REFACTORING (iteration 5), MANUAL_REVIEW (beyond 5).
- **Iteration_Telemetry**: A per-iteration record of error_count, error_families, top_family, delta, and fixes_applied.
- **Healer_Category**: A group of related fix strategies (e.g., field discovery, semantic logic, root cause analysis, post-compilation) applied as a unit within a single iteration.
- **LLM_Attempt_Hash**: A SHA-1 hash of a single error's Error_Signature. Used to track whether the LLM has previously attempted to fix a specific error.
- **LLM_Attempt_Ledger**: A dict mapping LLM_Attempt_Hash to a bool indicating whether the LLM attempt reduced the error count. Persisted across iterations within a single healing run.

## Requirements

### Requirement 1: 9-Family Error Classifier

**User Story:** As a Gate D developer, I want compilation errors classified into nine root-cause families, so that the planner routes each error to the correct healer on the first attempt instead of relying on a binary mechanical/semantic split.

#### Acceptance Criteria

1. THE Error_Classifier SHALL evaluate families in the following total priority order: CONSTRUCTOR → ARITHMETIC → CONTRACT_MISMATCH → IMPORT_POISON → TYPE_DRIFT → ANNOTATION → STUB_COLLISION → SYNTAX → OTHER. The first matching family wins; no further families are evaluated.
2. THE Error_Classifier SHALL classify a javac error message into exactly one of the nine Error_Family values: CONTRACT_MISMATCH, IMPORT_POISON, TYPE_DRIFT, STUB_COLLISION, ARITHMETIC, ANNOTATION, CONSTRUCTOR, SYNTAX, OTHER.
3. WHEN the error message contains "constructor" and ("cannot be applied" or "argument lists differ"), THE Error_Classifier SHALL return CONSTRUCTOR.
4. WHEN the error message contains "cobolmath", THE Error_Classifier SHALL return ARITHMETIC.
5. WHEN the error message contains "cannot find symbol" and ("method" or "variable"), THE Error_Classifier SHALL return CONTRACT_MISMATCH.
6. WHEN the error message contains "cannot be applied to given types" and does not match CONSTRUCTOR or ARITHMETIC, THE Error_Classifier SHALL return CONTRACT_MISMATCH.
7. WHEN the error message contains "cannot find symbol" and "class", THE Error_Classifier SHALL return IMPORT_POISON.
8. WHEN the error message contains "package" and "does not exist", THE Error_Classifier SHALL return IMPORT_POISON.
9. WHEN the error message contains "incompatible types" or "cannot be converted" or "possible lossy conversion", THE Error_Classifier SHALL return TYPE_DRIFT.
10. WHEN the error message contains "annotation" or "@override" or "method does not override", THE Error_Classifier SHALL return ANNOTATION.
11. WHEN the error message contains "is already defined" or "duplicate", THE Error_Classifier SHALL return STUB_COLLISION.
12. WHEN the error message matches punctuation-anchored syntax tokens ("';' expected", "'(' expected", "')' expected", "illegal start", "reached end of file", "unclosed", "not a statement"), THE Error_Classifier SHALL return SYNTAX.
13. WHEN the error message matches no other family, THE Error_Classifier SHALL return OTHER.
14. THE Deep_Agent SHALL replace the binary `_is_mechanical()` method with a call to the Error_Classifier, treating SYNTAX, IMPORT_POISON, STUB_COLLISION, and ANNOTATION families as mechanical and all others as semantic.
15. FOR ALL valid error message strings, classifying the same message twice SHALL produce the same Error_Family (deterministic, pure function).

### Requirement 2: Error Clustering with Deduplication

**User Story:** As a Gate D developer, I want compilation errors clustered by root-cause family with deduplication, so that the planner can prioritize the dominant error family and avoid wasting iterations on duplicate errors.

#### Acceptance Criteria

1. THE Deep_Agent SHALL parse Maven multi-line error output, merging continuation lines into the primary error message before classification. Continuation lines are defined as lines beginning with whitespace followed by "symbol:" or "location:"; each such line SHALL be appended (parenthesized) to the preceding error message.
2. THE Deep_Agent SHALL extract an Error_Signature from each raw javac error line by stripping everything before and including the "error:" keyword, then trimming leading whitespace.
3. THE Deep_Agent SHALL deduplicate errors by Error_Signature so that identical signatures are counted once per family, regardless of differing file paths or line numbers.
4. THE Deep_Agent SHALL produce an Error_Cluster containing total_errors (int), families (dict mapping Error_Family to count), top_family (the Error_Family with the highest count), and sample_errors (dict mapping Error_Family to up to 3 truncated sample messages).
5. WHEN two or more families share the highest count, THE Deep_Agent SHALL select the family with the higher priority in the Req 1 AC 1 evaluation ordering as top_family.
6. WHEN the planner receives an Error_Cluster, THE Deep_Agent SHALL process errors from the top_family first.
7. WHEN the error list is empty, THE Deep_Agent SHALL return an Error_Cluster with total_errors=0, families={}, top_family="NONE", and sample_errors={}.
8. FOR ALL non-empty error lists, the sum of all family counts in the Error_Cluster SHALL equal total_errors.

### Requirement 3: Return-Early-on-Structural-Change

**User Story:** As a Gate D developer, I want the act phase to return early and recompile after any structural change, so that subsequent healers operate on fresh line numbers instead of stale offsets.

#### Acceptance Criteria

1. WHEN a healer in the act phase applies a Structural_Change (line insertion or deletion), THE Deep_Agent SHALL immediately recompile the module and return to the observe phase with the refreshed error list.
2. THE Deep_Agent SHALL apply healers in Healer_Category order: field discovery, semantic logic, root cause analysis, post-compilation.
3. WHEN a Healer_Category produces at least one Structural_Change, THE Deep_Agent SHALL skip all subsequent Healer_Category groups for that iteration.
4. WHEN a Healer_Category produces only non-structural fixes (e.g., import additions, annotation corrections), THE Deep_Agent SHALL continue to the next Healer_Category within the same iteration.
5. WHEN no Healer_Category produces any fix in an iteration, THE Deep_Agent SHALL recompile once to confirm the current error state.
6. THE Deep_Agent SHALL record whether an early return occurred and the Healer_Category that triggered the early return in the iteration result.
7. THE Legacy_Integration SHALL maintain the existing return-early behavior in `_run_healing_iteration()`.

### Requirement 4: Oscillation Detection and Best-Snapshot Rollback

**User Story:** As a Gate D developer, I want the healing loop to detect oscillation and rollback to the best-known snapshot, so that the loop does not cycle indefinitely between two error states or degrade the codebase.

#### Acceptance Criteria

1. THE Deep_Agent SHALL compute an Error_Fingerprint (SHA-1 of sorted error signatures) after each iteration.
2. THE Deep_Agent SHALL compute a Fix_Fingerprint (SHA-1 of sorted fix descriptions) after each iteration.
3. AFTER each iteration, THE Deep_Agent SHALL evaluate the following three oscillation conditions and record at most one oscillation event per iteration, even if multiple conditions are true simultaneously:
    a. Two-cycle pattern: the Error_Fingerprint at position N equals the fingerprint at position N-2 and differs from position N-1.
    b. Repeated ineffective fix: the Fix_Fingerprint is identical to the previous iteration's Fix_Fingerprint and the error count did not decrease.
    c. Stagnation: the error count did not decrease for two consecutive iterations (regardless of fingerprint changes).
4. WHEN the cumulative oscillation event count reaches 2, THE Deep_Agent SHALL halt the healing loop.
5. THE Deep_Agent SHALL capture the initial Best_Snapshot from the current file state immediately before the first healing iteration begins.
6. THE Deep_Agent SHALL track the Best_Snapshot (file contents at the iteration with the fewest errors).
7. THE Deep_Agent SHALL store the Best_Snapshot as an in-memory dict mapping file path (str) to file content (str).
8. THE Deep_Agent SHALL update the Best_Snapshot only when the current error count is strictly less than the previous best error count; an equal error count SHALL NOT replace the existing Best_Snapshot.
9. WHERE the project contains more than 100 Java files, THE Deep_Agent MAY write the Best_Snapshot to a temporary directory instead of holding the snapshot in memory.
10. WHEN the healing loop halts due to oscillation and the Best_Snapshot has fewer errors than the current state, THE Deep_Agent SHALL restore all Java files from the Best_Snapshot.
11. WHEN the healing loop halts due to oscillation and the Best_Snapshot has equal or more errors than the current state, THE Deep_Agent SHALL retain the current file state.
12. WHEN the oscillation halt condition is triggered, THE Deep_Agent SHALL discard any LLM fix results that have not yet been applied to source files and proceed directly to the Best_Snapshot rollback check.
13. THE Deep_Agent SHALL record oscillation_detected (bool), oscillation_events (list), and rollback_performed (bool) in the GateDResult.

### Requirement 5: Phased LLM Escalation

**User Story:** As a Gate D developer, I want LLM invocations gated by iteration phase, so that deterministic fixes are attempted first and token consumption is minimized.

#### Acceptance Criteria

1. WHILE the iteration is 1 or 2, THE Deep_Agent SHALL use deterministic healers only and skip all LLM calls.
2. WHILE the iteration is 3 or 4, THE Deep_Agent SHALL invoke LLM only for errors classified as TYPE_DRIFT, CONTRACT_MISMATCH, or CONSTRUCTOR.
3. WHEN the iteration is 5, THE Deep_Agent SHALL permit full LLM refactoring for all remaining errors.
4. WHEN the iteration exceeds 5, THE Deep_Agent SHALL flag all remaining errors for manual review and skip LLM calls.
5. THE Deep_Agent SHALL expose the current LLM_Phase (DETERMINISTIC_ONLY, SELECTIVE_LLM, FINAL_REFACTORING, MANUAL_REVIEW) in the iteration telemetry.
6. WHEN the Deep_Agent determines an error qualifies for LLM in the SELECTIVE_LLM phase, THE Deep_Agent SHALL compute the LLM_Attempt_Hash for that error's Error_Signature and consult the LLM_Attempt_Ledger; if the ledger indicates a previous attempt for that hash did not reduce the error count, THE Deep_Agent SHALL skip the LLM call for that error.
7. AFTER each LLM call in the SELECTIVE_LLM or FINAL_REFACTORING phase, THE Deep_Agent SHALL record the LLM_Attempt_Hash and whether the subsequent recompilation produced fewer errors than before the call into the LLM_Attempt_Ledger.

### Requirement 6: Per-Iteration Telemetry

**User Story:** As a Gate D developer, I want structured telemetry emitted after each healing iteration, so that I can debug healing loop behavior and measure performance.

#### Acceptance Criteria

1. THE Deep_Agent SHALL emit an Iteration_Telemetry record after each healing iteration containing: iteration (int), error_count (int), error_families (dict), top_family (str), delta (int, previous error count minus current), and fixes_applied (int). fixes_applied SHALL equal the total number of fixes applied in the iteration up to and including the fix that triggered early return, if any.
2. THE Deep_Agent SHALL include the Error_Fingerprint (first 12 hex characters) and Fix_Fingerprint (first 12 hex characters) in each Iteration_Telemetry record.
3. THE Deep_Agent SHALL include the current LLM_Phase in each Iteration_Telemetry record.
4. THE Deep_Agent SHALL store the complete list of Iteration_Telemetry records in the GateDResult.
5. WHEN the healing loop completes, THE Deep_Agent SHALL log a summary line containing the initial error count, final error count, iterations used, and whether oscillation was detected.
6. THE Deep_Agent SHALL log each Iteration_Telemetry record as a structured JSON line at INFO level.
7. WHEN an SSE callback is provided, THE Deep_Agent SHALL emit each Iteration_Telemetry record as an SSE event with event type "gate_d_iteration".


### Requirement 7: Legacy Integration Parity

**User Story:** As a Gate D developer, I want the legacy GateDIntegration fallback to use the same 9-family classifier, error clustering, oscillation detection, and phased LLM escalation as the deep agent, so that both paths produce consistent healing behavior.

#### Acceptance Criteria

1. THE Legacy_Integration SHALL call the module-level `classify_error()` function directly rather than re-implementing classification logic.
2. THE Legacy_Integration SHALL call the module-level `cluster_errors()` function directly rather than re-implementing clustering logic.
3. THE Legacy_Integration SHALL call the shared module-level `detect_oscillation()` function and `snapshot_and_rollback()` function directly rather than re-implementing oscillation detection or best-snapshot rollback logic.
4. THE Legacy_Integration SHALL call the shared module-level `get_llm_phase()` function directly rather than re-implementing phased LLM escalation logic.
5. THE Legacy_Integration SHALL maintain the existing return-early behavior in `_run_healing_iteration()`.
6. THE Legacy_Integration SHALL emit the same Iteration_Telemetry records as the Deep_Agent.
