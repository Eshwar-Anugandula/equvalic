"""
Enhanced Logging System for COBOL-to-Java Conversion
Provides detailed, structured logging with multiple output formats for easy debugging
"""
import json
import logging
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional, List
from logging.handlers import RotatingFileHandler, TimedRotatingFileHandler
import sys


class ColoredFormatter(logging.Formatter):
    """Colored console formatter for better readability"""
    
    # ANSI color codes
    COLORS = {
        'DEBUG': '\033[36m',      # Cyan
        'INFO': '\033[32m',       # Green
        'WARNING': '\033[33m',    # Yellow
        'ERROR': '\033[31m',      # Red
        'CRITICAL': '\033[35m',   # Magenta
        'RESET': '\033[0m',       # Reset
        'BOLD': '\033[1m',        # Bold
    }
    
    def format(self, record):
        # Add color to level name
        levelname = record.levelname
        if levelname in self.COLORS:
            record.levelname = f"{self.COLORS[levelname]}{self.COLORS['BOLD']}{levelname}{self.COLORS['RESET']}"
        
        # Format the message
        formatted = super().format(record)
        # Ensure console output is ASCII-safe under legacy Windows encodings (cp1252).
        # We escape non-ASCII characters instead of raising UnicodeEncodeError.
        try:
            formatted = formatted.encode("ascii", errors="backslashreplace").decode("ascii")
        except Exception:  # pragma: no cover - defensive
            pass
        return formatted


class JSONFormatter(logging.Formatter):
    """JSON formatter for structured logging"""
    
    def format(self, record):
        log_data = {
            'timestamp': datetime.fromtimestamp(record.created).isoformat(),
            'level': record.levelname,
            'logger': record.name,
            'module': record.module,
            'function': record.funcName,
            'line': record.lineno,
            'message': record.getMessage(),
        }
        
        # Add extra fields
        if hasattr(record, 'component'):
            log_data['component'] = record.component
        if hasattr(record, 'event_type'):
            log_data['event_type'] = record.event_type
        if hasattr(record, 'metadata'):
            log_data['metadata'] = record.metadata
        if hasattr(record, 'duration_ms'):
            log_data['duration_ms'] = record.duration_ms
        if hasattr(record, 'file_path'):
            log_data['file_path'] = record.file_path
        if hasattr(record, 'stage'):
            log_data['stage'] = record.stage
        
        # Add exception info if present
        if record.exc_info:
            log_data['exception'] = {
                'type': record.exc_info[0].__name__,
                'message': str(record.exc_info[1]),
                'traceback': traceback.format_exception(*record.exc_info)
            }
        
        return json.dumps(log_data, default=str, ensure_ascii=False)


class DetailedFileFormatter(logging.Formatter):
    """Detailed file formatter with all context"""
    
    def format(self, record):
        # Build detailed log entry
        lines = [
            f"{'=' * 100}",
            f"[{self.formatTime(record)}] {record.levelname}",
            f"Logger: {record.name}",
            f"Location: {record.pathname}:{record.lineno} in {record.funcName}()",
        ]
        
        # Add component and event type if present
        if hasattr(record, 'component'):
            lines.append(f"Component: {record.component}")
        if hasattr(record, 'event_type'):
            lines.append(f"Event Type: {record.event_type}")
        if hasattr(record, 'stage'):
            lines.append(f"Stage: {record.stage}")
        if hasattr(record, 'file_path'):
            lines.append(f"File: {record.file_path}")
        if hasattr(record, 'duration_ms'):
            lines.append(f"Duration: {record.duration_ms}ms")
        
        lines.append(f"\nMessage: {record.getMessage()}")
        
        # Add metadata if present
        if hasattr(record, 'metadata') and record.metadata:
            lines.append(f"\nMetadata:")
            if isinstance(record.metadata, dict):
                for key, value in record.metadata.items():
                    lines.append(f"  {key}: {value}")
            else:
                lines.append(f"  {record.metadata}")
        
        # Add exception info if present
        if record.exc_info:
            lines.append(f"\nException:")
            lines.append(''.join(traceback.format_exception(*record.exc_info)))
        
        lines.append(f"{'=' * 100}\n")
        
        return '\n'.join(lines)


