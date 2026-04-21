# Implementation Plan — Analysis + Conversion Engine Integration
## Version: 1.0 | Grounded in Actual Codebase
### Based on: ANALYSIS_ENGINE_HLD/LLD.md + CONVERSION_ENGINE_HLD/LLD.md

---

## How to Read This Plan

- Every task names the **exact file** to create or modify
- Every task names the **exact method / class** to add or change
- `[NEW]` = create from scratch
- `[MODIFY]` = edit existing file — existing logic untouched unless stated
- `[DELETE]` = remove symbol or file
- `[MANDATORY]` = property test — cannot be skipped even for MVP
- `*` = optional, can defer to post-MVP

---

## Execution Order (Required)

```
Phase 0 → Phase 1 → Phase 2 → Phase 3 → Phase 4 → Phase 5 → Phase 6 → Phase 7
   ↓           ↓          ↓          ↓          ↓          ↓          ↓          ↓
 Package    Shared    Conv Eng   Analysis   New Svc   Endpoints  Legacy    Tests
 shared/   Modules   Changes    Changes    Layer      + WS      Cleanup
```

No phase begins until the prior checkpoint passes.

---

## Phase 0 — Package `shared/` as Installable Module

> **Why first:** Every subsequent phase imports from `shared/`.
> The package must install cleanly before any other task runs.

### Task 0.1 — Create `shared/pyproject.toml` `[NEW]`

**File:** `workspace/shared/pyproject.toml`

```toml
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.backends.legacy:build"

[project]
name = "cobol-platform-shared"
version = "0.1.0"
requires-python = ">=3.10"
dependencies = ["filelock>=3.12", "jsonschema>=4.20"]

[tool.setuptools.packages.find]
where = ["."]
include = ["shared*"]
```

- [ ] Create `workspace/shared/pyproject.toml` with content above
- [ ] Create `workspace/shared/__init__.py` (empty)
- [ ] Add `cobol-platform-shared` to `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/requirements.txt`
- [ ] Add `cobol-platform-shared` to `code-converter-cobol-java/backend_conversion_engine/requirements.txt`
- [ ] Document in README: `pip install -e ./shared`
- [ ] Document Dockerfile snippet: `COPY shared/ ./shared && pip install ./shared`

### Task 0.2 — Verify Install

- [ ] Run `pip install -e ./shared` in a clean virtual env
- [ ] Run `python -c "from shared.platform_config import PlatformConfig; print('OK')"` — must succeed without any `sys.path` addition

---

## ✓ Checkpoint 0

`pip install -e ./shared` succeeds. Both engine environments can import shared modules without path manipulation.

---

## Phase 1 — Shared Modules

### Task 1.1 — `shared/platform_config.py` `[NEW]`

**File:** `workspace/shared/platform_config.py`

- [ ] Implement `PlatformConfig` class with:
  - `load(config_path: Optional[Path] = None) -> PlatformConfig` — loads `workspace/platform_config.json`; logs warning and uses defaults if missing
  - `get(key_path: str, default: Any = None) -> Any` — dot-notation nested key access (e.g., `"conversion_engine.port"`)
- [ ] Implement `DEFAULTS` dict with all 13 default values (see design doc Section 3.1)
- [ ] Create `workspace/platform_config.json` with full structure (see design doc Section 2.3)

### Task 1.2 — `shared/path_resolver.py` `[NEW]`

**File:** `workspace/shared/path_resolver.py`

