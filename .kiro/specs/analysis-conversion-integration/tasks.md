# Implementation Plan: Analysis-Conversion Integration (v3.0 — Grounded)

## Overview

Integrate the Analysis Engine (port 8000) and Conversion Engine (port 8001) into a unified COBOL-to-Java conversion platform. All file paths, code signatures, and component designs reference the actual codebase (see design.md v3.0).

## How to Read This Plan

- Every task names the **exact file** to create or modify
- `[NEW]` = create from scratch
- `[MODIFY]` = edit existing file — existing logic untouched unless stated
- `[DELETE]` = remove symbol or file
- `[MANDATORY]` = property test that cannot be skipped
- `*` = optional, can defer to post-MVP

## Execution Order

```
Phase 0 → Phase 1 → Phase 2 → Phase 3 → Phase 4 → Phase 5 → Phase 6 → Phase 7
Package    Shared    Conv Eng   Analysis   New Svc   Endpoints  Legacy    Tests
shared/   Modules   Changes    Changes    Layer      + WS      Cleanup
```

No phase begins until the prior checkpoint passes.

## Tasks

### Phase 0 — Package `shared/` as Installable Module

> Every subsequent phase imports from `shared/`. The package must install cleanly before any other task runs.

- [x] 0.1 Create `shared/pyproject.toml` and `shared/__init__.py` `[NEW]`
  - File: `workspace/shared/pyproject.toml`
  - Create with: package name `cobol-platform-shared`, deps `filelock>=3.12`, `jsonschema>=4.20`, requires-python `>=3.10`
  - Create `workspace/shared/__init__.py` (empty)
  - Add `cobol-platform-shared` to `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/requirements.txt`
  - Add `cobol-platform-shared` to `code-converter-cobol-java/backend_conversion_engine/requirements.txt`
  - Document in README: `pip install -e ./shared`
  - Document Dockerfile snippet: `COPY shared/ ./shared && pip install ./shared`
  - _Requirements: Req 10, Design §2.2_

- [x] 0.2 Verify Install
  - Run `pip install -e ./shared` in a clean virtual env
  - Run `python -c "from shared.platform_config import PlatformConfig; print('OK')"` — must succeed without any `sys.path` addition

- [ ] **Checkpoint 0** — `pip install -e ./shared` succeeds. Both engine environments can import shared modules without path manipulation.

### Phase 1 — Shared Modules

- [x] 1.1 Create `shared/platform_config.py` `[NEW]`
  - File: `workspace/shared/platform_config.py`
  - Implement `PlatformConfig` class with `load(config_path)` and `get(key_path, default)` per Design §3.1
  - `DEFAULTS` dict with all 13 default values (conversion_engine.*, file_lock.*, retry.*, pipeline.*, sse.*, schemas_dir)
  - Create `workspace/platform_config.json` with full structure per Design §2.3
  - Fall back to defaults if file missing; log warning
  - _Requirements: Req 10.1–10.4, Design §3.1_

