# Integration Design Document — Analysis + Conversion Engine Platform
## Version: 1.0 | Grounded in Actual Codebase
### Based on: ANALYSIS_ENGINE_HLD/LLD.md + CONVERSION_ENGINE_HLD/LLD.md

---

## 1. What We Are Actually Integrating

Before any new code is written, here is the exact state of both engines
and the precise touch-points where integration work must happen.

### 1.1 Analysis Engine — Real Entry Points

```
Root: Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/
Key files that will be changed:
  main.py                                         ← lifespan: add health loop, PlatformConfig
  api/routers/cobol_conversion_modular.py         ← add 4 new endpoints (pipeline, health, retry, WS)
  services/conversion_engine_manager.py           ← add health loop + auto-restart
  services/conversion_engine_client.py            ← replace resolve_paths(), hardcoded URL, _get_config()
  services/wave_planner_service.py                ← replace _locked_read_modify_write() with shared file lock
```

### 1.2 Conversion Engine — Real Entry Points

```
Root: code-converter-cobol-java/backend_conversion_engine/
Key files that will be changed:
  api/app.py                                      ← add SSE endpoint GET /api/v1/events/{project_id}
                                                    add PlatformConfig loading at startup
  core/wave_plan_consumer.py                      ← add file lock, retry, cascade reset, sequence counter
                                                    add SSE event emission
  core/manifest_loader.py                         ← add ArtifactValidator calls, check_source_files()
  config/schema_versions.py                       ← to be removed (replaced by shared/schemas/)
```

### 1.3 Existing Behavior That Must Not Break

| Existing Feature | Endpoint / File | Must Remain Working |
|-----------------|-----------------|---------------------|
| Single program analysis | `POST /convert` | Yes |
| Batch repository analysis | `POST /batch-convert` | Yes |
| Wave plan generation | `POST /{project_id}/wave-plan/generate` | Yes |
| Wave plan dashboard | `GET /{project_id}/wave-plan/dashboard` | Yes |
| Convert single wave | `POST /{project_id}/conversion-engine/convert-wave` | Yes |
| Convert all waves | `POST /{project_id}/conversion-engine/convert-all` | Yes |
| Conversion Engine health | `GET /{project_id}/conversion-engine/health` | Yes |
| 9-phase pipeline (Gate B/C/D) | `core/generator.py` | Untouched |
| Self-learning engine | `core/self_learning/` | Untouched |
| Dialect plugins | `core/dialect/` | Untouched |
| All reviewer agent logic | `reviewer_agent/` | Untouched |

---

## 2. Shared Package — `cobol-platform-shared`

### 2.1 Location and Install

```
workspace/
  shared/
    pyproject.toml        ← pip install -e ./shared for dev
    __init__.py
    platform_config.py
    path_resolver.py
    file_lock.py
    artifact_validator.py
    schemas/
      wave_plan.schema.json
      enriched_manifest.schema.json
      unified_architecture.schema.json
      ir.schema.json
      program_summary.schema.json
      platform_config.schema.json
  platform_config.json    ← workspace root
```

Both engines add `cobol-platform-shared` to their `pyproject.toml` / `requirements.txt`.
**No `sys.path` manipulation anywhere.**

### 2.2 `shared/pyproject.toml`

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

### 2.3 `platform_config.json` — Full Structure

```json
{
  "conversion_engine": {
    "port": 8001,
    "base_url": "http://localhost:8001",
    "auto_start": true,
    "startup_timeout_seconds": 30,
    "health_check_interval_seconds": 30,
    "health_check_max_failures": 3
  },
  "file_lock": {
    "timeout_seconds": 10,
    "max_retries": 3
  },
  "retry": {
    "max_attempts": 2,
    "base_delay_seconds": 1.0
  },
  "pipeline": {
    "auto_validate_artifacts": true
  },
  "sse": {
    "fallback_poll_interval_seconds": 5
  },
  "schemas_dir": "shared/schemas"
}
```

---

## 3. Component Designs — Exact Code Signatures

### 3.1 `shared/platform_config.py`

```python
import json, logging
from pathlib import Path
from typing import Any, Optional

DEFAULTS = {
    "conversion_engine.port": 8001,
    "conversion_engine.base_url": "http://localhost:8001",
    "conversion_engine.auto_start": True,
    "conversion_engine.startup_timeout_seconds": 30,
    "conversion_engine.health_check_interval_seconds": 30,
    "conversion_engine.health_check_max_failures": 3,
    "file_lock.timeout_seconds": 10,
    "file_lock.max_retries": 3,
    "retry.max_attempts": 2,
    "retry.base_delay_seconds": 1.0,
    "pipeline.auto_validate_artifacts": True,
    "sse.fallback_poll_interval_seconds": 5,
    "schemas_dir": "shared/schemas",
}

class PlatformConfig:
    def __init__(self, data: dict):
        self._data = data

    @classmethod
    def load(cls, config_path: Optional[Path] = None) -> "PlatformConfig":
        path = config_path or (Path(__file__).parent.parent / "platform_config.json")
        if not path.exists():
            logging.warning(f"platform_config.json not found at {path}. Using defaults.")
            return cls({})
        with open(path) as f:
            data = json.load(f)
        # Schema validation happens here (see ArtifactValidator)
        return cls(data)

    def get(self, key_path: str, default: Any = None) -> Any:
        # key_path: "conversion_engine.port" → nested dict traversal
        keys = key_path.split(".")
        val = self._data
        for k in keys:
            if not isinstance(val, dict) or k not in val:
                return DEFAULTS.get(key_path, default)
            val = val[k]
        return val
```