- [ ] Implement `PathResolver` with static methods:
  - `resolve_artifacts_dir(project_dir: Path) -> Path`
  - `resolve_wave_plan_path(project_dir: Path) -> Path` → `{project}/analysis/wave_plan.json`
  - `resolve_program_dir(artifacts_dir: Path, program_name: str) -> Path` → `analysis/analysis/batch_{name}/`
  - `resolve_unified_dir(artifacts_dir: Path) -> Path` → `unified/`
  - `normalize(path: Path) -> Path` — handles both `/` and `\`, returns absolute OS-native, idempotent
  - `validate_exists(path: Path) -> None` — raises `FileNotFoundError` with descriptive message

> **Critical:** `resolve_program_dir()` must produce `analysis/analysis/batch_{name}/` (double `analysis/`), confirmed from Analysis Engine LLD Section 9.

### Task 1.3 — `shared/file_lock.py` `[NEW]`

**File:** `workspace/shared/file_lock.py`

- [ ] Implement `locked_file_operation(file_path, timeout, max_retries, mode)` context manager
  - `mode="r"` → shared read lock (multiple concurrent reads allowed)
  - `mode="w"` or `mode="r+"` → exclusive write lock
  - Retries: 1s, 2s, 4s (exponential backoff)
  - Raises `FileLockTimeoutError` after exhausting retries
  - Logs each retry attempt at `WARNING` level
- [ ] Implement `FileLockTimeoutError(Exception)`

### Task 1.4 — JSON Schema Files `[NEW]`

**Directory:** `workspace/shared/schemas/`

- [ ] Create `wave_plan.schema.json` — required: `project_id`, `created_at`, `waves[].wave_id`, `waves[].programs[].program_name`, `waves[].programs[].status` (enum includes `NOT_STARTED` from existing Conversion Engine code)
- [ ] Create `enriched_manifest.schema.json` — required: `project_id`, `programs[].program_name`
- [ ] Create `unified_architecture.schema.json` — required fields from existing `unified_architecture.json` output
- [ ] Create `ir.schema.json` — required: `program_id`, `program_name`, `data_division`, `procedure_division`
- [ ] Create `program_summary.schema.json` — required fields from existing `_summary.json` output
- [ ] Create `platform_config.schema.json` — mirrors `platform_config.json` structure
- [ ] Validate all 6 schema files: `python -m jsonschema --instance /dev/null shared/schemas/wave_plan.schema.json` (expect schema-not-instance error, not parse error)

> **Important:** Look at real output files in `output/{project}/analysis/` before writing schemas.
> The schemas must match the actual artifact structure, not assumed structure.

### Task 1.5 — `shared/artifact_validator.py` `[NEW]`

**File:** `workspace/shared/artifact_validator.py`

- [ ] Implement `ValidationError` dataclass: `file_path`, `schema_type`, `message`, `json_path`
- [ ] Implement `ArtifactValidator`:
  - `__init__(schemas_dir: Path)`
  - `validate(artifact: dict, schema_type: str, file_path: str) -> List[ValidationError]`
  - `validate_file(file_path: Path, schema_type: str) -> List[ValidationError]`
  - `validate_project_artifacts(artifacts_dir: Path) -> List[ValidationError]` — validates enriched_manifest, unified_architecture, wave_plan, and per-program IR files; calls `check_source_files()` per program
  - `check_source_files(program_dir: Path) -> bool` — checks `{program_dir}/source/` for `.cbl`/`.cob`/`.cobol`
  - `copy_source_atomic(source_file: Path, program_dir: Path) -> None` — write to `.tmp/` then rename

### Task 1.6* — Property test P17: PlatformConfig

- [ ] Generate random config dicts; verify `get()` returns correct value or documented default

### Task 1.7* — Property test P14: PathResolver normalization

- [ ] Generate random paths with mixed separators; verify absolute OS-native output and idempotence

### Task 1.8* — Property test P8: FileLock retry

- [ ] Simulate lock contention; verify attempt count = `1 + max_retries` and delay sequence = 1s, 2s, 4s

---

## ✓ Checkpoint 1

All shared module unit tests pass. Schema files validate as valid JSON Schema Draft-07. Ask the user if questions arise.

---

## Phase 2 — Conversion Engine Changes

### Task 2.1 — Load PlatformConfig at startup `[MODIFY]`

**File:** `code-converter-cobol-java/backend_conversion_engine/api/app.py`

- [ ] Add at module top: `from shared.platform_config import PlatformConfig`
- [ ] Add at startup: `platform_config = PlatformConfig.load()`
- [ ] Use `platform_config.get("conversion_engine.port", 8001)` instead of hardcoded port

### Task 2.2 — Add SSE event stream endpoint `[MODIFY]`

**File:** `code-converter-cobol-java/backend_conversion_engine/api/app.py`

- [ ] Add module-level: `_event_queues: Dict[str, asyncio.Queue] = {}`
- [ ] Add `emit_event(project_id: str, event: dict) -> None` function (puts to queue)
- [ ] Add `GET /api/v1/events/{project_id}` endpoint with `StreamingResponse(media_type="text/event-stream")`
  - Generator yields `data: {json}\n\n` from queue
  - Yields `: keepalive\n\n` on 30s timeout
  - Cleans up queue on disconnect

### Task 2.3 — Enhance `ManifestLoader` with validation `[MODIFY]`

**File:** `code-converter-cobol-java/backend_conversion_engine/core/manifest_loader.py`

- [ ] Add to `__init__`: create `ArtifactValidator(schemas_dir)` from config
- [ ] Add `_load_and_validate(file_path: Path, schema_type: str) -> dict` method
- [ ] Replace `load_enriched_manifest()` internals: call `_load_and_validate(path, "enriched_manifest")`
- [ ] Replace `load_unified_architecture()` internals: call `_load_and_validate(path, "unified_architecture")`
- [ ] In `load_ir_files()`: call `_load_and_validate(ir_path, "ir")` per program; on `ValueError` mark program as FAILED in caller context
- [ ] After loading each program's IR: call `self._validator.check_source_files(program_dir)` and log WARNING if missing

### Task 2.4 — Enhance `WavePlanConsumer` — full rewrite of 5 methods `[MODIFY]`

**File:** `code-converter-cobol-java/backend_conversion_engine/core/wave_plan_consumer.py`

- [ ] Add imports: `from shared.file_lock import locked_file_operation`, `from shared.path_resolver import PathResolver`, `from shared.platform_config import PlatformConfig`
- [ ] Add import: `from api.app import emit_event`
- [ ] Add module-level config load for `_LOCK_TIMEOUT`, `_LOCK_RETRIES`, `_MAX_RETRIES`, `_BASE_DELAY`
- [ ] **Replace** `_save_wave_plan()`: use `locked_file_operation(mode="w")`
- [ ] **Replace** `_find_artifacts_dir()` / path logic: use `PathResolver.resolve_program_dir()`
- [ ] **Add** `_convert_program_with_retry(program_name, wave_id) -> dict` — retry loop, logs each attempt
- [ ] **Modify** `convert_wave()`: call `_convert_program_with_retry()`; emit `program_start`, `program_complete`, `wave_summary` SSE events
- [ ] **Modify** `_update_status()`: add `updated_at` ISO 8601 + `sequence` counter (max existing + 1); use `locked_file_operation(mode="r+")`
- [ ] **Add** `reset_failed_with_cascade() -> dict` — reset FAILED → PENDING; cascade BLOCKED dependents (one-level bound); handle missing dependency graph with WARNING

### Task 2.5 — Property test P9: Retry limits `[MANDATORY]`

**File:** `tests/test_wave_plan_consumer_retry.py`

- [ ] Mock `_run_single_conversion()` to fail N times then succeed
- [ ] Use `hypothesis` with `@settings(max_examples=100)`
- [ ] Generate random `max_retry` values (0–5); verify attempt count = `1 + max_retry` and final status = FAILED on exhaustion
- [ ] **This test must pass before Checkpoint 2**

### Task 2.6 — Property test P10: BLOCKED cascade `[MANDATORY]`

**File:** `tests/test_wave_plan_consumer_cascade.py`

- [ ] Generate random wave plans with mixed statuses and dependency graphs
- [ ] Call `reset_failed_with_cascade()`
- [ ] Verify: all FAILED → PENDING; correct BLOCKED cascade; other statuses unchanged
- [ ] **This test must pass before Checkpoint 2**

### Task 2.7* — Property test P3: Invalid artifact marks FAILED without blocking

- [ ] Generate wave with K invalid programs; verify exactly K are FAILED and N-K are attempted

### Task 2.8* — Property test P15: Sequence counter monotonically increasing

- [ ] Generate random status update sequences; verify `sequence` is strictly increasing per program

---

## ✓ Checkpoint 2

Conversion Engine starts cleanly with `PlatformConfig`. SSE endpoint at `GET /api/v1/events/{test_project_id}` returns `text/event-stream`. `WavePlanConsumer` uses file locks. Mandatory tests P9, P10 pass. Ask the user if questions arise.

---

## Phase 3 — Analysis Engine Changes

### Task 3.1 — Remove `PYTHONPATH` injection from `ConversionEngineManager` `[MODIFY]`

**File:** `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/services/conversion_engine_manager.py`

- [ ] Find and remove any line that modifies `env["PYTHONPATH"]` in the subprocess launch
- [ ] Verify the subprocess still starts correctly (shared/ is now an installed package)

### Task 3.2 — Add health loop and auto-restart to `ConversionEngineManager` `[MODIFY]`

**File:** `services/conversion_engine_manager.py`

- [ ] Add instance variables: `_started_at`, `_consecutive_failures`, `_last_health_check`
- [ ] Add `start_health_loop(interval: int = 30) -> None` — async method, `asyncio.Task`
  - Calls `is_healthy()` every `interval` seconds
  - Increments `_consecutive_failures` on failure; resets on success
  - After `health_check_max_failures` consecutive failures: calls `restart()`, resets counter
- [ ] Add `restart() -> bool` — `stop()` then `start()`, logs event
- [ ] Add `uptime` property (seconds since `_started_at`)
- [ ] Add `last_health_check` property
- [ ] Add `consecutive_failures` property
- [ ] In existing `start()`: set `self._started_at = datetime.utcnow()` on success

### Task 3.3 — Replace legacy code in `ConversionEngineClient` `[MODIFY]`

**File:** `services/conversion_engine_client.py`

- [ ] **Delete** `resolve_paths()` static method
- [ ] **Delete** `_get_config()` module-level helper function
- [ ] **Replace** hardcoded `http://localhost:8001` with `PlatformConfig.load().get("conversion_engine.base_url")`
- [ ] **Add** SSE relay logic to `convert_all_waves()` (see design doc Section 4.3)
  - Subscribe to `GET {base_url}/api/v1/events/{project_id}` using `httpx.AsyncClient`
  - For each SSE line: parse JSON, call `await progress_hub.emit(project_id, event)`
  - On stream failure: log WARNING, emit `DEGRADED_RELAY` event, fall back to polling `wave_plan.json`