- [x] 1.2 Create `shared/path_resolver.py` `[NEW]`
  - File: `workspace/shared/path_resolver.py`
  - Implement `PathResolver` with static methods per Design §3.2:
    - `resolve_artifacts_dir(project_dir)` → `project_dir / "analysis"`
    - `resolve_wave_plan_path(project_dir)` → `project_dir / "analysis" / "wave_plan.json"`
    - `resolve_program_dir(artifacts_dir, program_name)` → `analysis/analysis/batch_{name}/` (double `analysis/` confirmed from LLD §9)
    - `resolve_unified_dir(artifacts_dir)` → `unified/`
    - `normalize(path)` — handles both `/` and `\`, returns absolute OS-native, idempotent
    - `validate_exists(path)` — raises `FileNotFoundError` with descriptive message
  - _Requirements: Req 8.1, 8.2, 8.5, Design §3.2_

- [x] 1.3 Create `shared/file_lock.py` `[NEW]`
  - File: `workspace/shared/file_lock.py`
  - Implement `locked_file_operation(file_path, timeout, max_retries, mode)` context manager per Design §3.3
  - `mode="r"` → shared read; `mode="w"` / `mode="r+"` → exclusive write
  - Retries: 1s, 2s, 4s (exponential backoff)
  - Raises `FileLockTimeoutError` after exhausting retries; logs each retry at WARNING
  - _Requirements: Req 4.1–4.5, Design §3.3_

- [x] 1.4 Create JSON Schema files `[NEW]`
  - Directory: `workspace/shared/schemas/`
  - Create `wave_plan.schema.json` per Design §7 — required: `project_id`, `created_at`, `waves`; program status enum with 7 values; `sequence` field
  - Create `enriched_manifest.schema.json` per Design §7 — required: `project_id`, `programs`
  - Create `unified_architecture.schema.json` — required fields from existing output
  - Create `ir.schema.json` — required: `program_id`, `program_name`, `data_division`, `procedure_division`
  - Create `program_summary.schema.json` — required fields from existing output
  - Create `platform_config.schema.json` — mirrors `platform_config.json` structure
  - **Important:** Inspect real output files in `output/{project}/analysis/` before writing schemas
  - _Requirements: Req 2.1, Design §7_

- [x] 1.5 Create `shared/artifact_validator.py` `[NEW]`
  - File: `workspace/shared/artifact_validator.py`
  - Implement `ValidationError` dataclass: `file_path`, `schema_type`, `message`, `json_path`
  - Implement `ArtifactValidator` per Design §3.4:
    - `__init__(schemas_dir)` with schema cache
    - `validate(artifact, schema_type, file_path)` → `List[ValidationError]`
    - `validate_file(file_path, schema_type)` → `List[ValidationError]`
    - `validate_project_artifacts(artifacts_dir)` — validates enriched_manifest, unified_architecture, wave_plan, per-program IR; calls `check_source_files()` per program
    - `check_source_files(program_dir)` → bool (checks `.cbl`/`.cob`/`.cobol` in `source/`)
    - `copy_source_atomic(source_file, program_dir)` — write to `.tmp/` then rename
  - _Requirements: Req 2.1–2.7, Design §3.4_

- [x] 1.6 Property test P17: PlatformConfig defaults
  - Generate random config dicts; verify `get()` returns correct value or documented default

- [x] 1.7 Property test P14: PathResolver normalization
  - Generate random paths with mixed separators; verify absolute OS-native output and idempotence

- [x] 1.8 Property test P8: FileLock retry
  - Simulate lock contention; verify attempt count = `1 + max_retries` and delay sequence = 1s, 2s, 4s

- [ ] **Checkpoint 1** — All shared module unit tests pass. Schema files validate as valid JSON Schema Draft-07. Ask the user if questions arise.

### Phase 2 — Conversion Engine Changes

- [x] 2.1 Load PlatformConfig at startup `[MODIFY]`
  - File: `code-converter-cobol-java/backend_conversion_engine/api/app.py`
  - Add at module top: `from shared.platform_config import PlatformConfig`
  - Add at startup: `platform_config = PlatformConfig.load()`
  - Use `platform_config.get("conversion_engine.port", 8001)` instead of hardcoded port
  - _Requirements: Req 10.3, Design §5.1_

- [x] 2.2 Add SSE event stream endpoint `[MODIFY]`
  - File: `code-converter-cobol-java/backend_conversion_engine/api/app.py`
  - Add module-level: `_event_queues: Dict[str, asyncio.Queue] = {}`
  - Add `emit_event(project_id, event)` function (puts to queue)
  - Add `GET /api/v1/events/{project_id}` endpoint with `StreamingResponse(media_type="text/event-stream")`
    - Generator yields `data: {json}\n\n` from queue
    - Yields `: keepalive\n\n` on 30s timeout
    - Cleans up queue on disconnect
  - _Requirements: Req 7.2–7.4, Design §5.1_

- [x] 2.3 Enhance `ManifestLoader` with validation `[MODIFY]`
  - File: `code-converter-cobol-java/backend_conversion_engine/core/manifest_loader.py`
  - Add to `__init__`: create `ArtifactValidator(schemas_dir)` from config
  - Add `_load_and_validate(file_path, schema_type)` method
  - Replace `load_enriched_manifest()` internals: call `_load_and_validate(path, "enriched_manifest")`
  - Replace `load_unified_architecture()` internals: call `_load_and_validate(path, "unified_architecture")`
  - In `load_ir_files()`: call `_load_and_validate(ir_path, "ir")` per program; on `ValueError` mark program FAILED
  - After loading each program's IR: call `check_source_files(program_dir)` and log WARNING if missing
  - _Requirements: Req 2.4, 2.5, 2.6, 2.7, Design §5.3_

- [x] 2.4 Enhance `WavePlanConsumer` — full rewrite of 5 methods `[MODIFY]`
  - File: `code-converter-cobol-java/backend_conversion_engine/core/wave_plan_consumer.py`
  - Add imports: `locked_file_operation`, `PathResolver`, `PlatformConfig`, `emit_event`
  - Add module-level config: `_LOCK_TIMEOUT`, `_LOCK_RETRIES`, `_MAX_RETRIES`, `_BASE_DELAY`
  - **Replace** `_save_wave_plan()`: use `locked_file_operation(mode="w")`
  - **Replace** `_find_artifacts_dir()` / path logic: use `PathResolver.resolve_program_dir()`
  - **Add** `_convert_program_with_retry(program_name, wave_id)` — retry loop with exponential backoff, logs each attempt
  - **Modify** `convert_wave()`: call `_convert_program_with_retry()`; emit `program_start`, `program_complete`, `wave_summary` SSE events via `emit_event()`
  - **Modify** `_update_status()`: add `updated_at` ISO 8601 + `sequence` counter (max existing + 1); use `locked_file_operation(mode="r+")`
  - **Add** `reset_failed_with_cascade()` — reset FAILED → PENDING; cascade BLOCKED dependents (one-level bound); handle missing dependency graph with WARNING
  - **Add** `_get_program_status(data, program_name)` static helper
  - _Requirements: Req 4.1–4.2, 5.1–5.5, 8.3–8.4, 9.1, Design §5.2_

- [x] 2.5 Property test P9: Retry limits `[MANDATORY]`
  - File: `tests/test_wave_plan_consumer_retry.py`
  - Mock `_run_single_conversion()` to fail N times then succeed
  - Use `hypothesis` with `@settings(max_examples=100)`
  - Generate random `max_retry` values (0–5); verify attempt count = `1 + max_retry` and final status = FAILED on exhaustion
  - **Must pass before Checkpoint 2**

- [x] 2.6 Property test P10: BLOCKED cascade `[MANDATORY]`
  - File: `tests/test_wave_plan_consumer_cascade.py`
  - Generate random wave plans with mixed statuses and dependency graphs
  - Call `reset_failed_with_cascade()`; verify: all FAILED → PENDING; correct BLOCKED cascade; other statuses unchanged
  - **Must pass before Checkpoint 2**

- [x] 2.7 Property test P3: Invalid artifact marks FAILED without blocking
  - Generate wave with K invalid programs; verify exactly K are FAILED and N-K are attempted

- [x] 2.8 Property test P15: Sequence counter monotonically increasing
  - Generate random status update sequences; verify `sequence` is strictly increasing per program

- [ ] **Checkpoint 2** — Conversion Engine starts with `PlatformConfig`. SSE endpoint returns `text/event-stream`. `WavePlanConsumer` uses file locks. Mandatory tests P9, P10 pass.

### Phase 3 — Analysis Engine Changes

- [x] 3.1 Remove `PYTHONPATH` injection from `ConversionEngineManager` `[MODIFY]`
  - File: `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/services/conversion_engine_manager.py`
  - Find and remove any line that modifies `env["PYTHONPATH"]` in subprocess launch
  - Verify subprocess still starts correctly (shared/ is now an installed package)
  - _Requirements: Req 11.1, Design §4.2_

- [x] 3.2 Add health loop and auto-restart to `ConversionEngineManager` `[MODIFY]`
  - File: `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/services/conversion_engine_manager.py`
  - Add instance variables: `_started_at`, `_consecutive_failures`, `_last_health_check`
  - Add `start_health_loop(interval=30)` — async method, runs as `asyncio.Task`
    - Calls `is_healthy()` every `interval` seconds
    - Increments `_consecutive_failures` on failure; resets on success
    - After `health_check_max_failures` (default 3) consecutive failures: calls `restart()`, resets counter
  - Add `restart()` — `stop()` then `start()`, logs event
  - Add properties: `uptime` (seconds since `_started_at`), `last_health_check`, `consecutive_failures`
  - In existing `start()`: set `self._started_at = datetime.utcnow()` on success
  - _Requirements: Req 1.1–1.5, Design §4.2_

- [x] 3.3 Replace legacy code in `ConversionEngineClient` `[MODIFY]`
  - File: `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/services/conversion_engine_client.py`
  - **Delete** `resolve_paths()` static method
  - **Delete** `_get_config()` module-level helper function
  - **Replace** hardcoded `http://localhost:8001` with `PlatformConfig.load().get("conversion_engine.base_url")`
  - **Add** SSE relay logic to `convert_all_waves()` per Design §4.3:
    - Subscribe to `GET {base_url}/api/v1/events/{project_id}` using `httpx.AsyncClient`
    - For each SSE line: parse JSON, call `await progress_hub.emit(project_id, event)`
    - On stream failure: log WARNING, emit `DEGRADED_RELAY` event, fall back to polling
  - _Requirements: Req 8.1–8.3, 10.2, 11.1–11.2, Design §4.3_

