# Implementation Plan: Gate D Sandbox Healing

## Overview

Integrate six sandbox-proven improvements into the production Gate D healing pipeline. All changes target existing files: `deep_agent_models.py` (data models), `gate_d_deep_agent.py` (shared functions + Deep Agent), `gate_d_integration.py` (legacy fallback), and `test_gate_d_deep_agent_properties.py` (property + unit tests). No new files created. All Maven calls go through `docker_maven.py`.

## Tasks

- [x] 1. Add data models and constants to `deep_agent_models.py`
  - [x] 1.1 Add `ErrorFamily` enum, `MECHANICAL_FAMILIES` frozenset, `LLMPhase` enum, `SELECTIVE_LLM_FAMILIES` frozenset, and `FAMILY_PRIORITY` tuple constant
    - Add `ErrorFamily(str, Enum)` with nine values: CONTRACT_MISMATCH, IMPORT_POISON, TYPE_DRIFT, STUB_COLLISION, ARITHMETIC, ANNOTATION, CONSTRUCTOR, SYNTAX, OTHER
    - Add `MECHANICAL_FAMILIES: frozenset` = {SYNTAX, IMPORT_POISON, STUB_COLLISION, ANNOTATION}
    - Add `LLMPhase(str, Enum)` with four values: DETERMINISTIC_ONLY, SELECTIVE_LLM, FINAL_REFACTORING, MANUAL_REVIEW
    - Add `SELECTIVE_LLM_FAMILIES: frozenset` = {TYPE_DRIFT, CONTRACT_MISMATCH, CONSTRUCTOR}
    - Add `FAMILY_PRIORITY: tuple` with the nine families in evaluation order
    - _Requirements: 1.1, 1.2, 1.14, 5.1, 5.2, 5.3, 5.4_

  - [x] 1.2 Add `OscillationTracker` dataclass
    - Fields: `error_fingerprint_history`, `fix_fingerprint_history`, `prev_error_counts` (all `List`), `oscillation_event_count` (int, default 0), `oscillation_events` (List[dict]), `best_snapshot` (Optional[Dict[str, str]]), `best_snapshot_dir` (Optional[Path]), `best_error_count` (int, default 999_999)
    - _Requirements: 4.1, 4.2, 4.3, 4.6, 4.7, 4.9_

  - [x] 1.3 Add `IterationTelemetry` dataclass
    - Fields: `iteration`, `error_count`, `error_families`, `top_family`, `delta`, `fixes_applied`, `error_fingerprint` (str, 12 hex chars), `fix_fingerprint` (str, 12 hex chars), `llm_phase`, `early_return` (bool), `early_return_category` (str)
    - _Requirements: 6.1, 6.2, 6.3_

  - [x] 1.4 Extend `GateDResult` with new fields
    - Add fields with defaults: `oscillation_detected` (bool, False), `oscillation_events` (List[dict]), `rollback_performed` (bool, False), `iteration_telemetry` (List[dict]), `initial_error_count` (int, 0), `final_error_count` (int, 0), `llm_attempts` (int, 0)
    - All new fields have defaults so existing tests constructing `GateDResult` are unaffected
    - _Requirements: 4.13, 6.4_

