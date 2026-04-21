# Requirements Document

## Introduction

The COBOL-to-Java conversion platform uses a gate-based pipeline (Gate A → B → C → D → E) to convert individual COBOL programs into Java modules. Programs can fail at any gate for different reasons: LLM generation issues (Gate B), type inconsistencies (Gate C), compilation failures (Gate D), or test failures (Gate E). Currently, the only retry mechanism is `reset_failed_with_cascade`, which resets all FAILED programs to PENDING and re-runs the entire `convert_all_waves` flow. This is coarse-grained — it re-converts every failed program from scratch without leveraging gate-specific fix strategies.

This feature adds a targeted per-program retry capability that is gate-aware: it reads the diagnostic data (already surfaced by the diagnostic drilldown feature) to determine which gate failed, selects an appropriate retry strategy, and re-runs only the necessary pipeline stages for that single program — all while keeping the shared module frozen and writing output to the same directory.

## Glossary

- **Conversion_Engine**: The FastAPI service on port 8001 that runs the gate-based conversion pipeline (`code-converter-cobol-java/backend_conversion_engine/`)
- **Analysis_Engine**: The FastAPI service on port 8000 that orchestrates analysis and proxies conversion requests (`Code_converter_analysis/c2j_analysis_engine/`)
- **Dashboard**: The Conversion Status Dashboard at `/static/conversion-status.html`
- **Detail_Panel**: The slide-out panel that shows per-file diagnostic data when a user clicks a file row
- **Diagnostic_View**: The rich diagnostic content rendered inside the Detail_Panel (from the diagnostic drilldown feature)
- **Gate_Pipeline**: The sequential quality gates: Gate A (templates), Gate B (LLM code generation), Gate C (type consistency), Gate D (compilation + healing), Gate E (tests)
- **Shared_Module**: The frozen `shared-module/` directory containing DTOs, entities, repositories, and utilities generated in Phase A for all programs
- **Program_Module**: The per-program `{PROGRAM}-module/` directory generated in Phase B containing the service class and program-specific code
- **Conversion_Report**: The `conversion_report.json` artifact containing per-program outcomes, gate traces, and compilation status
- **Gate_D_Feedback**: The `gate_d_feedback.json` artifact containing error patterns from Gate D that feed into the next Gate B run
- **Intra_Run_Learning_Cache**: The ephemeral cache (`intra_run_learning_cache.py`) that records which prompt approaches failed for specific IR patterns within a single run
- **WavePlanConsumer**: The orchestrator class that drives per-program conversion within a wave, managing status updates and retry loops
- **Retry_Strategy**: A named approach for retrying a failed program, determined by which gate failed and the nature of the failure
- **Retry_Request**: A JSON payload specifying the program name, project ID, and optional strategy override for a single-program retry
- **Retry_Result**: A JSON response containing the retry outcome, before/after gate status comparison, and any remaining errors
- **Frozen_Marker**: The `.shared_module_frozen` file that indicates the shared module has been generated and must not be regenerated

## Requirements

### Requirement 1: Retry Strategy Selection Based on Failure Gate

**User Story:** As a developer, I want the system to automatically select the right retry strategy based on which gate failed, so that the retry is efficient and targets the actual root cause.

#### Acceptance Criteria

1. WHEN a retry is requested for a program whose Conversion_Report shows Gate B as the first failing gate, THE Conversion_Engine SHALL select the `full_pipeline` strategy, which re-runs the complete Gate A → E pipeline for that single program, benefiting from any existing Gate_D_Feedback from prior runs.
2. WHEN a retry is requested for a program whose Conversion_Report shows Gate C as the first failing gate, THE Conversion_Engine SHALL select the `from_gate_b` strategy, which re-runs from Gate B onward with enhanced type-consistency hints injected into the Gate B prompt.
3. WHEN a retry is requested for a program whose Conversion_Report shows Gate D as the first failing gate with compilation errors, THE Conversion_Engine SHALL select the `from_gate_b_enhanced` strategy, which re-runs from Gate B onward with the Gate_D_Feedback error patterns and Intra_Run_Learning_Cache hints injected into the prompt.
4. WHEN a retry is requested for a program whose Conversion_Report shows Gate E as the first failing gate, THE Conversion_Engine SHALL select the `gate_e_only` strategy, which re-runs only Gate E (test generation and execution) without regenerating the service code.
5. WHEN a Retry_Request includes an explicit `strategy` field, THE Conversion_Engine SHALL use the specified strategy instead of the auto-detected one.
6. WHEN no Conversion_Report data exists for the requested program, THE Conversion_Engine SHALL default to the `full_pipeline` strategy.

