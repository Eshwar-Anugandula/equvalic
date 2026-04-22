"""
Docker-based Maven compilation helper.

When Maven is not available on the host PATH (e.g. the conversion engine
server process can't see it), this module provides a fallback that runs
Maven inside a Docker container with volume mounts for the project and
the local .m2 cache.

Used by Gate D (gate_d_integration.py) and Gate C (_method_library.py).

Fix history:
  - Issue 1:  mvn clean compile replaces mvn compile — prevents stale .class
              files from masking real errors across Gate D healing iterations.
  - Issue 2:  shell=True removed from check_local_maven — on Windows,
              shell=True with a list arg wraps the command in cmd.exe, which
              double-quotes the arguments and can cause mvn.cmd to be
              invoked incorrectly. shell=False with a list is the correct
              cross-platform usage for subprocess.run.
  - Issue 3:  Timeout and exception return dicts now include "stdout", "stderr",
              and "raw_log" keys to match the success dict shape.  Callers that
              do result.get("raw_log", "") or result.get("stdout", "") would
              previously get empty strings instead of an explanation, making
              compilation.log empty and error diagnosis impossible.
  - Issue 4:  m2 volume mount uses :ro (read-only) flag.  Gate D never writes
              to the Maven cache — mounting it read-write risks cache corruption
              if two concurrent Docker runs overlap on the same host.
  - Issue 5:  Docker --memory and --cpus resource limits added so a runaway
              Maven compile in a Docker container cannot starve the host
              process or consume unbounded memory.
  - Issue 6:  _win_path_to_docker handles UNC paths (\\\\server\\share) that
              arise when the project is on a network drive — previously these
              would produce a malformed mount string and docker run would fail
              silently with a bind-mount error.
"""

import logging
import os
import platform
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
from utils.path_utils import safe_write_text

from core.maven_reactor_utils import resolve_maven_reactor_invocation

logger = logging.getLogger(__name__)

# Docker image that has Maven + JDK 17
MAVEN_DOCKER_IMAGE = "maven:3.9.14-eclipse-temurin-17"


def write_maven_unavailable_log(project_path: Path, *, reason: str = "") -> None:
    """Write ``compilation.log`` when no Maven backend is usable (never silent)."""
    project_path = Path(project_path)
    lines = [
        "=== Maven / JDK unavailable for this compile ===",
        "",
        reason.strip() if reason else "Neither local Maven nor Docker Maven could be used.",
        "",
        "Remediation:",
        f"  • Install JDK 17 + Apache Maven on PATH (must match POM java.version / compiler release), or",
        f"  • Install Docker Desktop and pull: docker pull {MAVEN_DOCKER_IMAGE}",
        "  • Or set environment: GATE_D_MAVEN_PREFERENCE=docker",
        "  • Or set generation.compilation.maven_preference to: docker | docker_first | local | auto",
        "",
        "If Docker is installed but compile still fails, verify `docker run --rm "
        f"{MAVEN_DOCKER_IMAGE} mvn -v` succeeds (image pull + daemon access).",
        "",
    ]
    log_file = project_path / "compilation.log"
    try:
        safe_write_text(log_file, "\n".join(lines))
        logger.error("Wrote %s — Maven unavailable for Gate D", log_file.name)
    except OSError as exc:
        logger.error("Could not write compilation.log for Maven unavailable: %s", exc)

# Resource limits for Docker containers — prevents runaway compiles from
# starving the host process.  Override via environment variables if needed.
_DOCKER_MEMORY = os.environ.get("GATE_D_DOCKER_MEMORY", "2g")
_DOCKER_CPUS   = os.environ.get("GATE_D_DOCKER_CPUS",   "2")

# Optional extra dirs to search for mvn (colon-separated), e.g. Homebrew on macOS
_MAVEN_PATH_EXTRA = os.environ.get("GATE_D_MAVEN_PATH_EXTRA", "")

# Probes: Docker Desktop on Windows often needs >15s when cold; default 60s.
def _docker_inspect_timeout_seconds() -> int:
    return max(5, int(os.environ.get("GATE_D_DOCKER_INSPECT_TIMEOUT_SECONDS", "60")))


def _local_maven_probe_timeout_seconds() -> int:
    return max(5, int(os.environ.get("GATE_D_LOCAL_MAVEN_PROBE_TIMEOUT_SECONDS", "60")))