- [x] 2. Implement shared module-level functions in `gate_d_deep_agent.py`
  - [x] 2.1 Implement `classify_error(message: str) -> str`
    - Pure function, no `self`; coerce non-string input to `str()` before matching
    - Evaluate families in total priority order: CONSTRUCTOR → ARITHMETIC → CONTRACT_MISMATCH → IMPORT_POISON → TYPE_DRIFT → ANNOTATION → STUB_COLLISION → SYNTAX → OTHER; first match wins
    - Case-insensitive matching on the lowercased message (implementation decision: javac/Maven output is consistently lowercase, but real Maven output may capitalise error tokens; lowercasing defensively ensures consistent classification regardless of Maven version)
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 1.10, 1.11, 1.12, 1.13, 1.15_

  - [x] 2.2 Write property tests for `classify_error` (P1, P2, P3, P4)
    - **Property 1: Classifier output is always a valid ErrorFamily** — `st.text()` → verify output ∈ 9 families
    - **Validates: Requirements 1.2**
    - **Property 2: Classifier is deterministic** — `st.text()` → call twice, assert equal
    - **Validates: Requirements 1.15**
    - **Property 3: Classifier respects priority ordering** — generate messages with overlapping family triggers, verify higher-priority family wins
    - **Validates: Requirements 1.1, 1.3–1.13**
    - **Property 4: Mechanical/semantic split derived from family** — `st.text()` → classify → check split against MECHANICAL_FAMILIES
    - **Validates: Requirements 1.14**

  - [x] 2.3 Implement `cluster_errors(errors: List[dict], *, priority_order: tuple = FAMILY_PRIORITY) -> dict`
    - Merge Maven continuation lines (lines starting with whitespace + "symbol:" or "location:") into preceding error message
    - Extract Error_Signature by stripping everything before and including "error:" keyword, then trim whitespace
    - Deduplicate by Error_Signature; count each unique signature once per family
    - Return dict with `total_errors`, `families`, `top_family` (tie-break by priority_order), `sample_errors` (up to 3 per family)
    - Empty input returns `{"total_errors": 0, "families": {}, "top_family": "NONE", "sample_errors": {}}`
    - Handle malformed error dicts (missing "message" key) by treating as `message=""`
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8_

  - [x] 2.4 Write property tests for `cluster_errors` (P5, P6, P7)
    - **Property 5: Error clustering sum invariant** — for any non-empty error list, sum of family counts == total_errors
    - **Validates: Requirements 2.4, 2.8**
    - **Property 6: Error clustering deduplication** — duplicate signatures counted once; total_errors ≤ len(errors)
    - **Validates: Requirements 2.3**
    - **Property 7: Cluster top_family tie-breaking by priority** — equal-count families → higher-priority family wins
    - **Validates: Requirements 2.5**

  - [x] 2.5 Implement `detect_oscillation(tracker, error_fp, fix_fp, error_count, prev_error_count) -> Optional[str]`
    - Evaluate three conditions: two-cycle (needs ≥3 error fingerprints), repeated ineffective fix (needs ≥2 fix fingerprints), stagnation (needs ≥2 error counts)
    - Record at most one oscillation event per call (increment `oscillation_event_count` by 1), but capture all matched condition names in the event's `reasons` list
    - Silently skip conditions with insufficient history
    - Append error_fp and fix_fp to tracker history; append error_count to prev_error_counts
    - _Requirements: 4.1, 4.2, 4.3_

  - [x] 2.6 Write property tests for `detect_oscillation` (P9, P10)
    - **Property 9: Oscillation detection covers all three conditions** — generate trackers with sufficient history for each condition; explicitly test insufficient-history paths (tracker with 1 fingerprint, tracker with 1 error count) return None
    - **Validates: Requirements 4.3**
    - **Property 10: Oscillation halt at threshold 2** — tracker with oscillation_event_count reaching 2 triggers halt eligibility
    - **Validates: Requirements 4.4**

  - [x] 2.7 Implement `snapshot_and_rollback(tracker, project_path, current_error_count) -> bool`
    - If `oscillation_event_count >= 2` and `best_error_count < current_error_count`, restore Java files from best_snapshot (in-memory dict) or best_snapshot_dir (temp dir for >100 files)
    - Return True if rollback performed, False otherwise
    - Handle file write failures: log error, return False
    - _Requirements: 4.4, 4.5, 4.6, 4.7, 4.8, 4.9, 4.10, 4.11, 4.12_

  - [x] 2.8 Write property tests for snapshot/rollback (P11, P12)
    - **Property 11: Best snapshot tracks strict minimum** — snapshot updated only when error count strictly less than best_error_count; equal does not replace
    - **Validates: Requirements 4.6, 4.8**
    - **Property 12: Rollback decision — best < current** — rollback iff best_error_count < current_error_count
    - **Validates: Requirements 4.10, 4.11**

  - [x] 2.9 Implement `get_llm_phase(iteration: int) -> str`
    - Pure function: 1–2 → DETERMINISTIC_ONLY, 3–4 → SELECTIVE_LLM, 5 → FINAL_REFACTORING, >5 → MANUAL_REVIEW
    - Defensive: iteration ≤ 0 → DETERMINISTIC_ONLY
    - _Requirements: 5.1, 5.2, 5.3, 5.4_

  - [x] 2.10 Write property test for `get_llm_phase` (P13)
    - **Property 13: LLM phase mapping** — `st.integers(min_value=1, max_value=20)` → verify correct phase
    - **Validates: Requirements 5.1, 5.2, 5.3, 5.4**

  - [x] 2.11 Write property test for fingerprint confluence (P8)
    - **Property 8: Fingerprint computation is SHA-1 of sorted signatures** — generate error lists, shuffle, assert same fingerprint (confluence)
    - **Validates: Requirements 4.1, 4.2**

