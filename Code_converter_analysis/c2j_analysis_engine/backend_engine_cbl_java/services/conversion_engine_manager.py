"""
Conversion Engine Process Manager

Automatically starts and stops the conversion engine (code-converter-cobol-java)
as a subprocess when the analysis engine starts up. This removes the need for
users to manually start the conversion engine in a separate terminal.
"""

import asyncio
import atexit
import logging
import os
import signal
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# Resolve the conversion engine directory relative to the analysis engine.
# Layout:  workspace/
#            Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/  (analysis)
#            code-converter-cobol-java/backend_conversion_engine/                  (conversion)
_ANALYSIS_ENGINE_DIR = Path(__file__).resolve().parent.parent  # backend_engine_cbl_java
_WORKSPACE_ROOT = _ANALYSIS_ENGINE_DIR.parent.parent.parent    # workspace root

# Try common relative locations for the conversion engine
_CONVERSION_ENGINE_CANDIDATES = [
    _WORKSPACE_ROOT / "code-converter-cobol-java" / "backend_conversion_engine",
    _ANALYSIS_ENGINE_DIR.parent / "code-converter-cobol-java" / "backend_conversion_engine",
    Path(os.environ.get("CONVERSION_ENGINE_DIR", "")) if os.environ.get("CONVERSION_ENGINE_DIR") else None,
]


