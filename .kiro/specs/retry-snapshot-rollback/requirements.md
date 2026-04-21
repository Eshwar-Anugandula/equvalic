# Requirements Document

## Introduction

The COBOL-to-Java conversion platform has a per-program retry mechanism that re-runs the gate pipeline for failed programs. Currently, when a retry executes, it overwrites the generated Java files and conversion reports in place. If the retry introduces a regression (e.g., compilation errors increase from 6 to 14), there is no way to recover the previous version. The `regression_detected` flag is already surfaced in the `RetryResult` and displayed as a warning in the frontend comparison card, but the user has no actionable recourse.

This feature adds a snapshot-and-rollback mechanism so that before each retry, a full snapshot of the program's generated files and reports is captured to disk. After retry, if regression is detected, the user can choose to rollback to the previous version. The system also supports automatic rollback when regression exceeds a configurable threshold, and retains a configurable number of historical snapshots per program.

## Glossary

- **Conversion_Engine**: The FastAPI service on port 8001 that runs the gate-based conversion pipeline (`code-converter-cobol-java/backend_conversion_engine/`)
- **Analysis_Engine**: The FastAPI service on port 8000 that orchestrates analysis and proxies conversion requests (`Code_converter_analysis/c2j_analysis_engine/`)
- **Dashboard**: The Conversion Status Dashboard at `/static/conversion-status.html`
- **Retry_Orchestrator**: The class in `core/retry_orchestrator.py` that coordinates the full retry lifecycle for a single program
- **Retry_Result**: The JSON response from a retry containing `success`, `comparison`, `regression_detected`, and gate results
- **Snapshot**: A timestamped copy of a program's module directory and associated conversion reports, stored under `.snapshots/` in the output tree
- **Snapshot_Manifest**: A JSON file (`snapshot_manifest.json`) within each snapshot directory recording metadata: timestamp, program name, error counts, gate status, and the snapshot ID
- **Snapshot_Manager**: A new utility class responsible for creating, listing, pruning, and restoring snapshots
- **Program_Module**: The per-program `{PROGRAM}-module/` directory under `batch/repo/` containing the generated Java service code
- **Conversion_Reports**: The set of JSON report files associated with a program's conversion: `conversion_report.json`, `gate_d_feedback.json`, `semantic_equivalence_report.json`, `testing_report.json`
- **Rollback**: The act of restoring a program's module directory and reports from a previous snapshot, replacing the current (regressed) version
- **Comparison_Card**: The before/after metrics card rendered in the frontend after a retry completes
- **Active_Snapshot**: The snapshot whose files are currently deployed as the live version of a program's module
- **Snapshot_Retention_Limit**: The maximum number of snapshots retained per program (configurable, default 3)

## Requirements

### Requirement 1: Pre-Retry Snapshot Creation

**User Story:** As a developer, I want the system to automatically capture a snapshot of my program's generated files before each retry, so that I can recover the previous version if the retry makes things worse.

#### Acceptance Criteria

1. WHEN the Retry_Orchestrator begins a retry for a program, THE Snapshot_Manager SHALL create a timestamped snapshot directory at `{output_dir}/.snapshots/{program_name}/{snapshot_id}/` containing a full copy of the Program_Module directory before the retry pipeline executes.
2. WHEN creating a snapshot, THE Snapshot_Manager SHALL also copy the program-relevant sections of the Conversion_Reports (`conversion_report.json`, `gate_d_feedback.json`, `semantic_equivalence_report.json`, `testing_report.json`) into the snapshot directory under a `reports/` subdirectory.
3. WHEN creating a snapshot, THE Snapshot_Manager SHALL write a `snapshot_manifest.json` file inside the snapshot directory containing: `snapshot_id` (ISO-8601 timestamp string), `program_name`, `created_at` (ISO-8601), `compilation_error_count`, `gate_failed`, `semantic_coverage_pct`, `test_pass_count`, and `is_active` (boolean, set to false once a newer version is deployed).
4. IF the Program_Module directory does not exist for the program being retried, THEN THE Snapshot_Manager SHALL skip snapshot creation and log a warning, allowing the retry to proceed without a rollback target.
5. THE Snapshot_Manager SHALL use `shutil.copytree` with `dirs_exist_ok=True` for directory copying and `pathlib.Path` for all path construction, following the project convention for cross-platform path safety.

### Requirement 2: Snapshot Retention and Pruning

**User Story:** As a platform operator, I want the system to retain only the last N snapshots per program, so that disk usage does not grow unbounded across repeated retries.

#### Acceptance Criteria