### 3.2 `shared/path_resolver.py`

```python
import os
from pathlib import Path

class PathResolver:
    @staticmethod
    def resolve_artifacts_dir(project_dir: Path) -> Path:
        return PathResolver.normalize(project_dir / "analysis")

    @staticmethod
    def resolve_wave_plan_path(project_dir: Path) -> Path:
        return PathResolver.normalize(project_dir / "analysis" / "wave_plan.json")

    @staticmethod
    def resolve_program_dir(artifacts_dir: Path, program_name: str) -> Path:
        # Matches existing layout: analysis/analysis/batch_{PROGRAM_NAME}/
        return PathResolver.normalize(artifacts_dir / "analysis" / f"batch_{program_name}")

    @staticmethod
    def resolve_unified_dir(artifacts_dir: Path) -> Path:
        return PathResolver.normalize(artifacts_dir / "unified")

    @staticmethod
    def normalize(path: Path) -> Path:
        return Path(os.path.normpath(str(path).replace("\\", os.sep).replace("/", os.sep))).resolve()

    @staticmethod
    def validate_exists(path: Path) -> None:
        if not path.exists():
            raise FileNotFoundError(
                f"Expected artifact path does not exist: {path}\n"
                f"Expected structure: analysis/batch_{{PROGRAM}}/ir/IR.json"
            )
```

> **Note on path layout:** The Analysis Engine LLD (Section 9) shows the actual directory layout is
> `output/{project}/analysis/analysis/batch_{PROGRAM}/` — the `resolve_program_dir()` above
> reflects this double-`analysis/` nesting. Verify against the actual filesystem before finalizing.

### 3.3 `shared/file_lock.py`

```python
import time, logging
from contextlib import contextmanager
from pathlib import Path
from typing import Generator, IO
from filelock import FileLock, Timeout

logger = logging.getLogger(__name__)

class FileLockTimeoutError(Exception):
    pass

@contextmanager
def locked_file_operation(
    file_path: Path,
    timeout: float = 10.0,
    max_retries: int = 3,
    mode: str = "r"
) -> Generator[IO, None, None]:
    lock_path = str(file_path) + ".lock"
    # mode "r" → shared read; mode "w"/"r+" → exclusive write
    lock = FileLock(lock_path, timeout=timeout)

    for attempt in range(max_retries + 1):
        try:
            with lock.acquire(timeout=timeout):
                with open(file_path, mode, encoding="utf-8") as fh:
                    yield fh
                    return
        except Timeout:
            if attempt < max_retries:
                delay = 1.0 * (2 ** attempt)   # 1s, 2s, 4s
                logger.warning(
                    f"File lock timeout on {file_path} "
                    f"(attempt {attempt+1}/{max_retries+1}). "
                    f"Retrying in {delay}s..."
                )
                time.sleep(delay)
            else:
                raise FileLockTimeoutError(
                    f"Could not acquire lock on {file_path} after "
                    f"{max_retries+1} attempts. Lock contention on wave_plan.json."
                )
```

### 3.4 `shared/artifact_validator.py`

