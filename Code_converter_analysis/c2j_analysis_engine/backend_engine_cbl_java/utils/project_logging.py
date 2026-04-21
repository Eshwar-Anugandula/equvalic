"""
Utilities for project-scoped logging.

Creates per-project trace log files that capture detailed events from
project creation through all backend workflows (conversion, analysis,
testing, etc.). Logs are written to ``<project_dir>/logs`` to keep the
full trace alongside other project artifacts.
"""
from __future__ import annotations

import json
import logging
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path
from typing import Any, Dict, Optional

# Keep a cache of loggers so we do not attach duplicate handlers
_PROJECT_LOGGERS: Dict[str, logging.Logger] = {}


class ProjectLogFormatter(logging.Formatter):
    """Formatter that injects project metadata into each log line."""

    default_time_format = "%Y-%m-%d %H:%M:%S"
    default_msec_format = "%s.%03d"

    def format(self, record: logging.LogRecord) -> str:
        record.project_id = getattr(record, "project_id", "unknown")
        record.project_name = getattr(record, "project_name", "unknown")
        record.event_type = getattr(record, "event_type", "event")
        metadata = getattr(record, "metadata", None)

        if metadata is None:
            record.metadata = "-"
        elif isinstance(metadata, str):
            record.metadata = metadata
        else:
            try:
                record.metadata = json.dumps(
                    metadata,
                    default=str,
                    ensure_ascii=True,
                    separators=(",", ":"),
                )
            except Exception:  # pragma: no cover - defensive fallback
                record.metadata = str(metadata)

        return super().format(record)


def _ensure_log_dir(project_dir: Path) -> Path:
    log_dir = project_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    return log_dir


def get_project_logger(
    project_id: str,
    project_name: str,
    project_dir: Path,
) -> logging.Logger:
    """
    Return a logger configured for the given project.

    Each project logger writes to ``<project_dir>/logs/project_trace.log`` with
    daily rotation (7-day retention). The logger does not propagate to avoid
    double logging when the root logger is also configured.
    """
    cache_key = f"{project_id}:{project_name}"
    if cache_key in _PROJECT_LOGGERS:
        return _PROJECT_LOGGERS[cache_key]

    log_dir = _ensure_log_dir(project_dir)
    log_file = log_dir / "project_trace.log"

    logger = logging.getLogger(f"project_trace.{project_id}")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    # Attach handler only once
    if not logger.handlers:
        handler = TimedRotatingFileHandler(
            filename=str(log_file),
            when="midnight",
            backupCount=7,
            encoding="utf-8",
            delay=True,
        )
        handler.setLevel(logging.INFO)
        formatter = ProjectLogFormatter(
            fmt="%(asctime)s | %(levelname)s | %(project_id)s | %(project_name)s | %(event_type)s | %(message)s | metadata=%(metadata)s",
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)

    _PROJECT_LOGGERS[cache_key] = logger
    return logger


def log_project_event(
    *,
    project_id: str,
    project_name: str,
    project_dir: Path,
    event_type: str,
    message: str,
    metadata: Optional[Dict[str, Any]] = None,
    level: int = logging.INFO,
) -> None:
    """
    Log a structured project event.

    Args:
        project_id: Identifier for the project.
        project_name: Human-readable project name.
        project_dir: Directory that contains the project artifacts.
        event_type: Short code describing the event (e.g., ``PROJECT_CREATED``).
        message: Human-readable message describing the event.
        metadata: Optional dictionary with additional details. Values are
            JSON-serialised to keep each log entry self-contained.
        level: Logging level to use (defaults to ``logging.INFO``).
    """
    logger = get_project_logger(project_id, project_name, project_dir)
    logger.log(
        level,
        message,
        extra={
            "project_id": project_id,
            "project_name": project_name,
            "event_type": event_type,
            "metadata": metadata or {},
        },
    )