### Requirement 2: Conversion Engine Retry Endpoint

**User Story:** As the Analysis Engine, I want a dedicated API endpoint on the Conversion Engine to trigger a per-program retry, so that I can orchestrate retries without re-submitting the entire wave.

#### Acceptance Criteria

1. THE Conversion_Engine SHALL expose a `POST /retry-program` endpoint that accepts a JSON body with fields: `program_name` (required string), `wave_plan_path` (required string), `artifacts_base_dir` (required string), `output_dir` (required string), `config_path` (optional string), `strategy` (optional string, one of `full_pipeline`, `from_gate_b`, `from_gate_b_enhanced`, `gate_e_only`), and `project_id` (optional string).
2. WHEN the `POST /retry-program` endpoint receives a valid request, THE Conversion_Engine SHALL verify that the Frozen_Marker exists in the output directory, confirming the Shared_Module is already generated.
3. IF the Frozen_Marker does not exist in the output directory, THEN THE Conversion_Engine SHALL return HTTP 409 with a message indicating the shared module must be generated first via a full wave conversion.
4. WHEN the `POST /retry-program` endpoint processes a retry, THE Conversion_Engine SHALL write the regenerated Program_Module files to the same output directory, overwriting the previous failed output for that program.
5. WHEN the retry completes, THE Conversion_Engine SHALL return a Retry_Result containing: `success` (boolean), `program_name`, `strategy_used`, `gate_results` (per-gate pass/fail status), `compilation_status`, `error_count_before`, `error_count_after`, and `errors` (list of remaining errors if any).
6. WHEN the retry completes, THE Conversion_Engine SHALL update the program's status in the wave plan file to `CONVERTED` on success or `FAILED` on failure, using the same locked file operation as the WavePlanConsumer.
7. THE Conversion_Engine SHALL emit SSE events (`retry_start`, `retry_gate_progress`, `retry_complete`) on the existing `/api/v1/events/{project_id}` stream during the retry.

### Requirement 3: Analysis Engine Retry Proxy Endpoint

**User Story:** As the frontend, I want to trigger a per-program retry through the Analysis Engine API, so that I use the same authentication and project resolution as all other operations.

#### Acceptance Criteria

1. THE Analysis_Engine SHALL expose a `POST /api/v1/cobol/{project_id}/retry-program` endpoint that accepts a JSON body with fields: `program_name` (required string) and `strategy` (optional string).
2. WHEN the endpoint receives a request, THE Analysis_Engine SHALL resolve the project's `wave_plan_path`, `artifacts_base_dir`, and `output_dir` from the project registry and the `conversion_output_pointer.json` file.
3. THE Analysis_Engine SHALL forward the retry request to the Conversion_Engine's `POST /retry-program` endpoint via the ConversionEngineClient, passing the resolved paths and the caller-supplied `program_name` and `strategy`.
4. WHEN the Conversion_Engine returns a Retry_Result, THE Analysis_Engine SHALL re-run the enrichment step (`ConversionStatusService.enrich_with_conversion_health_card`) to update the `conversion_status.json` with the new diagnostic data for the retried program.
5. THE Analysis_Engine SHALL return the Retry_Result to the frontend, augmented with a `diagnostics_updated` boolean indicating whether the enrichment succeeded.
6. IF the project is not found or the wave plan does not exist, THEN THE Analysis_Engine SHALL return HTTP 404 with a descriptive error message.
7. IF the Conversion_Engine is unreachable, THEN THE Analysis_Engine SHALL return HTTP 502 with a message indicating the conversion engine is not available.

### Requirement 4: Retry Button in Diagnostic Panel

**User Story:** As a developer viewing a failed program's diagnostic details, I want a "Retry Conversion" button in the Detail_Panel, so that I can trigger a retry directly from the diagnostic view.

#### Acceptance Criteria

