"""
Centralized logging configuration for the COBOL to Java Conversion Engine.

Features:
- Detailed file logging with rotation
- LLM request/response logging
- Flow tracking (which gate/phase we're in)
- Console output with configurable verbosity
- Structured logging for easy parsing

Usage:
    from utils.logging_config import setup_logging, get_logger, log_llm_call, FlowTracker

    # Initialize logging (call once at startup)
    setup_logging(log_dir="logs", level="DEBUG")
    
    # Get a logger for your module
    logger = get_logger(__name__)
    
    # Log LLM calls
    log_llm_call(prompt="...", response="...", model="gpt-4", duration_ms=1234)
    
    # Track flow through pipeline
    with FlowTracker("Gate B.2", "Service Generation"):
        # ... your code here ...
"""

import os
import sys
import json
import time
import logging
import functools
from pathlib import Path
from datetime import datetime
from typing import Optional, Any, Dict, Callable
from contextlib import contextmanager
import threading

# Use loguru for structured logging
from loguru import logger as loguru_logger

# Thread-local storage for flow context
_flow_context = threading.local()

# Global configuration
_config = {
    "log_dir": None,
    "llm_log_file": None,
    "flow_log_file": None,
    "main_log_file": None,
    "initialized": False,
    "log_level": "INFO",
}


def setup_logging(
    log_dir: str = "logs",
    level: str = "DEBUG",
    console_level: str = "INFO",
    rotation: str = "10 MB",
    retention: str = "7 days",
    enable_llm_logging: bool = True,
    enable_flow_logging: bool = True,
) -> None:
    """
    Initialize the logging system with file handlers.
    
    Args:
        log_dir: Directory for log files (relative to backend_conversion_engine or absolute)
        level: Minimum log level for file logging (DEBUG, INFO, WARNING, ERROR)
        console_level: Minimum log level for console output
        rotation: Log file rotation size (e.g., "10 MB", "1 day")
        retention: How long to keep old log files (e.g., "7 days", "1 week")
        enable_llm_logging: Whether to log LLM calls to separate file
        enable_flow_logging: Whether to log flow tracking to separate file
    """
    if _config["initialized"]:
        loguru_logger.debug("Logging already initialized, skipping")
        return
    
    # Determine log directory
    if not os.path.isabs(log_dir):
        # Relative to backend_conversion_engine
        base_dir = Path(__file__).parent.parent
        log_path = base_dir / log_dir
    else:
        log_path = Path(log_dir)
    
    log_path.mkdir(parents=True, exist_ok=True)
    
    _config["log_dir"] = str(log_path)
    _config["log_level"] = level
    
    # Remove default handler
    loguru_logger.remove()
    
    # Console handler with color (INFO level by default)
    loguru_logger.add(
        sys.stderr,
        level=console_level,
        format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{extra[flow]}</cyan> | <level>{message}</level>",
        filter=lambda record: record["extra"].setdefault("flow", "MAIN"),
        colorize=True,
    )
    
    # Main log file - captures everything
    main_log = log_path / "conversion_{time:YYYY-MM-DD}.log"
    _config["main_log_file"] = str(main_log)
    loguru_logger.add(
        str(main_log),
        level=level,
        format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {extra[flow]: <20} | {name}:{function}:{line} | {message}",
        rotation=rotation,
        retention=retention,
        filter=lambda record: record["extra"].setdefault("flow", "MAIN"),
        enqueue=True,  # Thread-safe
    )
    
    # LLM-specific log file - captures all LLM requests and responses
    if enable_llm_logging:
        llm_log = log_path / "llm_calls_{time:YYYY-MM-DD}.log"
        _config["llm_log_file"] = str(llm_log)
        loguru_logger.add(
            str(llm_log),
            level="DEBUG",
            format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {message}",
            rotation=rotation,
            retention=retention,
            filter=lambda record: record["extra"].get("llm_call", False),
            enqueue=True,
        )
    
    # Flow tracking log file - captures pipeline flow
    if enable_flow_logging:
        flow_log = log_path / "flow_{time:YYYY-MM-DD}.log"
        _config["flow_log_file"] = str(flow_log)
        loguru_logger.add(
            str(flow_log),
            level="DEBUG",
            format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {message}",
            rotation=rotation,
            retention=retention,
            filter=lambda record: record["extra"].get("flow_event", False),
            enqueue=True,
        )
    
    # Detailed debug log (separate file for verbose debugging)
    debug_log = log_path / "debug_{time:YYYY-MM-DD}.log"
    loguru_logger.add(
        str(debug_log),
        level="DEBUG",
        format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {extra[flow]: <20} | {name}:{function}:{line} | {message}",
        rotation=rotation,
        retention=retention,
        filter=lambda record: record["extra"].setdefault("flow", "MAIN"),
        enqueue=True,
    )
    
    _config["initialized"] = True
    
    # ── Bridge standard logging -> loguru ──────────────────────────────
    # Many modules use logging.getLogger(__name__) (standard library).
    # Without this intercept, their output bypasses loguru's file handlers.
    # We install a handler on the root logger that forwards everything to
    # loguru, then disable propagation so messages aren't duplicated.
    class _InterceptHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            # Map standard log levels to loguru levels
            try:
                lvl = loguru_logger.level(record.levelname).name
            except ValueError:
                lvl = record.levelno
            # Find the caller frame that originated the log call
            frame, depth = sys._getframe(6), 6
            while frame and frame.f_code.co_filename == logging.__file__:
                frame = frame.f_back
                depth += 1
            try:
                message = record.getMessage()
            except (TypeError, ValueError):
                # Defensive: a malformed %-format string in a logger.warning()
                # call would crash here.  Surface the raw message instead of
                # killing the pipeline.
                message = (
                    f"[LOG FORMAT ERROR] raw={record.msg!r} args={record.args!r}"
                )
            loguru_logger.opt(depth=depth, exception=record.exc_info).bind(
                flow=getattr(_flow_context, "current_flow", "MAIN")
            ).log(lvl, message)

    logging.basicConfig(handlers=[_InterceptHandler()], level=0, force=True)
    
    # Log initialization
    loguru_logger.bind(flow="INIT").info(
        f"Logging initialized: log_dir={log_path}, level={level}, console_level={console_level}"
    )