### Task 3.4 — Replace raw file writes in `WavePlannerService` `[MODIFY]`

**File:** `services/wave_planner_service.py`

- [ ] **Replace** `_locked_read_modify_write()` internals: import and use `locked_file_operation(mode="r+")`
- [ ] **Replace** `_save_wave_plan()` raw `json.dump()`: use `locked_file_operation(mode="w")`
- [ ] **Replace** `_load_wave_plan()` raw `json.load()`: use `locked_file_operation(mode="r")` (shared read lock)

### Task 3.5 — Update `main.py` lifespan `[MODIFY]`

**File:** `main.py`

- [ ] Add after `conversion_engine_manager.start()`:
  ```python
  platform_config = PlatformConfig.load()
  app.state.platform_config = platform_config
  interval = platform_config.get("conversion_engine.health_check_interval_seconds", 30)
  health_task = asyncio.create_task(conversion_engine_manager.start_health_loop(interval))
  ```
- [ ] Add to shutdown (after `yield`):
  ```python
  health_task.cancel()
  try: await health_task
  except asyncio.CancelledError: pass
  ```

### Task 3.6 — Property test P1: Health check restart trigger `[MANDATORY]`

**File:** `tests/test_conversion_engine_manager.py`

- [ ] Generate random sequences of `True/False` health check results using hypothesis
- [ ] Feed to `start_health_loop()` logic (mock `is_healthy()`)
- [ ] Verify: `restart()` called exactly when 3 consecutive failures occur; not called otherwise
- [ ] **This test must pass before Checkpoint 3**

