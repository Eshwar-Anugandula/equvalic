"""
Unified logging system for backend-wide tracing and debugging.

This module creates enterprise-level logs that capture activity across all
modules (API layer, services, core, utilities). Logs are stored under
``logs/system`` with daily rotation so that the full processing trace can be
reviewed during troubleshooting and debugging.

USAGE:
    from utils.system_logging import log_system_event, SystemLogger
    
    # Structured logging
    log_system_event(
        component="services.conversion",
        event_type="CONVERSION_START",
        message="Starting conversion",
        metadata={"file": "test.cbl"},
        level=logging.DEBUG
    )
    
    # Or use the logger wrapper for simpler syntax
    logger = SystemLogger("services.conversion")
    logger.debug("Processing file", file="test.cbl")
    logger.info("Conversion complete", duration_ms=1234)
    logger.error("Failed to parse", error=str(e), exc_info=True)
"""
from __future__ import annotations

import json
import logging
import traceback
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path
from typing import Any, Dict, Optional, List
import sys

# Windows console can default to cp1252 and raise UnicodeEncodeError on emojis/box chars.
# Set stdout to tolerate such characters so logging/prints never crash the server.
try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
except Exception:
    pass

_SYSTEM_LOGGER: Optional[logging.Logger] = None


class SystemLogFormatter(logging.Formatter):
    """Formatter that structures log lines with module metadata and JSON payloads."""

    default_time_format = "%Y-%m-%d %H:%M:%S"
    default_msec_format = "%s.%03d"

    def formatMessage(self, record: logging.LogRecord) -> str:
        """
        Ensure message text is safe for Windows terminals that default to cp1252.
        We escape non-ASCII characters instead of raising UnicodeEncodeError.
        """
        msg = super().formatMessage(record)
        try:
            return msg.encode("ascii", errors="backslashreplace").decode("ascii")
        except Exception:  # pragma: no cover - defensive
            return msg

    def format(self, record: logging.LogRecord) -> str:
        record.module_name = getattr(record, "module_name", record.module)
        record.component = getattr(record, "component", "backend")
        record.event_type = getattr(record, "event_type", "event")
        
        # Add function and line number for DEBUG level
        if record.levelno == logging.DEBUG:
            record.location = f"{record.funcName}:{record.lineno}"
        else:
            record.location = "-"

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
            except Exception:  # pragma: no cover - defensive
                record.metadata = str(metadata)
        
        # Add exception info if present
        if record.exc_info:
            record.exception_trace = "\n" + "".join(traceback.format_exception(*record.exc_info))
        else:
            record.exception_trace = ""

        return super().format(record)


def _build_system_logger(enable_console: bool = True) -> logging.Logger:
    logs_dir = Path(__file__).parent.parent / "logs" / "system"
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_file = logs_dir / "system_trace.log"

    logger = logging.getLogger("system_trace")
    logger.setLevel(logging.DEBUG)  # Changed to DEBUG for detailed logging
    logger.propagate = False  # Changed to False to avoid duplicate logs

    if not logger.handlers:
        # File handler - detailed logs
        file_handler = TimedRotatingFileHandler(
            filename=str(log_file),
            when="midnight",
            backupCount=30,  # Increased to 30 days for better history
            encoding="utf-8",
            delay=True,
        )
        file_handler.setLevel(logging.DEBUG)  # Changed to DEBUG
        file_handler.setFormatter(
            SystemLogFormatter(
                fmt="%(asctime)s | %(levelname)-8s | %(component)s | %(module_name)s | %(event_type)s | %(location)s | %(message)s | metadata=%(metadata)s%(exception_trace)s",
            )
        )
        logger.addHandler(file_handler)
        
        # Console handler - simplified output (INFO and above)
        if enable_console:
            import sys
            console_handler = logging.StreamHandler(sys.stdout)
            console_handler.setLevel(logging.INFO)  # Only INFO and above to console
            # Use SystemLogFormatter so console output is ASCII-safe on Windows cp1252.
            console_formatter = SystemLogFormatter(
                fmt='%(asctime)s | %(levelname)-8s | %(component)s | %(message)s',
                datefmt='%H:%M:%S',
            )
            console_handler.setFormatter(console_formatter)
            logger.addHandler(console_handler)
    
    return logger


def get_system_logger(enable_console: bool = True) -> logging.Logger:
    """
    Return the shared system logger, configuring it on first use.
    
    Args:
        enable_console: If True, also log INFO+ messages to console/terminal
    """
    global _SYSTEM_LOGGER
    if _SYSTEM_LOGGER is None:
        _SYSTEM_LOGGER = _build_system_logger(enable_console=enable_console)
    return _SYSTEM_LOGGER


def configure_console_output(enabled: bool = True):
    """
    Enable or disable console output for system logging.
    
    Args:
        enabled: If True, log INFO+ to console. If False, only log to file.
    """
    global _SYSTEM_LOGGER
    
    # Get or create logger
    logger = get_system_logger(enable_console=False)  # Get without adding console
    
    # Remove existing console handlers
    import sys
    logger.handlers = [h for h in logger.handlers if not isinstance(h, logging.StreamHandler)]
    
    # Add console handler if enabled
    if enabled:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.INFO)
        # Use SystemLogFormatter so console output is ASCII-safe on Windows cp1252.
        console_formatter = SystemLogFormatter(
            fmt='%(asctime)s | %(levelname)-8s | %(component)s | %(message)s',
            datefmt='%H:%M:%S',
        )
        console_handler.setFormatter(console_formatter)
        logger.addHandler(console_handler)


