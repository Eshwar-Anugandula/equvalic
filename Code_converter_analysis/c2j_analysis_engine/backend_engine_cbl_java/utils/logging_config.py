"""
Centralized Logging Configuration
Sets up all loggers for the application with consistent formatting
"""
import logging
import sys
from pathlib import Path
from typing import Optional
from logging.handlers import RotatingFileHandler, TimedRotatingFileHandler


def setup_application_logging(
    log_level: str = "INFO",
    logs_dir: Optional[Path] = None,
    enable_console: bool = False,  # Disabled by default - use clean console
    enable_file: bool = True,
    clean_console: bool = True
):
    """
    Setup application-wide logging configuration - SINGLE LOG FILE
    
    Args:
        log_level: Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        logs_dir: Directory for log files (default: backend_engine_cbl_java/logs)
        enable_console: Enable standard console output (not recommended)
        enable_file: Enable file output
        clean_console: Use clean console output (recommended)
    """
    # Determine logs directory
    if logs_dir is None:
        logs_dir = Path(__file__).parent.parent / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    
    # Convert log level string to logging constant
    numeric_level = getattr(logging, log_level.upper(), logging.INFO)
    
    # Configure root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(numeric_level)
    
    # Clear existing handlers
    root_logger.handlers.clear()
    
    # Console handler (only if explicitly enabled)
    if enable_console and not clean_console:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(numeric_level)
        console_formatter = logging.Formatter(
            '%(asctime)s - %(levelname)s - %(message)s',
            datefmt='%H:%M:%S'
        )
        console_handler.setFormatter(console_formatter)
        root_logger.addHandler(console_handler)
    
    # Single file handler - everything goes here
    if enable_file:
        file_handler = TimedRotatingFileHandler(
            filename=str(logs_dir / "conversion.log"),
            when='midnight',
            interval=1,
            backupCount=7,  # Keep 7 days
            encoding='utf-8'
        )
        file_handler.setLevel(logging.DEBUG)
        file_formatter = logging.Formatter(
            '%(asctime)s - %(levelname)s - %(name)s - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        file_handler.setFormatter(file_formatter)
        root_logger.addHandler(file_handler)
    
    # Suppress noisy third-party loggers
    _suppress_noisy_loggers()
    
    # Setup clean console if enabled
    if clean_console:
        from utils.clean_console_output import suppress_noisy_loggers
        suppress_noisy_loggers()


def _suppress_noisy_loggers():
    """Suppress noisy third-party loggers"""
    noisy_loggers = [
        "httpx",
        "httpcore", 
        "watchfiles",
        "uvicorn.access",
        "openai._base_client",
        "anthropic",
        "httpcore.http11",
        "httpcore.connection"
    ]
    
    for logger_name in noisy_loggers:
        logger = logging.getLogger(logger_name)
        logger.setLevel(logging.ERROR)  # Only show errors
        logger.propagate = False


def get_module_logger(module_name: str) -> logging.Logger:
    """Get a logger for a specific module"""
    return logging.getLogger(module_name)
