# Optimization Opportunities — COBOL to Java Analysis & Conversion Engine

> Code review date: April 2026
> Scope: `backend_engine_cbl_java/main.py` and all referenced modules

---

## Analysis Engine

### Critical

| # | Issue | File(s) | Impact |
|---|-------|---------|--------|
| 1 | **ProjectOverviewService: N×6 redundant IR file reads** — `get_project_overview` calls 6 private methods (`_get_project_statistics`, `_get_classification_breakdown`, `_get_sql_analysis`, `_get_table_usage`, `_get_data_flow_insights`, `_get_programs_summary`), each independently `json.load()`-ing every IR file. For 50 programs → 300 file reads when 50 would suffice. | `services/project_overview_service.py` | ~80% latency reduction on overview endpoint |
| 2 | **`list_projects` rescans entire disk on every call** — Every `GET /api/v1/projects` triggers `scan_existing_projects()` which walks the output directory, runs 16 glob patterns per project, stats files, and generates UUIDs. | `api/routers/projects.py` | Blocks event loop; O(projects × files) on every list call |
| 3 | **`projects_db` is an unprotected dict shared across async + threaded contexts** — Mutated from async endpoints, background threads (`run_analysis_job`), and lifespan startup with no lock. Can cause `RuntimeError: dictionary changed size during iteration`. | `api/routers/projects.py`, `api/routers/analysis_jobs.py`, `main.py` | Race condition / crash under concurrent load |
| 4 | **`get_repo_summary` calls blocking LLM generation on the async event loop** — `generate_repo_summary()` is synchronous and called inside an `async def` endpoint without `asyncio.to_thread()`. Freezes all HTTP handling during LLM inference. | `main.py` (line ~680), `services/project_overview_service.py` | Event loop starvation under load |

### High

| # | Issue | File(s) | Impact |
|---|-------|---------|--------|
| 5 | **Stage 6: repeated ThreadPoolExecutor creation** — 4–5 separate `ThreadPoolExecutor` instances are created and torn down sequentially (IR enhancement, re-classification, host-variable linking, blueprint aggregation). Each incurs thread pool spin-up/down overhead. | `modules/batch/services/batch_orchestrator.py` (`_stage6_unified_blueprint_generation`) | Wasted wall-clock time on pool lifecycle |
| 6 | **IRCache single-lock contention** — All `get()`/`put()` operations serialize through one `threading.Lock()`. During Stage 6 parallel processing with 8 workers, this becomes a bottleneck. | `utils/ir_cache.py` | Thread starvation in parallel stages |
| 7 | **`scan_existing_projects` globs with 16 patterns per project** — Runs 8 `*_source.{ext}` globs, then 8 more `*.{ext}` globs per project. Each glob recursively walks the entire project tree including deep `analysis/analysis/batch_*/` structures. | `api/routers/projects.py` (`scan_existing_projects`) | Slow startup + slow list endpoint |
| 8 | **`output_list` endpoint: synchronous recursive directory walk** — `sum(f.stat().st_size for f in p.rglob("*"))` recursively walks every project directory to compute size on every API call, blocking the event loop. | `main.py` (line ~430) | Blocks event loop for large output dirs |
| 9 | **`start_batch_conversion` and `run_analysis_job` duplicate the entire analysis flow** — Both instantiate `BatchModule`, call `analyze_repository`, update `projects_db`, and auto-generate wave plan. ~60 lines of duplicated logic that will drift. | `api/routers/cobol_conversion_modular.py`, `api/routers/analysis_jobs.py` | Maintenance risk; bug fixes applied to one path but not the other |
| 10 | **Wave plan generated twice after analysis** — Both `run_analysis_job` and `start_batch_conversion` call `WavePlannerService().generate_wave_plan()` after analysis. If both code paths are reachable for the same project, the plan is regenerated unnecessarily. | `api/routers/analysis_jobs.py`, `api/routers/cobol_conversion_modular.py` | Wasted compute (wave planning touches disk + dependency graph) |

### Medium