```python
import json, logging
from dataclasses import dataclass
from pathlib import Path
from typing import List
import jsonschema

logger = logging.getLogger(__name__)

SCHEMA_MAP = {
    "wave_plan":              "wave_plan.schema.json",
    "enriched_manifest":      "enriched_manifest.schema.json",
    "unified_architecture":   "unified_architecture.schema.json",
    "ir":                     "ir.schema.json",
    "program_summary":        "program_summary.schema.json",
    "platform_config":        "platform_config.schema.json",
}

@dataclass
class ValidationError:
    file_path: str
    schema_type: str
    message: str
    json_path: str

class ArtifactValidator:
    def __init__(self, schemas_dir: Path):
        self._schemas_dir = schemas_dir
        self._schema_cache: dict = {}

    def _load_schema(self, schema_type: str) -> dict:
        if schema_type not in self._schema_cache:
            schema_file = self._schemas_dir / SCHEMA_MAP[schema_type]
            with open(schema_file) as f:
                self._schema_cache[schema_type] = json.load(f)
        return self._schema_cache[schema_type]

    def validate(self, artifact: dict, schema_type: str, file_path: str = "") -> List[ValidationError]:
        schema = self._load_schema(schema_type)
        errors = []
        validator = jsonschema.Draft7Validator(schema)
        for err in validator.iter_errors(artifact):
            errors.append(ValidationError(
                file_path=file_path,
                schema_type=schema_type,
                message=err.message,
                json_path="$." + ".".join(str(p) for p in err.absolute_path),
            ))
        return errors

    def validate_file(self, file_path: Path, schema_type: str) -> List[ValidationError]:
        with open(file_path) as f:
            artifact = json.load(f)
        return self.validate(artifact, schema_type, str(file_path))

    def validate_project_artifacts(self, artifacts_dir: Path) -> List[ValidationError]:
        """Validates all artifacts for a project. Also checks source file presence."""
        all_errors = []
        unified_dir = artifacts_dir / "unified"

        # Validate top-level artifacts
        for fname, schema_type in [
            ("enriched_manifest.json",    "enriched_manifest"),
            ("unified_architecture.json", "unified_architecture"),
            ("wave_plan.json",            "wave_plan"),
        ]:
            fpath = unified_dir / fname if fname != "wave_plan.json" else artifacts_dir / fname
            if fpath.exists():
                all_errors.extend(self.validate_file(fpath, schema_type))
            else:
                all_errors.append(ValidationError(
                    file_path=str(fpath), schema_type=schema_type,
                    message=f"Required artifact missing: {fname}", json_path="$"
                ))

        # Validate per-program artifacts + source file check
        analysis_dir = artifacts_dir / "analysis"
        if analysis_dir.exists():
            for batch_dir in analysis_dir.iterdir():
                if batch_dir.is_dir() and batch_dir.name.startswith("batch_"):
                    # IR validation
                    ir_path = batch_dir / "ir" / "IR.json"
                    if ir_path.exists():
                        all_errors.extend(self.validate_file(ir_path, "ir"))
                    # Source file check (F-05)
                    if not self.check_source_files(batch_dir):
                        logger.warning(f"No COBOL source file in {batch_dir}/source/")

        return all_errors

    def check_source_files(self, program_dir: Path) -> bool:
        source_dir = program_dir / "source"
        if not source_dir.exists():
            return False
        return any(
            f.suffix.lower() in (".cbl", ".cob", ".cobol")
            for f in source_dir.iterdir() if f.is_file()
        )

    def copy_source_atomic(self, source_file: Path, program_dir: Path) -> None:
        """Atomic copy: write to .tmp/, then rename to source/. [F-05]"""
        import shutil
        source_dir = program_dir / "source"
        tmp_dir = program_dir / "source" / ".tmp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        tmp_dest = tmp_dir / source_file.name
        try:
            shutil.copy2(source_file, tmp_dest)
            source_dir.mkdir(parents=True, exist_ok=True)
            final_dest = source_dir / source_file.name
            tmp_dest.rename(final_dest)
        except Exception as e:
            # Cleanup on failure
            if tmp_dir.exists():
                shutil.rmtree(tmp_dir, ignore_errors=True)
            raise RuntimeError(f"SOURCE_COPY_FAILED: {source_file} → {program_dir}: {e}")
```

---

## 4. Analysis Engine Changes

### 4.1 `main.py` — Updated Lifespan

```python
# Existing lifespan steps 1–6 are unchanged.
# Add between step 5 (start ConversionEngineManager) and step 6 (atexit):

async def lifespan(app):
    setup_logging()
    display_llm_info()
    check_docker_health()
    scan_existing_projects()

    # EXISTING: start subprocess
    await conversion_engine_manager.start()

    # NEW: load platform config
    platform_config = PlatformConfig.load()
    app.state.platform_config = platform_config

    # NEW: start health check loop
    health_interval = platform_config.get("conversion_engine.health_check_interval_seconds", 30)
    health_task = asyncio.create_task(
        conversion_engine_manager.start_health_loop(interval=health_interval)
    )

    register_atexit_cleanup()
    yield

    # Shutdown
    health_task.cancel()
    try:
        await health_task
    except asyncio.CancelledError:
        pass
    conversion_engine_manager.stop()
```

### 4.2 `services/conversion_engine_manager.py` — Enhanced

**Exact methods to add** (existing `start()`, `stop()`, `is_healthy()`, stale-process logic all unchanged):

```python
# Add to existing ConversionEngineManager class:

import asyncio
from datetime import datetime
from typing import Optional

_started_at: Optional[datetime] = None
_consecutive_failures: int = 0
_last_health_check: Optional[datetime] = None
_health_task: Optional[asyncio.Task] = None

async def start_health_loop(self, interval: int = 30) -> None:
    """Background asyncio.Task. Call from lifespan after start()."""
    max_failures = PlatformConfig.load().get(
        "conversion_engine.health_check_max_failures", 3
    )
    while True:
        await asyncio.sleep(interval)
        healthy = await self.is_healthy()
        self._last_health_check = datetime.utcnow()
        if healthy:
            self._consecutive_failures = 0
        else:
            self._consecutive_failures += 1
            logger.warning(
                f"Conversion Engine health check failed "
                f"({self._consecutive_failures}/{max_failures})"
            )
            if self._consecutive_failures >= max_failures:
                logger.error("Auto-restarting Conversion Engine after 3 consecutive failures")
                await self.restart()
                self._consecutive_failures = 0

async def restart(self) -> bool:
    """stop() then start(). Logs restart event."""
    logger.info("ConversionEngineManager.restart(): stopping...")
    self.stop()
    await asyncio.sleep(2)
    logger.info("ConversionEngineManager.restart(): starting...")
    result = await self.start()
    if result:
        self._started_at = datetime.utcnow()
        logger.info("ConversionEngineManager.restart(): successful")
    else:
        logger.error("ConversionEngineManager.restart(): failed to restart")
    return result

@property
def uptime(self) -> Optional[float]:
    if self._started_at is None:
        return None
    return (datetime.utcnow() - self._started_at).total_seconds()

@property
def last_health_check(self) -> Optional[datetime]:
    return self._last_health_check

@property
def consecutive_failures(self) -> int:
    return self._consecutive_failures
```

