# Issue note: conversion engine crash, subprocess pipe behavior, and analysis “Unknown error”

**Related COBOL input folder (project `test3`):**

| Item | Path |
|------|------|
| Project output root | `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/output/test3/` |
| COBOL sources (uploaded / project tree) | `.../output/test3/sources/test3/COBOL/` |
| Copybooks (same sample) | `.../output/test3/sources/test3/COPYBOOK/` |
| JCL | `.../output/test3/sources/test3/JCL/` |

Sample programs referenced in logs for this folder: `ORDINV.cbl`, `ORDVAL.cbl`, plus copybooks `INVSTRUC.cpy`, `ORDSTRUC.cpy`, `SQLCODES.cpy`.

---

## 1. `AttributeError: 'NoneType' object has no attribute 'poll'`

**Where:** `services/conversion_engine_manager.py` — `ConversionEngineManager.start()` while waiting for the child uvicorn process to become healthy.

**Cause:** `start()` runs a loop that uses `await self.is_running()`. During those await points, another asyncio task (e.g. the conversion-engine health loop calling `restart()` → `stop()`) could set `self._process = None`. The next iteration then called `self._process.poll()` and crashed.

**Fix (conceptual):** After `subprocess.Popen`, keep a local reference (e.g. `proc`) and use `proc.poll()` in the wait loop so clearing `self._process` does not leave a dangling `None` poll.

---

## 2. Conversion engine “not responsive within 45 seconds” / Windows stderr message

**Symptom:** Logs showed the conversion engine failing to answer health checks within the timeout, with stderr often reported as not readable on Windows.

**Cause:** Child process had `stdout`/`stderr` redirected to `PIPE` without the parent continuously draining them. The child can block when the pipe buffer fills, so the server never finishes starting.

**Fix (conceptual):** Redirect child `stdout`/`stderr` to `subprocess.DEVNULL` (or another strategy that avoids a full unread pipe). Log messages on failure can suggest running uvicorn manually under `code-converter-cobol-java/backend_conversion_engine` for a visible traceback.

---

## 3. Analysis jobs: “Unknown error” despite Stage 2 failures

**Where:** `api/routers/analysis_jobs.py` — background `run_analysis_job` when `BatchModule.analyze_repository()` returns `success: False`.

**Cause:** Stage 2 in `batch_orchestrator.py` can return a dict with an `errors` list but no top-level `error` string. The router only read `result.get('error', 'Unknown error')`, so the job looked like an unknown failure.

**Fix (conceptual):** Derive the user-visible message from `error` if present, otherwise from the first entry in `errors` (handling both strings and dict-shaped entries).

---

## Log context

Observed in `backend_engine_cbl_java/logs/conversion.log` around the same investigation window as terminal session processing **project `test3`** (paths under `output/test3/...`).

---

## Date

2026-03-21
