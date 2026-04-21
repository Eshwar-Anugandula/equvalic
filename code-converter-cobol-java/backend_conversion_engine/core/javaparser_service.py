"""
JavaParser Service — local JAR-based Java syntax validation and structure extraction.

Uses the bundled JavaParser 3.25.9 JAR (lib/javaparser/) invoked via ``java``
subprocess.  No Docker required — only a local JRE/JDK on PATH.

Three capabilities:
  1. **validate** — parse a Java file and return structured errors.
  2. **structure** — extract class/method/field structure as JSON.
  3. **fix_braces** — detect and fix unbalanced braces, write back.

Falls back gracefully when ``java`` is not on PATH.
"""

from __future__ import annotations

import json
import logging
import platform
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

_LIB_DIR = Path(__file__).resolve().parent.parent / "lib" / "javaparser"
_JAR = _LIB_DIR / "javaparser-core-3.25.9.jar"
_CLI_CLASS = "JavaParserCli"

# Cache the availability check so we only probe once per process.
_java_available: Optional[bool] = None


def _is_windows() -> bool:
    return platform.system() == "Windows"


def _check_java() -> bool:
    """Return True if ``java`` is on PATH and the JAR + class exist."""
    global _java_available
    if _java_available is not None:
        return _java_available

    if not _JAR.exists():
        logger.warning("JavaParser JAR not found at %s", _JAR)
        _java_available = False
        return False

    cli_class = _LIB_DIR / f"{_CLI_CLASS}.class"
    if not cli_class.exists():
        logger.warning("JavaParserCli.class not found at %s", cli_class)
        _java_available = False
        return False

    try:
        r = subprocess.run(
            ["java", "-version"],
            capture_output=True, timeout=5,
        )
        _java_available = r.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        _java_available = False

    if _java_available:
        logger.info("JavaParser service available (JAR: %s)", _JAR.name)
    else:
        logger.warning("java not found on PATH — JavaParser service disabled")
    return _java_available


def _run(command: str, file_path: str, timeout: int = 30) -> Optional[Dict[str, Any]]:
    """Run the JavaParserCli and return parsed JSON, or None on failure."""
    if not _check_java():
        return None

    # Build classpath: the lib dir (for .class) + the JAR
    sep = ";" if _is_windows() else ":"
    cp = f"{_LIB_DIR}{sep}{_JAR}"

    try:
        r = subprocess.run(
            ["java", "-cp", cp, _CLI_CLASS, command, file_path],
            capture_output=True, text=True, timeout=timeout,
        )
        stdout = r.stdout.strip()
        if not stdout:
            logger.debug("JavaParserCli returned empty stdout (rc=%d)", r.returncode)
            return None
        return json.loads(stdout)
    except json.JSONDecodeError as e:
        logger.warning("JavaParserCli returned invalid JSON: %s", e)
        return None
    except subprocess.TimeoutExpired:
        logger.warning("JavaParserCli timed out after %ds", timeout)
        return None
    except FileNotFoundError:
        logger.warning("java command not found")
        return None
    except Exception as e:
        logger.warning("JavaParserCli failed: %s", e)
        return None


# ── Public API ────────────────────────────────────────────────────────────

def is_available() -> bool:
    """Return True if the JavaParser service can be used."""
    return _check_java()


def validate_file(file_path: str | Path) -> Optional[Dict[str, Any]]:
    """Parse a Java file and return structured validation result.

    Returns dict with keys:
      - success (bool)
      - error_count (int)
      - errors (list of {message, line, column})

    Returns None if the service is unavailable.
    """
    return _run("validate", str(file_path))


def get_structure(file_path: str | Path) -> Optional[Dict[str, Any]]:
    """Extract class/method/field structure from a Java file.

    Returns dict with keys:
      - success (bool)
      - package (str)
      - imports (list of str)
      - classes (list of {name, fields, methods})

    Returns None if the service is unavailable or the file has parse errors.
    """
    return _run("structure", str(file_path))


def fix_braces(file_path: str | Path) -> Optional[Dict[str, Any]]:
    """Detect and fix unbalanced braces in a Java file.

    Writes the fixed content back to the file if a fix was applied.

    Returns dict with keys:
      - success (bool)
      - modified (bool)
      - message (str)

    Returns None if the service is unavailable.
    """
    return _run("fix-braces", str(file_path))


def validate_source(java_source: str) -> Optional[Dict[str, Any]]:
    """Parse Java source code (string) and return structured validation result.

    Writes to a temp file, validates, then cleans up.
    Returns None if the service is unavailable.
    """
    if not _check_java():
        return None

    tmp = None
    try:
        tmp = tempfile.NamedTemporaryFile(
            suffix=".java", mode="w", encoding="utf-8", delete=False,
        )
        tmp.write(java_source)
        tmp.close()
        return _run("validate", tmp.name)
    finally:
        if tmp is not None:
            try:
                Path(tmp.name).unlink(missing_ok=True)
            except OSError:
                pass


def get_structure_from_source(java_source: str) -> Optional[Dict[str, Any]]:
    """Extract structure from Java source code (string).

    Writes to a temp file, extracts structure, then cleans up.
    Returns None if the service is unavailable.
    """
    if not _check_java():
        return None

    tmp = None
    try:
        tmp = tempfile.NamedTemporaryFile(
            suffix=".java", mode="w", encoding="utf-8", delete=False,
        )
        tmp.write(java_source)
        tmp.close()
        return _run("structure", tmp.name)
    finally:
        if tmp is not None:
            try:
                Path(tmp.name).unlink(missing_ok=True)
            except OSError:
                pass