### 4.3 `services/conversion_engine_client.py` — Replacements

**Remove:**
- `resolve_paths()` static method → replaced by `PathResolver`
- `_get_config()` module-level helper → replaced by `PlatformConfig.get()`
- Hardcoded `http://localhost:8001` string → replaced by config

**Add:**

```python
from shared.path_resolver import PathResolver
from shared.platform_config import PlatformConfig

_config = PlatformConfig.load()
BASE_URL = _config.get("conversion_engine.base_url", "http://localhost:8001")

class ConversionEngineClient:
    # ... existing health_check(), convert_wave(), convert_program(), get_job_status() unchanged ...

    async def convert_all_waves(
        self,
        project_id: str,
        wave_plan_path: str,
        artifacts_dir: str,
        output_dir: str,
        progress_hub=None       # injected by PipelineManager
    ) -> dict:
        """Trigger conversion + subscribe to SSE relay. [F-03]"""
        import httpx, asyncio

        # Trigger conversion job
        trigger_resp = await self._post("/convert-all-waves", {
            "wave_plan_path": wave_plan_path,
            "artifacts_dir": artifacts_dir,
            "output_dir": output_dir,
        })
        job_id = trigger_resp.get("job_id")

        # Subscribe to SSE stream from Conversion Engine [F-03]
        sse_url = f"{BASE_URL}/api/v1/events/{project_id}"
        fallback_interval = _config.get("sse.fallback_poll_interval_seconds", 5)

        try:
            async with httpx.AsyncClient(timeout=None) as client:
                async with client.stream("GET", sse_url) as response:
                    async for line in response.aiter_lines():
                        if line.startswith("data:") and progress_hub:
                            import json
                            event = json.loads(line[5:].strip())
                            await progress_hub.emit(project_id, event)
        except Exception as e:
            logger.warning(f"SSE relay failed: {e}. Falling back to polling.")
            if progress_hub:
                await progress_hub.emit(project_id, {
                    "event_type": "pipeline_step",
                    "status": "DEGRADED_RELAY",
                    "message": str(e)
                })
            # Polling fallback
            while True:
                await asyncio.sleep(fallback_interval)
                status = await self.get_job_status(job_id)
                if status.get("status") in ("completed", "failed"):
                    break

        return await self.get_job_status(job_id)
```

### 4.4 `services/wave_planner_service.py` — File Lock

**Replace** `_locked_read_modify_write()` and `_save_wave_plan()` internals:

```python
from shared.file_lock import locked_file_operation
from shared.platform_config import PlatformConfig

_cfg = PlatformConfig.load()
_LOCK_TIMEOUT = _cfg.get("file_lock.timeout_seconds", 10)
_LOCK_RETRIES = _cfg.get("file_lock.max_retries", 3)

# Replace existing raw json.dump with:
def _save_wave_plan(self, data: dict) -> None:
    with locked_file_operation(
        self._wave_plan_path,
        timeout=_LOCK_TIMEOUT,
        max_retries=_LOCK_RETRIES,
        mode="w"
    ) as fh:
        json.dump(data, fh, indent=2)

def _load_wave_plan(self) -> dict:
    with locked_file_operation(
        self._wave_plan_path,
        timeout=_LOCK_TIMEOUT,
        max_retries=_LOCK_RETRIES,
        mode="r"
    ) as fh:
        return json.load(fh)
```

### 4.5 New Services — `services/` (Analysis Engine)

#### `services/health_aggregator.py` (new)

```python
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from typing import Optional
from services.conversion_engine_manager import conversion_engine_manager

@dataclass
class PlatformHealthResponse:
    overall: str             # HEALTHY | DEGRADED | UNHEALTHY
    analysis_engine: dict    # {"status": "up", "version": "1.0.0"}
    conversion_engine: dict  # {"status": "up|down", "uptime": float, "last_health_check": str}
    timestamp: str           # ISO 8601

class HealthAggregator:
    async def check(self) -> PlatformHealthResponse:
        timestamp = datetime.now(timezone.utc).isoformat()
        try:
            ce_healthy = await conversion_engine_manager.is_healthy()
            ce_status = {
                "status": "up" if ce_healthy else "down",
                "uptime": conversion_engine_manager.uptime,
                "last_health_check": (
                    conversion_engine_manager.last_health_check.isoformat()
                    if conversion_engine_manager.last_health_check else None
                ),
            }
            ae_status = {"status": "up", "version": "1.0.0"}
            overall = "HEALTHY" if ce_healthy else "DEGRADED"
            return PlatformHealthResponse(overall, ae_status, ce_status, timestamp)
        except Exception as e:
            return PlatformHealthResponse(
                overall="UNHEALTHY",
                analysis_engine={"status": "error", "error": str(e)},
                conversion_engine={"status": "unknown"},
                timestamp=timestamp,
            )
```

#### `services/progress_hub.py` (new)