- [x] 3.4 Replace raw file writes in `WavePlannerService` `[MODIFY]`
  - File: `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/services/wave_planner_service.py`
  - **Replace** `_locked_read_modify_write()` internals: use `locked_file_operation(mode="r+")`
  - **Replace** `_save_wave_plan()` raw `json.dump()`: use `locked_file_operation(mode="w")`
  - **Replace** `_load_wave_plan()` raw `json.load()`: use `locked_file_operation(mode="r")`
  - _Requirements: Req 4.1, 4.3, Design §4.4_

- [x] 3.5 Update `main.py` lifespan `[MODIFY]`
  - File: `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/main.py`
  - Add after `conversion_engine_manager.start()`: load `PlatformConfig`, store in `app.state`, create `health_task` via `asyncio.create_task(start_health_loop(interval))`
  - Add to shutdown (after `yield`): `health_task.cancel()` with `CancelledError` handling
  - _Requirements: Req 1.1–1.2, 1.4, 10.2, Design §4.1_

- [x] 3.6 Property test P1: Health check restart trigger `[MANDATORY]`
  - File: `tests/test_conversion_engine_manager.py`
  - Generate random sequences of `True/False` health check results using hypothesis
  - Feed to `start_health_loop()` logic (mock `is_healthy()`)
  - Verify: `restart()` called exactly when 3 consecutive failures occur; not called otherwise
  - **Must pass before Checkpoint 3**

