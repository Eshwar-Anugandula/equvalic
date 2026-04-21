"""
LLM Observability Utilities

Logs LLM calls with model_name, prompt_id, and key parameters for traceability.
"""

from __future__ import annotations

import uuid
import time
import logging
from typing import Dict, Any, Optional
from datetime import datetime
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from utils.system_logging import log_system_event


def generate_prompt_id(component: str, stage: str) -> str:
    """
    Generate unique prompt ID for traceability.
    
    Args:
        component: Component name (e.g., "orchestrator", "summarizer", "design_agent")
        stage: Stage name (e.g., "stage_3", "blueprint_design")
        
    Returns:
        Unique prompt ID string
    """
    timestamp = int(time.time())
    unique_id = uuid.uuid4().hex[:8]
    return f"{component}_{stage}_{timestamp}_{unique_id}"


def log_llm_call(
    prompt_id: str,
    component: str,
    model_name: str,
    prompt_size: int,
    stage: str,
    conversion_id: Optional[str] = None,
    parameters: Optional[Dict[str, Any]] = None,
    metadata: Optional[Dict[str, Any]] = None
) -> None:
    """
    Log LLM call for observability.
    
    Args:
        prompt_id: Unique prompt ID
        component: Component making the call (e.g., "orchestrator", "summarizer")
        model_name: LLM model name (e.g., "gpt-5", "gpt-4o")
        prompt_size: Size of prompt in characters
        stage: Pipeline stage (e.g., "stage_3", "blueprint_design")
        conversion_id: Optional conversion ID
        parameters: Optional LLM parameters (temperature, max_tokens, etc.)
        metadata: Optional additional metadata
    """
    log_metadata = {
        "prompt_id": prompt_id,
        "model_name": model_name,
        "component": component,
        "stage": stage,
        "prompt_size_chars": prompt_size,
    }
    
    if conversion_id:
        log_metadata["conversion_id"] = conversion_id
    
    if parameters:
        log_metadata["llm_parameters"] = parameters
    
    if metadata:
        log_metadata.update(metadata)
    
    log_system_event(
        component=f"llm.{component}",
        event_type="LLM_CALL_STARTED",
        message=f"LLM call initiated: {component} at {stage}",
        metadata=log_metadata
    )


def log_llm_response(
    prompt_id: str,
    component: str,
    model_name: str,
    response_size: int,
    processing_time: float,
    stage: str,
    conversion_id: Optional[str] = None,
    success: bool = True,
    error: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None
) -> None:
    """
    Log LLM response for observability.
    
    Args:
        prompt_id: Unique prompt ID (must match log_llm_call)
        component: Component making the call
        model_name: LLM model name
        response_size: Size of response in characters
        processing_time: Time taken in seconds
        stage: Pipeline stage
        conversion_id: Optional conversion ID
        success: Whether call was successful
        error: Error message if unsuccessful
        metadata: Optional additional metadata
    """
    log_metadata = {
        "prompt_id": prompt_id,
        "model_name": model_name,
        "component": component,
        "stage": stage,
        "response_size_chars": response_size,
        "processing_time_seconds": round(processing_time, 4),
        "success": success,
    }
    
    if conversion_id:
        log_metadata["conversion_id"] = conversion_id
    
    if error:
        log_metadata["error"] = error
    
    if metadata:
        log_metadata.update(metadata)
    
    event_type = "LLM_CALL_COMPLETED" if success else "LLM_CALL_FAILED"
    
    log_system_event(
        component=f"llm.{component}",
        event_type=event_type,
        message=f"LLM call completed: {component} at {stage}",
        metadata=log_metadata,
        level=logging.ERROR if not success else logging.INFO
    )


def get_model_name(llm) -> str:
    """
    Extract model name from LLM client.
    
    Args:
        llm: LLM client instance
        
    Returns:
        Model name string
    """
    # Try to get model name from various attributes
    if hasattr(llm, "model_name"):
        return llm.model_name
    if hasattr(llm, "model"):
        return str(llm.model)
    if hasattr(llm, "__class__"):
        return llm.__class__.__name__
    return "unknown"