| # | Issue | File(s) | Impact |
|---|-------|---------|--------|
| 11 | **Session store has no expiry — unbounded memory growth** — `sessions` dict grows forever. Abandoned sessions (user closes browser) are never cleaned up. `created_at` is stored but never checked. | `api/routers/auth.py` | Memory leak over time |
| 12 | **`JobManager.cleanup_old_jobs` is never called** — The method exists but nothing invokes it. `job_manager.jobs` grows unbounded. | `api/services/job_manager.py` | Memory leak over time |
| 13 | **`AnalysisOrchestrator` IR rebuild skip is broken for re-analysis** — Skips IR rebuild if files exist (`if ir_path.exists()`), but `conversion_id` is always `batch_{stem}`. Re-analyzing modified source code returns stale IR when called via single-file endpoint. | `modules/analysis/services/analysis_orchestrator.py` | Stale analysis results on re-run |
| 14 | **Excessive logging in Stage 2** — Every program submission, completion, byte count, and result is logged individually at INFO level. For 100+ programs this generates thousands of log lines. | `modules/batch/services/batch_orchestrator.py` | Log noise; minor I/O overhead |
| 15 | **`_stage6_unified_blueprint_generation` is a 450-line method with 7+ nesting levels** — Creates `ManifestEnhancementPipeline()` twice (once per thread in `_enhance_single_ir`, once at outer scope). Hard to profile, test, or optimize individual sub-steps. | `modules/batch/services/batch_orchestrator.py` | Maintainability; duplicated initialization per thread |
| 16 | **`ProgressHub` has no cleanup for stale WebSocket references** — Dead sockets are only cleaned during `emit()`. If no events are emitted for a project, disconnected clients accumulate. | `services/progress_hub.py` | Memory leak for idle projects |

### Low

| # | Issue | File(s) | Impact |
|---|-------|---------|--------|
| 17 | **Synchronous Docker health check at startup** — `get_docker_health_status()` called synchronously in `lifespan()`. If Docker is slow, startup is delayed. | `main.py` (lifespan) | Slower startup |
| 18 | **`_load_creds()` reads from disk on every login attempt** — File never changes at runtime but is re-read and JSON-parsed on each `POST /auth/login`. | `api/routers/auth.py` | Negligible; easy fix |
| 19 | **`_import_ws_shared` loads 6 modules eagerly at startup** — Some (`wave_plan_contract`, `sql_table_inference`) aren't needed until analysis runs. | `main.py` (module level) | Minor startup cost |
| 20 | **Session middleware does string checks on every request** — `path.startswith("/api/v1")` and `is_valid_session()` run on every HTTP request including static file serving. | `main.py` (middleware) | Negligible at current scale |

---

## Conversion Engine

### Critical

| # | Issue | File(s) | Impact |
|---|-------|---------|--------|
| 1 | **`ConversionEngineManager.start()` uses blocking `time.sleep(1)` in async method** — The 45-iteration startup poll uses `time.sleep(1)` instead of `await asyncio.sleep(1)`. Called from background task at startup (acceptable), but `start_health_loop` → `restart()` → `start()` runs on the event loop. A health-triggered restart freezes all HTTP handling for up to 45 seconds. | `services/conversion_engine_manager.py` | Event loop freeze on auto-restart |

### High

| # | Issue | File(s) | Impact |
|---|-------|---------|--------|
| 2 | **`httpx.AsyncClient` created per-request** — Every call to `convert_all_waves`, `health_check`, `convert_wave`, etc. creates a new `AsyncClient` (new connection pool, new TCP connections). The health loop runs every 30 seconds, causing constant connection churn. | `services/conversion_engine_client.py` | Wasted TCP setup/teardown; higher latency |
| 3 | **`convert_all_waves` timeout handling is ambiguous** — On `ReadTimeout`, the method returns `{"success": False, "timeout": True}` but notes "conversion may still be running in background". No mechanism to reconcile state afterward. | `services/conversion_engine_client.py` | Orphaned conversion jobs; inconsistent state |

### Medium

| # | Issue | File(s) | Impact |
|---|-------|---------|--------|
| 4 | **`_kill_stale_process_on_port` uses `netstat` parsing on Windows** — Fragile text parsing of `netstat -ano` output. On Unix, `lsof` is more reliable but still subprocess-based. Neither approach handles edge cases (IPv6 binding, multiple listeners). | `services/conversion_engine_manager.py` | Potential failure to clean up zombie processes |
| 5 | **Health loop reloads `PlatformConfig` on every iteration** — `PlatformConfig.load()` is called inside `start_health_loop` to read `max_failures`. Config doesn't change at runtime. | `services/conversion_engine_manager.py` | Minor I/O every 30 seconds |
| 6 | **SSE relay in `convert_all_waves` runs after HTTP response** — `_relay_sse_events` is awaited after the conversion trigger response is received. If the SSE stream is slow or hangs, the caller blocks indefinitely. | `services/conversion_engine_client.py` | Potential hang on SSE failure |

---

## Items That Directly Impact Analysis / Conversion Pipeline Time

> The tables above cover all issues (API responsiveness, memory leaks, thread safety, maintainability, etc.).
> This section isolates only the items that add wall-clock seconds to the actual analysis or conversion pipeline execution.
> Everything else (ProjectOverviewService reads, `list_projects` scan, `projects_db` safety, session expiry, job cleanup, `output_list` sizing) affects frontend/API latency but does not slow down the pipeline itself.

### Analysis Pipeline Time