- [x] 3.7 Property test P7: Concurrent wave plan writes `[MANDATORY]`
  - File: `tests/test_file_lock_concurrent.py`
  - Use `threading.Thread` to simulate 5 concurrent writers to a temp `wave_plan.json`
  - Each writer uses `locked_file_operation(mode="w")`
  - After all writes: verify file is valid JSON and represents exactly one written value
  - **Must pass before Checkpoint 3**

- [ ] **Checkpoint 3** — Analysis Engine starts with health loop. `ConversionEngineClient` has no hardcoded URLs, no `resolve_paths()`, no `_get_config()`. `WavePlannerService` uses `locked_file_operation()`. Mandatory tests P1, P7 pass.

### Phase 4 — New Services (Analysis Engine)

- [x] 4.1 Create `services/health_aggregator.py` `[NEW]`
  - File: `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/services/health_aggregator.py`
  - Implement `PlatformHealthResponse` dataclass: `overall`, `analysis_engine`, `conversion_engine`, `timestamp`
  - Implement `HealthAggregator.check()`:
    - CE healthy → `HEALTHY`; CE down → `DEGRADED`; unhandled exception → `UNHEALTHY`
    - Always include: both engine statuses, CE `uptime`, `last_health_check` timestamp
  - _Requirements: Req 6.1–6.5, Design §4.5_