def get_logger(name: str = None):
    """
    Get a logger instance bound with the current flow context.
    
    Returns a *standard-library* ``logging.Logger`` so that callers can
    use either ``%s``-style or f-string formatting.  The ``_InterceptHandler``
    installed by ``setup_logging()`` bridges all standard log records into
    loguru's sinks (file rotation, coloured console, etc.).

    Args:
        name: Logger name (usually __name__)
        
    Returns:
        A standard logging.Logger instance
    """
    return logging.getLogger(name)


def get_flow_context() -> str:
    """Get the current flow context string."""
    return getattr(_flow_context, "current_flow", "MAIN")


def set_flow_context(flow: str) -> None:
    """Set the current flow context."""
    _flow_context.current_flow = flow


class FlowTracker:
    """
    Context manager for tracking flow through the conversion pipeline.
    
    Usage:
        with FlowTracker("Gate B.2", "ServiceGenerator.generate_service"):
            # ... code here runs within this flow context ...
    """
    
    def __init__(self, gate: str, component: str, **extra_context):
        """
        Initialize flow tracker.
        
        Args:
            gate: Current gate (e.g., "Gate A", "Gate B.2", "Gate C")
            component: Component or method name
            **extra_context: Additional context to log
        """
        self.gate = gate
        self.component = component
        self.extra_context = extra_context
        self.start_time = None
        self.previous_flow = None
    
    def __enter__(self):
        self.previous_flow = getattr(_flow_context, "current_flow", "MAIN")
        self.flow_name = f"{self.gate}:{self.component}"
        _flow_context.current_flow = self.flow_name
        self.start_time = time.time()
        
        # Log flow entry
        context_str = ", ".join(f"{k}={v}" for k, v in self.extra_context.items())
        loguru_logger.bind(flow=self.flow_name, flow_event=True).info(
            f">>> ENTER {self.flow_name}" + (f" [{context_str}]" if context_str else "")
        )
        
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        duration_ms = (time.time() - self.start_time) * 1000
        
        if exc_type:
            loguru_logger.bind(flow=self.flow_name, flow_event=True).error(
                f"<<< EXIT {self.flow_name} [FAILED: {exc_type.__name__}: {exc_val}] ({duration_ms:.2f}ms)"
            )
        else:
            loguru_logger.bind(flow=self.flow_name, flow_event=True).info(
                f"<<< EXIT {self.flow_name} [OK] ({duration_ms:.2f}ms)"
            )
        
        # Restore previous flow context
        _flow_context.current_flow = self.previous_flow
        return False  # Don't suppress exceptions


