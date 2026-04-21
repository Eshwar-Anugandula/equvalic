# Tasks

## Task 1: Create ErrorCollapser Module
- [x] 1.1 Create `core/error_collapser.py` with `ErrorGroup` and `CollapseSummary` dataclasses
- [x] 1.2 Implement `ErrorCollapser._extract_root_symbol()` — parse "cannot find symbol" (extract symbol name) and "package does not exist" (extract package name); return SHA-1 fallback for unrecognizable messages
- [x] 1.3 Implement `ErrorCollapser.collapse()` — group errors by root symbol, designate first as primary, sort groups by derivative count descending, return empty list for empty input
- [x] 1.4 Implement `ErrorCollapser.summary()` — produce `CollapseSummary` with original_count, collapsed_count, and root_symbols dict
- [x] 1.5 Write unit tests for ErrorCollapser: empty input, unrecognizable errors get singleton groups, known javac message formats
- [x] 1.6 [PBT] Write property test: Collapse Round-Trip — for any list of error dicts, collapse then flatten all primary+derivative errors equals original set (Property 1, min 100 iterations)
- [x] 1.7 [PBT] Write property test: Collapse Structural Invariants — same-symbol errors in same group, primary is first by original order, groups sorted by derivative count desc, summary counts consistent (Property 2, min 100 iterations)
- [x] 1.8 [PBT] Write property test: Root Symbol Extraction — for any generated symbol/package name embedded in javac message format, _extract_root_symbol returns the correct name (Property 3, min 100 iterations)

## Task 2: Integrate ErrorCollapser into Gate D Deep Agent
- [x] 2.1 Modify `GateDDeepAgent._observe()` in `core/gate_d_deep_agent.py` — after `compile_module()`, call `ErrorCollapser.collapse()` on raw errors, store `error_groups` in state
- [x] 2.2 Add collapse ratio logging: `"Collapsed %d errors into %d root causes"` when groups < errors
- [x] 2.3 Write integration test: mock ErrorCollapser, verify `_observe` calls `collapse()` and logs ratio

## Task 3: Add Auto-Rollback on Regression to RetryOrchestrator
- [x] 3.1 Add `auto_rolled_back: bool = False` and `rollback_reason: Optional[str] = None` fields to `RetryResult` dataclass in `core/retry_orchestrator.py`; update `to_dict()` to include them
- [x] 3.2 Capture `pre_retry_status` from wave plan before setting IN_FLIGHT in `execute_retry()`
- [x] 3.3 After regression detection (step 12), add auto-rollback logic: if `err_after > err_before` and `err_before > 0` and `snapshot_id` exists, call `snapshot_mgr.restore_snapshot()`, set `auto_rolled_back=True`, populate `rollback_reason`, restore wave plan status to `pre_retry_status`
- [x] 3.4 Add error handling: if `restore_snapshot()` raises, log error, set `auto_rolled_back=False`, keep `regression_detected=True`
- [x] 3.5 Write unit tests: RetryResult has new fields with correct defaults; auto-rollback logs warning; restore_snapshot failure is handled gracefully
- [x] 3.6 [PBT] Write property test: Auto-Rollback Correctness — for any (before, after) error count pair, rollback occurs iff after > before and before > 0 (Property 4, min 100 iterations)

## Task 4: Add Error Scope Guard to Retry Strategy
- [x] 4.1 Modify `load_before_snapshot()` in `core/retry_strategy.py` — after building `type_counts`, classify `error_scope` as "class_level", "method_local", or "none" based on Error_Family distribution; add `error_scope` to returned snapshot dict
- [x] 4.2 Modify `_write_method_scope_file()` in `core/retry_orchestrator.py` — read `error_scope` from before-snapshot; if "class_level", set `failed_methods=[]` and `scope="class_level"`; if "method_local", populate `failed_methods` normally and set `scope="method_local"`
- [x] 4.3 Write unit test: empty error set → scope "none"
- [x] 4.4 [PBT] Write property test: Error Scope Classification — for any set of errors with known families, scope matches the classification rules (Property 5, min 100 iterations)
- [x] 4.5 [PBT] Write property test: Method Scope File Content — for any scope value and failed methods list, written JSON matches the scope rules (Property 6, min 100 iterations)

## Task 5: Implement Fix-Rate Stop Conditions
- [x] 5.1 Add `_get_fix_rate_history()` method to `RetryOrchestrator` — read fix_rate values from wave plan retry history entries for a program
- [x] 5.2 Modify `_append_retry_history()` — include `fix_rate` field computed as `max(0, (err_before - err_after) / err_before)` when `err_before > 0`, else `0.0`
- [x] 5.3 Rewrite `_check_diminishing_returns()` — use fix-rate history: raise `DiminishingReturnsWarning` when last 2 fix rates are both < 10%; skip check if fewer than 2 entries
- [x] 5.4 Write unit tests: fix rate computation with known values; fewer than 2 retries skips check
- [x] 5.5 [PBT] Write property test: Fix-Rate Stop Condition — for any sequence of fix rates, warning raised iff last two are both < 0.10 (Property 7, min 100 iterations)