- [x] 4.2 Create `services/progress_hub.py` `[NEW]`
  - File: `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/services/progress_hub.py`
  - Implement `ProgressHub` with per-project WebSocket client lists
  - `connect(project_id, ws)` — `await ws.accept()`, add to list
  - `disconnect(project_id, ws)` — remove from list
  - `emit(project_id, event)` — broadcast JSON; catch and remove dead connections
  - Module-level singleton: `progress_hub = ProgressHub()`
  - _Requirements: Req 7.1–7.5, Design §4.5_

- [x] 4.3 Create `services/pipeline_manager.py` `[NEW]`
  - File: `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/services/pipeline_manager.py`
  - Implement `PipelineStatus` enum: `IDLE`, `ANALYZING`, `PLANNING`, `VALIDATING`, `CONVERTING`, `COMPLETED`, `FAILED`
  - Implement `PipelineState` dataclass: `project_id`, `status`, `current_step`, `started_at`, `completed_at`, `error_step`, `error_details`, `progress`
  - Implement `PipelineAlreadyRunningError(Exception)`
  - Module-level: `_active_pipelines: Dict[str, PipelineManager] = {}`
  - Implement `PipelineManager`:
    - `start_pipeline(project_id, project_dir, config)` — checks registry, raises error if running
    - `run(config)` — executes: ANALYZING → PLANNING → VALIDATING → CONVERTING → COMPLETED; halts on failure; removes from registry on completion
    - `get_state()`, `cancel()`
  - Wire `_run_analysis()` to existing `BatchModule.analyze_repository()` or `AnalysisModule.analyze_cobol()`
  - Wire `_run_planning()` to existing `WavePlannerService.generate_wave_plan()`
  - _Requirements: Req 3.1–3.4, Design §4.5_

- [x] 4.4 Property test P5: Pipeline state machine `[MANDATORY]`
  - File: `tests/test_pipeline_manager_states.py`
  - Generate random pipeline configs; mock each step to succeed
  - Verify state sequence: `IDLE → ANALYZING → PLANNING → VALIDATING → CONVERTING → COMPLETED`
  - Verify no step is skipped or reordered
  - **Must pass before Checkpoint 4**

- [x] 4.5 Property test P6: Pipeline failure halts `[MANDATORY]`
  - File: `tests/test_pipeline_manager_failure.py`
  - For each step index (0–4): mock that step to raise an exception
  - Verify: status = `FAILED`, `error_step` = failing step name, no subsequent steps executed
  - **Must pass before Checkpoint 4**

- [x] 4.6 Property test P11: Health status derivation
  - Test all 3 combinations: HEALTHY, DEGRADED, UNHEALTHY

- [x] 4.7 Property test P12: Progress events contain required fields
  - Verify `program_start`, `program_complete`, `wave_summary` events have all required keys

- [x] 4.8 Property test P13: Wave summary consistency
  - Verify `converted + failed + skipped == total`

- [ ] **Checkpoint 4** — `ProgressHub` broadcasts to connected WebSocket test clients. `PipelineManager` rejects concurrent runs with `PipelineAlreadyRunningError`. Mandatory tests P5, P6 pass.

### Phase 5 — New API Endpoints

- [x] 5.1 Add 4 new endpoints to `cobol_conversion_modular.py` `[MODIFY]`
  - File: `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/api/routers/cobol_conversion_modular.py`
  - Add **without modifying any existing endpoints**:
    - `POST /{project_id}/pipeline/run` — calls `PipelineManager.start_pipeline()`; returns HTTP 409 if already running
    - `GET /{project_id}/pipeline/status` — returns `PipelineState.__dict__` from registry
    - `POST /{project_id}/wave-plan/retry-failed` — calls `WavePlanConsumer.reset_failed_with_cascade()`; re-submits via `ConversionEngineClient.convert_all_waves()`
    - `GET /health` (mounted as `/api/v1/health`) — returns `HealthAggregator.check()`
  - **Note:** Verify if `/pipeline/run` and `/pipeline/status` already exist per LLD §3.1 — if so, enhance rather than duplicate
  - _Requirements: Req 3.5–3.6, 5.4–5.5, 6.1, Design §6_

