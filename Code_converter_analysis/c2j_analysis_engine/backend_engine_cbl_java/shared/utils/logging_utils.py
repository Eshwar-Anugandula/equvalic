"""
Shared Logging Utilities

Common logging functions used across modules.
"""
import sys
import logging
from pathlib import Path
from typing import Dict, Any, Optional

# Add parent directories to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from utils.system_logging import log_system_event, SystemLogger
from utils.system_logging import SystemLogger

__all__ = ['log_system_event', 'get_module_logger']


def get_module_logger(module_name: str) -> SystemLogger:
    """
    Get a logger for a specific module.
    
    Args:
        module_name: Name of the module (e.g., "analysis", "generation", "testing")
        
    Returns:
        Logger instance
    """
    return SystemLogger(f"modules.{module_name}")



def log_module_event(
    module_name: str,
    event_type: str,
    message: str,
    conversion_id: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
    level: int = logging.INFO
):
    """
    Log a module event using the system logging.
    
    Args:
        module_name: Name of the module
        event_type: Type of event
        message: Event message
        conversion_id: Optional conversion ID
        metadata: Optional metadata
        level: Logging level
    """
    component = f"modules.{module_name}"
    event_metadata = metadata or {}
    if conversion_id:
        event_metadata['conversion_id'] = conversion_id
    
    log_system_event(
        component=component,
        event_type=event_type,
        message=message,
        metadata=event_metadata,
        level=level
    )