1. THE Snapshot_Manager SHALL enforce a configurable Snapshot_Retention_Limit (default: 3) per program.
2. WHEN a new snapshot is created and the number of existing snapshots for that program exceeds the Snapshot_Retention_Limit, THE Snapshot_Manager SHALL delete the oldest snapshot directories (by `created_at` timestamp in the manifest) until the count equals the limit.
3. THE Snapshot_Manager SHALL read the Snapshot_Retention_Limit from an environment variable `SNAPSHOT_RETENTION_LIMIT` if set, falling back to the default value of 3.
4. IF a snapshot directory lacks a valid `snapshot_manifest.json`, THEN THE Snapshot_Manager SHALL treat it as the oldest snapshot for pruning purposes.

### Requirement 3: Rollback Execution

**User Story:** As a developer, I want to rollback a program to a previous snapshot version when a retry caused regression, so that I can restore the better-performing code.

#### Acceptance Criteria

1. WHEN a rollback is requested for a program and snapshot ID, THE Snapshot_Manager SHALL copy the snapshot's Program_Module directory back to the live `{repo}/{PROGRAM}-module/` location, overwriting the current files.
2. WHEN a rollback is requested, THE Snapshot_Manager SHALL restore the snapshot's `reports/` contents back to the output directory, replacing the current Conversion_Reports.
3. WHEN a rollback completes, THE Snapshot_Manager SHALL update the restored snapshot's `snapshot_manifest.json` to set `is_active` to true, and set all other snapshots for that program to `is_active` false.
4. WHEN a rollback completes, THE Retry_Orchestrator SHALL update the program's status in the wave plan to reflect the restored snapshot's gate status (e.g., `FAILED` with the original error count).
5. IF the requested snapshot ID does not exist or the snapshot directory is missing, THEN THE Snapshot_Manager SHALL raise a `SnapshotNotFoundError` with a descriptive message.
6. THE Snapshot_Manager SHALL create a snapshot of the current (regressed) state before performing the rollback, so that the regressed version is also recoverable.

### Requirement 4: Conversion Engine Rollback Endpoint

**User Story:** As the Analysis Engine, I want a dedicated API endpoint on the Conversion Engine to trigger a rollback for a specific program, so that I can orchestrate rollbacks through the same proxy pattern as retries.

#### Acceptance Criteria

1. THE Conversion_Engine SHALL expose a `POST /rollback-program` endpoint that accepts a JSON body with fields: `program_name` (required string), `snapshot_id` (optional string, defaults to the most recent snapshot), `wave_plan_path` (required string), `output_dir` (required string), and `project_id` (optional string).
2. WHEN the endpoint receives a valid request with no `snapshot_id`, THE Conversion_Engine SHALL rollback to the most recent snapshot for the specified program.
3. WHEN the endpoint receives a valid request, THE Conversion_Engine SHALL invoke the Snapshot_Manager to restore the snapshot and return a JSON response containing: `success` (boolean), `program_name`, `restored_snapshot_id`, `compilation_error_count` (from the restored snapshot), and `gate_failed` (from the restored snapshot).
4. IF no snapshots exist for the requested program, THEN THE Conversion_Engine SHALL return HTTP 404 with a message indicating no snapshots are available for rollback.
5. THE Conversion_Engine SHALL reject a rollback request with HTTP 409 if the program's current status in the wave plan is `IN_FLIGHT` or `IN_PROGRESS`.
6. WHEN a rollback completes, THE Conversion_Engine SHALL emit an SSE event (`rollback_complete`) on the existing `/api/v1/events/{project_id}` stream with the restored snapshot metadata.

### Requirement 5: Analysis Engine Rollback Proxy

**User Story:** As the frontend, I want to trigger a rollback through the Analysis Engine API, so that I use the same authentication and project resolution as all other operations.

#### Acceptance Criteria

1. THE Analysis_Engine SHALL expose a `POST /api/v1/cobol/{project_id}/rollback-program` endpoint that accepts a JSON body with fields: `program_name` (required string) and `snapshot_id` (optional string).
2. WHEN the endpoint receives a request, THE Analysis_Engine SHALL resolve the project's `wave_plan_path` and `output_dir` from the project registry and the `conversion_output_pointer.json` file, following the same pattern as the existing `retry-program` proxy.
3. THE Analysis_Engine SHALL forward the rollback request to the Conversion_Engine's `POST /rollback-program` endpoint via the ConversionEngineClient.
4. WHEN the Conversion_Engine returns a successful rollback result, THE Analysis_Engine SHALL re-run the enrichment step (`ConversionStatusService.enrich_with_conversion_health_card`) to update the `conversion_status.json` with the restored diagnostic data.
5. THE Analysis_Engine SHALL return the rollback result to the frontend, augmented with a `diagnostics_updated` boolean indicating whether the enrichment succeeded.
6. IF the project is not found or the output directory does not exist, THEN THE Analysis_Engine SHALL return HTTP 404 with a descriptive error message.
7. IF the Conversion_Engine is unreachable, THEN THE Analysis_Engine SHALL return HTTP 502 with a message indicating the conversion engine is not available.