1. WHEN the Detail_Panel displays a Diagnostic_View for a file with status `failed` or `partial`, THE Dashboard SHALL render a "Retry Conversion" button at the top of the Diagnostic_View, below the status summary.
2. THE "Retry Conversion" button SHALL display the auto-detected Retry_Strategy name (e.g. "Retry — from Gate B") based on the `diagnostics.gate_failed` field.
3. WHEN a user clicks the "Retry Conversion" button, THE Dashboard SHALL send a POST request to `/api/v1/cobol/{project_id}/retry-program` with the program name derived from the file entry.
4. WHILE the retry is in progress, THE Dashboard SHALL disable the button, show a spinner, and display "Retrying..." text.
5. WHEN the retry completes successfully, THE Dashboard SHALL update the file entry's status badge to reflect the new status, refresh the diagnostic data in the Detail_Panel, and show a success toast notification.
6. WHEN the retry fails, THE Dashboard SHALL re-enable the button, update the diagnostic data with the new error information, and show an error toast notification with the failure reason.
7. THE Dashboard SHALL provide a dropdown next to the retry button allowing the user to override the auto-detected strategy with any of the available strategies (`full_pipeline`, `from_gate_b`, `from_gate_b_enhanced`, `gate_e_only`).

### Requirement 5: Shared Module Integrity During Retry

**User Story:** As a platform operator, I want the retry to never regenerate the shared module, so that other programs' dependencies remain stable and consistent.

#### Acceptance Criteria

1. WHEN the Conversion_Engine processes a retry request, THE Conversion_Engine SHALL verify the Frozen_Marker exists and skip Phase A (shared module generation) entirely.
2. THE Conversion_Engine SHALL scope the ConversionEngine instance to the single retried program by setting `program_name` in `run_conversion`, ensuring only the Program_Module for that program is regenerated.
3. THE Conversion_Engine SHALL pass the existing `consolidated_architecture` (rebuilt from the current output directory's module structure) to `run_conversion` so that Maven inter-module dependencies remain correct.
4. IF the retry's Gate A phase detects that the Program_Module's POM needs updated dependencies (e.g. a new callee discovered), THE Conversion_Engine SHALL update only that program's child POM, not the parent POM or other modules' POMs.

### Requirement 6: Cross-Run Learning Integration for Retry

**User Story:** As a developer, I want the retry to leverage all available learning from previous runs, so that the same mistakes are not repeated.

#### Acceptance Criteria

1. WHEN the `from_gate_b_enhanced` strategy is selected, THE Conversion_Engine SHALL load the existing `gate_d_feedback.json` from the output directory and inject its `prompt_text` into the Gate B system prompt for the retried program.
2. WHEN the `from_gate_b_enhanced` strategy is selected, THE Conversion_Engine SHALL create a fresh Intra_Run_Learning_Cache and pre-populate it with failure records derived from the previous run's compilation errors for the retried program.
3. WHEN any retry strategy that includes Gate B is selected, THE Conversion_Engine SHALL load the existing `gate_d_feedback.json` (if present) so that the LLM benefits from prior error patterns.

### Requirement 7: Retry Status Tracking and Before/After Comparison

**User Story:** As a developer, I want to see what changed after a retry, so that I can assess whether the retry improved the conversion quality.

#### Acceptance Criteria

1. WHEN a retry completes, THE Retry_Result SHALL include a `comparison` object containing `before` and `after` snapshots, each with fields: `gate_failed` (gate name or null), `compilation_error_count`, `semantic_coverage_pct`, and `test_pass_count`.
2. WHEN the Dashboard receives a successful Retry_Result, THE Dashboard SHALL display a before/after comparison card in the Detail_Panel showing the delta for each metric (e.g. "Errors: 12 → 3", "Coverage: 45% → 78%").
3. THE Conversion_Engine SHALL record the retry attempt in the wave plan's `conversion_statuses` history array with `action` set to `retry` and the `strategy` used.

### Requirement 8: Retry Concurrency and Safety

**User Story:** As a platform operator, I want retry operations to be safe against concurrent access, so that two retries for the same program do not corrupt the output.

#### Acceptance Criteria

1. THE Conversion_Engine SHALL reject a retry request with HTTP 409 if the program's current status in the wave plan is `IN_FLIGHT` or `IN_PROGRESS`.
2. WHEN a retry begins, THE Conversion_Engine SHALL set the program's wave plan status to `IN_FLIGHT` before starting the pipeline, using the same locked file operation as the WavePlanConsumer.
3. WHEN a retry completes (success or failure), THE Conversion_Engine SHALL update the program's wave plan status to `CONVERTED` or `FAILED` using the locked file operation.
4. THE Conversion_Engine SHALL use the same `FileLock` mechanism as the WavePlanConsumer for all wave plan reads and writes during retry, preventing split-brain with concurrent wave conversions.