class EnhancedLogger:
    """Enhanced logger with multiple output formats and debugging features"""
    
    def __init__(self, name: str, base_dir: Optional[Path] = None):
        self.name = name
        self.base_dir = base_dir or Path(__file__).parent.parent
        self.logs_dir = self.base_dir / "logs"
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        
        # Create logger
        self.logger = logging.getLogger(name)
        self.logger.setLevel(logging.DEBUG)
        self.logger.propagate = False
        
        # Clear existing handlers
        self.logger.handlers.clear()
        
        # Setup handlers
        self._setup_console_handler()
        self._setup_file_handlers()
        self._setup_json_handler()
        self._setup_error_handler()
    
    def _setup_console_handler(self):
        """Setup colored console handler"""
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.INFO)
        console_formatter = ColoredFormatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        console_handler.setFormatter(console_formatter)
        self.logger.addHandler(console_handler)
    
    def _setup_file_handlers(self):
        """Setup detailed file handlers with rotation"""
        # Daily rotating handler for all logs
        all_logs_file = self.logs_dir / f"{self.name}_all.log"
        all_handler = TimedRotatingFileHandler(
            filename=str(all_logs_file),
            when='midnight',
            interval=1,
            backupCount=30,
            encoding='utf-8'
        )
        all_handler.setLevel(logging.DEBUG)
        all_handler.setFormatter(DetailedFileFormatter())
        self.logger.addHandler(all_handler)
        
        # Size-based rotating handler for detailed logs
        detailed_logs_file = self.logs_dir / f"{self.name}_detailed.log"
        detailed_handler = RotatingFileHandler(
            filename=str(detailed_logs_file),
            maxBytes=50 * 1024 * 1024,  # 50MB
            backupCount=10,
            encoding='utf-8'
        )
        detailed_handler.setLevel(logging.DEBUG)
        detailed_handler.setFormatter(DetailedFileFormatter())
        self.logger.addHandler(detailed_handler)
    
    def _setup_json_handler(self):
        """Setup JSON handler for structured logs"""
        json_logs_file = self.logs_dir / f"{self.name}_structured.jsonl"
        json_handler = RotatingFileHandler(
            filename=str(json_logs_file),
            maxBytes=50 * 1024 * 1024,  # 50MB
            backupCount=10,
            encoding='utf-8'
        )
        json_handler.setLevel(logging.DEBUG)
        json_handler.setFormatter(JSONFormatter())
        self.logger.addHandler(json_handler)
    
    def _setup_error_handler(self):
        """Setup separate handler for errors only"""
        error_logs_file = self.logs_dir / f"{self.name}_errors.log"
        error_handler = RotatingFileHandler(
            filename=str(error_logs_file),
            maxBytes=10 * 1024 * 1024,  # 10MB
            backupCount=10,
            encoding='utf-8'
        )
        error_handler.setLevel(logging.ERROR)
        error_handler.setFormatter(DetailedFileFormatter())
        self.logger.addHandler(error_handler)
    
    def log(self, level: int, message: str, **kwargs):
        """Log with extra context"""
        extra = {}
        for key, value in kwargs.items():
            extra[key] = value
        self.logger.log(level, message, extra=extra)
    
    def debug(self, message: str, **kwargs):
        """Log debug message"""
        self.log(logging.DEBUG, message, **kwargs)
    
    def info(self, message: str, **kwargs):
        """Log info message"""
        self.log(logging.INFO, message, **kwargs)
    
    def warning(self, message: str, **kwargs):
        """Log warning message"""
        self.log(logging.WARNING, message, **kwargs)
    
    def error(self, message: str, exc_info=None, **kwargs):
        """Log error message"""
        if exc_info:
            self.logger.error(message, exc_info=exc_info, extra=kwargs)
        else:
            self.log(logging.ERROR, message, **kwargs)
    
    def critical(self, message: str, exc_info=None, **kwargs):
        """Log critical message"""
        if exc_info:
            self.logger.critical(message, exc_info=exc_info, extra=kwargs)
        else:
            self.log(logging.CRITICAL, message, **kwargs)
    
    def stage_start(self, stage: str, component: str, **kwargs):
        """Log stage start"""
        self.info(
            f"🚀 Starting stage: {stage}",
            component=component,
            event_type="STAGE_START",
            stage=stage,
            metadata=kwargs
        )
    
    def stage_end(self, stage: str, component: str, duration_ms: Optional[float] = None, **kwargs):
        """Log stage end"""
        msg = f"✅ Completed stage: {stage}"
        if duration_ms:
            msg += f" ({duration_ms:.2f}ms)"
        
        self.info(
            msg,
            component=component,
            event_type="STAGE_END",
            stage=stage,
            duration_ms=duration_ms,
            metadata=kwargs
        )
    
    def file_operation(self, operation: str, file_path: str, component: str, **kwargs):
        """Log file operation"""
        self.info(
            f"📁 {operation}: {file_path}",
            component=component,
            event_type="FILE_OPERATION",
            file_path=file_path,
            metadata={'operation': operation, **kwargs}
        )
    
    def llm_call(self, model: str, purpose: str, component: str, **kwargs):
        """Log LLM API call"""
        self.info(
            f"🤖 LLM call: {model} for {purpose}",
            component=component,
            event_type="LLM_CALL",
            metadata={'model': model, 'purpose': purpose, **kwargs}
        )
    
    def compilation_result(self, success: bool, file_path: str, component: str, **kwargs):
        """Log compilation result"""
        status = "✅ SUCCESS" if success else "❌ FAILED"
        self.info(
            f"🔨 Compilation {status}: {file_path}",
            component=component,
            event_type="COMPILATION_RESULT",
            file_path=file_path,
            metadata={'success': success, **kwargs}
        )
    
    def validation_result(self, passed: bool, validator: str, component: str, **kwargs):
        """Log validation result"""
        status = "✅ PASSED" if passed else "❌ FAILED"
        self.info(
            f"🔍 Validation {status}: {validator}",
            component=component,
            event_type="VALIDATION_RESULT",
            metadata={'passed': passed, 'validator': validator, **kwargs}
        )


# Global logger instance
_enhanced_logger: Optional[EnhancedLogger] = None


def get_enhanced_logger(name: str = "cobol_converter") -> EnhancedLogger:
    """Get or create the enhanced logger instance"""
    global _enhanced_logger
    if _enhanced_logger is None:
        _enhanced_logger = EnhancedLogger(name)
    return _enhanced_logger


def create_session_logger(session_id: str, base_dir: Optional[Path] = None) -> EnhancedLogger:
    """Create a session-specific logger"""
    return EnhancedLogger(f"session_{session_id}", base_dir)