```python
import asyncio, json, logging
from typing import Dict, List
from fastapi import WebSocket
from starlette.websockets import WebSocketDisconnect

logger = logging.getLogger(__name__)

class ProgressHub:
    def __init__(self):
        self._clients: Dict[str, List[WebSocket]] = {}

    async def connect(self, project_id: str, ws: WebSocket) -> None:
        await ws.accept()
        self._clients.setdefault(project_id, []).append(ws)

    def disconnect(self, project_id: str, ws: WebSocket) -> None:
        if project_id in self._clients:
            self._clients[project_id] = [c for c in self._clients[project_id] if c != ws]

    async def emit(self, project_id: str, event: dict) -> None:
        dead = []
        for ws in self._clients.get(project_id, []):
            try:
                await ws.send_text(json.dumps(event))
            except (WebSocketDisconnect, Exception):
                dead.append(ws)
        for ws in dead:
            self.disconnect(project_id, ws)

progress_hub = ProgressHub()   # singleton
```

#### `services/pipeline_manager.py` (new)

```python
import asyncio, logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Dict, Optional, Any

logger = logging.getLogger(__name__)

class PipelineStatus(str, Enum):
    IDLE       = "IDLE"
    ANALYZING  = "ANALYZING"
    PLANNING   = "PLANNING"
    VALIDATING = "VALIDATING"
    CONVERTING = "CONVERTING"
    COMPLETED  = "COMPLETED"
    FAILED     = "FAILED"

@dataclass
class PipelineState:
    project_id: str
    status: PipelineStatus = PipelineStatus.IDLE
    current_step: str = ""
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    error_step: Optional[str] = None
    error_details: Optional[str] = None
    progress: Dict[str, Any] = field(default_factory=dict)

class PipelineAlreadyRunningError(Exception):
    pass

# Project-scoped registry [F-02]
_active_pipelines: Dict[str, "PipelineManager"] = {}

class PipelineManager:
    def __init__(self, project_id: str, project_dir: Path):
        self._project_id = project_id
        self._project_dir = project_dir
        self._state = PipelineState(project_id=project_id)

    @classmethod
    def start_pipeline(cls, project_id: str, project_dir: Path, config: dict) -> "PipelineManager":
        if project_id in _active_pipelines:
            raise PipelineAlreadyRunningError(project_id)
        mgr = cls(project_id, project_dir)
        _active_pipelines[project_id] = mgr
        return mgr

    def get_state(self) -> PipelineState:
        return self._state

    async def run(self, config: dict) -> PipelineState:
        from shared.artifact_validator import ArtifactValidator
        from shared.platform_config import PlatformConfig
        from services.conversion_engine_client import ConversionEngineClient
        from services.wave_planner_service import WavePlannerService
        from services.progress_hub import progress_hub

        self._state.started_at = datetime.now(timezone.utc)
        cfg = PlatformConfig.load()
        schemas_dir = Path(cfg.get("schemas_dir", "shared/schemas"))
        validator = ArtifactValidator(schemas_dir)

        try:
            # Step 1: ANALYZING
            await self._set_status(PipelineStatus.ANALYZING, "Analyzing COBOL source")
            await self._run_analysis(config)

            # Step 2: PLANNING
            await self._set_status(PipelineStatus.PLANNING, "Generating wave plan")
            await self._run_planning(config)

            # Step 3: VALIDATING
            await self._set_status(PipelineStatus.VALIDATING, "Validating artifacts")
            artifacts_dir = self._project_dir / "analysis"
            errors = validator.validate_project_artifacts(artifacts_dir)
            if errors:
                raise ValueError(
                    f"Artifact validation failed with {len(errors)} errors: "
                    + "; ".join(f"{e.file_path}: {e.message}" for e in errors[:3])
                )

            # Step 4: CONVERTING
            await self._set_status(PipelineStatus.CONVERTING, "Converting waves")
            client = ConversionEngineClient()
            from shared.path_resolver import PathResolver
            wave_plan_path = str(PathResolver.resolve_wave_plan_path(self._project_dir))
            artifacts_dir_str = str(PathResolver.resolve_artifacts_dir(self._project_dir))
            output_dir = str(self._project_dir / "conversion_output")
            await client.convert_all_waves(
                self._project_id, wave_plan_path, artifacts_dir_str, output_dir,
                progress_hub=progress_hub
            )

            self._state.status = PipelineStatus.COMPLETED
            self._state.completed_at = datetime.now(timezone.utc)

        except PipelineAlreadyRunningError:
            raise
        except Exception as e:
            self._state.status = PipelineStatus.FAILED
            self._state.error_step = self._state.current_step
            self._state.error_details = str(e)
            self._state.completed_at = datetime.now(timezone.utc)
            logger.error(f"Pipeline FAILED at {self._state.error_step}: {e}")
        finally:
            _active_pipelines.pop(self._project_id, None)

        return self._state

    async def _set_status(self, status: PipelineStatus, step: str) -> None:
        self._state.status = status
        self._state.current_step = step
        logger.info(f"[{self._project_id}] Pipeline → {status.value}: {step}")

    async def _run_analysis(self, config: dict) -> None:
        # Calls existing batch analysis logic
        # (delegates to BatchModule.analyze_repository or single-file analyze)
        pass   # wired in Task 7.5a

    async def _run_planning(self, config: dict) -> None:
        # Calls WavePlannerService.generate_wave_plan()
        pass   # wired in Task 7.5a
```

