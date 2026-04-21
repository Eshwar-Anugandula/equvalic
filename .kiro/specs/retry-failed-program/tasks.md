# Implementation Plan: Retry Failed Program

## Overview

Implement a gate-aware per-program retry capability across three layers: Conversion Engine core modules (strategy selector + orchestrator), API endpoints (conversion engine + analysis engine proxy), and frontend UI (retry button, strategy dropdown, comparison card). Tasks are ordered so each builds on the previous, with property-based tests validating correctness properties from the design.

## Tasks

- [x] 1. Create RetryStrategySelector module
  - [x] 1.1 Implement `RetryStrategy` enum and `StrategySelection` dataclass
    - Create `code-converter-cobol-java/backend_conversion_engine/core/retry_strategy.py`
    - Define `RetryStrategy` enum with values: `FULL_PIPELINE`, `FROM_GATE_B`, `FROM_GATE_B_ENHANCED`, `GATE_E_ONLY`
    - Define `StrategySelection` dataclass with fields: `strategy`, `reason`, `gate_failed`
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.6_

  - [x] 1.2 Implement `select_retry_strategy` function
    - Read `conversion_report.json` from `output_dir` to find the program's `gate_failed` value
    - Map gate failures to strategies: Gate B → `full_pipeline`, Gate C → `from_gate_b`, Gate D → `from_gate_b_enhanced`, Gate E → `gate_e_only`, missing/unknown → `full_pipeline`
    - When `override` is provided, return it directly ignoring auto-detection
    - Validate override is a valid strategy name
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6_

  - [x] 1.3 Implement `load_before_snapshot` function
    - Read `conversion_report.json` and `semantic_equivalence_report.json` from `output_dir`
    - Extract pre-retry metrics: `gate_failed`, `compilation_error_count`, `semantic_coverage_pct`, `test_pass_count`
    - Return dict with `before` snapshot; gracefully handle missing files
    - _Requirements: 7.1_

  - [ ]* 1.4 Write property tests for RetryStrategySelector
    - [ ]* 1.4.1 Property 1: Strategy auto-detection maps gate_failed to correct strategy
      - **Property 1: Strategy auto-detection mapping**
      - Generate random `gate_failed` values (valid gate names, None, unknown strings, empty string)
      - Verify the returned strategy matches the defined mapping table
      - **Validates: Requirements 1.1, 1.2, 1.3, 1.4, 1.6**
    - [ ]* 1.4.2 Property 2: Strategy override always takes precedence
      - **Property 2: Strategy override precedence**
      - Generate random (gate_failed, override) pairs where override is a valid strategy
      - Verify the returned strategy always equals the override regardless of gate_failed
      - **Validates: Requirements 1.5**

