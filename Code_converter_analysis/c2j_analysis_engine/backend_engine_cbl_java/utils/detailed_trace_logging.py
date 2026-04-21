"""
Detailed Trace Logging - 100% Visibility Logger

This module creates extremely detailed logs that include:
- Complete file paths
- File contents (full or snippets for large files)
- All operation details
- Full metadata

Logs are stored in logs/system/detailed_trace.log
"""
from __future__ import annotations
import logging

import json
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path
from typing import Any, Dict, Optional, List
import traceback
from utils.system_logging import SystemLogger

_DETAILED_LOGGER: Optional[logging.Logger] = None

# Maximum file size to include full content (in bytes)
MAX_FULL_FILE_SIZE = 100000  # 100KB
MAX_SNIPPET_LINES = 50  # First and last N lines for large files


class DetailedTraceFormatter(logging.Formatter):
    """Formatter that includes file contents and complete details."""

    default_time_format = "%Y-%m-%d %H:%M:%S"
    default_msec_format = "%s.%03d"

    def format(self, record: logging.LogRecord) -> str:
        """Format log record with detailed information."""
        lines = []
        
        # Header
        lines.append("=" * 100)
        lines.append(f"TIMESTAMP: {self.formatTime(record)}")
        lines.append(f"LEVEL: {record.levelname}")
        lines.append(f"COMPONENT: {getattr(record, 'component', 'unknown')}")
        lines.append(f"MODULE: {getattr(record, 'module_name', record.module)}")
        lines.append(f"EVENT_TYPE: {getattr(record, 'event_type', 'event')}")
        lines.append(f"MESSAGE: {record.getMessage()}")
        lines.append("-" * 100)
        
        # Metadata
        metadata = getattr(record, "metadata", None)
        if metadata:
            lines.append("METADATA:")
            if isinstance(metadata, dict):
                for key, value in metadata.items():
                    lines.append(f"  {key}: {value}")
            else:
                lines.append(f"  {metadata}")
            lines.append("-" * 100)
        
        # File paths and contents
        file_details = getattr(record, "file_details", None)
        if file_details:
            lines.append("FILE DETAILS:")
            for file_info in file_details:
                file_path = file_info.get("path")
                file_role = file_info.get("role", "unknown")
                include_content = file_info.get("include_content", True)
                max_size = file_info.get("max_size", MAX_FULL_FILE_SIZE)
                
                lines.append(f"  [{file_role}]")
                lines.append(f"    Path: {file_path}")
                
                if file_path and Path(file_path).exists():
                    file_path_obj = Path(file_path)
                    file_size = file_path_obj.stat().st_size
                    lines.append(f"    Size: {file_size} bytes")
                    lines.append(f"    Exists: Yes")
                    
                    if include_content and file_size > 0:
                        try:
                            if file_size <= max_size:
                                # Include full content
                                content = file_path_obj.read_text(encoding="utf-8", errors="replace")
                                lines.append(f"    Content (FULL - {len(content)} chars):")
                                lines.append("    " + "-" * 96)
                                for line in content.split("\n"):
                                    lines.append(f"    {line}")
                                lines.append("    " + "-" * 96)
                            else:
                                # Include snippet
                                content_lines = file_path_obj.read_text(encoding="utf-8", errors="replace").split("\n")
                                total_lines = len(content_lines)
                                lines.append(f"    Content (SNIPPET - {total_lines} total lines, showing first {MAX_SNIPPET_LINES} and last {MAX_SNIPPET_LINES}):")
                                lines.append("    " + "-" * 96)
                                
                                # First N lines
                                for line in content_lines[:MAX_SNIPPET_LINES]:
                                    lines.append(f"    {line}")
                                
                                if total_lines > MAX_SNIPPET_LINES * 2:
                                    lines.append(f"    ... ({total_lines - MAX_SNIPPET_LINES * 2} lines omitted) ...")
                                
                                # Last N lines
                                for line in content_lines[-MAX_SNIPPET_LINES:]:
                                    lines.append(f"    {line}")
                                
                                lines.append("    " + "-" * 96)
                        except Exception as e:
                            lines.append(f"    Content: [ERROR reading file: {str(e)}]")
                else:
                    lines.append(f"    Exists: No")
                    lines.append(f"    Content: [File not found]")
                
                lines.append("")
            
            lines.append("-" * 100)
        
        # Stack trace for errors
        if record.exc_info:
            lines.append("STACK TRACE:")
            lines.append("".join(traceback.format_exception(*record.exc_info)))
            lines.append("-" * 100)
        
        # Footer
        lines.append("=" * 100)
        lines.append("")
        
        return "\n".join(lines)