### Task 3.7 — Property test P7: Concurrent wave plan writes `[MANDATORY]`

**File:** `tests/test_file_lock_concurrent.py`

- [ ] Use `threading.Thread` to simulate 5 concurrent writers to a temp `wave_plan.json`
- [ ] Each writer uses `locked_file_operation(mode="w")`
- [ ] After all writes: verify file is valid JSON and represents exactly one written value
- [ ] **This test must pass before Checkpoint 3**

---

## ✓ Checkpoint 3

Analysis Engine starts with health loop running. `ConversionEngineClient` has no hardcoded URLs, no `resolve_paths()`, no `_get_config()`. `WavePlannerService` uses `locked_file_operation()`. Mandatory tests P1, P7 pass. Ask the user if questions arise.

---

## Phase 4 — New Services (Analysis Engine)

### Task 4.1 — Create `services/health_aggregator.py` `[NEW]`

**File:** `services/health_aggregator.py`

- [ ] Implement `PlatformHealthResponse` dataclass: `overall`, `analysis_engine`, `conversion_engine`, `timestamp`
- [ ] Implement `HealthAggregator.check() -> PlatformHealthResponse`:
  - Try block: call `conversion_engine_manager.is_healthy()`
    - CE healthy → `HEALTHY`
    - CE down → `DEGRADED`
  - Except block: any unhandled exception → `UNHEALTHY` with `error=str(e)`
  - Always include: both engine statuses, CE `uptime`, `last_health_check` timestamp

