# Implementation Plan: Retry Snapshot & Rollback

## Overview

Implement a disk-based snapshot-and-rollback mechanism for the per-program retry flow. Work proceeds bottom-up: core SnapshotManager → RetryOrchestrator integration → Conversion Engine endpoints → Analysis Engine proxy → Frontend controls.

## Tasks

- [x] 1. Implement SnapshotManager core module
  - [x] 1.1 Create `core/snapshot_manager.py` with `SnapshotNotFoundError` and `SnapshotManager` class
    - Implement `__init__(self, output_dir: Path, retention_limit: int = 3)` reading `SNAPSHOT_RETENTION_LIMIT` env var
    - Implement `_snapshots_dir()`, `_module_dir()` private path helpers using `pathlib.Path`
    - Implement `_write_manifest()` and `_read_manifest()` for `snapshot_manifest.json` I/O
    - Implement `_copy_reports()` and `_restore_reports()` for report file copying
    - Implement `_set_active_flag()` to update `is_active` across all manifests for a program
    - _Requirements: 1.1, 1.2, 1.3, 1.5, 2.3, 3.3_

  - [x] 1.2 Implement `create_snapshot()` method
    - Use `shutil.copytree` with `dirs_exist_ok=True` to copy `{PROGRAM}-module/` into `.snapshots/{program_name}/{snapshot_id}/module/`
    - Copy conversion reports into `reports/` subdirectory via `_copy_reports()`
    - Write `snapshot_manifest.json` with all required fields from `before_metrics`
    - Return `None` with logged warning if module directory does not exist
    - _Requirements: 1.1, 1.2, 1.3, 1.4_

  - [x] 1.3 Implement `_prune_snapshots()` and call it from `create_snapshot()`
    - Sort existing snapshots by `created_at` from manifest (missing manifest = oldest)
    - Delete oldest directories exceeding retention limit
    - _Requirements: 2.1, 2.2, 2.4_

  - [x] 1.4 Implement `restore_snapshot()` method
    - Create a snapshot of the current (regressed) state before restoring
    - Copy snapshot `module/` back to live `{PROGRAM}-module/` location
    - Restore `reports/` contents back to output directory
    - Update `is_active` flags via `_set_active_flag()`
    - Raise `SnapshotNotFoundError` if snapshot_id not found
    - Default to most recent snapshot when `snapshot_id` is None
    - _Requirements: 3.1, 3.2, 3.3, 3.5, 3.6_

  - [x] 1.5 Implement `list_snapshots()` and `get_latest_snapshot_id()` methods
    - Read manifests from all snapshot directories for a program
    - Return sorted list (newest first by `created_at`)
    - Return empty list if no snapshots exist
    - _Requirements: 6.1, 6.2, 6.3, 6.5_

  - [ ]* 1.6 Write property test: Snapshot creation completeness (Property 1)
    - **Property 1: Snapshot creation completeness (round-trip)**
    - Generate random file trees and report contents with Hypothesis, create snapshot, verify exact copy + valid manifest fields
    - **Validates: Requirements 1.1, 1.2, 1.3**

  - [ ]* 1.7 Write property test: Retention limit enforcement (Property 2)
    - **Property 2: Retention limit enforcement**
    - Generate random retention limits (1–10) and create 2× limit snapshots, verify exactly limit remain and they are the newest
    - **Validates: Requirements 2.1, 2.2**

  - [ ]* 1.8 Write property test: Rollback round-trip (Property 3)
    - **Property 3: Rollback round-trip**
    - Generate random file trees, snapshot, mutate files randomly, restore, verify byte-for-byte match with original
    - **Validates: Requirements 3.1, 3.2, 3.6**

  - [ ]* 1.9 Write property test: Active snapshot invariant (Property 4)
    - **Property 4: Active snapshot invariant**
    - Generate 1–5 snapshots, restore to a random one, verify exactly one `is_active=true` across all manifests
    - **Validates: Requirements 3.3**

  - [ ]* 1.10 Write property test: Snapshot listing sort order (Property 5)
    - **Property 5: Snapshot listing sort order**
    - Generate N snapshots with random timestamps, call `list_snapshots`, verify descending sort and field completeness
    - **Validates: Requirements 6.1, 6.2, 6.3**

- [x] 2. Checkpoint — Ensure SnapshotManager tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 3. Integrate SnapshotManager into RetryOrchestrator
  - [x] 3.1 Add `rollback_available` and `latest_snapshot_id` fields to `RetryResult` dataclass
    - Add fields with defaults (`False` and `None`)
    - Update `to_dict()` to include the new fields
    - _Requirements: 9.2_

  - [x] 3.2 Add snapshot creation call in `execute_retry()`
    - Import and instantiate `SnapshotManager` after step 3 (before metrics capture) and before step 7 (pipeline execution)
    - Call `create_snapshot(program_name, before_metrics=before)`
    - After step 12, set `result.rollback_available` and `result.latest_snapshot_id` from the snapshot_id
    - Add `_get_retention_limit()` helper to read config/env
    - _Requirements: 9.1, 9.2, 9.3, 9.4_

  - [ ]* 3.3 Write unit tests for RetryResult serialization
    - Verify `to_dict()` includes `rollback_available` and `latest_snapshot_id`
    - _Requirements: 9.2_