- [x] 3. Checkpoint — Shared functions, models, and SSE callback stubs
  - [x] 3.1 Add `sse_callback: Optional[Callable[[str, dict], None]]` parameter to `GateDDeepAgent.__init__`
    - Store as `self.sse_callback`; default `None`
    - Wrap callback invocations in try/except, log exceptions at WARNING level
    - _Requirements: 6.7_

  - [x] 3.2 Add `sse_callback` parameter to `GateDIntegration.__init__` (or pipeline entry)
    - Same pattern as Deep Agent
    - _Requirements: 6.7_

  - Ensure all tests pass after tasks 1–2 and 3.1–3.2 are complete. Ask the user if questions arise.

- [x] 4. Integrate shared functions into `GateDDeepAgent`
  - [x] 4.1 Add initial snapshot capture in `run()` entry point
    - Count Java files under `project_path`; if count > 100, write to `tempfile.mkdtemp()` and set `tracker.best_snapshot_dir`; otherwise read into `tracker.best_snapshot` dict
    - Initialize `OscillationTracker` with `best_error_count=999_999` (sentinel — any real error count is strictly less, so the first non-early-return pass through `_act` step 5 will replace it)
    - Initialize `LLM_Attempt_Ledger` as `dict[str, bool]` on the agent instance
    - Initialize `self._rollback_performed = False`
    - _Requirements: 4.5, 4.6, 4.7_

  - [x] 4.2 Update `_observe` to use `cluster_errors` and compute fingerprints
    - After `compile_module()`, call `cluster_errors()` on the raw error list
    - Store `ErrorCluster` in `state["error_cluster"]`
    - Compute Error_Fingerprint via SHA-1 of sorted error signatures, store in `state["error_fingerprint"]`
    - Use `.get(key, default)` for all new state keys to maintain backward compatibility
    - _Requirements: 2.1, 2.4, 4.1_

  - [x] 4.3 Update `_plan` to use `classify_error` and `get_llm_phase`
    - Replace `_is_mechanical(error)` with `classify_error(error["message"])` + `MECHANICAL_FAMILIES` check
    - Call `get_llm_phase(state["iteration"])` and store `llm_phase` in state
    - For DETERMINISTIC_ONLY: mark all errors as mechanical regardless of family
    - For SELECTIVE_LLM: permit LLM only for TYPE_DRIFT, CONTRACT_MISMATCH, CONSTRUCTOR; consult `LLM_Attempt_Ledger` before permitting
    - For FINAL_REFACTORING: permit full LLM for all remaining errors
    - For MANUAL_REVIEW: flag all errors for manual review, skip LLM
    - _Requirements: 1.14, 5.1, 5.2, 5.3, 5.4, 5.6_

  - [x] 4.4 Update `_act` with healer categories, early return, oscillation, snapshot update, and telemetry
    - Apply changes in this strict order:
      1. Apply healers in Healer_Category order: field_discovery → semantic_logic → root_cause_analysis → post_compilation
      2. After each category: if any fix was structural (line insertion/deletion), recompile via `compile_module()`, set `state["early_return"]=True` and `state["early_return_category"]`, return to observe (steps 3–10 are skipped; snapshot update deferred to next `_observe` → `_act` cycle)
      3. If non-structural: continue to next category
      4. After all categories complete with no early return: recompile once via `compile_module()` to obtain the fresh post-fix error count (this covers both the no-fix case per Req 3 AC 5 and the non-structural-fixes case, which is a superset of AC 5 and subsumes it — no separate AC exists for the non-structural-fixes recompile)
      5. Update `tracker.best_error_count` and `tracker.best_snapshot` if the fresh error count is strictly less than current best
      6. Compute Fix_Fingerprint via SHA-1 of sorted fix signatures, store in `state["fix_fingerprint"]`
      7. Call `detect_oscillation()` with tracker; if `oscillation_event_count >= 2`, call `snapshot_and_rollback()` and store the return value in `self._rollback_performed` for task 4.9 to read
      8. Record LLM attempt results in `LLM_Attempt_Ledger`; if oscillation halt fires mid-act, abandon remaining LLM calls (Req 4.12)
      9. Emit `IterationTelemetry` record; log as structured JSON line at INFO level
      10. If `self.sse_callback` provided, call it with `("gate_d_iteration", telemetry_record)`
    - _act returns normally after rollback; `_should_continue` reads `tracker.oscillation_event_count` directly to decide END (no separate halt flag needed — the tracker is the single source of truth)
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 4.3, 4.4, 4.6, 4.8, 4.12, 5.7, 6.1, 6.2, 6.3, 6.6, 6.7_

  - [x] 4.5 Write property test for structural early return (P15)
    - **Property 15: Structural change triggers early return** — mock healers with/without structural changes; verify early_return flag and category skipping
    - **Validates: Requirements 3.1, 3.3, 3.4, 3.6**

  - [x] 4.6 Write property test for LLM attempt ledger (P14)
    - **Property 14: LLM attempt ledger round-trip** — `st.text()` for hash, `st.booleans()` for outcome; verify ledger[h] == b and skip behavior
    - **Validates: Requirements 5.6, 5.7**

  - [x] 4.7 Update `_should_continue` with oscillation halt condition
    - Add: if `tracker.oscillation_event_count >= 2`, return END
    - `_should_continue` reads `tracker.oscillation_event_count` directly — no separate halt flag; `_act` returns normally after rollback, and `_should_continue` is the sole LangGraph mechanism that terminates the loop
    - Existing conditions (empty errors, halt flag, max iterations, no progress) remain unchanged
    - _Requirements: 4.4_

  - [x] 4.8 Remove `_is_mechanical()` method
    - Delete the method entirely to avoid dead code
    - Verify no remaining references to `_is_mechanical` in the codebase
    - _Requirements: 1.14_

  - [x] 4.9 Populate `GateDResult` at run completion
    - In `run()`, copy fields from `OscillationTracker` and telemetry list into `GateDResult` atomically
    - Set `oscillation_detected = len(tracker.oscillation_events) > 0`
    - Set `rollback_performed` from `self._rollback_performed` (captured in task 4.4 step 7)
    - Log summary line: initial error count, final error count, iterations used, oscillation detected
    - _Requirements: 4.13, 6.4, 6.5_

  - [x] 4.10 Write property tests for telemetry and result (P16, P17, P18)
    - **Property 16: Telemetry record structural invariant** — verify all required fields present and correct types after mock iterations; telemetry list length == iterations_used
    - **Validates: Requirements 6.1, 6.2, 6.3, 6.4**
    - **Property 17: SSE callback receives telemetry** — mock callback, verify invoked once per iteration with event type "gate_d_iteration"
    - **Validates: Requirements 6.7**
    - **Property 18: GateDResult contains oscillation fields** — run agent with oscillation-inducing errors, verify oscillation_detected, oscillation_events, rollback_performed
    - **Validates: Requirements 4.13**