### Task 4.2 — Create `services/progress_hub.py` `[NEW]`

**File:** `services/progress_hub.py`

- [ ] Implement `ProgressHub` with per-project WebSocket client lists
- [ ] `connect(project_id, ws)` — `await ws.accept()`, add to list
- [ ] `disconnect(project_id, ws)` — remove from list
- [ ] `emit(project_id, event)` — broadcast JSON to all connected clients; catch and remove dead connections
- [ ] Module-level singleton: `progress_hub = ProgressHub()`

### Task 4.3 — Create `services/pipeline_manager.py` `[NEW]`

**File:** `services/pipeline_manager.py`

- [ ] Implement `PipelineStatus` enum: `IDLE`, `ANALYZING`, `PLANNING`, `VALIDATING`, `CONVERTING`, `COMPLETED`, `FAILED`
- [ ] Implement `PipelineState` dataclass: `project_id`, `status`, `current_step`, `started_at`, `completed_at`, `error_step`, `error_details`, `progress`
- [ ] Implement `PipelineAlreadyRunningError(Exception)`
- [ ] Module-level: `_active_pipelines: Dict[str, PipelineManager] = {}`
- [ ] Implement `PipelineManager`:
  - `start_pipeline(project_id, project_dir, config) -> PipelineManager` — checks registry, raises 409 error if running
  - `run(config) -> PipelineState` — executes 5 steps in order; halts on failure; removes from registry on completion
  - `get_state() -> PipelineState`
  - `cancel() -> None`
- [ ] Wire `_run_analysis()` to existing `BatchModule.analyze_repository()` or `AnalysisModule.analyze_cobol()`
- [ ] Wire `_run_planning()` to existing `WavePlannerService.generate_wave_plan()`

### Task 4.4 — Property test P5: Pipeline state machine `[MANDATORY]`

**File:** `tests/test_pipeline_manager_states.py`

- [ ] Generate random pipeline configs; mock each step to succeed
- [ ] Verify state sequence: `IDLE → ANALYZING → PLANNING → VALIDATING → CONVERTING → COMPLETED`
- [ ] Verify no step is skipped or reordered
- [ ] **This test must pass before Checkpoint 4**

### Task 4.5 — Property test P6: Pipeline failure halts `[MANDATORY]`

**File:** `tests/test_pipeline_manager_failure.py`

- [ ] For each step index (0–4): mock that step to raise an exception
- [ ] Verify: status = `FAILED`, `error_step` = failing step name, no subsequent steps executed
- [ ] **This test must pass before Checkpoint 4**

---

## ✓ Checkpoint 4