| Priority | Issue | Where in Pipeline | Estimated Time Saved | Details |
|----------|-------|-------------------|---------------------|---------|
| P0 | **Stage 6: repeated ThreadPoolExecutor creation** (Analysis #5) | Stage 6 — Blueprint Generation | 2–5s per run | 4–5 separate thread pools are created and destroyed sequentially (IR enhancement, re-classification, host-variable linking, blueprint aggregation). Each pool incurs thread spawn/teardown overhead. Sharing one executor across all sub-phases eliminates this. |
| P0 | **IRCache single-lock contention** (Analysis #6) | Stage 3, 6 — all parallel phases | 5–15s for 50+ programs | 8 workers all serialize through one `threading.Lock()` on every `get()`/`put()`. Effectively turns parallel execution into serial for cache-heavy workloads. Per-key or sharded locking would restore true parallelism. |
| P1 | **Stage 2.5 LLM polish: per-program ThreadPoolExecutor + 15s timeout** | Stage 2.5 — Batch LLM Polish | 10–90s depending on program count | `_polish_with_llm` creates a `ThreadPoolExecutor(max_workers=1)` per program just to enforce a 15s timeout. For 50 programs at 8-wide parallelism, that's 50 pools created/destroyed. The outer `batch_polish_summaries` already has a pool. Worse, if the LLM is slow: 15s × 50 / 8 workers ≈ 94s wall time. Fix: use the outer pool's `future.result(timeout=15)` directly. |
| P1 | **Stage 6 `ManifestEnhancementPipeline()` instantiated per thread** (Analysis #15) | Stage 6 — IR Enhancement | 1–3s for 50+ programs | `_enhance_single_ir` creates a new `ManifestEnhancementPipeline()` inside each thread-pool task. If the constructor loads configs or compiles regex patterns, that work is duplicated N times. One shared instance (if thread-safe) or pre-built per-worker would be faster. |
| P1 | **Duplicate classification: Stage 3 classifies, Stage 6 re-classifies** | Stage 3 + Stage 6 | 2–8s for 50+ programs | `resolve_dependencies` (Stage 3) runs `ProjectClassifier().classify_program()` on every program and writes results into the dependency graph. Then Stage 6 runs `_reclassify_single` on every IR file again, overwriting Stage 3's results. The Stage 3 classification is wasted work — remove it or skip Stage 6 re-classification. |
| P2 | **Excessive INFO logging in Stage 2** (Analysis #14) | Stage 2 — Parallel Analysis | 0.5–2s for 100+ programs | Every program submission, byte count, completion, and result is logged individually. For 100+ programs this generates thousands of synchronous `logger.info()` calls that contend on the file handler lock. Demote per-file details to DEBUG. |

### Conversion Pipeline Time

| Priority | Issue | Where in Pipeline | Estimated Time Saved | Details |
|----------|-------|-------------------|---------------------|---------|
| P0 | **`ConversionEngineManager.start()` blocking `time.sleep(1)`** (Conversion #1) | Engine restart during conversion | Up to 45s | If a health-check-triggered restart happens mid-pipeline, `time.sleep(1)` in a 45-iteration loop freezes the event loop. All queued conversion requests stall. Replace with `await asyncio.sleep(1)`. |
| P0 | **`httpx.AsyncClient` created per-request** (Conversion #2) | Every conversion engine call | 50–200ms per call | Every `convert_wave`, `health_check`, and `convert_all_waves` creates a new `AsyncClient` (TCP handshake + TLS negotiation). For a 10-wave conversion that's 10+ unnecessary connection setups. A persistent client with connection pooling eliminates this. |
| P1 | **SSE relay blocks after conversion trigger** (Conversion #6) | Wave conversion | Unbounded (potential hang) | `_relay_sse_events` is awaited after the HTTP trigger response. If the SSE stream is slow or the conversion engine hangs, the caller blocks indefinitely with no timeout. This can make a conversion appear stuck when it's actually the SSE relay that's hung. |

### Not Impacting Pipeline Time

These items affect API/UI responsiveness, memory, correctness, or maintainability — but add zero seconds to the analysis or conversion pipeline:

- Analysis #1 (ProjectOverviewService N×6 IR reads) — overview endpoint only
- Analysis #2 (`list_projects` disk rescan) — project listing endpoint only
- Analysis #3 (`projects_db` thread safety) — correctness, not speed
- Analysis #4 (`get_repo_summary` blocking event loop) — on-demand endpoint only
- Analysis #7 (`scan_existing_projects` 16 globs) — startup + list endpoint
- Analysis #8 (`output_list` recursive walk) — output management endpoint only
- Analysis #9 (duplicated analysis flow) — maintainability
- Analysis #10 (wave plan generated twice) — only if both code paths triggered for same project
- Analysis #11–12 (session/job memory leaks) — memory, not speed
- Analysis #13 (stale IR on re-analysis) — correctness
- Analysis #16–20 (WebSocket cleanup, Docker check, creds, imports, middleware) — infra
- Conversion #3 (timeout reconciliation) — correctness
- Conversion #4–5 (port cleanup, config reload) — infra

---

## Suggested Fix Priority

```
Immediate (high ROI, low effort):
  ├── Analysis #1  — Single-pass IR loading in ProjectOverviewService
  ├── Analysis #4  — Wrap generate_repo_summary in asyncio.to_thread()
  ├── Conversion #1 — Replace time.sleep(1) with await asyncio.sleep(1)
  └── Conversion #2 — Reuse httpx.AsyncClient instance

Short-term (high ROI, moderate effort):
  ├── Analysis #2  — Cache scan_existing_projects, don't rescan on list
  ├── Analysis #3  — Add threading.Lock around projects_db access
  ├── Analysis #5  — Share single ThreadPoolExecutor across Stage 6 sub-phases
  ├── Analysis #8  — Run output_list size calc in asyncio.to_thread()
  └── Analysis #11 — Add session TTL check in is_valid_session()

Medium-term (moderate ROI, higher effort):
  ├── Analysis #6  — Per-key or sharded locking in IRCache
  ├── Analysis #9  — Extract shared _run_analysis() function
  ├── Analysis #15 — Decompose _stage6_unified_blueprint_generation
  └── Conversion #3 — Add conversion job reconciliation after timeout
```

---

## Implementation status (follow-up, April 2026)

The following items from this document have been **implemented** in `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/`:

| Item | Change |
|------|--------|
| **Analysis #1** | `ProjectOverviewService`: single-pass `_load_ir_entries()`; overview sections share parsed IR; data flow + recommendations use precomputed parts (no duplicate `json.load` per section). |
| **Analysis #2** | `scan_existing_projects(force_refresh=...)` with **30s TTL** cache; `invalidate_projects_scan_cache()` on create/delete; startup uses `force_refresh=True`. |
| **Analysis #3** | `projects_db_lock` (`threading.RLock`) on `list_projects` merge, `create_project`, `delete_project`; more endpoints can wrap the same lock over time. |
| **Analysis #4** | `get_repo_summary` in `main.py`: `generate_repo_summary` via **`asyncio.to_thread`**. |
| **Analysis #8** | `output_list`: directory sizing via **`asyncio.to_thread(_build_output_list_payload)`**. |
| **Analysis #11–12** | Sessions: **TTL** (`SESSION_TTL_SECONDS`); **cached** `_load_creds()`; **hourly** `job_manager.cleanup_old_jobs()` from lifespan + shutdown cancel. |
| **Analysis #13** | `AnalysisOrchestrator`: **always rebuild IR** from AST after a successful parse (removed skip when `IR.json` existed). |
| **Analysis #14** | Not changed (Stage 2 log volume); still optional to demote to DEBUG. |
| **Analysis #15–16** | Stage 6 monolith **not** refactored; `ProgressHub` **prune_stale_projects** after emit + empty-project cleanup. |
| **Analysis #17** | Docker check at startup: **`await asyncio.to_thread(get_docker_health_status)`**. |
| **Analysis #18** | Credentials file cached in memory (`_creds_cache`) with `invalidate_creds_cache()`. |
| **Analysis #19–20** | Not changed (lazy shared imports / middleware). |
| **Analysis #6 (IRCache)** | **16-way sharded locks** + MD5 bucket (reduces single-lock contention). |
| **Conversion #1** | `ConversionEngineManager.start()`: **`await asyncio.sleep(1)`** in the startup poll loop. |
| **Conversion #2** | **`get_shared_httpx_client()`** singleton + **`close_shared_httpx_client()`** on app shutdown; `is_running` / `is_healthy` use shared client. |
| **Conversion #3** | `ReadTimeout` responses include **`reconciliation`** hint dict; SSE relay wrapped in **`wait_for`** + config `sse_relay_timeout_seconds` / `conversion_engine.sse_relay_timeout_seconds`. |
| **Conversion #5** | Already loads `PlatformConfig` once per health loop start (no change). |
| **Conversion #6** | SSE relay **bounded** by `asyncio.wait_for` + long read timeout on stream. |

**Not fully implemented** (still recommended for follow-up): Analysis **#5** (single `ThreadPoolExecutor` across Stage 6 sub-phases), **#7** (narrower globs), **#9–10** (shared analysis runner + single wave-plan generation), **#14** (Stage 2 INFO→DEBUG), **#15** (split `_stage6_unified_blueprint_generation`), **Conversion #4** (stronger port cleanup / IPv6), deeper **`projects_db`** locking on every endpoint.