---

## 5. Conversion Engine Changes

### 5.1 `api/app.py` — SSE Endpoint + PlatformConfig `[F-03]`

```python
# Add at startup:
from shared.platform_config import PlatformConfig
platform_config = PlatformConfig.load()

# New SSE endpoint for real-time event relay:
import asyncio, json
from fastapi.responses import StreamingResponse
from typing import Dict
from asyncio import Queue

_event_queues: Dict[str, Queue] = {}   # per-project SSE queues

@app.get("/api/v1/events/{project_id}")
async def event_stream(project_id: str):
    """SSE stream for real-time progress events. [F-03]"""
    queue = asyncio.Queue()
    _event_queues[project_id] = queue

    async def generate():
        try:
            while True:
                event = await asyncio.wait_for(queue.get(), timeout=30.0)
                if event is None:   # sentinel to close stream
                    break
                yield f"data: {json.dumps(event)}\n\n"
        except asyncio.TimeoutError:
            yield ": keepalive\n\n"   # SSE keepalive comment
        finally:
            _event_queues.pop(project_id, None)

    return StreamingResponse(generate(), media_type="text/event-stream")

def emit_event(project_id: str, event: dict) -> None:
    """Called by WavePlanConsumer to push events to SSE queue."""
    if project_id in _event_queues:
        try:
            _event_queues[project_id].put_nowait(event)
        except asyncio.QueueFull:
            pass
```

### 5.2 `core/wave_plan_consumer.py` — Full Enhancement

```python
# Add imports:
from shared.file_lock import locked_file_operation, FileLockTimeoutError
from shared.path_resolver import PathResolver
from shared.platform_config import PlatformConfig
from api.app import emit_event   # SSE relay
import time

_cfg = PlatformConfig.load()
_LOCK_TIMEOUT = _cfg.get("file_lock.timeout_seconds", 10)
_LOCK_RETRIES = _cfg.get("file_lock.max_retries", 3)
_MAX_RETRIES  = _cfg.get("retry.max_attempts", 2)
_BASE_DELAY   = _cfg.get("retry.base_delay_seconds", 1.0)

class WavePlanConsumer:
    # __init__, load_wave_plan, get_wave_programs — unchanged

    def convert_wave(self, wave_id: str) -> dict:
        programs = self.get_wave_programs(wave_id, "NOT_STARTED")
        results = {"converted": [], "failed": [], "skipped": []}

        for prog in programs:
            program_name = prog["program_name"]
            emit_event(self._project_id, {
                "event_type": "program_start",
                "program": program_name,
                "wave_id": wave_id,
                "status": "IN_PROGRESS"
            })
            start = time.monotonic()

            result = self._convert_program_with_retry(program_name, wave_id)

            duration = round(time.monotonic() - start, 2)
            emit_event(self._project_id, {
                "event_type": "program_complete",
                "program": program_name,
                "wave_id": wave_id,
                "status": result["status"],
                "duration_seconds": duration,
                "error": result.get("error"),
            })

            results[result["status"]].append(program_name)

        emit_event(self._project_id, {
            "event_type": "wave_summary",
            "wave_id": wave_id,
            "total": len(programs),
            "converted": len(results["converted"]),
            "failed": len(results["failed"]),
            "skipped": len(results["skipped"]),
        })
        return results

    def _convert_program_with_retry(self, program_name: str, wave_id: str) -> dict:
        """Retry loop with exponential backoff. [Req 5]"""
        # Replace _find_artifacts_dir() with PathResolver
        program_dir = PathResolver.resolve_program_dir(
            Path(self._artifacts_base_dir), program_name
        )

        last_error = None
        for attempt in range(_MAX_RETRIES + 1):
            try:
                result = self._run_single_conversion(program_name, program_dir)
                self._update_status(program_name, "CONVERTED")
                return {"status": "converted"}
            except Exception as e:
                last_error = e
                logger.warning(
                    f"Conversion attempt {attempt+1}/{_MAX_RETRIES+1} "
                    f"failed for {program_name} in {wave_id}: {e}"
                )
                if attempt < _MAX_RETRIES:
                    time.sleep(_BASE_DELAY * (2 ** attempt))

        self._update_status(program_name, "FAILED", str(last_error))
        return {"status": "failed", "error": str(last_error)}

    def _update_status(self, program_name: str, status: str, error_message=None) -> None:
        """Read-modify-write with file lock + sequence counter. [Req 9, F-08]"""
        import json
        from datetime import datetime, timezone

        with locked_file_operation(
            Path(self._wave_plan_path),
            timeout=_LOCK_TIMEOUT,
            max_retries=_LOCK_RETRIES,
            mode="r+"
        ) as fh:
            data = json.load(fh)
            # Find max sequence across all programs
            max_seq = max(
                (p.get("sequence", 0) or 0)
                for wave in data.get("waves", [])
                for p in wave.get("programs", [])
            )
            for wave in data.get("waves", []):
                for prog in wave.get("programs", []):
                    if prog.get("program_name") == program_name:
                        prog["status"] = status
                        prog["updated_at"] = datetime.now(timezone.utc).isoformat()
                        prog["sequence"] = max_seq + 1
                        if error_message:
                            prog["error_message"] = error_message
                        if status == "CONVERTED":
                            prog["error_message"] = None
                        break
            fh.seek(0)
            json.dump(data, fh, indent=2)
            fh.truncate()

    def _save_wave_plan(self) -> None:
        """Replace raw file write with locked write. [Req 4]"""
        with locked_file_operation(
            Path(self._wave_plan_path),
            timeout=_LOCK_TIMEOUT,
            max_retries=_LOCK_RETRIES,
            mode="w"
        ) as fh:
            json.dump(self._wave_plan_data, fh, indent=2)

    def reset_failed_with_cascade(self) -> dict:
        """Reset FAILED programs to PENDING + cascade BLOCKED. [F-06]"""
        import json

        with locked_file_operation(
            Path(self._wave_plan_path),
            timeout=_LOCK_TIMEOUT,
            max_retries=_LOCK_RETRIES,
            mode="r+"
        ) as fh:
            data = json.load(fh)

        # Collect dependency graph
        dep_graph = data.get("dependency_graph", {})   # program → [dependencies]
        reset_programs = set()

        # Pass 1: reset FAILED → PENDING
        for wave in data.get("waves", []):
            for prog in wave.get("programs", []):
                if prog.get("status") == "FAILED":
                    prog["status"] = "PENDING"
                    prog["error_message"] = None
                    reset_programs.add(prog["program_name"])

        # Pass 2: cascade BLOCKED whose only blocker was a reset program
        if dep_graph:
            for wave in data.get("waves", []):
                for prog in wave.get("programs", []):
                    if prog.get("status") == "BLOCKED":
                        deps = dep_graph.get(prog["program_name"], [])
                        unresolved = [
                            d for d in deps
                            if self._get_program_status(data, d) not in ("CONVERTED", "PENDING")
                        ]
                        if all(d in reset_programs for d in unresolved):
                            prog["status"] = "PENDING"
        else:
            logger.warning("Dependency graph missing from wave plan — skipping BLOCKED cascade.")

        with locked_file_operation(
            Path(self._wave_plan_path),
            timeout=_LOCK_TIMEOUT,
            max_retries=_LOCK_RETRIES,
            mode="w"
        ) as fh:
            json.dump(data, fh, indent=2)

        return {"reset": list(reset_programs)}

    @staticmethod
    def _get_program_status(data: dict, program_name: str) -> str:
        for wave in data.get("waves", []):
            for prog in wave.get("programs", []):
                if prog.get("program_name") == program_name:
                    return prog.get("status", "UNKNOWN")
        return "UNKNOWN"
```