def _build_detailed_logger() -> logging.Logger:
    """Build the detailed trace logger."""
    logs_dir = Path(__file__).parent.parent / "logs" / "system"
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_file = logs_dir / "detailed_trace.log"

    logger = logging.getLogger("detailed_trace")
    logger.setLevel(logging.INFO)
    logger.propagate = False  # Don't propagate to avoid duplicate logs

    if not logger.handlers:
        handler = TimedRotatingFileHandler(
            filename=str(log_file),
            when="midnight",
            backupCount=30,  # Keep 30 days of detailed logs
            encoding="utf-8",
            delay=True,
        )
        handler.setLevel(logging.INFO)
        handler.setFormatter(DetailedTraceFormatter())
        logger.addHandler(handler)
    return logger


def get_detailed_logger() -> logging.Logger:
    """Return the detailed trace logger."""
    global _DETAILED_LOGGER
    if _DETAILED_LOGGER is None:
        _DETAILED_LOGGER = _build_detailed_logger()
    return _DETAILED_LOGGER


def log_detailed_event(
    *,
    component: str,
    event_type: str,
    message: str,
    metadata: Optional[Dict[str, Any]] = None,
    file_details: Optional[List[Dict[str, Any]]] = None,
    level: int = logging.INFO,
    module_name: Optional[str] = None,
    exc_info: Optional[Any] = None,
) -> None:
    """
    Log a detailed event with file contents and complete visibility.
    
    Args:
        component: Logical subsystem (e.g., "api.projects", "services.conversion").
        event_type: Short string describing the event (e.g., "CONVERSION_STARTED").
        message: Human-readable description.
        metadata: Optional additional details.
        file_details: List of file information dicts with keys:
            - path: File path (str)
            - role: Description of file role (str, e.g., "source", "output", "config")
            - include_content: Whether to include file content (bool, default True)
            - max_size: Max file size to include full content (int, default 100KB)
        level: Logging level (default INFO).
        module_name: Override module name.
        exc_info: Exception info for error logging.
    """
    logger = get_detailed_logger()
    
    # Process file details
    processed_file_details = []
    if file_details:
        for file_info in file_details:
            processed_file_details.append({
                "path": file_info.get("path"),
                "role": file_info.get("role", "file"),
                "include_content": file_info.get("include_content", True),
                "max_size": file_info.get("max_size", MAX_FULL_FILE_SIZE),
            })
    
    logger.log(
        level,
        message,
        extra={
            "component": component,
            "event_type": event_type,
            "metadata": metadata or {},
            "file_details": processed_file_details,
            "module_name": module_name or component,
        },
        exc_info=exc_info,
    )


def add_file_to_details(
    file_path: str,
    role: str = "file",
    include_content: bool = True,
    max_size: int = MAX_FULL_FILE_SIZE,
) -> Dict[str, Any]:
    """
    Helper to create a file detail dict.
    
    Args:
        file_path: Path to the file.
        role: Description of file role (e.g., "source", "output", "config", "ast").
        include_content: Whether to include file content.
        max_size: Max file size to include full content.
    
    Returns:
        File detail dict.
    """
    return {
        "path": str(file_path),
        "role": role,
        "include_content": include_content,
        "max_size": max_size,
    }