- [x] 5.2 Add WebSocket endpoint `[MODIFY]`
  - File: `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/api/routers/cobol_conversion_modular.py`
  - Add `@router.websocket("/{project_id}/pipeline/progress")`
  - Calls `await progress_hub.connect(project_id, ws)`; enters receive loop; calls `disconnect()` in `finally`
  - _Requirements: Req 7.1, 7.5, Design §6_

- [x] 5.3 Enhance dashboard endpoint with pipeline metrics `[MODIFY]`
  - File: `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/api/routers/cobol_conversion_modular.py`
  - Existing endpoint: `GET /{project_id}/wave-plan/dashboard`
  - Use `locked_file_operation(mode="r")` to read `wave_plan.json`
  - Add `in_progress_count` and `pending_count` to per-wave metrics
  - If pipeline active: include `pipeline_step` and `elapsed_time` from `_active_pipelines`
  - _Requirements: Req 9.2–9.4, Design §6_

- [x] 5.4 Property test P10: Retry-failed via endpoint `[MANDATORY]`
  - File: `tests/test_retry_failed_endpoint.py`
  - Generate random wave plans with mixed statuses
  - Call `POST /{project_id}/wave-plan/retry-failed` via `TestClient`
  - Verify: FAILED → PENDING; BLOCKED cascade correct; other statuses unchanged
  - **Must pass before Checkpoint 5**

- [x] 5.5 Property test P16: Dashboard metrics accuracy
  - Verify `total == sum of all status counts`

- [ ] **Checkpoint 5** — All 4 new endpoints return correct responses. HTTP 409 on concurrent pipeline. WebSocket connection established. Mandatory test P10 passes. Existing endpoints unchanged.

### Phase 6 — Legacy Removal

- [x] 6.1 Delete from `ConversionEngineClient` `[DELETE]`
  - File: `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/services/conversion_engine_client.py`
  - Delete `resolve_paths()` static method entirely
  - Delete `_get_config()` module-level function entirely
  - Delete any line containing `http://localhost:8001` as a string literal
  - Verify: `grep -r "resolve_paths\|_get_config\|localhost:8001" services/conversion_engine_client.py` returns empty
  - _Requirements: Req 11.1–11.2, 11.4_

- [x] 6.2 Delete from `WavePlanConsumer` `[DELETE]`
  - File: `code-converter-cobol-java/backend_conversion_engine/core/wave_plan_consumer.py`
  - Delete old `_save_wave_plan()` raw `json.dump()` body (replaced by `locked_file_operation`)
  - Delete `_find_artifacts_dir()` method body (replaced by `PathResolver`)
  - Verify no call sites remain for deleted logic
  - _Requirements: Req 11.1, 11.3, 11.4_

- [x] 6.3 Delete legacy schema files from Conversion Engine `[DELETE]`
  - File: `code-converter-cobol-java/backend_conversion_engine/config/schema_versions.py`
  - Remove file entirely if only consumer was old schema validator
  - Update any import of `schema_versions` to use `shared.schemas/` path via `PlatformConfig.get("schemas_dir")`
  - _Requirements: Req 11.1, 11.3_

- [x] 6.4 Remove Analysis Engine legacy schema validator (if exists) `[DELETE]`
  - File: `utils/schema_validator.py` (Analysis Engine)
  - If file exists: remove `SchemaVersionMismatchError` and `validate_artifact_schema()`
  - Update all callers to use `ArtifactValidator` from `shared.artifact_validator`
  - _Requirements: Req 11.1, 11.3_

- [x] 6.5 Validate config schema at startup in both engines `[MODIFY]`
  - Analysis Engine `main.py`: after `PlatformConfig.load()`, call `ArtifactValidator.validate_file(config_path, "platform_config")`; log errors, continue with defaults
  - Conversion Engine `api/app.py`: same validation at startup
  - _Requirements: Req 10.5_

