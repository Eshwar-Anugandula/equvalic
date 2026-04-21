"""
Parent POM reactor compile probe — single source of truth for "does the project compile?"

Uses ``mvn clean compile`` (local or Docker) so stale ``target/`` classes cannot hide errors.
See ``architecture/conversion-quality-strategy.md`` Phase A.
"""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

_EXCERPT_MAX = 12000


def _excerpt(text: str, max_len: int = _EXCERPT_MAX) -> str:
    if not text:
        return ""
    t = text.strip()
    if len(t) <= max_len:
        return t
    return f"…(truncated)\n{t[-max_len:]}"


def probe_reactor_compile(
    project_dir: Path,
    *,
    timeout_seconds: int = 900,
    skip_tests: bool = True,
) -> Dict[str, Any]:
    """
    Run ``mvn clean compile`` from ``project_dir`` (must contain parent ``pom.xml``).

    Returns a dict:
        success, return_code, mode (local|docker|unavailable),
        command (str), raw_log, log_excerpt, maven_unavailable (bool)
    """
    from core.docker_maven import (
        check_maven_available,
        compile_with_docker,
        resolve_maven_command,
    )
    from utils.path_utils import safe_write_text

    project_dir = project_dir.resolve()
    pom = project_dir / "pom.xml"
    if not pom.is_file():
        msg = f"No pom.xml at {project_dir}"
        logger.warning("[reactor_compile_probe] %s", msg)
        return {
            "success": False,
            "return_code": -1,
            "mode": "unavailable",
            "command": "",
            "raw_log": msg,
            "log_excerpt": msg,
            "maven_unavailable": True,
        }

    mode, avail = check_maven_available()
    if not avail:
        msg = "Maven not available (local PATH and Docker both unavailable)"
        logger.warning("[reactor_compile_probe] %s", msg)
        return {
            "success": False,
            "return_code": -1,
            "mode": "unavailable",
            "command": "",
            "raw_log": msg,
            "log_excerpt": msg,
            "maven_unavailable": True,
        }

    if mode == "docker":
        res = compile_with_docker(project_dir, timeout_seconds=timeout_seconds)
        raw = res.get("raw_log") or ""
        return {
            "success": bool(res.get("success")),
            "return_code": 0 if res.get("success") else 1,
            "mode": "docker",
            "command": "docker … mvn clean compile …",
            "raw_log": raw,
            "log_excerpt": _excerpt(raw),
            "maven_unavailable": False,
        }

    maven_exe = resolve_maven_command()
    if not maven_exe:
        msg = "Maven executable not found on PATH"
        return {
            "success": False,
            "return_code": -1,
            "mode": "local",
            "command": "",
            "raw_log": msg,
            "log_excerpt": msg,
            "maven_unavailable": False,
        }

    from core.maven_reactor_utils import resolve_maven_reactor_invocation

    mvn_root, reactor_pl_args = resolve_maven_reactor_invocation(project_dir)

    cmd = [
        maven_exe,
        *reactor_pl_args,
        "clean",
        "compile",
        "-B",
        "-T",
        "1C",
        "-Dmaven.javadoc.skip=true",
        "-Dcheckstyle.skip=true",
        "-Dpmd.skip=true",
        "-Dspotbugs.skip=true",
        "-Dmaven.source.skip=true",
        "-fae",
    ]
    if skip_tests:
        cmd.append("-DskipTests=true")

    cmd_str = " ".join(cmd)
    try:
        result = subprocess.run(
            cmd,
            cwd=str(mvn_root),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        raw = (result.stdout or "") + "\n" + (result.stderr or "")
        log_file = mvn_root / "compilation.log"
        try:
            safe_write_text(log_file, raw)
        except OSError as e:
            logger.debug("[reactor_compile_probe] could not write compilation.log: %s", e)

        ok = result.returncode == 0
        return {
            "success": ok,
            "return_code": result.returncode,
            "mode": "local",
            "command": cmd_str,
            "raw_log": raw,
            "log_excerpt": _excerpt(raw),
            "maven_unavailable": False,
        }
    except subprocess.TimeoutExpired:
        msg = f"reactor compile timed out after {timeout_seconds}s"
        logger.error("[reactor_compile_probe] %s", msg)
        return {
            "success": False,
            "return_code": -2,
            "mode": "local",
            "command": cmd_str,
            "raw_log": msg,
            "log_excerpt": msg,
            "maven_unavailable": False,
        }
    except (FileNotFoundError, OSError) as e:
        msg = str(e)
        return {
            "success": False,
            "return_code": -1,
            "mode": "local",
            "command": " ".join(cmd),
            "raw_log": msg,
            "log_excerpt": msg,
            "maven_unavailable": False,
        }