### 5.3 `core/manifest_loader.py` — Add Validation `[Req 2]`

```python
# Add to ManifestLoader.__init__:
from shared.artifact_validator import ArtifactValidator
from shared.platform_config import PlatformConfig
from pathlib import Path

_cfg = PlatformConfig.load()
schemas_dir = Path(_cfg.get("schemas_dir", "shared/schemas"))
self._validator = ArtifactValidator(schemas_dir)

# Replace existing _load_json() helper (or add validation wrapper):
def _load_and_validate(self, file_path: Path, schema_type: str) -> dict:
    import json
    with open(file_path) as f:
        data = json.load(f)
    errors = self._validator.validate(data, schema_type, str(file_path))
    if errors:
        raise ValueError(
            f"Artifact validation failed for {file_path}: "
            + "; ".join(f"{e.json_path}: {e.message}" for e in errors)
        )
    return data
```

---

## 6. New API Endpoints in `cobol_conversion_modular.py`

These four endpoints are **added** to the existing 50+ endpoints in the router.
No existing endpoints are modified.

```python
from services.pipeline_manager import PipelineManager, PipelineAlreadyRunningError
from services.health_aggregator import HealthAggregator
from services.progress_hub import progress_hub
from services.conversion_engine_client import ConversionEngineClient
from shared.path_resolver import PathResolver
from fastapi import WebSocket
from fastapi.responses import JSONResponse

health_aggregator = HealthAggregator()

# ── Pipeline endpoints ──────────────────────────────────────────────────────

@router.post("/{project_id}/pipeline/run")
async def run_pipeline(project_id: str, config: dict, background_tasks: BackgroundTasks):
    project_dir = get_project_dir(project_id)   # existing helper
    try:
        mgr = PipelineManager.start_pipeline(project_id, project_dir, config)
    except PipelineAlreadyRunningError:
        return JSONResponse(status_code=409, content={
            "error": "PIPELINE_ALREADY_RUNNING",
            "project_id": project_id,
        })
    background_tasks.add_task(mgr.run, config)
    return mgr.get_state().__dict__

@router.get("/{project_id}/pipeline/status")
async def get_pipeline_status(project_id: str):
    from services.pipeline_manager import _active_pipelines
    if project_id not in _active_pipelines:
        return {"status": "IDLE", "project_id": project_id}
    return _active_pipelines[project_id].get_state().__dict__

# ── Retry failed endpoint ───────────────────────────────────────────────────

@router.post("/{project_id}/wave-plan/retry-failed")
async def retry_failed(project_id: str):
    from shared.path_resolver import PathResolver
    project_dir = get_project_dir(project_id)
    wave_plan_path = PathResolver.resolve_wave_plan_path(project_dir)
    consumer = WavePlanConsumer(
        wave_plan_path=str(wave_plan_path),
        artifacts_base_dir=str(PathResolver.resolve_artifacts_dir(project_dir)),
        output_base_dir=str(project_dir / "conversion_output"),
        config_path=None,
    )
    result = consumer.reset_failed_with_cascade()
    # Re-submit for conversion
    client = ConversionEngineClient()
    await client.convert_all_waves(
        project_id,
        str(wave_plan_path),
        str(PathResolver.resolve_artifacts_dir(project_dir)),
        str(project_dir / "conversion_output"),
    )
    return result

# ── Unified health endpoint ─────────────────────────────────────────────────

@router.get("/health")   # Note: mounted at /api/v1/health
async def platform_health():
    from dataclasses import asdict
    response = await health_aggregator.check()
    return asdict(response)

# ── WebSocket progress streaming ────────────────────────────────────────────

@router.websocket("/{project_id}/pipeline/progress")
async def pipeline_progress_ws(project_id: str, ws: WebSocket):
    await progress_hub.connect(project_id, ws)
    try:
        while True:
            await ws.receive_text()   # keep connection alive, ignore client messages
    except Exception:
        pass
    finally:
        progress_hub.disconnect(project_id, ws)
```