_maven_avail_lock = threading.Lock()
# cache_key -> (mode, available, monotonic_ts)
_maven_avail_cache: Dict[str, Tuple[str, bool, float]] = {}


def clear_maven_availability_cache() -> None:
    """Clear cached results from :func:`check_maven_available` (tests, hot-reload)."""
    with _maven_avail_lock:
        _maven_avail_cache.clear()


def _maven_check_cache_disabled() -> bool:
    return os.environ.get("GATE_D_DISABLE_MAVEN_CHECK_CACHE", "").lower() in (
        "1",
        "true",
        "yes",
    )


def _maven_check_cache_ttl_seconds(available: bool) -> float:
    if _maven_check_cache_disabled():
        return 0.0
    if available:
        return float(os.environ.get("GATE_D_MAVEN_CHECK_CACHE_TTL_OK", "3600"))
    return float(os.environ.get("GATE_D_MAVEN_CHECK_CACHE_TTL_FAIL", "90"))


def resolve_maven_command() -> Optional[str]:
    """Return an executable path for Maven, or None.

    Order: PATH (``shutil.which``), then common macOS Homebrew locations,
    then ``GATE_D_MAVEN_PATH_EXTRA`` (colon-separated directories to prepend
    to PATH for a second which() attempt).
    """
    maven_name = "mvn.cmd" if platform.system() == "Windows" else "mvn"
    found = shutil.which(maven_name)
    if found:
        return found
    if platform.system() != "Windows":
        for candidate in (
            Path("/opt/homebrew/bin/mvn"),
            Path("/usr/local/bin/mvn"),
        ):
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return str(candidate)
    if _MAVEN_PATH_EXTRA.strip():
        extra = _MAVEN_PATH_EXTRA.strip()
        merged = f"{extra}{os.pathsep}{os.environ.get('PATH', '')}"
        found = shutil.which(maven_name, path=merged)
        if found:
            return found
    return None


def check_local_maven() -> bool:
    """Check if Maven is available locally on PATH.

    Issue 2 fix: removed ``shell=True``.  On Windows, passing a list with
    ``shell=True`` wraps the command in ``cmd.exe /c "..."`` which can
    mis-quote ``mvn.cmd`` and return a false negative.  ``shell=False``
    (the default) with a list is the correct cross-platform form.
    """
    maven_exe = resolve_maven_command()
    if not maven_exe:
        return False
    try:
        result = subprocess.run(
            [maven_exe, "--version"],
            capture_output=True,
            text=True,
            timeout=_local_maven_probe_timeout_seconds(),
        )
        if result.returncode == 0:
            version_line = (result.stdout or "").split("\n")[0].strip()
            logger.info(f"✅ Local Maven available: {version_line}")
            return True
        return False
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False
    except Exception:
        return False


def check_docker_maven() -> bool:
    """Check if Docker is available and the Maven image exists or can be pulled."""
    try:
        result = subprocess.run(
            ["docker", "image", "inspect", MAVEN_DOCKER_IMAGE],
            capture_output=True,
            text=True,
            timeout=_docker_inspect_timeout_seconds(),
        )
        if result.returncode == 0:
            logger.info(f"✅ Docker Maven available: {MAVEN_DOCKER_IMAGE}")
            return True
        # Image not found locally — try pulling
        logger.info(f"   Docker Maven image not found locally, pulling {MAVEN_DOCKER_IMAGE}...")
        pull = subprocess.run(
            ["docker", "pull", MAVEN_DOCKER_IMAGE],
            capture_output=True, text=True, timeout=120,
        )
        if pull.returncode == 0:
            logger.info(f"✅ Docker Maven image pulled: {MAVEN_DOCKER_IMAGE}")
            return True
        logger.warning(f"⚠️ Failed to pull Docker Maven image: {pull.stderr[:200]}")
        return False
    except FileNotFoundError:
        logger.warning("⚠️ Docker not found on PATH")
        return False
    except Exception as exc:
        logger.warning(f"⚠️ Docker Maven check failed: {exc}")
        return False