`ProgressHub` broadcasts to connected WebSocket test clients. `PipelineManager` rejects concurrent runs with `PipelineAlreadyRunningError`. Mandatory tests P5, P6 pass. Ask the user if questions arise.

---

## Phase 5 — New API Endpoints

### Task 5.1 — Add 4 new endpoints to `cobol_conversion_modular.py` `[MODIFY]`

**File:** `api/routers/cobol_conversion_modular.py`

Add these endpoints **without modifying any existing endpoints**:

- [ ] `POST /{project_id}/pipeline/run` — calls `PipelineManager.start_pipeline()`; returns HTTP 409 if already running
- [ ] `GET /{project_id}/pipeline/status` — returns `PipelineState.__dict__` from registry
- [ ] `POST /{project_id}/wave-plan/retry-failed` — calls `WavePlanConsumer.reset_failed_with_cascade()`; re-submits via `ConversionEngineClient.convert_all_waves()`
- [ ] `GET /health` (at `router` level, mounted as `/api/v1/health`) — returns `HealthAggregator.check()`

> **Note:** The existing `/pipeline/run` and `/pipeline/status` endpoints already exist per the LLD (Section 3.1). **Verify before adding** — if they exist, enhance them rather than creating duplicates.

### Task 5.2 — Add WebSocket endpoint `[MODIFY]`

**File:** `api/routers/cobol_conversion_modular.py`

- [ ] Add `@router.websocket("/{project_id}/pipeline/progress")` endpoint
  - Calls `await progress_hub.connect(project_id, ws)`
  - Enters receive loop to keep connection alive
  - Calls `progress_hub.disconnect()` in `finally`

### Task 5.3 — Enhance dashboard endpoint with pipeline metrics `[MODIFY]`

**File:** `api/routers/cobol_conversion_modular.py` — existing `/{project_id}/wave-plan/dashboard`

- [ ] Use `locked_file_operation(mode="r")` to read `wave_plan.json`
- [ ] Add `in_progress_count` and `pending_count` to per-wave metrics
- [ ] If pipeline active for project: include `pipeline_step` and `elapsed_time` from `_active_pipelines[project_id].get_state()`

### Task 5.4 — Property test P10: Retry-failed via endpoint `[MANDATORY]`

**File:** `tests/test_retry_failed_endpoint.py`

- [ ] Generate random wave plans with mixed statuses
- [ ] Call `POST /{project_id}/wave-plan/retry-failed` via `TestClient`
- [ ] Verify: FAILED → PENDING; BLOCKED cascade correct; other statuses unchanged
- [ ] **This test must pass before Checkpoint 5**

---

## ✓ Checkpoint 5

All 4 new endpoints return correct responses. HTTP 409 on concurrent pipeline. WebSocket connection established and receives test events. Mandatory test P10 passes. Existing endpoints still return same responses as before. Ask the user if questions arise.

---

## Phase 6 — Legacy Removal

### Task 6.1 — Delete from `ConversionEngineClient` `[DELETE]`

**File:** `services/conversion_engine_client.py`

- [ ] Delete `resolve_paths()` static method entirely
- [ ] Delete `_get_config()` module-level function entirely
- [ ] Delete any line containing `http://localhost:8001` as a string literal
- [ ] Run: `grep -r "resolve_paths\|_get_config\|localhost:8001" services/conversion_engine_client.py` → must return empty

### Task 6.2 — Delete from `WavePlanConsumer` `[DELETE]`

**File:** `core/wave_plan_consumer.py`

- [ ] Delete old `_save_wave_plan()` raw `json.dump()` body (replaced by `locked_file_operation`)
- [ ] Delete `_find_artifacts_dir()` method body (replaced by `PathResolver`)
- [ ] Verify no call sites remain for deleted logic

### Task 6.3 — Delete legacy schema files from Conversion Engine `[DELETE]`

**File:** `code-converter-cobol-java/backend_conversion_engine/config/schema_versions.py`

- [ ] Remove the file entirely if the only consumer was the old schema validator
- [ ] Update any import of `schema_versions` to use `shared.schemas/` path via `PlatformConfig.get("schemas_dir")`

