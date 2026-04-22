"""
Unified compilation log parser — single authoritative parser for Maven and Gradle output.

Replaces three previously separate parsers (now deleted):
  - ``_parse_maven_output`` (was in gate_d_deep_agent.py)
  - ``_parse_maven_errors`` (was in post_compilation_healing_module.py)
  - ``parse_compile_errors_from_log`` (this file, original version)

Produces canonical error dicts with keys:
  ``file``, ``line``, ``column``, ``message``, ``family``, ``raw_line``

Also provides :func:`write_compilation_errors_json` to persist a structured
``compilation_errors.json`` alongside the raw ``compilation.log``.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

# ── Maven format: [ERROR] /path/File.java:[line,col] message ──
_MAVEN_ERROR_RE = re.compile(r"\[ERROR\]\s+(.+?):\[(\d+),(\d+)\]\s+(.+)")
_MAVEN_SYMBOL_RE = re.compile(r"\[ERROR\]\s+symbol:\s+(.+)")
_MAVEN_LOCATION_RE = re.compile(r"\[ERROR\]\s+location:\s+(.+)")

# ── Gradle format: /path/File.java:line: error: message ──
_GRADLE_ERROR_RE = re.compile(r"^(.*?\.java):(\d+):\s*error:\s*(.*)")
_GRADLE_SYMBOL_RE = re.compile(r"^\s*symbol:\s*(.*)")

# ── Maven dependency resolution errors (no source file, Maven-level) ──
_MAVEN_DEP_RESOLUTION_RE = re.compile(
    r"\[ERROR\]\s+Failed to execute goal.*?on project\s+([\w-]+):\s*"
    r"Could not resolve dependencies"
)
_MAVEN_MISSING_ARTIFACT_RE = re.compile(
    r"\[ERROR\]\s+Could not find artifact\s+([\w.]+):([\w-]+):([\w]+):([\w.\-]+)"
)
_MAVEN_DEP_LINE_RE = re.compile(
    r"\[ERROR\]\s+dependency:\s+([\w.]+):([\w-]+):([\w]+):([\w.\-]+)"
)

# ── Continuation line detector (Maven [ERROR] symbol:/location:) ──
_CONTINUATION_RE = re.compile(r"^\s+(symbol:|location:)")


# ─────────────────────────────────────────────────────────────────────
# Path normalisation (shared across all callers)
# ─────────────────────────────────────────────────────────────────────

def normalize_maven_report_path(file_path: str) -> str:
    """Normalize paths from Maven/javac for ``pathlib`` on Windows.

    Handles ``file://`` URIs, ``/C:/...`` (Git Bash / MSYS), and
    Docker ``/workspace/...`` paths (mapped back to the host project
    root via ``_DOCKER_PROJECT_ROOT``).
    """
    if not file_path:
        return file_path
    s = file_path.strip()
    if s.startswith("file:"):
        from urllib.parse import unquote, urlparse

        parsed = urlparse(s)
        path_part = unquote(parsed.path or "")
        if path_part.startswith("/") and len(path_part) >= 4 and path_part[2] == ":":
            s = path_part.lstrip("/")
        elif path_part:
            s = path_part
        else:
            s = unquote(s.split("file:", 1)[-1].lstrip("/"))
    # Docker /workspace/ prefix → host project root
    if s.startswith("/workspace/") and _DOCKER_PROJECT_ROOT:
        s = str(Path(_DOCKER_PROJECT_ROOT) / s[len("/workspace/"):])
    while len(s) >= 3 and s[0] in "/\\" and s[2] == ":":
        s = s[1:]
    return s.replace("\\", "/").strip()


# Docker project root — set by callers (e.g. docker_maven.compile_project)
# so that ``/workspace/...`` paths can be mapped back to the host.
_DOCKER_PROJECT_ROOT: Optional[str] = None


def set_docker_project_root(project_root: str) -> None:
    """Register the host-side project root for Docker path translation."""
    global _DOCKER_PROJECT_ROOT
    _DOCKER_PROJECT_ROOT = project_root


def _normalize_maven_path(path: str) -> str:
    return normalize_maven_report_path(path)


def strip_ansi_escape_sequences(text: str) -> str:
    """Remove ANSI color/control sequences from Maven/javac output."""
    if not text:
        return text
    return _ANSI_ESCAPE_RE.sub("", text)


# ─────────────────────────────────────────────────────────────────────
# ErrorFamily classification (inlined to avoid circular imports)
# ─────────────────────────────────────────────────────────────────────

def classify_error_family(message: str) -> str:
    """Classify a javac error message into one of nine root-cause families.

    Single source of truth for error family classification.
    ``gate_d_deep_agent.classify_error`` delegates to this function.
    """
    msg = str(message).lower()

    if "constructor" in msg and ("cannot be applied" in msg or "argument lists differ" in msg):
        return "CONSTRUCTOR"
    if "cobolmath" in msg:
        return "ARITHMETIC"
    if "cannot find symbol" in msg:
        if "method" in msg or "variable" in msg:
            return "CONTRACT_MISMATCH"
        if "class" in msg:
            return "IMPORT_POISON"
    if "cannot be applied to given types" in msg:
        return "CONTRACT_MISMATCH"
    if "package" in msg and "does not exist" in msg:
        return "IMPORT_POISON"
    if "incompatible types" in msg or "cannot be converted" in msg or "possible lossy conversion" in msg:
        return "TYPE_DRIFT"
    if "@override" in msg or "annotation" in msg:
        return "ANNOTATION"
    if ("already defined" in msg or "duplicate" in msg or "already exists" in msg) and any(
        token in msg for token in ("method", "class", "variable", "field", "scope")
    ):
        return "STUB_COLLISION"
    _SYNTAX_TOKENS = (
        "';' expected", "'(' expected", "')' expected",
        "'{' expected", "'}' expected", "illegal start",
        "reached end of file", "expected",
        "unclosed", "not a statement",
    )
    for tok in _SYNTAX_TOKENS:
        if tok in msg:
            return "SYNTAX"
    if "could not resolve dependencies" in msg or "could not find artifact" in msg:
        return "DEPENDENCY_RESOLUTION"
    return "OTHER"


# ─────────────────────────────────────────────────────────────────────
# Unified parser
# ─────────────────────────────────────────────────────────────────────

def parse_compile_errors_from_log(
    log_output: str,
    *,
    deduplicate: bool = True,
    classify: bool = True,
) -> List[Dict[str, Any]]:
    """Parse Maven or Gradle compilation output into canonical error dicts.

    Returns a list of dicts, each with keys:
      ``file``, ``line``, ``column``, ``message``, ``family``, ``raw_line``

    Set *deduplicate* to False to keep duplicate ``(file, line, message)``
    entries (Maven sometimes reports the same error twice).
    Set *classify* to False to omit the ``family`` field.
    """
    if not log_output or not log_output.strip():
        return []

    log_output = strip_ansi_escape_sequences(log_output)

    errors: List[Dict[str, Any]] = []
    all_lines = log_output.splitlines()
    i = 0

    while i < len(all_lines):
        line = all_lines[i]

        # ── Try Maven format first ──
        m = _MAVEN_ERROR_RE.search(line)
        if m:
            file_path, line_num, col_num, error_msg = m.groups()
            symbol_info = ""
            location_info = ""
            for j in range(i + 1, min(i + 6, len(all_lines))):
                sm = _MAVEN_SYMBOL_RE.search(all_lines[j])
                if sm:
                    symbol_info = sm.group(1).strip()
                    continue
                lm = _MAVEN_LOCATION_RE.search(all_lines[j])
                if lm:
                    location_info = lm.group(1).strip()
                    continue
                if _MAVEN_ERROR_RE.search(all_lines[j]):
                    break

            full_message = error_msg.strip()
            if symbol_info:
                full_message += f"; symbol: {symbol_info}"
            if location_info:
                full_message += f"; location: {location_info}"

            entry: Dict[str, Any] = {
                "file": normalize_maven_report_path(file_path),
                "line": int(line_num),
                "column": int(col_num),
                "message": full_message,
                "raw_line": line,
            }
            if classify:
                entry["family"] = classify_error_family(full_message)
            errors.append(entry)
            i += 1
            continue

        # ── Try Gradle format ──
        gm = _GRADLE_ERROR_RE.search(line)
        if gm:
            file_path, line_num, error_msg = gm.groups()
            msg = error_msg.strip()

            j = i + 1
            while j < len(all_lines) and j <= i + 3:
                cont_line = all_lines[j].strip()
                sym_match = _GRADLE_SYMBOL_RE.match(cont_line)
                if sym_match:
                    msg = msg + " " + cont_line
                    j += 1
                elif cont_line.startswith("location:"):
                    msg = msg + " " + cont_line
                    j += 1
                elif cont_line.startswith("^"):
                    j += 1
                else:
                    break

            entry = {
                "file": normalize_maven_report_path(file_path),
                "line": int(line_num),
                "column": 0,
                "message": msg.strip(),
                "raw_line": line,
            }
            if classify:
                entry["family"] = classify_error_family(msg)
            errors.append(entry)
            i = j
            continue

        # ── Try Maven dependency resolution error ──
        dm = _MAVEN_DEP_RESOLUTION_RE.search(line)
        if dm:
            failing_module = dm.group(1)
            # Collect subsequent [ERROR] lines for full context
            dep_msg_parts = [line.strip()]
            missing_artifact = ""
            j = i + 1
            while j < len(all_lines) and j <= i + 8:
                next_line = all_lines[j]
                if not next_line.strip().startswith("[ERROR]"):
                    break
                dep_msg_parts.append(next_line.strip())
                am = _MAVEN_MISSING_ARTIFACT_RE.search(next_line)
                if am:
                    missing_artifact = am.group(2)
                dl = _MAVEN_DEP_LINE_RE.search(next_line)
                if dl and not missing_artifact:
                    missing_artifact = dl.group(2)
                j += 1

            full_msg = (
                f"Could not resolve dependencies for project {failing_module}; "
                f"Could not find artifact {missing_artifact}"
                if missing_artifact
                else f"Could not resolve dependencies for project {failing_module}"
            )
            entry = {
                "file": "",
                "line": 0,
                "column": 0,
                "message": full_msg,
                "raw_line": line,
            }
            if classify:
                entry["family"] = "DEPENDENCY_RESOLUTION"
            errors.append(entry)
            i = j
            continue

        i += 1

    # ── Deduplication ──
    if deduplicate and errors:
        seen: set = set()
        deduped: List[Dict[str, Any]] = []
        for err in errors:
            key = (err.get("file", ""), err.get("line", 0), err.get("message", ""))
            if key not in seen:
                seen.add(key)
                deduped.append(err)
        if len(deduped) < len(errors):
            logger.info(
                "Compile log parser: deduplicated %d -> %d errors",
                len(errors), len(deduped),
            )
        errors = deduped

    return errors


# ─────────────────────────────────────────────────────────────────────
# Structured JSON output
# ─────────────────────────────────────────────────────────────────────

def write_compilation_errors_json(
    project_path: Path,
    errors: List[Dict[str, Any]],
    *,
    error_groups: Optional[List[Dict[str, Any]]] = None,
) -> Path:
    """Write ``compilation_errors.json`` alongside ``compilation.log``.

    Returns the path to the written file.
    """
    from utils.path_utils import safe_write_text

    payload: Dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "total_errors": len(errors),
        "errors": errors,
    }
    if error_groups is not None:
        payload["error_groups"] = error_groups

    # Family summary
    family_counts: Dict[str, int] = {}
    for err in errors:
        fam = err.get("family", "OTHER")
        family_counts[fam] = family_counts.get(fam, 0) + 1
    payload["family_summary"] = family_counts

    out_path = Path(project_path) / "compilation_errors.json"
    safe_write_text(out_path, json.dumps(payload, indent=2, default=str))
    return out_path


def read_compilation_errors_json(
    project_path: Path,
) -> Optional[List[Dict[str, Any]]]:
    """Read ``compilation_errors.json`` and return the errors list, or None."""
    json_path = Path(project_path) / "compilation_errors.json"
    try:
        if json_path.is_file():
            data = json.loads(json_path.read_text(encoding="utf-8"))
            return data.get("errors", [])
    except (OSError, json.JSONDecodeError, KeyError) as exc:
        logger.warning("Could not read compilation_errors.json: %s", exc)
    return None