- [x] 2. Create RetryOrchestrator module
  - [x] 2.1 Implement `RetryResult` dataclass and `RetryOrchestrator.__init__`
    - Create `code-converter-cobol-java/backend_conversion_engine/core/retry_orchestrator.py`
    - Define `RetryResult` dataclass with fields: `success`, `program_name`, `strategy_used`, `gate_results`, `compilation_status`, `error_count_before`, `error_count_after`, `errors`, `comparison`
    - Initialize orchestrator with `wave_plan_path`, `artifacts_base_dir`, `output_dir`, `config_path`, `project_id`
    - _Requirements: 2.5_

  - [x] 2.2 Implement wave plan helpers (locked read/write, status check, history append)
    - Reuse `FileLock` pattern from `WavePlanConsumer` for locked reads and writes
    - Implement `_check_program_status` to reject IN_FLIGHT/IN_PROGRESS programs
    - Implement `_set_program_status` to update status with locked write
    - Implement `_append_retry_history` to add retry entry to `conversion_statuses[program].history`
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 7.3_

  - [x] 2.3 Implement `execute_retry` method — full lifecycle
    - Validate frozen marker exists (raise 409 if missing)
    - Check program not IN_FLIGHT (raise 409 if concurrent)
    - Capture before snapshot via `load_before_snapshot`
    - Select strategy via `select_retry_strategy`
    - Set status to IN_FLIGHT (locked)
    - Emit `retry_start` SSE event
    - For `from_gate_b_enhanced`: load `gate_d_feedback.json` and pre-populate `IntraRunLearningCache`
    - For strategies including Gate B: load `gate_d_feedback.json` if present
    - Call `run_conversion` scoped to single program with `consolidated_architecture`
    - Never call `run_shared_module_generation` (Phase A skipped)
    - Capture after snapshot
    - Update wave plan status to CONVERTED or FAILED (locked)
    - Append retry history entry
    - Emit `retry_complete` SSE event
    - Return `RetryResult` with comparison
    - _Requirements: 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 5.1, 5.2, 5.3, 5.4, 6.1, 6.2, 6.3, 7.1, 7.3, 8.1, 8.2, 8.3, 8.4_

  - [ ]* 2.4 Write property tests for RetryOrchestrator
    - [ ]* 2.4.1 Property 3: RetryResult contains all required fields
      - **Property 3: RetryResult field completeness**
      - Generate random retry outcomes, verify all required fields present and correctly typed
      - **Validates: Requirements 2.5**
    - [ ]* 2.4.2 Property 6: Concurrency guard rejects in-flight programs
      - **Property 6: Concurrency guard**
      - Generate wave plans with IN_FLIGHT/IN_PROGRESS programs, verify rejection
      - **Validates: Requirements 8.1**
    - [ ]* 2.4.3 Property 7: Status transitions to IN_FLIGHT before pipeline execution
      - **Property 7: IN_FLIGHT transition**
      - Generate wave plans with FAILED programs, verify IN_FLIGHT set before pipeline
      - **Validates: Requirements 8.2**
    - [ ]* 2.4.4 Property 10: Phase A (shared module generation) is never invoked during retry
      - **Property 10: Phase A never called**
      - Generate random retry scenarios, verify `run_shared_module_generation` not invoked
      - **Validates: Requirements 5.1**

- [ ] 3. Checkpoint — Ensure core modules work
  - Ensure all tests pass, ask the user if questions arise.

- [x] 4. Add Conversion Engine API endpoint
  - [x] 4.1 Add `POST /retry-program` endpoint to `app.py`
    - Modify `code-converter-cobol-java/backend_conversion_engine/api/app.py`
    - Define `RetryProgramRequest` Pydantic model with fields: `program_name`, `wave_plan_path`, `artifacts_base_dir`, `output_dir`, `config_path`, `strategy`, `project_id`
    - Implement endpoint that instantiates `RetryOrchestrator` and calls `execute_retry`
    - Run in background thread via `asyncio.to_thread` (same pattern as `_run_job`)
    - Return `RetryResult` as JSON; map orchestrator exceptions to HTTP 409/404/422/500
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7_

  - [ ]* 4.2 Write unit tests for retry endpoint
    - Test valid payload returns 200 with RetryResult shape
    - Test missing frozen marker returns 409
    - Test IN_FLIGHT program returns 409
    - Test invalid strategy returns 422
    - _Requirements: 2.1, 2.2, 2.3, 8.1_

- [x] 5. Add Analysis Engine proxy and client method
  - [x] 5.1 Add `retry_program` method to `ConversionEngineClient`
    - Modify `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/services/conversion_engine_client.py`
    - Implement `async def retry_program(...)` that POSTs JSON to `{base_url}/retry-program`
    - Handle connection errors, timeouts, and HTTP status errors (same pattern as existing methods)
    - _Requirements: 3.3, 3.7_

  - [x] 5.2 Add `POST /{project_id}/retry-program` proxy endpoint
    - Modify `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/api/routers/cobol_conversion_modular.py`
    - Define `RetryProgramProxyRequest` Pydantic model with `program_name` and optional `strategy`
    - Resolve `wave_plan_path`, `artifacts_base_dir`, `output_dir` from project registry and `conversion_output_pointer.json`
    - Forward to conversion engine via `ConversionEngineClient.retry_program`
    - On success, re-run `ConversionStatusService.enrich_with_conversion_health_card` to refresh diagnostics
    - Return result augmented with `diagnostics_updated` boolean
    - Return 404 for unknown project, 502 for unreachable conversion engine
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7_

  - [ ]* 5.3 Write unit tests for proxy endpoint
    - Test path resolution from project registry
    - Test 404 for unknown project
    - Test 502 when conversion engine unreachable
    - _Requirements: 3.2, 3.6, 3.7_