### Task 6.4 — Remove Analysis Engine legacy schema validator (if it exists) `[DELETE]`

**File:** `utils/schema_validator.py` (Analysis Engine)

- [ ] If file exists: remove `SchemaVersionMismatchError` and `validate_artifact_schema()` function
- [ ] Update all callers to use `ArtifactValidator` from `shared.artifact_validator`

### Task 6.5 — Validate config schema at startup in both engines `[MODIFY]`

- [ ] **Analysis Engine `main.py`**: after `PlatformConfig.load()`, call `ArtifactValidator(schemas_dir).validate_file(config_path, "platform_config")`; log errors, continue with defaults
- [ ] **Conversion Engine `api/app.py`**: same validation at startup

### Task 6.6 — Run full existing test suite `[VERIFY]`

- [ ] Run all existing tests in both engines
- [ ] Zero regressions in: wave plan generation, wave conversion, status reporting, dashboard, 9-phase pipeline

### Task 6.7 — Automated dead-code detection `[NEW]`

- [ ] `pip install vulture`
- [ ] Run: `vulture Code_converter_analysis/ code-converter-cobol-java/ shared/ --min-confidence 80`
- [ ] Run: `pylint Code_converter_analysis/ code-converter-cobol-java/ --disable=all --enable=W0611`
- [ ] Resolve all findings ≥ 80% confidence
- [ ] Commit results to `legacy_removal_audit.txt`

---

## ✓ Checkpoint 6

Dead-code scan returns zero findings ≥ 80%. `legacy_removal_audit.txt` committed. Full existing test suite passes. Ask the user if questions arise.

---

## Phase 7 — Integration Testing

### Task 7.1 — Create COBOL test fixture `[NEW]`

**Directory:** `workspace/test_fixtures/`

- [ ] Commit `test_fixtures/HELLO.cbl` — minimal valid COBOL program (< 50 lines, simple DISPLAY statement)
- [ ] Run the Analysis Engine's existing analysis pipeline against `HELLO.cbl` to generate real artifacts
- [ ] Commit the resulting `analysis/` directory as test fixture input

### Task 7.2 — Write end-to-end integration test `[NEW]`

**File:** `tests/integration/test_full_pipeline.py`

- [ ] Start both engines (use `pytest-asyncio` fixtures with `subprocess`)
- [ ] `POST /api/v1/cobol/HELLO_TEST/pipeline/run`
- [ ] Poll `GET /api/v1/cobol/HELLO_TEST/pipeline/status` until `COMPLETED` or 120s timeout
- [ ] Assert status = `COMPLETED`
- [ ] Assert at least one `.java` file exists in `conversion_output/`
- [ ] Assert `wave_plan.json` is valid JSON; all programs have `status = "CONVERTED"`
- [ ] Assert `GET /api/v1/health` returns `overall: "HEALTHY"`
- [ ] Assert all program entries in `wave_plan.json` have `sequence` field (F-08 check)
- [ ] Assert second `POST /pipeline/run` during first run returns HTTP 409 (F-02 check)
- [ ] Add to CI: run on every pull request

### Task 7.3* — Remaining optional property tests

- [ ] P2 — Artifact validation round trip
- [ ] P4 — Source file presence check
- [ ] P11 — Health status derivation (all 3 combinations)
- [ ] P12 — Progress events contain required fields
- [ ] P13 — Wave summary event consistency (`converted + failed + skipped == total`)
- [ ] P16 — Dashboard metrics accuracy (`total == sum of all status counts`)
- [ ] P17 — PlatformConfig validation and defaults

---

## ✓ Checkpoint 7 — FINAL

Integration test passes end-to-end. All 6 mandatory property tests pass (P1, P5, P6, P7, P9, P10). Full test suite green. Dead-code scan clean. Platform ready for production review.

---

## Mandatory Property Tests Summary