- [x] 4. Add Conversion Engine API endpoints
  - [x] 4.1 Add `POST /rollback-program` endpoint in `api/app.py`
    - Define `RollbackProgramRequest` Pydantic model with `program_name`, `snapshot_id`, `wave_plan_path`, `output_dir`, `project_id`
    - Check program not `IN_FLIGHT`/`IN_PROGRESS` via orchestrator helper (HTTP 409)
    - Invoke `SnapshotManager.restore_snapshot()` in a thread
    - Update wave plan status to reflect restored snapshot's gate status
    - Emit SSE `rollback_complete` event via `emit_event()`
    - Return `{success, program_name, restored_snapshot_id, compilation_error_count, gate_failed}`
    - Return HTTP 404 if no snapshots exist (`SnapshotNotFoundError`)
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6_

  - [x] 4.2 Add `GET /snapshots/{program_name}` endpoint in `api/app.py`
    - Accept `output_dir` as a required query parameter
    - Invoke `SnapshotManager.list_snapshots()` and return the JSON array
    - Return empty array if no snapshots exist
    - _Requirements: 6.1, 6.2, 6.3, 6.5_

  - [ ]* 4.3 Write unit tests for rollback endpoint
    - Test HTTP 404 for no snapshots, HTTP 409 for IN_FLIGHT programs, successful rollback response shape
    - _Requirements: 4.4, 4.5_

- [x] 5. Checkpoint — Ensure Conversion Engine endpoints work
  - Ensure all tests pass, ask the user if questions arise.

- [x] 6. Add ConversionEngineClient methods and Analysis Engine proxy
  - [x] 6.1 Add `rollback_program()` and `list_snapshots()` methods to `ConversionEngineClient`
    - Follow the same `httpx` pattern as `retry_program()`: POST/GET, handle `ConnectError`, `ReadTimeout`, `HTTPStatusError`
    - `rollback_program()` sends POST to `/rollback-program` with `program_name`, `snapshot_id`, `wave_plan_path`, `output_dir`, `project_id`
    - `list_snapshots()` sends GET to `/snapshots/{program_name}?output_dir=...`
    - _Requirements: 5.3, 6.4_

  - [x] 6.2 Add `POST /api/v1/cobol/{project_id}/rollback-program` proxy endpoint
    - Define `RollbackProgramProxyRequest` Pydantic model with `program_name` and `snapshot_id`
    - Resolve `wave_plan_path` and `output_dir` from project registry + `conversion_output_pointer.json` (same pattern as `retry_program_proxy`)
    - Forward to `ConversionEngineClient.rollback_program()`
    - Re-enrich `conversion_status.json` via `ConversionStatusService.enrich_with_conversion_health_card()`
    - Return result with `diagnostics_updated` boolean
    - Handle HTTP 404 (project/output not found), HTTP 502 (engine unreachable)
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7_

  - [x] 6.3 Add `GET /api/v1/cobol/{project_id}/snapshots/{program_name}` proxy endpoint
    - Resolve `output_dir` from project registry + `conversion_output_pointer.json`
    - Forward to `ConversionEngineClient.list_snapshots()`
    - _Requirements: 6.4_

  - [ ]* 6.4 Write unit tests for Analysis Engine proxy endpoints
    - Mock `ConversionEngineClient`, verify path resolution, forwarding, and re-enrichment
    - _Requirements: 5.3, 5.4, 5.5_

- [x] 7. Checkpoint — Ensure proxy layer works end-to-end
  - Ensure all tests pass, ask the user if questions arise.

- [x] 8. Implement frontend rollback controls and snapshot timeline
  - [x] 8.1 Add rollback/keep buttons to `renderComparisonCard()` in `conversion-status.js`
    - When `comparison.regression_detected` is true, render "⏪ Rollback to Previous" and "✅ Keep Current" buttons below the regression warning
    - _Requirements: 7.1_

  - [x] 8.2 Implement `handleRollbackClick(programName)` function
    - POST to `/api/v1/cobol/{project_id}/rollback-program` with `program_name`
    - Disable both buttons, show spinner on rollback button, display "Rolling back..." text
    - On success: show success toast with restored error count, remove comparison card, call `loadConversionStatus()`
    - On failure: re-enable buttons, show error toast with failure reason
    - _Requirements: 7.2, 7.3, 7.4, 7.6_

  - [x] 8.3 Implement `handleKeepClick(programName)` function
    - Dismiss rollback action buttons, collapse the comparison card action area
    - Show confirmation toast "Keeping current version"
    - _Requirements: 7.5_

  - [x] 8.4 Implement `loadSnapshotTimeline(programName)` and `renderSnapshotTimeline(snapshots, programName)`
    - GET snapshot list from `/api/v1/cobol/{project_id}/snapshots/{program_name}`
    - Render each snapshot as a timeline entry with: relative timestamp, compilation error count, gate failed status, "Active" badge
    - Visually distinguish active snapshot with highlighted border/background
    - Show "Restore this version" button on non-active snapshot click
    - _Requirements: 8.1, 8.2, 8.3, 8.4_

  - [x] 8.5 Implement `handleRestoreSnapshot(programName, snapshotId)` function
    - POST rollback with specific `snapshot_id`, reuse spinner/toast pattern from `handleRollbackClick`
    - _Requirements: 8.3_

- [x] 9. Final checkpoint — Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Property tests validate universal correctness properties from the design document
- The SnapshotManager is standalone with zero dependencies on RetryOrchestrator (Req 9.4)
- All path construction uses `pathlib.Path` per cross-platform convention (Req 1.5)
