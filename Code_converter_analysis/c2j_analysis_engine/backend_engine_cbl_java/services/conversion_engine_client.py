"""
Conversion Engine Client

HTTP client that bridges the Analysis Engine's Wave Planner with the
Conversion Engine (code-converter-cobol-java). Sends wave plans and
artifact paths to trigger COBOL→Java conversion, polls job status,
and relays results back to the wave planner.

Uses a **shared** ``httpx.AsyncClient`` (connection pooling) for all requests.
Call ``close_shared_httpx_client()`` from app shutdown.

Conversion Engine endpoints consumed:
    POST /batch/wave/convert      — convert a single wave
    POST /batch/wave/convert-all  — convert all waves sequentially
    GET  /batch/wave/plan         — read wave plan summary
    POST /convert                 — single-program conversion
    GET  /convert/{job_id}        — poll job status
    GET  /download/{job_id}       — download converted output
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any, Dict, Optional

import httpx

from shared.platform_config import PlatformConfig
from utils.system_logging import SystemLogger

logger = SystemLogger("services.conversion_engine_client")

_config = PlatformConfig.load()
BASE_URL = _config.get("conversion_engine.base_url", "http://localhost:8001")

# ── Shared HTTP client (pooling — avoids per-request TCP/TLS setup) ───────
_shared_http: Optional[httpx.AsyncClient] = None
_shared_http_lock = asyncio.Lock()


async def get_shared_httpx_client() -> httpx.AsyncClient:
    """Lazy singleton AsyncClient with generous defaults; per-request timeouts override."""
    global _shared_http
    async with _shared_http_lock:
        if _shared_http is None:
            _shared_http = httpx.AsyncClient(
                timeout=httpx.Timeout(600.0, connect=30.0),
                limits=httpx.Limits(max_connections=32, max_keepalive_connections=16),
            )
        return _shared_http


async def close_shared_httpx_client() -> None:
    """Close pooled client — invoke from FastAPI lifespan shutdown."""
    global _shared_http
    async with _shared_http_lock:
        if _shared_http is not None:
            await _shared_http.aclose()
            _shared_http = None


def _timeout_reconciliation() -> Dict[str, Any]:
    return {
        "hint": "The HTTP request timed out; the conversion engine may still be processing. "
        "Poll GET /health on the conversion engine and re-check batch status if your API exposes it.",
        "suggested_action": "poll_health_and_job_status",
    }


class ConversionEngineClient:
    """
    Async HTTP client for the Conversion Engine API.

    All public methods are async and return plain dicts so they can be
    serialised straight to JSON responses by FastAPI.
    """

    def __init__(self, base_url: Optional[str] = None):
        self.base_url = (base_url or BASE_URL).rstrip("/")
        self.timeout = float(_config.get("conversion_engine.timeout_seconds", 600))
        self.max_workers = int(_config.get("conversion_engine.max_workers", 4))
        self.stop_on_wave_failure = bool(_config.get("conversion_engine.stop_on_wave_failure", True))
        self.poll_interval = float(_config.get("conversion_engine.poll_interval_seconds", 5))
        self._sse_relay_timeout = float(_config.get("conversion_engine.sse_relay_timeout_seconds", 3600))

    # ── Health / connectivity ────────────────────────────────────────────

    async def health_check(self) -> Dict[str, Any]:
        """Check if the conversion engine is reachable."""
        try:
            client = await get_shared_httpx_client()
            resp = await client.get(f"{self.base_url}/health", timeout=10.0)
            reachable = resp.status_code == 200
            return {
                "reachable": reachable,
                "base_url": self.base_url,
                "status_code": resp.status_code,
            }
        except httpx.ConnectError:
            return {"reachable": False, "base_url": self.base_url, "error": "Connection refused"}
        except Exception as exc:
            return {"reachable": False, "base_url": self.base_url, "error": str(exc)}

    # ── Wave-level conversion ───────────────────────────────────────────

    async def convert_wave(
        self,
        wave_plan_path: str,
        artifacts_base_dir: str,
        wave_id: str,
        output_dir: Optional[str] = None,
        max_workers: Optional[int] = None,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """
        Trigger conversion of a single wave via POST /batch/wave/convert.
        """
        form_data = {
            "wave_plan_path": str(wave_plan_path),
            "artifacts_base_dir": str(artifacts_base_dir),
            "wave_id": wave_id,
            "max_workers": str(max_workers or self.max_workers),
            "dry_run": str(dry_run).lower(),
        }
        if output_dir:
            form_data["output_dir"] = str(output_dir)

        logger.info(
            f"Sending wave conversion request: wave={wave_id}, "
            f"artifacts={artifacts_base_dir}, dry_run={dry_run}"
        )

        try:
            client = await get_shared_httpx_client()
            resp = await client.post(
                f"{self.base_url}/batch/wave/convert",
                data=form_data,
                timeout=self.timeout,
            )
            resp.raise_for_status()
            result = resp.json()
            logger.info(f"Wave conversion response: {result}")
            return {"success": True, **result}
        except httpx.ConnectError:
            error = f"Cannot reach conversion engine at {self.base_url}"
            logger.error(error)
            return {"success": False, "error": error}
        except httpx.ReadTimeout:
            error = (
                f"Conversion engine timed out after {self.timeout}s for wave {wave_id}. "
                f"The conversion may still be running in the background."
            )
            logger.warning(error)
            return {
                "success": False,
                "error": error,
                "timeout": True,
                "reconciliation": _timeout_reconciliation(),
            }
        except httpx.HTTPStatusError as exc:
            error = f"Conversion engine returned HTTP {exc.response.status_code}"
            detail = ""
            try:
                detail = exc.response.json().get("detail", "")
            except Exception:
                detail = exc.response.text[:500]
            logger.error(f"{error}: {detail}")
            return {"success": False, "error": error, "detail": detail}
        except Exception as exc:
            logger.error(f"Wave conversion failed: {exc}")
            return {"success": False, "error": str(exc)}

    async def convert_all_waves(
        self,
        wave_plan_path: str,
        artifacts_base_dir: str,
        output_dir: Optional[str] = None,
        max_workers: Optional[int] = None,
        stop_on_wave_failure: Optional[bool] = None,
        project_id: Optional[str] = None,
        progress_hub=None,
    ) -> Dict[str, Any]:
        """
        Trigger sequential conversion of all waves via POST /batch/wave/convert-all.

        If project_id and progress_hub are provided, subscribes to the
        Conversion Engine SSE stream and relays events in real time.
        """
        form_data = {
            "wave_plan_path": str(wave_plan_path),
            "artifacts_base_dir": str(artifacts_base_dir),
            "max_workers": str(max_workers or self.max_workers),
            "stop_on_wave_failure": str(
                stop_on_wave_failure if stop_on_wave_failure is not None
                else self.stop_on_wave_failure
            ).lower(),
        }
        if output_dir:
            form_data["output_dir"] = str(output_dir)

        logger.info(
            f"Sending convert-all-waves request: "
            f"plan={wave_plan_path}, artifacts={artifacts_base_dir}"
        )

        try:
            client = await get_shared_httpx_client()
            resp = await client.post(
                f"{self.base_url}/batch/wave/convert-all",
                data=form_data,
                timeout=self.timeout,
            )
            resp.raise_for_status()
            result = resp.json()
            logger.info(f"Convert-all response: {result}")
            trigger_result = {"success": True, **result}
        except httpx.ConnectError:
            error = f"Cannot reach conversion engine at {self.base_url}"
            logger.error(error)
            return {"success": False, "error": error}
        except httpx.ReadTimeout:
            error = (
                f"Conversion engine timed out after {self.timeout}s for convert-all. "
                f"The conversion may still be running in the background."
            )
            logger.warning(error)
            return {
                "success": False,
                "error": error,
                "timeout": True,
                "reconciliation": _timeout_reconciliation(),
            }
        except httpx.HTTPStatusError as exc:
            error = f"Conversion engine returned HTTP {exc.response.status_code}"
            detail = ""
            try:
                detail = exc.response.json().get("detail", "")
            except Exception:
                detail = exc.response.text[:500]
            logger.error(f"{error}: {detail}")
            return {"success": False, "error": error, "detail": detail}
        except Exception as exc:
            logger.error(f"Convert-all failed: {exc}")
            return {"success": False, "error": str(exc)}

        # SSE relay: subscribe to real-time events from Conversion Engine [F-03]
        if project_id and progress_hub:
            try:
                await asyncio.wait_for(
                    self._relay_sse_events(project_id, progress_hub),
                    timeout=self._sse_relay_timeout,
                )
            except asyncio.TimeoutError:
                logger.warning(
                    "SSE relay exceeded sse_relay_timeout_seconds=%s — stopping relay",
                    self._sse_relay_timeout,
                )
                await progress_hub.emit(project_id, {
                    "event_type": "pipeline_step",
                    "status": "SSE_RELAY_TIMEOUT",
                    "message": "SSE relay stopped after configured timeout; conversion may continue on engine.",
                })

        return trigger_result

    async def _relay_sse_events(
        self,
        project_id: str,
        progress_hub,
    ) -> None:
        """
        Subscribe to GET {base_url}/api/v1/events/{project_id} SSE stream.
        Parse each SSE data line as JSON and relay via progress_hub.emit().
        """
        sse_url = f"{self.base_url}/api/v1/events/{project_id}"
        fallback_interval = _config.get("sse.fallback_poll_interval_seconds", 5)

        try:
            client = await get_shared_httpx_client()
            async with client.stream("GET", sse_url, timeout=httpx.Timeout(86400.0, connect=30.0)) as response:
                async for line in response.aiter_lines():
                    if line.startswith("data:"):
                        try:
                            event = json.loads(line[5:].strip())
                            await progress_hub.emit(project_id, event)
                        except json.JSONDecodeError:
                            logger.warning(f"SSE: unparseable data line: {line}")
        except Exception as e:
            logger.warning(f"SSE relay failed for project {project_id}: {e}. Falling back to polling.")
            await progress_hub.emit(project_id, {
                "event_type": "pipeline_step",
                "status": "DEGRADED_RELAY",
                "message": str(e),
            })
            while True:
                await asyncio.sleep(fallback_interval)
                try:
                    status = await self.health_check()
                    if not status.get("reachable"):
                        break
                except Exception:
                    break

    async def retry_program(
        self,
        program_name: str,
        wave_plan_path: str,
        artifacts_base_dir: str,
        output_dir: str,
        config_path: Optional[str] = None,
        strategy: Optional[str] = None,
        project_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """POST /retry-program on the conversion engine."""
        payload = {
            "program_name": program_name,
            "wave_plan_path": str(wave_plan_path),
            "artifacts_base_dir": str(artifacts_base_dir),
            "output_dir": str(output_dir),
        }
        if config_path:
            payload["config_path"] = str(config_path)
        if strategy:
            payload["strategy"] = strategy
        if project_id:
            payload["project_id"] = project_id

        try:
            client = await get_shared_httpx_client()
            resp = await client.post(
                f"{self.base_url}/retry-program",
                json=payload,
                timeout=self.timeout,
            )
            resp.raise_for_status()
            result = resp.json()
            return {"success": True, **result}
        except httpx.ConnectError:
            return {
                "success": False,
                "error": f"Cannot reach conversion engine at {self.base_url}",
            }
        except httpx.ReadTimeout:
            return {
                "success": False,
                "error": (
                    f"Conversion engine timed out after {self.timeout}s for retry. "
                    f"The retry may still be running in the background."
                ),
                "timeout": True,
            }
        except httpx.HTTPStatusError as exc:
            detail = ""
            try:
                detail = exc.response.json().get("detail", "")
            except Exception:
                detail = exc.response.text[:500]
            return {
                "success": False,
                "error": f"HTTP {exc.response.status_code}",
                "detail": detail,
                "status_code": exc.response.status_code,
            }
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    async def convert_program(
        self,
        artifacts_dir: str,
        output_dir: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Submit a single program conversion via POST /convert."""
        form_data = {"artifacts_dir": str(artifacts_dir)}
        if output_dir:
            form_data["output_dir"] = str(output_dir)

        try:
            client = await get_shared_httpx_client()
            resp = await client.post(
                f"{self.base_url}/convert",
                data=form_data,
                timeout=self.timeout,
            )
            resp.raise_for_status()
            result = resp.json()
            return {"success": True, **result}
        except httpx.ConnectError:
            return {"success": False, "error": f"Cannot reach conversion engine at {self.base_url}"}
        except httpx.HTTPStatusError as exc:
            detail = ""
            try:
                detail = exc.response.json().get("detail", "")
            except Exception:
                detail = exc.response.text[:500]
            return {"success": False, "error": f"HTTP {exc.response.status_code}", "detail": detail}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    async def get_job_status(self, job_id: str) -> Dict[str, Any]:
        """Poll a conversion job's status via GET /convert/{job_id}."""
        try:
            client = await get_shared_httpx_client()
            resp = await client.get(f"{self.base_url}/convert/{job_id}", timeout=30.0)
            resp.raise_for_status()
            return {"success": True, **resp.json()}
        except httpx.ConnectError:
            return {"success": False, "error": f"Cannot reach conversion engine at {self.base_url}"}
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return {"success": False, "error": f"Job {job_id} not found"}
            return {"success": False, "error": f"HTTP {exc.response.status_code}"}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    async def list_jobs(self) -> Dict[str, Any]:
        """List all conversion jobs via GET /convert."""
        try:
            client = await get_shared_httpx_client()
            resp = await client.get(f"{self.base_url}/convert", timeout=30.0)
            resp.raise_for_status()
            return {"success": True, **resp.json()}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    async def get_wave_plan_info(self, wave_plan_path: str) -> Dict[str, Any]:
        """Query the conversion engine's view of a wave plan."""
        try:
            client = await get_shared_httpx_client()
            resp = await client.get(
                f"{self.base_url}/batch/wave/plan",
                params={"wave_plan_path": str(wave_plan_path)},
                timeout=30.0,
            )
            resp.raise_for_status()
            return {"success": True, **resp.json()}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    async def rollback_program(
        self,
        program_name: str,
        wave_plan_path: str,
        output_dir: str,
        snapshot_id: Optional[str] = None,
        project_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """POST /rollback-program on the conversion engine."""
        payload: Dict[str, Any] = {
            "program_name": program_name,
            "wave_plan_path": str(wave_plan_path),
            "output_dir": str(output_dir),
        }
        if snapshot_id:
            payload["snapshot_id"] = snapshot_id
        if project_id:
            payload["project_id"] = project_id

        try:
            client = await get_shared_httpx_client()
            resp = await client.post(
                f"{self.base_url}/rollback-program",
                json=payload,
                timeout=self.timeout,
            )
            resp.raise_for_status()
            result = resp.json()
            return {"success": True, **result}
        except httpx.ConnectError:
            return {
                "success": False,
                "error": f"Cannot reach conversion engine at {self.base_url}",
            }
        except httpx.ReadTimeout:
            return {
                "success": False,
                "error": f"Conversion engine timed out after {self.timeout}s for rollback.",
                "timeout": True,
            }
        except httpx.HTTPStatusError as exc:
            detail = ""
            try:
                detail = exc.response.json().get("detail", "")
            except Exception:
                detail = exc.response.text[:500]
            return {
                "success": False,
                "error": f"HTTP {exc.response.status_code}",
                "detail": detail,
                "status_code": exc.response.status_code,
            }
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    async def list_snapshots(
        self,
        program_name: str,
        output_dir: str,
    ) -> Dict[str, Any]:
        """GET /snapshots/{program_name} on the conversion engine."""
        try:
            client = await get_shared_httpx_client()
            resp = await client.get(
                f"{self.base_url}/snapshots/{program_name}",
                params={"output_dir": str(output_dir)},
                timeout=30.0,
            )
            resp.raise_for_status()
            return {"success": True, "snapshots": resp.json()}
        except httpx.ConnectError:
            return {
                "success": False,
                "error": f"Cannot reach conversion engine at {self.base_url}",
            }
        except httpx.ReadTimeout:
            return {
                "success": False,
                "error": f"Conversion engine timed out for snapshot listing.",
            }
        except httpx.HTTPStatusError as exc:
            detail = ""
            try:
                detail = exc.response.json().get("detail", "")
            except Exception:
                detail = exc.response.text[:500]
            return {
                "success": False,
                "error": f"HTTP {exc.response.status_code}",
                "detail": detail,
                "status_code": exc.response.status_code,
            }
        except Exception as exc:
            return {"success": False, "error": str(exc)}