---

## 7. JSON Schema Field Definitions

### `wave_plan.schema.json`

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "WavePlan",
  "type": "object",
  "required": ["project_id", "created_at", "waves"],
  "properties": {
    "project_id": { "type": "string", "minLength": 1 },
    "created_at": { "type": "string", "format": "date-time" },
    "dependency_graph": { "type": "object" },
    "waves": {
      "type": "array", "minItems": 1,
      "items": {
        "type": "object",
        "required": ["wave_id", "programs"],
        "properties": {
          "wave_id": { "type": "string", "pattern": "^wave_[0-9]+$" },
          "programs": {
            "type": "array", "minItems": 1,
            "items": {
              "type": "object",
              "required": ["program_name", "status"],
              "properties": {
                "program_name":  { "type": "string", "minLength": 1 },
                "status":        { "type": "string",
                  "enum": ["PENDING","IN_PROGRESS","CONVERTED","FAILED","BLOCKED","SKIPPED","NOT_STARTED"] },
                "updated_at":    { "type": ["string","null"] },
                "sequence":      { "type": ["integer","null"], "minimum": 0 },
                "retry_count":   { "type": "integer", "minimum": 0, "default": 0 },
                "error_message": { "type": ["string","null"] }
              }
            }
          }
        }
      }
    }
  }
}
```

### `enriched_manifest.schema.json`

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "EnrichedManifest",
  "type": "object",
  "required": ["project_id", "programs"],
  "properties": {
    "project_id":        { "type": "string", "minLength": 1 },
    "analysis_version":  { "type": "string" },
    "programs": {
      "type": "array", "minItems": 1,
      "items": {
        "type": "object",
        "required": ["program_name"],
        "properties": {
          "program_name":  { "type": "string", "minLength": 1 },
          "source_file":   { "type": "string" },
          "ir_path":       { "type": "string" },
          "dependencies":  { "type": "array", "items": { "type": "string" } },
          "wave_id":       { "type": "string", "pattern": "^wave_[0-9]+$" }
        }
      }
    }
  }
}
```

---

## 8. Files to Delete (Legacy Removal)

| File / Symbol | Engine | Reason |
|---------------|--------|--------|
| `ConversionEngineClient.resolve_paths()` | Analysis | Replaced by `PathResolver` |
| `_get_config()` module helper | Analysis | Replaced by `PlatformConfig.get()` |
| Hardcoded `http://localhost:8001` string | Analysis | Replaced by config |
| `config/schema_versions.py` | Conversion | Replaced by `shared/schemas/` JSON files |
| `utils/schema_validator.py` (if it exists) | Analysis | Replaced by `ArtifactValidator` |
| Raw `json.dump()` in `_save_wave_plan()` | Conversion | Replaced by `locked_file_operation()` |
| `_find_artifacts_dir()` in `WavePlanConsumer` | Conversion | Replaced by `PathResolver` |
| `PYTHONPATH` injection in `ConversionEngineManager` | Analysis | Package is now installed |

---

## 9. Exact Artifact Path — Confirmed Layout

From Analysis Engine LLD Section 9:

```
output/{project_name}/
  analysis/
    analysis/
      batch_{PROGRAM_NAME}/
        ast/          → {PROGRAM}_ast.json
        ir/           → IR.json
        summary/      → {PROGRAM}_summary.json
        dependency_graph/ → dependency_graph.json
        source/       → {PROGRAM}.cbl  ← added by integration
    unified/
      enriched_manifest.json
      unified_architecture.json
      generation_manifest.json
    classification_report.json
    project_dna.json
    wave_plan.json    ← filelock protected
  sources/
  conversion_output/ ← written by Conversion Engine
```

`PathResolver.resolve_program_dir()` must produce:
`output/{project}/analysis/analysis/batch_{program}/`
(note the double `analysis/` — confirmed from LLD).
