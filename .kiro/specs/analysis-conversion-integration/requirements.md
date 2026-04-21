# Requirements Document

## Introduction

This feature integrates the Analysis Engine (port 8000) and the Conversion Engine (port 8001) into a single, seamless COBOL-to-Java code conversion platform. Today the two engines run as separate processes with fragile HTTP bridging, manual step triggering, no shared contract validation, and no file-locking coordination on the shared `wave_plan.json`. The goal is to unify lifecycle management, automate the analysis-to-conversion pipeline, harden the artifact contract between engines, and provide unified health and progress monitoring — all while preserving the existing artifact-based architecture.

## Glossary

- **Platform**: The unified COBOL-to-Java conversion system comprising the Analysis Engine and the Conversion Engine, exposed through a single set of API endpoints on the Analysis Engine (port 8000).
- **Analysis_Engine**: The FastAPI service (port 8000) that parses COBOL source code, generates intermediate representations (IR), enriched manifests, dependency graphs, and wave plans.
- **Conversion_Engine**: The FastAPI service (port 8001) that consumes analysis artifacts and converts COBOL programs to Java code, wave by wave.
- **Wave_Plan**: A JSON file (`wave_plan.json`) that defines dependency-aware conversion waves, each containing a set of COBOL programs to convert, along with their statuses.
- **Artifact_Directory**: The file-system directory structure produced by the Analysis_Engine containing IR files, manifests, summaries, and the Wave_Plan consumed by the Conversion_Engine.
- **Artifact_Contract**: The formal schema definition that specifies the structure, required fields, and valid values for all artifacts exchanged between the Analysis_Engine and the Conversion_Engine.
- **Pipeline**: The automated, end-to-end sequence: analysis → wave plan generation → wave-by-wave conversion, triggered by a single user action.
- **Conversion_Engine_Manager**: The component within the Analysis_Engine responsible for starting, stopping, health-checking, and restarting the Conversion_Engine subprocess.
- **Wave**: A group of COBOL programs that can be converted in parallel because their dependencies have already been converted in earlier waves.
- **Program_Status**: The conversion state of a single COBOL program within a Wave (e.g., PENDING, IN_PROGRESS, CONVERTED, FAILED, BLOCKED, SKIPPED).

## Requirements

### Requirement 1: Unified Lifecycle Management

**User Story:** As a developer, I want the Conversion Engine to be automatically managed by the Analysis Engine, so that I do not have to start, stop, or monitor two separate processes.

#### Acceptance Criteria

1. WHEN the Analysis_Engine starts, THE Conversion_Engine_Manager SHALL start the Conversion_Engine subprocess within 30 seconds.
2. WHILE the Analysis_Engine is running, THE Conversion_Engine_Manager SHALL perform a health check on the Conversion_Engine at a configurable interval (default 30 seconds).
3. IF the Conversion_Engine health check fails three consecutive times, THEN THE Conversion_Engine_Manager SHALL restart the Conversion_Engine subprocess and log the restart event.
4. WHEN the Analysis_Engine shuts down, THE Conversion_Engine_Manager SHALL send a graceful shutdown signal to the Conversion_Engine and wait up to 10 seconds before forcefully terminating the process.
5. IF a stale Conversion_Engine process is detected on the configured port at startup, THEN THE Conversion_Engine_Manager SHALL terminate the stale process before starting a new instance.

### Requirement 2: Artifact Contract Validation

**User Story:** As a developer, I want the artifacts produced by the Analysis Engine to be validated against a formal schema before the Conversion Engine consumes them, so that conversion failures caused by malformed artifacts are caught early.

#### Acceptance Criteria

1. THE Platform SHALL define a JSON Schema for each artifact type: `enriched_manifest.json`, `unified_architecture.json`, IR files (`IR.json`), program summary files, and `wave_plan.json`.
2. WHEN the Analysis_Engine finishes producing artifacts for a project, THE Analysis_Engine SHALL validate every generated artifact against the corresponding JSON Schema.
3. IF an artifact fails schema validation, THEN THE Analysis_Engine SHALL report the validation errors with the artifact file path and the specific schema violations.
4. WHEN the Conversion_Engine loads artifacts via the Manifest_Loader, THE Conversion_Engine SHALL validate each artifact against the corresponding JSON Schema before processing.
5. IF the Conversion_Engine encounters an artifact that fails schema validation, THEN THE Conversion_Engine SHALL mark the affected program as FAILED with a descriptive error message and continue processing remaining programs.
6. THE Analysis_Engine SHALL include the original COBOL source files (`.cbl`, `.cob`, `.cobol`) in the per-program artifact directory (e.g., `analysis/batch_{program_name}/source/`) so that the Conversion_Engine has access to the raw source code alongside the IR during conversion.
7. WHEN the Conversion_Engine processes a program, THE Manifest_Loader SHALL verify that at least one COBOL source file exists in the program's artifact directory and log a warning if the source is missing.