- [ ] 6. Checkpoint — Ensure backend integration works end-to-end
  - Ensure all tests pass, ask the user if questions arise.

- [x] 7. Add frontend retry UI
  - [x] 7.1 Add retry button and strategy dropdown to diagnostic detail panel
    - Modify `Code_converter_analysis/c2j_analysis_engine/Frontend2/conversion-status.js`
    - Implement `renderRetryButton(file, diagnostics)` — renders button with auto-detected strategy label from `diagnostics.gate_failed`; includes dropdown for strategy override with all 4 options
    - Call `renderRetryButton` from `renderDiagnosticView` or `showFileDetail` for files with status `failed` or `partial`
    - _Requirements: 4.1, 4.2, 4.7_

  - [x] 7.2 Implement retry request handler and UI state management
    - Implement `handleRetryClick(programName, strategy)` — sends POST to `/api/v1/cobol/{project_id}/retry-program`, disables button, shows spinner with "Retrying..." text
    - On success: update file status badge, refresh diagnostic data in detail panel, show success toast
    - On failure: re-enable button, update diagnostic data with new errors, show error toast
    - Implement `showToast(message, type)` for success/error notifications
    - _Requirements: 4.3, 4.4, 4.5, 4.6_

  - [x] 7.3 Implement before/after comparison card
    - Implement `renderComparisonCard(comparison)` — renders delta card showing before/after for: gate_failed, compilation_error_count, semantic_coverage_pct, test_pass_count
    - Display deltas with directional indicators (e.g. "Errors: 12 → 3 ↓", "Coverage: 45% → 78% ↑")
    - Insert comparison card into detail panel after successful retry
    - _Requirements: 7.1, 7.2_

  - [x] 7.4 Add CSS styles for retry UI components
    - Modify `Code_converter_analysis/c2j_analysis_engine/Frontend2/conversion-status.html`
    - Add styles for: retry button (`.retry-btn`), strategy dropdown (`.retry-strategy-dropdown`), spinner (`.retry-spinner`), comparison card (`.retry-comparison-card`), toast notifications (`.toast`)
    - _Requirements: 4.1, 4.4, 7.2_

- [x] 8. Add remaining property tests for wave plan and comparison
  - [ ]* 8.1 Property 4: Wave plan status reflects retry outcome
    - **Property 4: Wave plan status after retry**
    - Generate random wave plans with FAILED program, simulate success/failure outcomes
    - Verify status is CONVERTED on success, FAILED on failure, persisted via locked write
    - **Validates: Requirements 2.6, 8.3**
  - [ ]* 8.2 Property 5: Retry history entry records action and strategy
    - **Property 5: History entry correctness**
    - Generate random retries, verify history entry appended with `action="retry"` and correct `strategy`
    - **Validates: Requirements 7.3**
  - [ ]* 8.3 Property 8: Comparison object contains valid before/after snapshots
    - **Property 8: Comparison snapshot validity**
    - Generate random before/after metrics, verify comparison structure has correct fields and types
    - **Validates: Requirements 7.1**
  - [ ]* 8.4 Property 9: IntraRunLearningCache pre-populated from prior compilation errors
    - **Property 9: Cache pre-population**
    - Generate random compilation error lists, verify cache entries created for `from_gate_b_enhanced` strategy
    - **Validates: Requirements 6.2**

- [ ] 9. Final checkpoint — Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Property tests validate universal correctness properties from the design document
- Unit tests validate specific examples and edge cases
- The implementation language is Python for backend, JavaScript for frontend (matching existing codebase)