| ID | Property | File to Create | Linked Req |
|----|----------|----------------|------------|
| P1 | Health check restart triggers after exactly 3 failures | `tests/test_conversion_engine_manager.py` | 1.3 |
| P5 | Pipeline state sequence: `IDLE→ANALYZING→PLANNING→VALIDATING→CONVERTING→COMPLETED` | `tests/test_pipeline_manager_states.py` | 3.1–3.2 |
| P6 | Pipeline halts at failing step; no subsequent steps run | `tests/test_pipeline_manager_failure.py` | 3.3 |
| P7 | Concurrent `wave_plan.json` writes produce valid JSON (no corruption) | `tests/test_file_lock_concurrent.py` | 4.1–4.2 |
| P9 | Conversion retries exactly `1 + max_retries` times; final status = FAILED | `tests/test_wave_plan_consumer_retry.py` | 5.1–5.3 |
| P10 | Retry-failed: FAILED → PENDING; BLOCKED cascade; others unchanged | `tests/test_wave_plan_consumer_cascade.py` | 5.5 |

---

## Files Changed — Complete List

### New Files (Create)

| File | Phase |
|------|-------|
| `workspace/shared/pyproject.toml` | 0 |
| `workspace/shared/__init__.py` | 0 |
| `workspace/shared/platform_config.py` | 1 |
| `workspace/shared/path_resolver.py` | 1 |
| `workspace/shared/file_lock.py` | 1 |
| `workspace/shared/artifact_validator.py` | 1 |
| `workspace/shared/schemas/wave_plan.schema.json` | 1 |
| `workspace/shared/schemas/enriched_manifest.schema.json` | 1 |
| `workspace/shared/schemas/unified_architecture.schema.json` | 1 |
| `workspace/shared/schemas/ir.schema.json` | 1 |
| `workspace/shared/schemas/program_summary.schema.json` | 1 |
| `workspace/shared/schemas/platform_config.schema.json` | 1 |
| `workspace/platform_config.json` | 1 |
| `Analysis Engine: services/health_aggregator.py` | 4 |
| `Analysis Engine: services/progress_hub.py` | 4 |
| `Analysis Engine: services/pipeline_manager.py` | 4 |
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

### Modified Files (Add or Change Methods)

| File | What Changes | Phase |
|------|-------------|-------|
| `Analysis Engine: main.py` | Add `PlatformConfig.load()`, `start_health_loop()` task | 3 |
| `Analysis Engine: services/conversion_engine_manager.py` | Add `start_health_loop()`, `restart()`, properties | 3 |
| `Analysis Engine: services/conversion_engine_client.py` | Delete `resolve_paths()`, `_get_config()`; add SSE relay | 3 |
| `Analysis Engine: services/wave_planner_service.py` | Replace raw file writes with `locked_file_operation()` | 3 |
| `Analysis Engine: api/routers/cobol_conversion_modular.py` | Add 4 endpoints + WebSocket + dashboard enhancement | 5 |
| `Conversion Engine: api/app.py` | Add `PlatformConfig`, `_event_queues`, SSE endpoint | 2 |
| `Conversion Engine: core/manifest_loader.py` | Add `ArtifactValidator` calls and source file check | 2 |
| `Conversion Engine: core/wave_plan_consumer.py` | Replace 5 methods; add retry, cascade, sequence, SSE | 2 |
| `Analysis Engine: requirements.txt` | Add `cobol-platform-shared` | 0 |
| `Conversion Engine: requirements.txt` | Add `cobol-platform-shared` | 0 |

### Deleted Files / Symbols

| Symbol / File | Location | Phase |
|---------------|----------|-------|
| `ConversionEngineClient.resolve_paths()` | Analysis Engine | 6 |
| `_get_config()` module function | Analysis Engine | 6 |
| Hardcoded `http://localhost:8001` | Analysis Engine | 3 |
| `config/schema_versions.py` | Conversion Engine | 6 |
| `utils/schema_validator.py` | Analysis Engine (if exists) | 6 |
| Raw `json.dump()` in `_save_wave_plan()` | Conversion Engine | 2 |
| `_find_artifacts_dir()` method body | Conversion Engine | 2 |
| `PYTHONPATH` injection in subprocess launch | Analysis Engine | 3 |