class ConversionEngineManager:
    """Manages the conversion engine subprocess lifecycle."""

    def __init__(self, base_url: str = "http://localhost:8001", port: int = 8001):
        self.base_url = base_url.rstrip("/")
        self.port = port
        self._process: Optional[subprocess.Popen] = None
        self._engine_dir: Optional[Path] = None
        self._started_at: Optional[datetime] = None
        self._consecutive_failures: int = 0
        self._last_health_check: Optional[datetime] = None
        self._health_task: Optional[asyncio.Task] = None

    def _find_engine_dir(self) -> Optional[Path]:
        """Locate the conversion engine directory."""
        for candidate in _CONVERSION_ENGINE_CANDIDATES:
            if candidate and candidate.is_dir() and (candidate / "api" / "app.py").exists():
                return candidate
        return None

    def _is_port_in_use(self) -> bool:
        """Check if the port is bound by any process (even a zombie)."""
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.settimeout(1)
                s.connect(("127.0.0.1", self.port))
                return True
            except (ConnectionRefusedError, OSError, socket.timeout):
                return False

    def _kill_stale_process_on_port(self) -> bool:
        """
        Find and kill any process occupying self.port.
        Uses 'netstat' on Windows to find the PID, then taskkill to end it.
        Returns True if a process was killed.
        """
        try:
            if sys.platform == "win32":
                # Use netstat to find PID bound to the port
                result = subprocess.run(
                    ["netstat", "-ano"],
                    capture_output=True, text=True, timeout=10,
                )
                target_pids = set()
                for line in result.stdout.splitlines():
                    # Match lines like:  TCP    0.0.0.0:8001    0.0.0.0:0    LISTENING    12345
                    parts = line.split()
                    if len(parts) >= 5 and f":{self.port}" in parts[1]:
                        try:
                            pid = int(parts[-1])
                            if pid > 0:
                                target_pids.add(pid)
                        except ValueError:
                            pass

                if not target_pids:
                    return False

                for pid in target_pids:
                    logger.warning(
                        "Killing stale process on port %d (pid=%d)", self.port, pid
                    )
                    try:
                        subprocess.run(
                            ["taskkill", "/F", "/PID", str(pid)],
                            capture_output=True, timeout=10,
                        )
                    except Exception as e:
                        logger.warning("taskkill failed for pid %d: %s", pid, e)

                # Give OS time to release the port
                time.sleep(2)
                return True
            else:
                # Unix: use lsof
                result = subprocess.run(
                    ["lsof", "-ti", f":{self.port}"],
                    capture_output=True, text=True, timeout=10,
                )
                pids = result.stdout.strip().split()
                if not pids:
                    return False
                for pid_str in pids:
                    try:
                        pid = int(pid_str)
                        logger.warning(
                            "Killing stale process on port %d (pid=%d)", self.port, pid
                        )
                        os.kill(pid, signal.SIGKILL)
                    except (ValueError, ProcessLookupError, PermissionError) as e:
                        logger.warning("kill failed for pid %s: %s", pid_str, e)
                time.sleep(2)
                return True

        except Exception as exc:
            logger.warning("Could not detect/kill stale process on port %d: %s", self.port, exc)
            return False

    async def is_running(self) -> bool:
        """Check if the conversion engine is already responding."""
        try:
            from services.conversion_engine_client import get_shared_httpx_client

            client = await get_shared_httpx_client()
            resp = await client.get(f"{self.base_url}/docs", timeout=5.0)
            return resp.status_code in (200, 307, 404)
        except Exception:
            return False

    async def is_healthy(self) -> bool:
        """
        Check if the conversion engine is responding to actual API calls
        (not just TCP-connected but hung).
        """
        try:
            from services.conversion_engine_client import get_shared_httpx_client

            client = await get_shared_httpx_client()
            resp = await client.get(f"{self.base_url}/health", timeout=8.0)
            return resp.status_code == 200
        except Exception:
            return False

    async def start(self) -> bool:
        """
        Start the conversion engine if it isn't already running.
        Detects and kills zombie processes that hold the port.

        Returns True if the engine is running (either already was or just started).
        """
        # Check if engine is already running AND healthy
        if await self.is_running():
            if await self.is_healthy():
                logger.info(
                    "Conversion engine already running and healthy at %s", self.base_url
                )
                if self._started_at is None:
                    self._started_at = datetime.utcnow()
                return True
            else:
                # Port is bound but engine is unresponsive (zombie)
                logger.warning(
                    "Conversion engine on port %d is bound but unresponsive. "
                    "Killing stale process...", self.port
                )
                self._kill_stale_process_on_port()

        # Already started by us but check if it's still alive
        if self._process and self._process.poll() is None:
            if await self.is_healthy():
                logger.info("Conversion engine subprocess already active (pid=%d)", self._process.pid)
                if self._started_at is None:
                    self._started_at = datetime.utcnow()
                return True
            else:
                logger.warning("Our conversion engine subprocess (pid=%d) is unresponsive, restarting...", self._process.pid)
                self.stop()

        # If port is still in use (by something else), kill it
        if self._is_port_in_use():
            logger.warning("Port %d still in use, attempting to free it...", self.port)
            self._kill_stale_process_on_port()
            if self._is_port_in_use():
                logger.error("Port %d is still occupied after cleanup. Cannot start conversion engine.", self.port)
                return False

        # Locate the engine directory
        self._engine_dir = self._find_engine_dir()
        if not self._engine_dir:
            logger.warning(
                "Conversion engine directory not found. "
                "Searched: %s. Set CONVERSION_ENGINE_DIR env var or start manually.",
                [str(c) for c in _CONVERSION_ENGINE_CANDIDATES if c],
            )
            return False

        logger.info(
            "Starting conversion engine from %s on port %d ...",
            self._engine_dir, self.port,
        )

        try:
            # Use the same Python interpreter that's running the analysis engine
            python = sys.executable

            env = os.environ.copy()

            # Do not use PIPE for stdout/stderr: the parent never drains them and
            # the child can block once the pipe buffer fills (common on Windows).
            self._process = subprocess.Popen(
                [
                    python, "-m", "uvicorn",
                    "api.app:app",
                    "--host", "0.0.0.0",
                    "--port", str(self.port),
                    "--log-level", "warning",
                ],
                cwd=str(self._engine_dir),
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            # Local handle: another coroutine may call stop() during await
            # points below, which sets self._process = None; poll() must not run on None.
            proc = self._process

            # Register cleanup so the subprocess is killed if the analysis
            # engine exits unexpectedly.
            atexit.register(self.stop)

            # Wait for the engine to become responsive (up to 45s — the
            # conversion engine does heavy init: loading config, templates, etc.)
            for attempt in range(45):
                if proc.poll() is not None:
                    # Process exited prematurely (stderr not captured — see PIPE note above)
                    logger.error(
                        "Conversion engine exited immediately (code=%s). "
                        "Run manually: cd %s && %s -m uvicorn api.app:app --port %s",
                        proc.returncode,
                        self._engine_dir,
                        python,
                        self.port,
                    )
                    self._process = None
                    return False

                if await self.is_running():
                    logger.info(
                        "Conversion engine started successfully (pid=%d, port=%d)",
                        proc.pid, self.port,
                    )
                    self._started_at = datetime.utcnow()
                    return True

                # Yield the event loop — health-triggered restart must not block HTTP for ~45s
                await asyncio.sleep(1)

            logger.error(
                "Conversion engine did not become responsive within 45 seconds. "
                "Try starting it manually to see errors: cd %s && %s -m uvicorn api.app:app --port %s",
                self._engine_dir,
                sys.executable,
                self.port,
            )
            self.stop()
            return False

        except FileNotFoundError:
            logger.error(
                "Could not start conversion engine: uvicorn not found. "
                "Install it with: pip install uvicorn"
            )
            return False
        except Exception as exc:
            logger.error("Failed to start conversion engine: %s", exc, exc_info=True)
            return False

    async def start_health_loop(self, interval: int = 30) -> None:
        """Background asyncio.Task. Call from lifespan after start()."""
        from shared.platform_config import PlatformConfig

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
                    "Conversion Engine health check failed "
                    "(%d/%d)",
                    self._consecutive_failures, max_failures,
                )
                if self._consecutive_failures >= max_failures:
                    logger.error(
                        "Auto-restarting Conversion Engine after %d consecutive failures",
                        max_failures,
                    )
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
        """Seconds since the engine was started, or None if not started."""
        if self._started_at is None:
            return None
        return (datetime.utcnow() - self._started_at).total_seconds()

    @property
    def last_health_check(self) -> Optional[datetime]:
        """Timestamp of the last health check, or None if never checked."""
        return self._last_health_check

    @property
    def consecutive_failures(self) -> int:
        """Number of consecutive health check failures."""
        return self._consecutive_failures

    def stop(self):
        """Stop the conversion engine subprocess if we started it."""
        if self._process is None:
            return

        if self._process.poll() is not None:
            logger.info("Conversion engine already stopped (code=%d)", self._process.returncode)
            self._process = None
            return

        logger.info("Stopping conversion engine (pid=%d) ...", self._process.pid)
        try:
            # Terminate gracefully
            self._process.terminate()

            try:
                self._process.wait(timeout=10)
                logger.info("Conversion engine stopped gracefully")
            except subprocess.TimeoutExpired:
                logger.warning("Conversion engine did not stop gracefully, killing")
                self._process.kill()
                self._process.wait(timeout=5)
        except Exception as exc:
            logger.warning("Error stopping conversion engine: %s", exc)
        finally:
            self._process = None

    @property
    def is_managed(self) -> bool:
        """True if we started the conversion engine (vs. it was already running)."""
        return self._process is not None and self._process.poll() is None


# Module-level singleton
_manager: Optional[ConversionEngineManager] = None


def get_conversion_engine_manager() -> ConversionEngineManager:
    """Get or create the singleton manager instance."""
    global _manager
    if _manager is None:
        from config.config_loader import get_config
        base_url = get_config("conversion_engine.base_url", "http://localhost:8001")
        # Extract port from URL
        try:
            port = int(base_url.rstrip("/").rsplit(":", 1)[-1])
        except (ValueError, IndexError):
            port = 8001
        _manager = ConversionEngineManager(base_url=base_url, port=port)
    return _manager