def _win_path_to_docker(win_path: Path) -> str:
    """Convert a Windows path to a Docker-compatible bind-mount path.

    Docker Desktop on Windows (Linux containers) expects paths like
    /c/Users/... for bind mounts.  Examples:
        C:\\Users\\dev\\project  ->  /c/Users/dev/project
        D:\\work\\output         ->  /d/work/output

    Issue 6 fix: UNC paths (\\\\server\\share\\dir) are not convertible to
    Docker bind mounts — Docker Desktop does not support them.  We detect
    and raise a clear error rather than producing a silently malformed mount.
    """
    resolved = str(win_path.resolve())

    # UNC path guard
    if resolved.startswith("\\\\") or resolved.startswith("//"):
        raise ValueError(
            f"Cannot mount UNC/network path in Docker container: {resolved!r}. "
            "Copy the project to a local drive before running Gate D with Docker Maven."
        )

    if len(resolved) >= 2 and resolved[1] == ":":
        drive = resolved[0].lower()
        rest = resolved[2:].replace("\\", "/")
        return f"/{drive}{rest}"

    return resolved.replace("\\", "/")


def compile_with_docker(
    project_path: Path,
    timeout_seconds: int = 90,
    extra_maven_args: Optional[list] = None,
) -> Dict[str, Any]:
    """Run ``mvn clean compile`` inside a Docker container.

    Issue 1 fix: changed ``mvn compile`` to ``mvn clean compile``.  Without
    ``clean``, stale ``.class`` files from a previous (possibly broken)
    compile remain in ``target/``.  Maven's incremental compiler can then
    skip re-compiling files whose sources did not change, even if those
    sources now have errors introduced by Gate D's healing rewrites.  This
    causes Gate D to see "0 errors" when there are actually errors, or to
    miss errors introduced by a previous healing iteration.  ``clean``
    ensures every Gate D iteration compiles from a clean slate.

    Volume mounts:
        - project_path -> /workspace       (read-write: Maven writes to target/)
        - ~/.m2        -> /root/.m2 :ro    (read-only: cache is never modified)

    Issue 4 fix: .m2 mount is now ``:ro`` (read-only).  Gate D never installs
    new dependencies — mounting the cache read-write risks corruption if two
    Docker compilations run concurrently on the same host.

    Issue 5 fix: ``--memory`` and ``--cpus`` resource limits prevent a runaway
    compile from starving the host process.  Override via environment variables
    ``GATE_D_DOCKER_MEMORY`` and ``GATE_D_DOCKER_CPUS`` if needed.

    Returns the same dict shape as the local Maven compile path:
        {
            "success":  bool,
            "errors":   list,        # parsed errors (caller must parse raw_log)
            "stdout":   str,
            "stderr":   str,
            "raw_log":  str,         # stdout + stderr concatenated
        }
    """
    m2_path = Path.home() / ".m2"
    mvn_root, reactor_args = resolve_maven_reactor_invocation(project_path)

    try:
        project_mount = f"{_win_path_to_docker(mvn_root)}:/workspace"
        m2_mount = (
            f"{_win_path_to_docker(m2_path)}:/root/.m2:ro"   # Issue 4: read-only
            if m2_path.exists() else None
        )
    except ValueError as exc:
        # UNC path — cannot use Docker for this project
        logger.error(f"❌ Docker mount error: {exc}")
        return {
            "success": False,
            "errors": [{"type": "mount_error", "message": str(exc),
                        "file": "unknown", "line": 0, "column": 0}],
            "stdout": "", "stderr": str(exc), "raw_log": str(exc),
        }

    docker_cmd = [
        "docker", "run", "--rm",
        "--memory", _DOCKER_MEMORY,          # Issue 5: memory cap
        "--cpus",   _DOCKER_CPUS,            # Issue 5: CPU cap
        "-v", project_mount,
    ]
    if m2_mount:
        docker_cmd.extend(["-v", m2_mount])

    docker_cmd.extend([
        "-w", "/workspace",
        MAVEN_DOCKER_IMAGE,
        "mvn",
        *reactor_args,
        "clean",                             # Issue 1: always clean first
        "compile",
        "-T", "1C",
        "-DskipTests=true",
        "-Dmaven.javadoc.skip=true",
        "-Dcheckstyle.skip=true",
        "-Dpmd.skip=true",
        "-Dspotbugs.skip=true",
        "-Dmaven.source.skip=true",
        "-fae",
    ])
    if extra_maven_args:
        docker_cmd.extend(extra_maven_args)

    logger.info(
        f"🐳 Running Maven via Docker: docker run --rm "
        f"--memory {_DOCKER_MEMORY} --cpus {_DOCKER_CPUS} "
        f"-v <project>:/workspace {MAVEN_DOCKER_IMAGE} mvn clean compile ..."
    )
    logger.debug(f"   Full command: {' '.join(docker_cmd)}")

    try:
        result = subprocess.run(
            docker_cmd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )

        full_log = (result.stdout or "") + "\n" + (result.stderr or "")

        # Persist compilation log for Gate D error parsing and diagnostics
        log_file = mvn_root / "compilation.log"
        try:
            safe_write_text(log_file, full_log)
            logger.info(f"📝 Saved Docker compilation log to: {log_file}")
        except Exception as exc:
            logger.error(f"Failed to write compilation log: {exc}")

        ok = result.returncode == 0

        # Write structured compilation_errors.json for downstream consumers
        try:
            from core.compile_log_parser import (
                parse_compile_errors_from_log,
                set_docker_project_root,
                write_compilation_errors_json,
            )
            # Register host project root so /workspace/ paths in Docker
            # error output can be mapped back to host paths.
            set_docker_project_root(str(mvn_root))
            parsed = parse_compile_errors_from_log(full_log) if not ok else []
            write_compilation_errors_json(mvn_root, parsed)
        except Exception as exc2:
            logger.debug("Could not write compilation_errors.json: %s", exc2)

        if ok:
            logger.info("✅ Docker Maven compilation successful")
            return {
                "success": True,
                "errors": [],
                "stdout": result.stdout or "",
                "stderr": result.stderr or "",
                "raw_log": full_log,
            }
        else:
            logger.info(f"⚠️ Docker Maven compilation failed (exit {result.returncode})")
            return {
                "success": False,
                "errors": [],          # caller must parse errors from raw_log
                "stdout": result.stdout or "",
                "stderr": result.stderr or "",
                "raw_log": full_log,
            }

    except subprocess.TimeoutExpired:
        logger.error(f"⏰ Docker Maven compilation timed out after {timeout_seconds}s")
        # Issue 3 fix: include stdout/stderr/raw_log in timeout return so
        # callers that do result.get("raw_log", "") receive a meaningful string
        # instead of silently getting an empty compilation.log.
        timeout_msg = f"Docker compilation timed out after {timeout_seconds}s"
        return {
            "success": False,
            "errors": [{
                "type": "timeout",
                "message": timeout_msg,
                "file": "unknown", "line": 0, "column": 0,
            }],
            "stdout": "",
            "stderr": timeout_msg,
            "raw_log": timeout_msg,
        }

    except Exception as exc:
        logger.error(f"❌ Docker Maven compilation failed: {exc}")
        exc_msg = str(exc)
        return {
            "success": False,
            "errors": [{
                "type": "exception",
                "message": exc_msg,
                "file": "unknown", "line": 0, "column": 0,
            }],
            "stdout": "",
            "stderr": exc_msg,
            "raw_log": exc_msg,
        }