- [x] 6.6 Run full existing test suite `[VERIFY]`
  - Run all existing tests in both engines
  - Zero regressions in: wave plan generation, wave conversion, status reporting, dashboard, 9-phase pipeline
  - _Requirements: Req 11.5_

- [x] 6.7 Automated dead-code detection `[NEW]`
  - `pip install vulture`
  - Run: `vulture Code_converter_analysis/ code-converter-cobol-java/ shared/ --min-confidence 80`
  - Run: `pylint Code_converter_analysis/ code-converter-cobol-java/ --disable=all --enable=W0611`
  - Resolve all findings ≥ 80% confidence
  - Commit results to `legacy_removal_audit.txt`
  - _Requirements: Req 11.4_

- [ ] **Checkpoint 6** — Dead-code scan returns zero findings ≥ 80%. `legacy_removal_audit.txt` committed. Full existing test suite passes.

### Phase 7 — Integration Testing

- [x] 7.1 Create COBOL test fixture `[NEW]`
  - Directory: `workspace/test_fixtures/`
  - Commit `test_fixtures/HELLO.cbl` — minimal valid COBOL program (< 50 lines, simple DISPLAY)
  - Run Analysis Engine pipeline against `HELLO.cbl` to generate real artifacts
  - Commit resulting `analysis/` directory as test fixture input

- [x] 7.2 Write end-to-end integration test `[NEW]`
  - File: `tests/integration/test_full_pipeline.py`
  - Start both engines (use `pytest-asyncio` fixtures with `subprocess`)
  - `POST /api/v1/cobol/HELLO_TEST/pipeline/run`
  - Poll `GET /api/v1/cobol/HELLO_TEST/pipeline/status` until `COMPLETED` or 120s timeout
  - Assert: status = `COMPLETED`
  - Assert: at least one `.java` file exists in `conversion_output/`
  - Assert: `wave_plan.json` is valid JSON; all programs have `status = "CONVERTED"`
  - Assert: `GET /api/v1/health` returns `overall: "HEALTHY"`
  - Assert: all program entries have `sequence` field (F-08 check)
  - Assert: second `POST /pipeline/run` during first run returns HTTP 409 (F-02 check)
  - Add to CI: run on every pull request

- [x] 7.3 Remaining optional property tests
  - P2 — Artifact validation round trip
  - P4 — Source file presence check
  - P11 — Health status derivation (all 3 combinations)
  - P12 — Progress events contain required fields
  - P13 — Wave summary event consistency
  - P16 — Dashboard metrics accuracy
  - P17 — PlatformConfig validation and defaults

- [ ] **Checkpoint 7 — FINAL** — Integration test passes end-to-end. All 6 mandatory property tests pass (P1, P5, P6, P7, P9, P10). Full test suite green. Dead-code scan clean. Platform ready for production review.

---

## Mandatory Property Tests Summary

| ID | Property | File | Linked Req | Phase |
|----|----------|------|------------|-------|
| P1 | Health check restart triggers after exactly 3 failures | `tests/test_conversion_engine_manager.py` | 1.3 | 3 |
| P5 | Pipeline state sequence: IDLE→ANALYZING→...→COMPLETED | `tests/test_pipeline_manager_states.py` | 3.1–3.2 | 4 |
| P6 | Pipeline halts at failing step; no subsequent steps run | `tests/test_pipeline_manager_failure.py` | 3.3 | 4 |
| P7 | Concurrent wave_plan.json writes produce valid JSON | `tests/test_file_lock_concurrent.py` | 4.1–4.2 | 3 |
| P9 | Conversion retries exactly 1+max_retries times | `tests/test_wave_plan_consumer_retry.py` | 5.1–5.3 | 2 |
| P10 | Retry-failed: FAILED→PENDING; BLOCKED cascade; others unchanged | `tests/test_wave_plan_consumer_cascade.py` | 5.5 | 2 |

---