### Requirement 3: Automated End-to-End Pipeline

**User Story:** As a developer, I want to trigger a single action that runs analysis, generates the wave plan, and converts all waves automatically, so that I do not have to manually trigger each step.

#### Acceptance Criteria

1. WHEN a user triggers the automated pipeline for a project, THE Platform SHALL execute the following steps in order: analysis, wave plan generation, and wave-by-wave conversion.
2. WHILE the automated pipeline is executing, THE Platform SHALL update the pipeline status after each step completes (ANALYZING, PLANNING, CONVERTING, COMPLETED, FAILED).
3. IF any step in the automated pipeline fails, THEN THE Platform SHALL halt the pipeline, record the failure step and error details, and set the pipeline status to FAILED.
4. WHEN the automated pipeline completes wave plan generation, THE Platform SHALL validate all artifacts before proceeding to conversion.
5. THE Platform SHALL expose a single API endpoint `POST /api/v1/cobol/{project_id}/pipeline/run` that accepts pipeline configuration and triggers the automated pipeline.
6. THE Platform SHALL expose an API endpoint `GET /api/v1/cobol/{project_id}/pipeline/status` that returns the current pipeline status, current step, and any error details.

### Requirement 4: Wave Plan File Coordination

**User Story:** As a developer, I want the wave plan file to be safely shared between both engines, so that concurrent reads and writes do not corrupt the data.

#### Acceptance Criteria

1. WHEN the Analysis_Engine writes to `wave_plan.json`, THE Analysis_Engine SHALL acquire a file lock before writing and release the lock after writing.
2. WHEN the Conversion_Engine writes to `wave_plan.json`, THE Conversion_Engine SHALL acquire a file lock before writing and release the lock after writing.
3. THE Platform SHALL use the same file-locking mechanism (filelock library) in both the Analysis_Engine and the Conversion_Engine.
4. IF a file lock cannot be acquired within 10 seconds, THEN THE requesting engine SHALL retry up to 3 times with exponential backoff and log each retry attempt.
5. IF all file lock retries are exhausted, THEN THE requesting engine SHALL raise an error with a descriptive message indicating the lock contention on `wave_plan.json`.

### Requirement 5: Conversion Retry and Recovery

**User Story:** As a developer, I want failed program conversions to be retried automatically, so that transient errors do not require manual re-triggering.

#### Acceptance Criteria

1. IF a program conversion fails during wave processing, THEN THE Conversion_Engine SHALL retry the conversion up to a configurable number of times (default 2 retries) with exponential backoff.
2. WHEN all retry attempts for a program are exhausted, THE Conversion_Engine SHALL mark the program status as FAILED and record the final error message in the Wave_Plan.
3. WHEN a program conversion fails, THE Conversion_Engine SHALL log the attempt number, program name, wave identifier, and error details for each retry.
4. THE Platform SHALL expose an API endpoint `POST /api/v1/cobol/{project_id}/wave-plan/retry-failed` that re-triggers conversion for all programs with FAILED status.
5. WHEN the retry-failed endpoint is invoked, THE Platform SHALL reset FAILED programs to PENDING status and re-submit them for conversion.

### Requirement 6: Unified Health Monitoring

**User Story:** As a developer, I want a single health endpoint that reports the status of both engines and the overall platform, so that I can quickly determine if the system is operational.

#### Acceptance Criteria

1. THE Platform SHALL expose a single API endpoint `GET /api/v1/health` that returns the health status of both the Analysis_Engine and the Conversion_Engine.
2. THE health endpoint response SHALL include: overall platform status, Analysis_Engine status, Conversion_Engine status, Conversion_Engine uptime, and timestamp of the last successful health check.
3. WHEN both engines are healthy, THE health endpoint SHALL return an overall status of HEALTHY.
4. WHEN the Conversion_Engine is unreachable, THE health endpoint SHALL return an overall status of DEGRADED with a description indicating the Conversion_Engine is unavailable.
5. IF the Analysis_Engine detects an internal error during the health check, THEN THE health endpoint SHALL return an overall status of UNHEALTHY with error details.

### Requirement 7: Real-Time Progress Reporting

**User Story:** As a developer, I want to receive real-time progress updates during wave conversion, so that I can monitor conversion progress without polling.