def compile_project(
    project_path: Path,
    *,
    timeout_seconds: int = 90,
    clean_first: bool = True,
    extra_maven_args: Optional[list] = None,
    maven_preference: Optional[str] = None,
) -> Dict[str, Any]:
    """Run ``mvn clean compile`` (default) on a Maven reactor root (local or Docker).

    Unified entry for Gate B Deep Agent and other callers. Return shape matches
    ``compile_with_docker`` (``success``, ``errors``, ``stdout``, ``stderr``,
    ``raw_log``). Writes ``compilation.log`` under ``project_path``.

    When Docker is used, ``compile_with_docker`` always runs ``mvn clean compile``
    (see Issue 1 in that function). Local mode runs ``clean`` before ``compile``
    unless ``clean_first=False`` (incremental compile only).

    ``maven_preference`` overrides :func:`check_maven_available` (same values as
    ``generation.compilation.maven_preference``).
    """
    project_path = Path(project_path)
    pref = maven_preference if maven_preference is not None else os.environ.get(
        "GATE_D_MAVEN_PREFERENCE"
    )
    mode, available = check_maven_available(preference=pref)
    if not available:
        msg = "Maven not available (neither local nor Docker)"
        logger.error(msg)
        write_maven_unavailable_log(project_path, reason=msg)
        return {
            "success": False,
            "maven_unavailable": True,
            "errors": [],
            "stdout": "",
            "stderr": msg,
            "raw_log": msg,
        }

    if mode == "docker":
        return compile_with_docker(
            project_path,
            timeout_seconds=timeout_seconds,
            extra_maven_args=extra_maven_args,
        )

    # Local Maven
    maven_exe = resolve_maven_command()
    if not maven_exe:
        msg = "Local Maven executable not found"
        return {
            "success": False,
            "errors": [],
            "stdout": "",
            "stderr": msg,
            "raw_log": msg,
        }

    mvn_root, reactor_args = resolve_maven_reactor_invocation(project_path)
    cmd: List[str] = [maven_exe, *reactor_args]
    if clean_first:
        cmd.extend(["clean", "compile"])
    else:
        cmd.append("compile")
    if extra_maven_args:
        cmd.extend(extra_maven_args)

    try:
        result = subprocess.run(
            cmd,
            cwd=str(mvn_root),
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired:
        timeout_msg = f"Maven compile timed out after {timeout_seconds}s"
        logger.error(timeout_msg)
        return {
            "success": False,
            "errors": [{
                "type": "timeout",
                "message": timeout_msg,
                "file": "unknown",
                "line": 0,
                "column": 0,
            }],
            "stdout": "",
            "stderr": timeout_msg,
            "raw_log": timeout_msg,
        }
    except Exception as exc:
        exc_msg = str(exc)
        return {
            "success": False,
            "errors": [{
                "type": "exception",
                "message": exc_msg,
                "file": "unknown",
                "line": 0,
                "column": 0,
            }],
            "stdout": "",
            "stderr": exc_msg,
            "raw_log": exc_msg,
        }

    full_log = (result.stdout or "") + "\n" + (result.stderr or "")
    log_file = mvn_root / "compilation.log"
    try:
        safe_write_text(log_file, full_log)
    except OSError as exc:
        logger.warning("Could not write compilation.log: %s", exc)

    ok = result.returncode == 0
    if ok:
        logger.info(
            "✅ Local Maven compile succeeded (compile_project, scope=%s)",
            "reactor" if not reactor_args else f"-pl {' '.join(reactor_args[1:2])} -am",
        )
    else:
        logger.info(
            "⚠️ Local Maven compile failed (exit %s)",
            result.returncode,
        )

    # Write structured compilation_errors.json for downstream consumers
    try:
        from core.compile_log_parser import (
            parse_compile_errors_from_log,
            write_compilation_errors_json,
        )
        parsed = parse_compile_errors_from_log(full_log) if not ok else []
        write_compilation_errors_json(mvn_root, parsed)
    except Exception as exc:
        logger.debug("Could not write compilation_errors.json: %s", exc)
        parsed = []

    return {
        "success": ok,
        "errors": parsed if not ok else [],
        "stdout": result.stdout or "",
        "stderr": result.stderr or "",
        "raw_log": full_log,
    }


def run_tests(
    project_path: Path,
    *,
    timeout_seconds: int = 300,
    extra_maven_args: Optional[list] = None,
    maven_preference: Optional[str] = None,
) -> Dict[str, Any]:
    """Run ``mvn test`` on a Maven project (local or Docker).

    Unified entry for executing JUnit tests in the generated project.
    Return shape matches ``compile_project`` (``success``, ``errors``,
    ``stdout``, ``stderr``, ``raw_log``).

    Args:
        project_path: Path to the Maven project root.
        timeout_seconds: Maximum time for test execution (default 300s).
        extra_maven_args: Additional Maven arguments.
        maven_preference: Override Maven backend selection.

    Returns:
        Dict with success status and output logs.
    """
    project_path = Path(project_path)
    pref = maven_preference if maven_preference is not None else os.environ.get(
        "GATE_D_MAVEN_PREFERENCE"
    )
    mode, available = check_maven_available(preference=pref)
    if not available:
        msg = "Maven not available (neither local nor Docker)"
        logger.error(msg)
        return {
            "success": False,
            "maven_unavailable": True,
            "errors": [],
            "stdout": "",
            "stderr": msg,
            "raw_log": msg,
        }

    if mode == "docker":
        # Use Docker with 'test' goal instead of 'compile'
        m2_path = Path.home() / ".m2"
        mvn_root, reactor_args = resolve_maven_reactor_invocation(project_path)

        try:
            project_mount = f"{_win_path_to_docker(mvn_root)}:/workspace"
            m2_mount = (
                f"{_win_path_to_docker(m2_path)}:/root/.m2:ro"
                if m2_path.exists() else None
            )
        except ValueError as exc:
            return {
                "success": False,
                "errors": [{"type": "mount_error", "message": str(exc),
                            "file": "unknown", "line": 0, "column": 0}],
                "stdout": "", "stderr": str(exc), "raw_log": str(exc),
            }

        docker_cmd = [
            "docker", "run", "--rm",
            "--memory", _DOCKER_MEMORY,
            "--cpus", _DOCKER_CPUS,
            "-v", project_mount,
        ]
        if m2_mount:
            docker_cmd.extend(["-v", m2_mount])

        docker_cmd.extend([
            "-w", "/workspace",
            MAVEN_DOCKER_IMAGE,
            "mvn",
            *reactor_args,
            "clean", "test",
            "-T", "1C",
            "-fae",
        ])
        if extra_maven_args:
            docker_cmd.extend(extra_maven_args)

        logger.info("🐳 Running Maven tests via Docker")
        try:
            result = subprocess.run(
                docker_cmd, capture_output=True, text=True, timeout=timeout_seconds,
            )
            full_log = (result.stdout or "") + "\n" + (result.stderr or "")
            return {
                "success": result.returncode == 0,
                "errors": [],
                "stdout": result.stdout or "",
                "stderr": result.stderr or "",
                "raw_log": full_log,
            }
        except subprocess.TimeoutExpired:
            return {
                "success": False,
                "errors": [{"type": "timeout", "message": f"Test timed out after {timeout_seconds}s",
                            "file": "unknown", "line": 0, "column": 0}],
                "stdout": "", "stderr": f"Timed out after {timeout_seconds}s",
                "raw_log": f"Timed out after {timeout_seconds}s",
            }
        except Exception as exc:
            return {
                "success": False,
                "errors": [{"type": "exception", "message": str(exc),
                            "file": "unknown", "line": 0, "column": 0}],
                "stdout": "", "stderr": str(exc), "raw_log": str(exc),
            }

    # Local Maven
    maven_exe = resolve_maven_command()
    if not maven_exe:
        return {
            "success": False,
            "errors": [],
            "stdout": "",
            "stderr": "Local Maven executable not found",
            "raw_log": "Local Maven executable not found",
        }

    mvn_root, reactor_args = resolve_maven_reactor_invocation(project_path)
    cmd: List[str] = [maven_exe, *reactor_args, "clean", "test"]
    if extra_maven_args:
        cmd.extend(extra_maven_args)

    try:
        result = subprocess.run(
            cmd, cwd=str(mvn_root), capture_output=True, text=True,
            check=False, timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "errors": [{"type": "timeout", "message": f"Test timed out after {timeout_seconds}s",
                        "file": "unknown", "line": 0, "column": 0}],
            "stdout": "", "stderr": f"Timed out after {timeout_seconds}s",
            "raw_log": f"Timed out after {timeout_seconds}s",
        }
    except Exception as exc:
        return {
            "success": False,
            "errors": [{"type": "exception", "message": str(exc),
                        "file": "unknown", "line": 0, "column": 0}],
            "stdout": "", "stderr": str(exc), "raw_log": str(exc),
        }

    full_log = (result.stdout or "") + "\n" + (result.stderr or "")
    ok = result.returncode == 0
    if ok:
        logger.info("✅ Maven tests passed (run_tests)")
    else:
        logger.info("⚠️ Maven tests failed (exit %s)", result.returncode)

    return {
        "success": ok,
        "errors": [],
        "stdout": result.stdout or "",
        "stderr": result.stderr or "",
        "raw_log": full_log,
    }


def run_dependency_resolve(
    project_path: Path,
    *,
    timeout_seconds: int = 90,
    maven_preference: Optional[str] = None,
) -> Dict[str, Any]:
    """Run ``mvn dependency:resolve`` at the reactor root (Gate A Phase 1 check).

    Validates that POMs and dependency coordinates resolve before later phases.
    Writes ``phase1_dependency_resolve.log`` under ``project_path`` (does not
    overwrite ``compilation.log``).

    Returns dict with ``success``, ``stdout``, ``stderr``, ``raw_log``, and
    ``skipped`` (True when no Maven backend is available).
    """
    project_path = Path(project_path)
    mvn_root, reactor_args = resolve_maven_reactor_invocation(project_path)
    log_path = mvn_root / "phase1_dependency_resolve.log"
    mode, available = check_maven_available(preference=maven_preference)
    if not available:
        msg = "Maven not available — skipping dependency:resolve (Gate A Phase 1)"
        logger.warning(msg)
        try:
            safe_write_text(log_path, msg + "\n")
        except OSError:
            pass
        return {
            "success": False,
            "skipped": True,
            "maven_unavailable": True,
            "stdout": "",
            "stderr": msg,
            "raw_log": msg,
        }

    if mode == "docker":
        m2_path = Path.home() / ".m2"
        try:
            project_mount = f"{_win_path_to_docker(mvn_root)}:/workspace"
            m2_mount = (
                f"{_win_path_to_docker(m2_path)}:/root/.m2:ro"
                if m2_path.exists()
                else None
            )
        except ValueError as exc:
            err = str(exc)
            return {
                "success": False,
                "skipped": False,
                "stdout": "",
                "stderr": err,
                "raw_log": err,
            }

        docker_cmd = [
            "docker", "run", "--rm",
            "--memory", _DOCKER_MEMORY,
            "--cpus", _DOCKER_CPUS,
            "-v", project_mount,
        ]
        if m2_mount:
            docker_cmd.extend(["-v", m2_mount])
        docker_cmd.extend([
            "-w", "/workspace",
            MAVEN_DOCKER_IMAGE,
            "mvn",
            *reactor_args,
            "dependency:resolve", "-q", "-B",
        ])
        try:
            result = subprocess.run(
                docker_cmd,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
            )
        except subprocess.TimeoutExpired:
            tmsg = f"dependency:resolve timed out after {timeout_seconds}s"
            return {
                "success": False,
                "skipped": False,
                "stdout": "",
                "stderr": tmsg,
                "raw_log": tmsg,
            }
        except Exception as exc:
            emsg = str(exc)
            return {
                "success": False,
                "skipped": False,
                "stdout": "",
                "stderr": emsg,
                "raw_log": emsg,
            }
        full_log = (result.stdout or "") + "\n" + (result.stderr or "")
        try:
            safe_write_text(log_path, full_log)
        except OSError as exc:
            logger.warning("Could not write %s: %s", log_path.name, exc)
        ok = result.returncode == 0
        if ok:
            logger.info("✅ Maven dependency:resolve succeeded (Gate A Phase 1)")
        else:
            logger.warning(
                "⚠️ Maven dependency:resolve failed (exit %s) — see %s",
                result.returncode,
                log_path.name,
            )
        return {
            "success": ok,
            "skipped": False,
            "stdout": result.stdout or "",
            "stderr": result.stderr or "",
            "raw_log": full_log,
        }

    maven_exe = resolve_maven_command()
    if not maven_exe:
        msg = "Local Maven executable not found"
        return {
            "success": False,
            "skipped": True,
            "stdout": "",
            "stderr": msg,
            "raw_log": msg,
        }

    cmd = [
        maven_exe,
        *reactor_args,
        "dependency:resolve",
        "-q",
        "-B",
    ]
    try:
        result = subprocess.run(
            cmd,
            cwd=str(mvn_root),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
            shell=platform.system() == "Windows",
        )
    except subprocess.TimeoutExpired:
        tmsg = f"dependency:resolve timed out after {timeout_seconds}s"
        return {
            "success": False,
            "skipped": False,
            "stdout": "",
            "stderr": tmsg,
            "raw_log": tmsg,
        }
    except Exception as exc:
        emsg = str(exc)
        return {
            "success": False,
            "skipped": False,
            "stdout": "",
            "stderr": emsg,
            "raw_log": emsg,
        }

    full_log = (result.stdout or "") + "\n" + (result.stderr or "")
    try:
        safe_write_text(log_path, full_log)
    except OSError as exc:
        logger.warning("Could not write %s: %s", log_path.name, exc)
    ok = result.returncode == 0
    if ok:
        logger.info("✅ Maven dependency:resolve succeeded (Gate A Phase 1)")
    else:
        logger.warning(
            "⚠️ Maven dependency:resolve failed (exit %s) — see %s",
            result.returncode,
            log_path.name,
        )
    return {
        "success": ok,
        "skipped": False,
        "stdout": result.stdout or "",
        "stderr": result.stderr or "",
        "raw_log": full_log,
    }


def _check_maven_available_uncached(
    pref: str,
    skip_docker: bool,
) -> Tuple[str, bool]:
    """Run local/Docker probes (no cache)."""
    if pref == "local" or (skip_docker and pref != "docker"):
        if check_local_maven():
            return ("local", True)
        logger.error(
            "❌ Local Maven required (preference=%s / GATE_D_SKIP_DOCKER_MAVEN) "
            "but not available on PATH.",
            pref,
        )
        return ("none", False)

    if pref == "docker":
        if check_docker_maven():
            return ("docker", True)
        logger.error(
            "❌ compilation.maven_preference is 'docker' but Docker Maven "
            "is not available (install Docker and pull %s).",
            MAVEN_DOCKER_IMAGE,
        )
        return ("none", False)

    if pref == "docker_first":
        if not skip_docker and check_docker_maven():
            return ("docker", True)
        if check_local_maven():
            if not skip_docker:
                logger.info(
                    "Docker Maven unavailable — using local Maven (docker_first fallback)"
                )
            return ("local", True)
        logger.error(
            "❌ docker_first: neither Docker Maven nor local Maven available."
        )
        return ("none", False)

    # --- auto: local first, then Docker ---
    if check_local_maven():
        return ("local", True)
    if skip_docker:
        logger.warning(
            "Local Maven not found and GATE_D_SKIP_DOCKER_MAVEN is set — "
            "skipping Docker Maven fallback."
        )
        return ("none", False)
    if check_docker_maven():
        return ("docker", True)
    logger.error(
        "❌ Neither local Maven nor Docker Maven available. "
        "Install JDK 17 + Maven on PATH, or Docker + %s. "
        "Set GATE_D_MAVEN_PREFERENCE=docker if only Docker should be used.",
        MAVEN_DOCKER_IMAGE,
    )
    return ("none", False)


def check_maven_available(
    preference: Optional[str] = None,
) -> Tuple[str, bool]:
    """Check Maven availability for Gate D / compile_project.

    ``preference`` (or env ``GATE_D_MAVEN_PREFERENCE``) controls resolution order:

    * ``auto`` (default): local Maven first, then Docker (unless
      ``GATE_D_SKIP_DOCKER_MAVEN=1``).
    * ``local``: host ``mvn`` only — no Docker fallback.
    * ``docker``: Docker image only (``MAVEN_DOCKER_IMAGE``) — fails loud if
      Docker or the image is unavailable (use when JDK 17 alignment matters).
    * ``docker_first``: try Docker first, then local (use when host Maven
      exists but uses the wrong JDK and Docker should win).

    Results are cached per (preference, skip_docker) to avoid spawning dozens
    of ``docker image inspect`` calls during Gate D / FastJavac (each probe
    can take many seconds on a cold Docker Desktop). Override with
    ``GATE_D_DISABLE_MAVEN_CHECK_CACHE=1``. Tune probe timeouts with
    ``GATE_D_DOCKER_INSPECT_TIMEOUT_SECONDS`` and
    ``GATE_D_LOCAL_MAVEN_PROBE_TIMEOUT_SECONDS`` (default 60).

    Returns:
        (mode, available) where mode is "local", "docker", or "none".
    """
    pref_raw = (
        preference
        if preference is not None
        else os.environ.get("GATE_D_MAVEN_PREFERENCE", "auto")
    )
    pref = (pref_raw or "auto").lower().strip()

    skip_docker = os.environ.get("GATE_D_SKIP_DOCKER_MAVEN", "").lower() in (
        "1", "true", "yes",
    )

    cache_key = f"{pref}|skip_docker={skip_docker}"
    now = time.monotonic()
    if not _maven_check_cache_disabled():
        with _maven_avail_lock:
            hit = _maven_avail_cache.get(cache_key)
            if hit:
                mode, avail, ts = hit
                ttl = _maven_check_cache_ttl_seconds(avail)
                if ttl > 0 and (now - ts) < ttl:
                    return mode, avail

    result = _check_maven_available_uncached(pref, skip_docker)

    if not _maven_check_cache_disabled():
        with _maven_avail_lock:
            _maven_avail_cache[cache_key] = (result[0], result[1], now)
    return result