## Files Changed — Complete List

### New Files

| File | Phase |
|------|-------|
| `shared/pyproject.toml` | 0 |
| `shared/__init__.py` | 0 |
| `shared/platform_config.py` | 1 |
| `shared/path_resolver.py` | 1 |
| `shared/file_lock.py` | 1 |
| `shared/artifact_validator.py` | 1 |
| `shared/schemas/wave_plan.schema.json` | 1 |
| `shared/schemas/enriched_manifest.schema.json` | 1 |
| `shared/schemas/unified_architecture.schema.json` | 1 |
| `shared/schemas/ir.schema.json` | 1 |
| `shared/schemas/program_summary.schema.json` | 1 |
| `shared/schemas/platform_config.schema.json` | 1 |
| `platform_config.json` | 1 |
| `services/health_aggregator.py` (Analysis Engine) | 4 |
| `services/progress_hub.py` (Analysis Engine) | 4 |
| `services/pipeline_manager.py` (Analysis Engine) | 4 |
| `tests/test_conversion_engine_manager.py` | 3 |
| `tests/test_file_lock_concurrent.py` | 3 |
| `tests/test_pipeline_manager_states.py` | 4 |
| `tests/test_pipeline_manager_failure.py` | 4 |
| `tests/test_wave_plan_consumer_retry.py` | 2 |
| `tests/test_wave_plan_consumer_cascade.py` | 2 |
| `tests/test_retry_failed_endpoint.py` | 5 |
| `tests/integration/test_full_pipeline.py` | 7 |
| `test_fixtures/HELLO.cbl` | 7 |
| `legacy_removal_audit.txt` | 6 |

### Modified Files

| File | What Changes | Phase |
|------|-------------|-------|
| `Analysis: main.py` | Add PlatformConfig, health_task | 3 |
| `Analysis: services/conversion_engine_manager.py` | Add health loop, restart, properties | 3 |
| `Analysis: services/conversion_engine_client.py` | Delete resolve_paths/_get_config; add SSE relay | 3 |
| `Analysis: services/wave_planner_service.py` | Replace raw writes with locked_file_operation | 3 |
| `Analysis: api/routers/cobol_conversion_modular.py` | Add 4 endpoints + WebSocket + dashboard | 5 |
| `Conversion: api/app.py` | Add PlatformConfig, SSE endpoint, emit_event | 2 |
| `Conversion: core/manifest_loader.py` | Add ArtifactValidator, source file check | 2 |
| `Conversion: core/wave_plan_consumer.py` | Replace 5 methods; add retry, cascade, sequence, SSE | 2 |
| `Analysis: requirements.txt` | Add cobol-platform-shared | 0 |
| `Conversion: requirements.txt` | Add cobol-platform-shared | 0 |

### Deleted Files / Symbols

| Symbol / File | Location | Phase |
|---------------|----------|-------|
| `resolve_paths()` static method | Analysis: conversion_engine_client.py | 6 |
| `_get_config()` module function | Analysis: conversion_engine_client.py | 6 |
| Hardcoded `http://localhost:8001` | Analysis: conversion_engine_client.py | 3 |
| `config/schema_versions.py` | Conversion Engine | 6 |
| `utils/schema_validator.py` (if exists) | Analysis Engine | 6 |
| Raw `json.dump()` in `_save_wave_plan()` | Conversion: wave_plan_consumer.py | 2 |
| `_find_artifacts_dir()` method body | Conversion: wave_plan_consumer.py | 2 |
| `PYTHONPATH` injection in subprocess | Analysis: conversion_engine_manager.py | 3 |

## Notes

- Tasks marked with `*` are optional property tests — can be deferred to post-MVP
- Mandatory property tests (P1, P5, P6, P7, P9, P10) cannot be skipped
- `shared/` is an installable Python package (`pip install -e ./shared`), not a PYTHONPATH hack
- Each task references specific requirements and design sections for traceability
- Checkpoints ensure incremental validation after each phase
- Property tests use `hypothesis` with `@settings(max_examples=100)`
- Integration test (Task 7.2) runs in CI on every pull request