def flow_tracker(gate: str, component: str = None):
    """
    Decorator for tracking flow through functions.
    
    Usage:
        @flow_tracker("Gate B.2", "generate_method")
        def generate_method(self, ...):
            ...
    """
    def decorator(func: Callable) -> Callable:
        comp = component or func.__name__
        
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            with FlowTracker(gate, comp):
                return func(*args, **kwargs)
        
        return wrapper
    return decorator


def log_llm_call(
    prompt: str,
    response: str,
    model: str = "unknown",
    duration_ms: float = 0,
    temperature: float = None,
    max_tokens: int = None,
    call_type: str = "generate",
    method_name: str = None,
    paragraph_name: str = None,
    program_name: str = None,
    tier: str = None,
    success: bool = True,
    error: str = None,
) -> None:
    """
    Log an LLM API call with full request and response content.
    
    Args:
        prompt: The full prompt sent to the LLM
        response: The full response from the LLM
        model: Model name (e.g., "gpt-4")
        duration_ms: Call duration in milliseconds
        temperature: Temperature setting
        max_tokens: Max tokens setting
        call_type: Type of call (e.g., "generate", "correct", "validate")
        method_name: Java method being generated
        paragraph_name: COBOL paragraph being converted
        program_name: COBOL program name
        tier: Prompt tier (MINIMAL, STANDARD, FULL)
        success: Whether the call succeeded
        error: Error message if failed
    """
    flow = get_flow_context()
    timestamp = datetime.now().isoformat()
    
    # Build structured log entry
    log_entry = {
        "timestamp": timestamp,
        "flow": flow,
        "call_type": call_type,
        "model": model,
        "duration_ms": round(duration_ms, 2),
        "success": success,
        "program_name": program_name,
        "paragraph_name": paragraph_name,
        "method_name": method_name,
        "tier": tier,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "prompt_length": len(prompt) if prompt else 0,
        "response_length": len(response) if response else 0,
        "error": error,
    }
    
    # Log summary to main log
    summary = f"LLM {call_type}: model={model}, duration={duration_ms:.0f}ms, success={success}"
    if method_name:
        summary += f", method={method_name}"
    if paragraph_name:
        summary += f", paragraph={paragraph_name}"
    
    if success:
        loguru_logger.bind(flow=flow).info(summary)
    else:
        loguru_logger.bind(flow=flow).error(f"{summary}, error={error}")
    
    # Log full content to LLM log file
    separator = "=" * 80
    llm_log_content = f"""
{separator}
LLM CALL LOG - {timestamp}
{separator}
Flow: {flow}
Call Type: {call_type}
Model: {model}
Duration: {duration_ms:.2f}ms
Success: {success}
Program: {program_name or 'N/A'}
Paragraph: {paragraph_name or 'N/A'}
Method: {method_name or 'N/A'}
Tier: {tier or 'N/A'}
Temperature: {temperature}
Max Tokens: {max_tokens}
{separator}

>>> PROMPT ({len(prompt) if prompt else 0} chars):
{prompt or '[No prompt]'}

{separator}

<<< RESPONSE ({len(response) if response else 0} chars):
{response or '[No response]'}

{separator}
{f'ERROR: {error}' if error else ''}
"""
    
    loguru_logger.bind(llm_call=True, flow=flow).debug(llm_log_content)
    
    # Also write to JSONL for structured analysis
    if _config.get("log_dir"):
        jsonl_path = Path(_config["log_dir"]) / "llm_calls.jsonl"
        log_entry["prompt"] = prompt[:5000] if prompt else None  # Truncate for JSONL
        log_entry["response"] = response[:5000] if response else None  # Truncate for JSONL
        
        try:
            with open(jsonl_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(log_entry, ensure_ascii=False) + "\n")
        except Exception as e:
            loguru_logger.bind(flow=flow).warning(f"Failed to write LLM JSONL log: {e}")