def log_system_event(
    *,
    component: str,
    event_type: str,
    message: str,
    metadata: Optional[Dict[str, Any]] = None,
    level: int = logging.INFO,
    module_name: Optional[str] = None,
    file_details: Optional[List[Dict[str, Any]]] = None,
    exc_info: bool = False,
) -> None:
    """
    Log an enterprise-level event with detailed context.

    Args:
        component: Logical subsystem (e.g., ``api.projects``, ``services.conversion``).
        event_type: Short string describing the event (e.g., ``SERVER_START``, ``PARSE_ERROR``).
        message: Human-readable description.
        metadata: Optional additional details (serialised to JSON).
        level: Logging level (default INFO). Use logging.DEBUG for detailed troubleshooting.
        module_name: Override module name (defaults to calling module).
        file_details: Optional list of file details for detailed trace logging.
        exc_info: If True, include exception traceback (for errors).
    """
    logger = get_system_logger()
    logger.log(
        level,
        message,
        extra={
            "component": component,
            "event_type": event_type,
            "metadata": metadata or {},
            "module_name": module_name or component,
        },
        exc_info=exc_info,
    )
    
    # Also log to detailed trace logger if available
    try:
        from utils.detailed_trace_logging import log_detailed_event, add_file_to_details
        
        # Auto-extract file paths from metadata if file_details not provided
        if file_details is None and metadata:
            file_details = []
            # Look for common file path keys in metadata
            file_path_keys = [
                "source_file", "output_path", "ast_json_path", "blocks_json_path",
                "file_path", "java_file", "cobol_file", "test_file", "comparison_file",
                "synthetic_data_file", "summary_file", "issues_file", "refined_file",
                "optimized_file", "ast_file", "converted_file"
            ]
            
            for key in file_path_keys:
                if key in metadata:
                    file_path = metadata[key]
                    if file_path and isinstance(file_path, str):
                        # Determine role based on key
                        role_map = {
                            "source_file": "source",
                            "output_path": "output",
                            "ast_json_path": "ast",
                            "blocks_json_path": "blocks",
                            "java_file": "java_output",
                            "cobol_file": "cobol_source",
                            "test_file": "test",
                            "comparison_file": "comparison_results",
                            "synthetic_data_file": "synthetic_data",
                            "summary_file": "summary",
                            "issues_file": "issues_analysis",
                            "refined_file": "refined_output",
                            "optimized_file": "optimized_output",
                            "ast_file": "ast",
                            "converted_file": "converted_output",
                        }
                        role = role_map.get(key, "file")
                        file_details.append(add_file_to_details(file_path, role=role))
        
        log_detailed_event(
            component=component,
            event_type=event_type,
            message=message,
            metadata=metadata,
            file_details=file_details,
            level=level,
            module_name=module_name,
        )
    except Exception:
        # Don't fail if detailed logging fails
        pass


class SystemLogger:
    """
    Convenience wrapper around system logging for simpler syntax.
    
    Usage:
        logger = SystemLogger("services.conversion")
        logger.debug("Processing file", file="test.cbl", line_count=100)
        logger.info("Conversion complete", duration_ms=1234)
        logger.error("Failed to parse", error=str(e), exc_info=True)
    """
    
    def __init__(self, component: str):
        """
        Initialize logger for a specific component.
        
        Args:
            component: Component name (e.g., "services.conversion", "core.parser")
        """
        self.component = component
    
    def _log(self, level: int, message: str, event_type: Optional[str] = None, 
             exc_info: bool = False, **kwargs):
        """Internal logging method."""
        # If no event_type provided, derive from level
        if event_type is None:
            event_type_map = {
                logging.DEBUG: "DEBUG",
                logging.INFO: "INFO",
                logging.WARNING: "WARNING",
                logging.ERROR: "ERROR",
                logging.CRITICAL: "CRITICAL",
            }
            event_type = event_type_map.get(level, "EVENT")
        
        log_system_event(
            component=self.component,
            event_type=event_type,
            message=message,
            metadata=kwargs if kwargs else None,
            level=level,
            exc_info=exc_info,
        )
    
    def debug(self, message: str, event_type: Optional[str] = None, **kwargs):
        """Log debug message with optional metadata."""
        self._log(logging.DEBUG, message, event_type, **kwargs)
    
    def info(self, message: str, event_type: Optional[str] = None, **kwargs):
        """Log info message with optional metadata."""
        self._log(logging.INFO, message, event_type, **kwargs)
    
    def warning(self, message: str, event_type: Optional[str] = None, **kwargs):
        """Log warning message with optional metadata."""
        self._log(logging.WARNING, message, event_type, **kwargs)
    
    def error(self, message: str, event_type: Optional[str] = None, 
              exc_info: bool = False, **kwargs):
        """Log error message with optional metadata and exception info."""
        self._log(logging.ERROR, message, event_type, exc_info=exc_info, **kwargs)
    
    def critical(self, message: str, event_type: Optional[str] = None, 
                 exc_info: bool = False, **kwargs):
        """Log critical message with optional metadata and exception info."""
        self._log(logging.CRITICAL, message, event_type, exc_info=exc_info, **kwargs)


