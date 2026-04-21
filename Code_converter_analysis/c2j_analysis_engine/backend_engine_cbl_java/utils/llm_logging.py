"""
LLM Call Logging - Detailed logging of all LLM interactions

This module provides comprehensive logging of all LLM API calls including:
- Full request prompts (system + user messages)
- Complete response content
- Token usage statistics
- Timing information
- Model and provider details
- Error details if calls fail

Logs are stored in logs/system/llm_calls.log
"""
from __future__ import annotations
import logging

import json
import time
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path
from typing import Any, Dict, Optional, List
import traceback
from datetime import datetime
from utils.system_logging import SystemLogger

_LLM_LOGGER: Optional[logging.Logger] = None


class LLMCallFormatter(logging.Formatter):
    """Formatter for detailed LLM call logging."""

    default_time_format = "%Y-%m-%d %H:%M:%S"
    default_msec_format = "%s.%03d"

    def format(self, record: logging.LogRecord) -> str:
        """Format log record with complete LLM call details."""
        lines = []
        
        # Header
        lines.append("=" * 120)
        lines.append(f"TIMESTAMP: {self.formatTime(record)}")
        lines.append(f"CALL_ID: {getattr(record, 'call_id', 'unknown')}")
        lines.append(f"PROVIDER: {getattr(record, 'provider', 'unknown')}")
        lines.append(f"MODEL: {getattr(record, 'model', 'unknown')}")
        lines.append(f"COMPONENT: {getattr(record, 'component', 'unknown')}")
        lines.append(f"STATUS: {getattr(record, 'status', 'unknown')}")
        lines.append("-" * 120)
        
        # Timing information
        duration = getattr(record, 'duration_seconds', None)
        if duration is not None:
            lines.append(f"DURATION: {duration:.3f} seconds")
            lines.append("-" * 120)
        
        # Request details
        messages = getattr(record, 'messages', None)
        if messages:
            lines.append("REQUEST MESSAGES:")
            lines.append("")
            for i, msg in enumerate(messages, 1):
                role = msg.get('role', 'unknown')
                content = msg.get('content', '')
                lines.append(f"  Message {i} [{role.upper()}]:")
                lines.append("  " + "-" * 116)
                # Split content into lines for better readability
                for line in str(content).split('\n'):
                    lines.append(f"  {line}")
                lines.append("  " + "-" * 116)
                lines.append("")
            lines.append("-" * 120)
        
        # Request parameters
        request_params = getattr(record, 'request_params', None)
        if request_params:
            lines.append("REQUEST PARAMETERS:")
            for key, value in request_params.items():
                lines.append(f"  {key}: {value}")
            lines.append("-" * 120)
        
        # Response details
        response_content = getattr(record, 'response_content', None)
        if response_content:
            lines.append("RESPONSE CONTENT:")
            lines.append("")
            # Split content into lines for better readability
            for line in str(response_content).split('\n'):
                lines.append(f"  {line}")
            lines.append("")
            lines.append("-" * 120)
        
        # Token usage
        token_usage = getattr(record, 'token_usage', None)
        if token_usage:
            lines.append("TOKEN USAGE:")
            for key, value in token_usage.items():
                lines.append(f"  {key}: {value}")
            lines.append("-" * 120)
        
        # Response metadata
        response_metadata = getattr(record, 'response_metadata', None)
        if response_metadata:
            lines.append("RESPONSE METADATA:")
            for key, value in response_metadata.items():
                # Skip token_usage as it's already shown above
                if key != 'token_usage':
                    lines.append(f"  {key}: {value}")
            lines.append("-" * 120)
        
        # Error details
        error = getattr(record, 'error', None)
        if error:
            lines.append("ERROR:")
            lines.append(f"  {error}")
            lines.append("-" * 120)
        
        # Stack trace for errors
        if record.exc_info:
            lines.append("STACK TRACE:")
            lines.append("".join(traceback.format_exception(*record.exc_info)))
            lines.append("-" * 120)
        
        # Additional metadata
        metadata = getattr(record, 'metadata', None)
        if metadata:
            lines.append("ADDITIONAL METADATA:")
            for key, value in metadata.items():
                lines.append(f"  {key}: {value}")
            lines.append("-" * 120)
        
        # Footer
        lines.append("=" * 120)
        lines.append("")
        
        return "\n".join(lines)


def _build_llm_logger() -> logging.Logger:
    """Build the LLM call logger."""
    logs_dir = Path(__file__).parent.parent / "logs" / "system"
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_file = logs_dir / "llm_calls.log"

    logger = logging.getLogger("llm_calls")
    logger.setLevel(logging.INFO)
    logger.propagate = False  # Don't propagate to avoid duplicate logs

    if not logger.handlers:
        handler = TimedRotatingFileHandler(
            filename=str(log_file),
            when="midnight",
            backupCount=30,  # Keep 30 days of LLM call logs
            encoding="utf-8",
            delay=True,
        )
        handler.setLevel(logging.INFO)
        handler.setFormatter(LLMCallFormatter())
        logger.addHandler(handler)
    return logger