def log_flow_event(
    event: str,
    gate: str = None,
    component: str = None,
    details: Dict[str, Any] = None,
) -> None:
    """
    Log a flow event (for pipeline tracking).
    
    Args:
        event: Event description
        gate: Current gate
        component: Current component
        details: Additional details
    """
    flow = get_flow_context()
    timestamp = datetime.now().isoformat()
    
    log_entry = {
        "timestamp": timestamp,
        "event": event,
        "flow": flow,
        "gate": gate,
        "component": component,
        "details": details or {},
    }
    
    loguru_logger.bind(flow=flow, flow_event=True).info(
        f"FLOW: {event}" + (f" | gate={gate}" if gate else "") + (f" | component={component}" if component else "")
    )


def log_generation_step(
    step: str,
    program_name: str = None,
    artifact_type: str = None,
    artifact_name: str = None,
    success: bool = True,
    details: Dict[str, Any] = None,
) -> None:
    """
    Log a code generation step.
    
    Args:
        step: Step description (e.g., "Generating entity", "Writing file")
        program_name: COBOL program name
        artifact_type: Type of artifact (entity, service, repository, etc.)
        artifact_name: Name of the generated artifact
        success: Whether the step succeeded
        details: Additional details
    """
    flow = get_flow_context()
    
    msg = f"STEP: {step}"
    if program_name:
        msg += f" | program={program_name}"
    if artifact_type:
        msg += f" | type={artifact_type}"
    if artifact_name:
        msg += f" | name={artifact_name}"
    if not success:
        msg += " | FAILED"
    
    if success:
        loguru_logger.bind(flow=flow).info(msg)
    else:
        loguru_logger.bind(flow=flow).error(msg)


# Compatibility layer for existing logging module usage
class LoggingAdapter:
    """
    Adapter to make loguru work like standard logging module.
    
    This allows gradual migration from:
        logger = logging.getLogger(__name__)
        logger.info("message")
    
    To:
        from utils.logging_config import get_logger
        logger = get_logger(__name__)
        logger.info("message")
    """
    
    def __init__(self, name: str):
        self.name = name
    
    def _log(self, level: str, message: str, *args, **kwargs):
        flow = get_flow_context()
        if args:
            try:
                message = message % args
            except (TypeError, ValueError):
                message = f"{message} {args}"
        
        log_method = getattr(loguru_logger.bind(flow=flow), level.lower())
        log_method(message)
    
    def debug(self, message: str, *args, **kwargs):
        self._log("debug", message, *args, **kwargs)
    
    def info(self, message: str, *args, **kwargs):
        self._log("info", message, *args, **kwargs)
    
    def warning(self, message: str, *args, **kwargs):
        self._log("warning", message, *args, **kwargs)
    
    def error(self, message: str, *args, **kwargs):
        self._log("error", message, *args, **kwargs)
    
    def exception(self, message: str, *args, **kwargs):
        flow = get_flow_context()
        loguru_logger.bind(flow=flow).exception(message)
    
    def critical(self, message: str, *args, **kwargs):
        self._log("critical", message, *args, **kwargs)


def get_logging_adapter(name: str) -> LoggingAdapter:
    """
    Get a logging adapter that works like standard logging module.
    
    Use this for backward compatibility with existing code.
    """
    return LoggingAdapter(name)


# Export commonly used items
__all__ = [
    "setup_logging",
    "get_logger",
    "get_flow_context",
    "set_flow_context",
    "FlowTracker",
    "flow_tracker",
    "log_llm_call",
    "log_flow_event",
    "log_generation_step",
    "get_logging_adapter",
    "LoggingAdapter",
]
