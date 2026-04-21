"""
COBOL Code Summary Service
Generates high-level functional summary of COBOL code
"""
import json
import time
from typing import Dict, Any, List
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent.parent))
from llm_config import get_llm
from config.config_loader import get_config
from utils.system_logging import SystemLogger


class CobolSummaryService:
    """Service for generating high-level code summaries"""

    def __init__(self, llm_client=None):
        """Initialize the summary service"""
        self.llm = get_llm(llm_client=llm_client, fast=True)  # Structured extraction — fast model is sufficient
        self._fallback_llm = None  # Lazy initialization for fallback

    def generate_summary(self, cobol_code: str, project_dir: str, project_name: str) -> Dict[str, Any]:
        """
        Generate high-level functional summary of COBOL code
        
        Args:
            cobol_code: The COBOL source code
            project_dir: Project directory path
            project_name: Project name
            
        Returns:
            Dictionary containing summary information
        """
        start_time = time.time()
        
        # Count lines and basic metrics
        lines = cobol_code.split('\n')
        line_count = len([line for line in lines if line.strip()])
        
        # Count functions/procedures (basic heuristic)
        function_count = cobol_code.count('PROCEDURE DIVISION') + cobol_code.count('PROGRAM-ID')
        
        # Generate summary using LLM
        system_prompt = """You are an expert COBOL code analyst. Generate a high-level functional summary of the COBOL code.
Return STRICT JSON only with the following schema:
{
  "purpose": "<brief description of what the program does>",
  "key_components": ["<component1>", "<component2>", ...],
  "complexity": "Low|Medium|High"
}"""

        user_prompt = f"""Analyze the following COBOL code and provide a high-level functional summary.

COBOL CODE:
{cobol_code[:5000]}  # Limit to first 5000 chars for summary

Provide:
1. Purpose: A brief description of what the program does
2. Key Components: List of main components/modules (max 5)
3. Complexity: Low, Medium, or High based on code structure

Return only valid JSON."""

        from langchain_core.messages import HumanMessage, SystemMessage
        from utils.system_logging import log_system_event
        from utils.detailed_trace_logging import add_file_to_details
        from pathlib import Path as PathLib
        
        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_prompt)
        ]
        
        # Save prompt for logging
        project_path = PathLib(project_dir)
        debug_dir = project_path / "debug"
        debug_dir.mkdir(parents=True, exist_ok=True)
        prompt_path = debug_dir / f"{project_name}_summary_prompt.txt"
        prompt_path.write_text(f"SYSTEM:\n{system_prompt}\n\nUSER:\n{user_prompt}", encoding="utf-8")
        
        # Log LLM call
        log_system_event(
            component="services.summary",
            event_type="LLM_CALL_STARTED",
            message="LLM call for code summary generation",
            metadata={
                "project_name": project_name,
                "prompt_size_chars": len(user_prompt),
                "cobol_code_size": len(cobol_code),
                "prompt_path": str(prompt_path),
            },
            file_details=[
                add_file_to_details(str(prompt_path), role="llm_prompt", include_content=True),
            ],
        )
        
        llm_start_time = time.time()
        try:
            response = self.llm.invoke(messages)
        except Exception as e:
            # Check error type for fallback handling
            error_str = str(e).lower()
            error_type = type(e).__name__
            
            # Check if it's a model not found error (404) or access issue
            # Note: OpenAI returns organization verification issues as "model_not_found" errors
            is_model_not_found = (
                'notfounderror' in error_type.lower() or
                'model_not_found' in error_str or
                'does not exist' in error_str or
                '404' in error_str or
                'not found' in error_str or
                'organization must be verified' in error_str  # GPT-5 access requires org verification
            )
            
            # Check if it's specifically an organization verification issue
            is_org_verification_required = (
                'organization must be verified' in error_str or
                'verify organization' in error_str
            )
            
            # Check if it's a quota exceeded error (429)
            is_quota_exceeded = (
                'quota' in error_str or
                '429' in error_str or
                'resourceexhausted' in error_type.lower() or
                'exceeded your current quota' in error_str
            )
            
            # Check if it's a connection/network error
            is_connection_error = (
                'connection' in error_str or 
                'getaddrinfo' in error_str or 
                'connect' in error_str or
                'ConnectionError' in error_type or
                'APIConnectionError' in error_type
            )
            
            current_provider = get_config('llm.provider', 'azure_openai').lower()
            
            # Handle model not found error - fallback to gpt-4o
            if is_model_not_found and current_provider == 'openai':
                # Determine the reason for fallback
                if is_org_verification_required:
                    fallback_reason = "Organization verification required for GPT-5 access"
                    fallback_message = f"GPT-5 requires organization verification. Falling back to gpt-4o. Error: {str(e)}"
                else:
                    fallback_reason = "Model not found or inaccessible"
                    fallback_message = f"Model not found, falling back to gpt-4o. Error: {str(e)}"
                
                log_system_event(
                    component="services.summary",
                    event_type="LLM_FALLBACK_MODEL_NOT_FOUND",
                    message=fallback_message,
                    metadata={
                        "project_name": project_name,
                        "original_error": str(e),
                        "error_type": error_type,
                        "fallback_model": "gpt-4o",
                        "fallback_reason": fallback_reason,
                        "is_org_verification_required": is_org_verification_required,
                    },
                )
                
                # Initialize fallback client with gpt-5.2-2025-12-11 if not already done
                if self._fallback_llm is None:
                    # Use OpenAI as fallback
                    self._fallback_llm = get_llm(provider='openai')
                
                # Retry with fallback model
                try:
                    response = self._fallback_llm.invoke(messages)
                except Exception as fallback_error:
                    # If fallback also fails, log and re-raise original error
                    log_system_event(
                        component="services.summary",
                        event_type="LLM_FALLBACK_FAILED",
                        message=f"Fallback to gpt-4o also failed: {str(fallback_error)}",
                        metadata={
                            "project_name": project_name,
                            "original_error": str(e),
                            "fallback_error": str(fallback_error),
                        },
                    )
                    raise e  # Re-raise original error
            
            # If it's a connection error and we're using Azure OpenAI, try fallback to OpenAI
            elif is_connection_error and current_provider == 'azure_openai':
                # Try fallback to OpenAI
                log_system_event(
                    component="services.summary",
                    event_type="LLM_FALLBACK",
                    message=f"Azure OpenAI connection failed, falling back to OpenAI. Error: {str(e)}",
                    metadata={
                        "project_name": project_name,
                        "original_error": str(e),
                        "error_type": error_type,
                    },
                )
                
                # Initialize fallback client if not already done
                if self._fallback_llm is None:
                    self._fallback_llm = get_llm(provider='openai')
                
                # Retry with OpenAI
                response = self._fallback_llm.invoke(messages)
            else:
                # Not a handled error type, re-raise
                raise
        
        llm_time = time.time() - llm_start_time
        
        # Handle response content - may be string or list depending on provider
        if hasattr(response, 'content'):
            raw = response.content
            # If content is a list (some providers return list), join or take first element
            if isinstance(raw, list):
                raw = '\n'.join(str(item) for item in raw) if raw else ''
            else:
                raw = str(raw)
        else:
            raw = str(response)
        
        # Ensure raw is a string before calling strip
        raw = str(raw).strip()
        
        # Save response for logging
        response_path = debug_dir / f"{project_name}_summary_response.txt"
        response_path.write_text(raw, encoding="utf-8")
        
        # Log LLM response
        log_system_event(
            component="services.summary",
            event_type="LLM_CALL_COMPLETED",
            message="LLM call completed for code summary",
            metadata={
                "project_name": project_name,
                "llm_time": round(llm_time, 4),
                "response_size_chars": len(raw),
                "response_path": str(response_path),
            },
            file_details=[
                add_file_to_details(str(response_path), role="llm_response", include_content=True),
            ],
        )
        
        # Parse JSON response with robust extraction
        summary_data = None
        json_error = None
        
        try:
            summary_data = json.loads(raw)
        except json.JSONDecodeError as e:
            json_error = e
            cleaned = raw.strip()
            
            # Strategy 1: Extract from markdown code blocks
            if "```json" in cleaned:
                json_start = cleaned.find("```json") + 7
                json_end = cleaned.find("```", json_start)
                if json_end > json_start:
                    cleaned = cleaned[json_start:json_end].strip()
            elif cleaned.startswith("```"):
                # Remove opening code fence
                cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else cleaned[3:]
            if cleaned.endswith("```"):
                # Remove closing code fence
                cleaned = cleaned.rsplit("\n", 1)[0] if "\n" in cleaned else cleaned[:-3]
            
            cleaned = cleaned.strip()
            
            # Strategy 2: Try parsing cleaned version
            try:
                summary_data = json.loads(cleaned)
            except json.JSONDecodeError:
                # Strategy 3: Extract JSON object using regex (find balanced braces)
                import re
                json_match = re.search(r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}', cleaned, re.DOTALL)
                if json_match:
                    try:
                        json_str = json_match.group(0)
                        summary_data = json.loads(json_str)
                    except json.JSONDecodeError:
                        pass
                
                # Strategy 4: Find first { and matching closing }
                if summary_data is None:
                    try:
                        start_idx = cleaned.find('{')
                        if start_idx >= 0:
                            # Find matching closing brace
                            brace_count = 0
                            end_idx = start_idx
                            for i in range(start_idx, len(cleaned)):
                                if cleaned[i] == '{':
                                    brace_count += 1
                                elif cleaned[i] == '}':
                                    brace_count -= 1
                                    if brace_count == 0:
                                        end_idx = i
                                        break
                            
                            if end_idx > start_idx:
                                json_str = cleaned[start_idx:end_idx + 1]
                                summary_data = json.loads(json_str)
                    except (json.JSONDecodeError, ValueError, IndexError):
                        pass
        
        # If still no valid JSON, create a default structure
        if summary_data is None:
            import logging
            logger = SystemLogger("services.cobol_summary_service")
            logger.warning(f"Could not parse JSON from LLM response. Raw response: {raw[:200]}...")
            # Create default summary structure
            summary_data = {
                "purpose": "Unable to parse LLM response",
                "key_components": [],
                "complexity": "Unknown"
            }

        # Save summary to file
        project_path = Path(project_dir)
        summary_dir = project_path / "analysis"
        summary_dir.mkdir(parents=True, exist_ok=True)
        
        summary_json_path = summary_dir / f"{project_name}_summary.json"
        summary_data.update({
            "line_count": line_count,
            "function_count": function_count
        })
        
        summary_json_path.write_text(json.dumps(summary_data, indent=2), encoding="utf-8")
        
        processing_time = time.time() - start_time
        
        return {
            "success": True,
            "purpose": summary_data.get("purpose", "Not available"),
            "key_components": summary_data.get("key_components", []),
            "complexity": summary_data.get("complexity", "Unknown"),
            "line_count": line_count,
            "function_count": function_count,
            "processing_time": processing_time
        }