def get_llm_logger() -> logging.Logger:
    """Return the LLM call logger."""
    global _LLM_LOGGER
    if _LLM_LOGGER is None:
        _LLM_LOGGER = _build_llm_logger()
    return _LLM_LOGGER


def log_llm_call(
    *,
    call_id: str,
    provider: str,
    model: str,
    component: str,
    messages: List[Dict[str, Any]],
    request_params: Optional[Dict[str, Any]] = None,
    response_content: Optional[str] = None,
    token_usage: Optional[Dict[str, Any]] = None,
    response_metadata: Optional[Dict[str, Any]] = None,
    duration_seconds: Optional[float] = None,
    status: str = "success",
    error: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
    level: int = logging.INFO,
    exc_info: Optional[Any] = None,
) -> None:
    """
    Log an LLM API call with complete details.
    
    Args:
        call_id: Unique identifier for this call
        provider: LLM provider name (e.g., "azure_openai", "openai", "gemini")
        model: Model name used
        component: Component making the call (e.g., "services.summary")
        messages: List of message dicts with 'role' and 'content'
        request_params: Request parameters (temperature, max_tokens, etc.)
        response_content: Full response content from LLM
        token_usage: Token usage statistics
        response_metadata: Additional response metadata
        duration_seconds: Call duration in seconds
        status: Call status ("success", "error", "timeout", etc.)
        error: Error message if call failed
        metadata: Additional metadata
        level: Logging level (default INFO)
        exc_info: Exception info for error logging
    """
    logger = get_llm_logger()
    
    logger.log(
        level,
        f"LLM Call: {status.upper()}",
        extra={
            "call_id": call_id,
            "provider": provider,
            "model": model,
            "component": component,
            "messages": messages,
            "request_params": request_params or {},
            "response_content": response_content,
            "token_usage": token_usage or {},
            "response_metadata": response_metadata or {},
            "duration_seconds": duration_seconds,
            "status": status,
            "error": error,
            "metadata": metadata or {},
        },
        exc_info=exc_info,
    )


class LLMCallLogger:
    """Context manager for logging LLM calls."""
    
    def __init__(
        self,
        provider: str,
        model: str,
        component: str,
        messages: List[Dict[str, Any]],
        request_params: Optional[Dict[str, Any]] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ):
        """
        Initialize LLM call logger.
        
        Args:
            provider: LLM provider name
            model: Model name
            component: Component making the call
            messages: Request messages
            request_params: Request parameters
            metadata: Additional metadata
        """
        self.call_id = f"{component}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"
        self.provider = provider
        self.model = model
        self.component = component
        self.messages = messages
        self.request_params = request_params or {}
        self.metadata = metadata or {}
        self.start_time = None
        self.duration = None
        self.response = None
        self.error = None
    
    def __enter__(self):
        """Start timing the LLM call."""
        self.start_time = time.time()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Log the LLM call on exit."""
        self.duration = time.time() - self.start_time
        
        if exc_type is not None:
            # Error occurred
            self.error = str(exc_val)
            log_llm_call(
                call_id=self.call_id,
                provider=self.provider,
                model=self.model,
                component=self.component,
                messages=self.messages,
                request_params=self.request_params,
                duration_seconds=self.duration,
                status="error",
                error=self.error,
                metadata=self.metadata,
                level=logging.ERROR,
                exc_info=(exc_type, exc_val, exc_tb),
            )
        else:
            # Success
            response_content = None
            token_usage = None
            response_metadata = None
            
            if self.response:
                # Extract response details
                if hasattr(self.response, 'content'):
                    response_content = self.response.content
                elif isinstance(self.response, str):
                    response_content = self.response
                else:
                    response_content = str(self.response)
                
                # Extract token usage
                if hasattr(self.response, 'usage_metadata'):
                    usage = self.response.usage_metadata
                    token_usage = {
                        'input_tokens': getattr(usage, 'input_tokens', None),
                        'output_tokens': getattr(usage, 'output_tokens', None),
                        'total_tokens': getattr(usage, 'total_tokens', None),
                    }
                elif hasattr(self.response, 'response_metadata'):
                    resp_meta = self.response.response_metadata
                    if 'token_usage' in resp_meta:
                        token_usage = resp_meta['token_usage']
                    response_metadata = {k: v for k, v in resp_meta.items() if k != 'token_usage'}
            
            log_llm_call(
                call_id=self.call_id,
                provider=self.provider,
                model=self.model,
                component=self.component,
                messages=self.messages,
                request_params=self.request_params,
                response_content=response_content,
                token_usage=token_usage,
                response_metadata=response_metadata,
                duration_seconds=self.duration,
                status="success",
                metadata=self.metadata,
            )
        
        return False  # Don't suppress exceptions
    
    def set_response(self, response):
        """Set the response for logging."""
        self.response = response
        return response