#### Acceptance Criteria

1. THE Platform SHALL expose a WebSocket endpoint `WS /api/v1/cobol/{project_id}/pipeline/progress` that streams progress events during pipeline execution.
2. WHEN a program conversion starts, THE Platform SHALL emit a progress event containing the program name, wave identifier, and status IN_PROGRESS.
3. WHEN a program conversion completes or fails, THE Platform SHALL emit a progress event containing the program name, wave identifier, final status, and duration.
4. WHEN a wave completes, THE Platform SHALL emit a summary event containing the wave identifier, total programs, converted count, failed count, and skipped count.
5. IF the WebSocket connection is lost, THEN THE Platform SHALL continue processing and allow the client to reconnect and receive the current state via the polling endpoint.

### Requirement 8: Path Resolution Consistency

**User Story:** As a developer, I want artifact paths to be resolved consistently between both engines, so that path mismatches do not cause conversion failures.

#### Acceptance Criteria

1. THE Platform SHALL define a single path resolution function that both the Analysis_Engine and the Conversion_Engine use to locate the Artifact_Directory for a given project.
2. WHEN the Analysis_Engine sends artifact paths to the Conversion_Engine, THE Analysis_Engine SHALL send absolute, normalized paths.
3. WHEN the Conversion_Engine receives artifact paths, THE Conversion_Engine SHALL validate that the paths exist on the file system before processing.
4. IF an artifact path does not exist, THEN THE Conversion_Engine SHALL return an error response with the missing path and the expected directory structure.
5. THE path resolution function SHALL handle both forward-slash and backslash path separators to support cross-platform operation.

### Requirement 9: Conversion Status Synchronization

**User Story:** As a developer, I want the Analysis Engine dashboard to always reflect the latest conversion statuses, so that I have an accurate view of project progress.

#### Acceptance Criteria

1. WHEN the Conversion_Engine updates a program status in the Wave_Plan, THE Conversion_Engine SHALL include a timestamp with each status update.
2. WHEN the Analysis_Engine reads the Wave_Plan for dashboard display, THE Analysis_Engine SHALL read the latest version of `wave_plan.json` using the file-locking mechanism.
3. THE Analysis_Engine dashboard endpoint SHALL return per-wave summary metrics: total programs, converted count, failed count, blocked count, skipped count, and in-progress count.
4. WHEN a pipeline is actively running, THE Analysis_Engine dashboard endpoint SHALL include the current pipeline step and elapsed time.

### Requirement 10: Configuration Unification

**User Story:** As a developer, I want a single configuration source for shared settings between both engines, so that I do not have to maintain duplicate configuration values.

#### Acceptance Criteria

1. THE Platform SHALL define a shared configuration file (`platform_config.json`) that contains settings used by both engines: Conversion_Engine port, health check interval, retry limits, file lock timeout, and artifact schema paths.
2. WHEN the Analysis_Engine starts, THE Analysis_Engine SHALL load the shared configuration file and apply the settings.
3. WHEN the Conversion_Engine starts, THE Conversion_Engine SHALL load the shared configuration file and apply the settings.
4. IF the shared configuration file is missing, THEN THE Platform SHALL use documented default values for all settings and log a warning.
5. THE Platform SHALL validate the shared configuration file against a JSON Schema at startup and report any invalid settings.

### Requirement 11: Legacy Bridge Code Removal

**User Story:** As a developer, I want all legacy bridging code between the two engines to be removed and replaced with the new unified integration layer, so that the codebase is clean, maintainable, and free of dead or duplicated logic.

#### Acceptance Criteria

1. THE Platform SHALL remove all legacy/ad-hoc HTTP bridging code that was used to connect the Analysis_Engine and Conversion_Engine prior to the unified integration, including hardcoded URLs, duplicated path resolution logic, and one-off retry wrappers.
2. WHEN the legacy bridge code is removed, THE Platform SHALL replace it with calls to the new unified `ConversionEngineClient`, `ConversionEngineManager`, and shared path resolution utilities defined in this integration.
3. THE Platform SHALL identify and remove any duplicate artifact-loading logic that exists in both engines (e.g., redundant manifest parsing, duplicated schema validation) and consolidate it into a single shared module or clearly separated responsibilities.
4. AFTER legacy bridge code removal, THE Platform SHALL ensure that no orphaned imports, unused configuration keys, or dead code paths referencing the old bridging layer remain in either engine.
5. THE Platform SHALL verify that all existing API endpoints and frontend integrations continue to function correctly after the legacy code is removed, with no regressions in wave plan generation, wave conversion, or status reporting.