### Requirement 6: Snapshot Listing Endpoint

**User Story:** As a developer, I want to see the snapshot history for a program, so that I can choose which version to rollback to.

#### Acceptance Criteria

1. THE Conversion_Engine SHALL expose a `GET /snapshots/{program_name}` endpoint that returns a JSON array of snapshot metadata objects, sorted by `created_at` descending (newest first).
2. WHEN the endpoint is called, THE Snapshot_Manager SHALL read the `snapshot_manifest.json` from each snapshot directory for the specified program and return the list of manifests.
3. Each snapshot metadata object SHALL include: `snapshot_id`, `program_name`, `created_at`, `compilation_error_count`, `gate_failed`, `semantic_coverage_pct`, `test_pass_count`, and `is_active`.
4. THE Analysis_Engine SHALL expose a `GET /api/v1/cobol/{project_id}/snapshots/{program_name}` proxy endpoint that resolves the output directory and forwards to the Conversion_Engine.
5. IF no snapshots exist for the program, THEN THE endpoint SHALL return an empty array.

### Requirement 7: Frontend Rollback Controls on Regression

**User Story:** As a developer viewing a retry result with regression, I want to see rollback and keep buttons, so that I can decide whether to accept or revert the retry outcome.

#### Acceptance Criteria

1. WHEN the Comparison_Card displays a retry result where `regression_detected` is true, THE Dashboard SHALL render two action buttons below the regression warning: "Rollback to Previous" and "Keep Current".
2. WHEN the user clicks "Rollback to Previous", THE Dashboard SHALL send a POST request to `/api/v1/cobol/{project_id}/rollback-program` with the program name and no snapshot ID (defaulting to the most recent snapshot).
3. WHILE the rollback is in progress, THE Dashboard SHALL disable both buttons, show a spinner on the "Rollback to Previous" button, and display "Rolling back..." text.
4. WHEN the rollback completes successfully, THE Dashboard SHALL show a success toast notification with the restored error count, remove the Comparison_Card, and refresh the dashboard data via `loadConversionStatus()`.
5. WHEN the user clicks "Keep Current", THE Dashboard SHALL dismiss the rollback option, collapse the Comparison_Card action buttons, and show a confirmation toast "Keeping current version".
6. WHEN the rollback fails, THE Dashboard SHALL re-enable both buttons and show an error toast notification with the failure reason.

### Requirement 8: Snapshot History in Retry Timeline

**User Story:** As a developer, I want to see which snapshot version is currently active in the retry history, so that I can track the progression of retry attempts and rollbacks.

#### Acceptance Criteria

1. WHEN the Dashboard renders the retry history section for a program, THE Dashboard SHALL fetch the snapshot list from `/api/v1/cobol/{project_id}/snapshots/{program_name}` and display each snapshot as a timeline entry.
2. Each timeline entry SHALL display: the snapshot timestamp (formatted as relative time, e.g., "2 hours ago"), the compilation error count, the gate failed status, and an "Active" badge if `is_active` is true.
3. WHEN a user clicks a non-active snapshot entry in the timeline, THE Dashboard SHALL show a "Restore this version" button that triggers a rollback to that specific snapshot ID.
4. THE Dashboard SHALL visually distinguish the active snapshot entry from inactive ones using a highlighted border or background color.

### Requirement 9: Integration with Existing Retry Orchestrator

**User Story:** As a platform developer, I want the snapshot mechanism to integrate cleanly into the existing retry flow, so that no changes are needed to the retry strategy selection or pipeline execution logic.

#### Acceptance Criteria

1. THE Retry_Orchestrator SHALL invoke `Snapshot_Manager.create_snapshot()` after the before-metrics snapshot (step 3 in `execute_retry`) and before the pipeline execution (step 7), passing the program name and output directory.
2. WHEN the retry completes with `regression_detected` set to true, THE Retry_Result SHALL include a `rollback_available` boolean set to true and a `latest_snapshot_id` string containing the snapshot ID created before this retry.
3. THE Retry_Orchestrator SHALL pass the Snapshot_Retention_Limit to the Snapshot_Manager, allowing the orchestrator's configuration to control pruning behavior.
4. THE Snapshot_Manager SHALL be implemented as a standalone module at `core/snapshot_manager.py` with no dependencies on the retry orchestrator, enabling reuse by other components.