- [x] 5. Checkpoint — Deep Agent integration
  - Ensure all tests pass, ask the user if questions arise.

- [x] 6. Update `GateDIntegration` legacy fallback
  - [x] 6.1 Replace inline classification and clustering with shared functions
    - Import `classify_error`, `cluster_errors`, `detect_oscillation`, `snapshot_and_rollback`, `get_llm_phase` from `gate_d_deep_agent`
    - Replace `_classify_error_family()` calls with `classify_error()`
    - Replace `_cluster_errors()` calls with `cluster_errors()`
    - _Requirements: 7.1, 7.2_

  - [x] 6.2 Replace inline oscillation/snapshot logic with shared functions and capture initial snapshot
    - Initialize `OscillationTracker` in `_run_gate_d_healing_pipeline`
    - Capture initial snapshot immediately after `OscillationTracker` initialisation, before the first call to `_run_healing_iteration()`: count Java files under project_path; if >100 use `best_snapshot_dir`, otherwise `best_snapshot` dict
    - After each `_run_healing_iteration()` call, update `tracker.best_error_count` and `tracker.best_snapshot` if the new error count is strictly less than current best
    - Replace inline oscillation detection with `detect_oscillation()` calls
    - Replace inline snapshot/rollback with `snapshot_and_rollback()` calls
    - _Requirements: 7.3, 4.7, 4.10_

  - [x] 6.3 Add phased LLM escalation via `get_llm_phase()`
    - Call `get_llm_phase(iteration)` to gate LLM invocations per iteration
    - _Requirements: 7.4_

  - [x] 6.4 Emit `IterationTelemetry` records and SSE events
    - Emit same telemetry format as Deep Agent after each iteration
    - Log each `IterationTelemetry` record as structured JSON line at INFO level
    - If `self.sse_callback` provided, call with `("gate_d_iteration", telemetry_record)`
    - Catch SSE callback exceptions at WARNING level; do not halt healing loop
    - _Requirements: 7.6, 6.6, 6.7_

  - [x] 6.5 Remove replaced static methods
    - Delete `_classify_error_family()` static method
    - Delete `_cluster_errors()` static method
    - Inline or remove `_error_fingerprint()` and `_fix_fingerprint()` if fully replaced by `detect_oscillation`
    - Preserve `_run_healing_iteration()` and its existing return-early behavior (Req 3.7)
    - _Requirements: 7.1, 7.2, 7.5_

  - [x] 6.6 Write unit tests verifying legacy integration calls shared functions
    - Use `unittest.mock.patch` to confirm `classify_error`, `cluster_errors`, `detect_oscillation`, `snapshot_and_rollback`, `get_llm_phase` are called by the legacy path
    - _Requirements: 7.1, 7.2, 7.3, 7.4_

- [x] 7. Checkpoint — Legacy integration and backward compatibility
  - Ensure all 95+ existing Gate D tests pass alongside new tests. Ask the user if questions arise.

- [x] 8. Final checkpoint — Full test suite
  - Ensure all tests pass (existing 95+ Gate D tests + all new property and unit tests). Ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP; unmarked property tests (P1–P12, P13, P15) are required for correctness coverage
- Each task references specific requirements for traceability
- All property tests use `hypothesis` with `@settings(max_examples=100)` in `test_gate_d_deep_agent_properties.py`
- No new files created — all changes extend existing modules
- All Maven calls go through `docker_maven.py` (Maven is on Docker, not Windows host)
- `GateDState` TypedDict is NOT modified; new keys are injected as plain dict entries using `.get(key, default)`
- `GateDResult` new fields all have defaults, preserving backward compatibility
- Case-insensitive matching in `classify_error` is an implementation decision (not an AC) — javac output is consistently lowercase but we lowercase defensively for robustness
