"""
Cobol Issues Analysis Service
Produces structured findings for Java code converted from COBOL.
"""
from __future__ import annotations
import logging

import json
import sys
from pathlib import Path
from typing import Dict, Any, Optional

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))
from llm_config import get_llm
from config.config_loader import get_config


class CobolIssuesAnalysisService:
    """Identify potential migration issues in converted Java code."""

    def __init__(self, llm_client=None):
        self.llm = get_llm(llm_client=llm_client, fast=True)

    def analyze(
        self,
        java_code: str,
        project_dir: str,
        project_name: str,
        extra_context: str = "",
    ) -> Dict[str, Any]:
        """Run issue analysis and persist JSON + markdown report."""
        numbered_code = "\n".join(f"{idx+1:04d}: {line}" for idx, line in enumerate(java_code.splitlines()))
        system_prompt = (
            "You are a modernization auditor for COBOL-to-Java migrations. "
            "You MUST return ONLY valid JSON. Do not include any markdown code blocks, "
            "explanatory text, or formatting. Return the JSON object directly without any wrapper text."
        )
        user_prompt = f"""
Review the Java code below and list modernization issues.
Schema:
{{
  "issues": [
    {{
      "lines": [<int>, ...],
      "type": "performance|correctness|maintainability|observability|security",
      "severity": "critical|major|minor|info",
      "summary": "<short text>",
      "details": "<longer explanation>",
      "recommendation": "<actionable fix>",
      "category": "legacy_pattern|io|data_type|control_flow|error_handling|logging|other"
    }}
  ],
  "summary": {{
    "issue_count": <int>,
    "critical_count": <int>,
    "major_count": <int>,
    "minor_count": <int>
  }}
}}

Focus on COBOL carry-overs (e.g., fixed-format data handling, file IO semantics, numeric precision, global state).
If no issues, return {{"issues": [], "summary": {{"issue_count": 0, "critical_count": 0, "major_count": 0, "minor_count": 0}}}} exactly.

IMPORTANT: Return ONLY the JSON object. Do not wrap it in markdown code blocks or add any explanatory text.

CODE:
{numbered_code}

EXTRA CONTEXT:
{extra_context}
"""
        from langchain_core.messages import HumanMessage, SystemMessage
        from utils.system_logging import log_system_event
        from utils.detailed_trace_logging import add_file_to_details
        import time
        
        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_prompt)
        ]
        
        # Save prompt for logging
        project_path = Path(project_dir)
        debug_dir = project_path / "debug"
        debug_dir.mkdir(parents=True, exist_ok=True)
        prompt_path = debug_dir / f"{project_name}_issues_prompt.txt"
        prompt_path.write_text(f"SYSTEM:\n{system_prompt}\n\nUSER:\n{user_prompt}", encoding="utf-8")
        
        # Log LLM call
        log_system_event(
            component="services.issues_analysis",
            event_type="LLM_CALL_STARTED",
            message="LLM call for issues analysis",
            metadata={
                "project_name": project_name,
                "prompt_size_chars": len(user_prompt),
                "java_code_size": len(java_code),
                "prompt_path": str(prompt_path),
            },
            file_details=[
                add_file_to_details(str(prompt_path), role="llm_prompt", include_content=True),
            ],
        )
        
        llm_start_time = time.time()
        response = self.llm.invoke(messages)
        llm_time = time.time() - llm_start_time
        
        raw = response.content if hasattr(response, 'content') else str(response)
        raw = raw.strip()
        
        # Save response for logging
        response_path = debug_dir / f"{project_name}_issues_response.txt"
        response_path.write_text(raw, encoding="utf-8")
        
        # Log LLM response
        log_system_event(
            component="services.issues_analysis",
            event_type="LLM_CALL_COMPLETED",
            message="LLM call completed for issues analysis",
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
        # Try to parse JSON with multiple fallback strategies
        analysis = None
        json_error = None
        import re
        import logging
        
        try:
            # Strategy 0: Direct parse
            analysis = json.loads(raw)
        except json.JSONDecodeError as e:
            json_error = e
            cleaned = raw.strip()
            
            # Strategy 1: Remove markdown code fences (more robust)
            # Remove ```json or ``` at start
            cleaned = re.sub(r'^```(?:json)?\s*\n?', '', cleaned, flags=re.MULTILINE)
            # Remove ``` at end
            cleaned = re.sub(r'\n?```\s*$', '', cleaned, flags=re.MULTILINE)
            cleaned = cleaned.strip()
            
            try:
                analysis = json.loads(cleaned)
            except json.JSONDecodeError as e2:
                json_error = e2
                
                # Strategy 2: Extract JSON object using regex (find balanced braces)
                json_match = re.search(r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}', cleaned, re.DOTALL)
                if json_match:
                    try:
                        json_str = json_match.group(0)
                        analysis = json.loads(json_str)
                    except json.JSONDecodeError:
                        pass
                
                # Strategy 3: Find first { and matching closing }
                if analysis is None:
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
                                analysis = json.loads(json_str)
                    except (json.JSONDecodeError, ValueError, IndexError):
                        pass
                
                # Strategy 4: Fix numbers with leading zeros (e.g., 0038 -> 38, 0000 -> 0)
                # This is a common issue when LLM returns line numbers with leading zeros
                if analysis is None:
                    try:
                        fixed = cleaned
                        # Replace numbers with leading zeros
                        # Pattern matches: 0038 -> 38, 0000 -> 0, 0042 -> 42
                        def fix_number(match):
                            num_str = match.group(0)
                            # Convert to integer to remove leading zeros
                            # This handles both cases: 0038 -> 38 and 0000 -> 0
                            return str(int(num_str))
                        
                        # Fix numbers with leading zeros
                        # \b0+\d+\b matches word boundaries, one or more zeros, then digits
                        # This will match 0038, 0000, 0042, etc.
                        fixed = re.sub(r'\b0+(\d+)\b', fix_number, fixed)
                        
                        analysis = json.loads(fixed)
                    except (json.JSONDecodeError, ValueError):
                        pass
                
                # Strategy 5: Try to fix other common JSON issues (trailing commas, etc.)
                if analysis is None:
                    try:
                        fixed = cleaned
                        # Remove trailing commas before } or ] (but not inside strings)
                        fixed = re.sub(r',(\s*[}\]])', r'\1', fixed)
                        # Try parsing the fixed version
                        analysis = json.loads(fixed)
                    except (json.JSONDecodeError, ValueError):
                        pass
                
                # Strategy 6: Return empty structure with detailed error info
                if analysis is None:
                    # Extract error position if available
                    error_pos = "unknown"
                    if hasattr(json_error, 'lineno') and hasattr(json_error, 'colno'):
                        error_pos = f"line {json_error.lineno}, col {json_error.colno}"
                    elif hasattr(json_error, 'pos'):
                        error_pos = f"position {json_error.pos}"
                    
                    # Log detailed error information
                    log_system_event(
                        component="services.issues_analysis",
                        event_type="JSON_PARSE_ERROR",
                        message="Failed to parse LLM response as JSON after all strategies, using empty result",
                        metadata={
                            "project_name": project_name,
                            "error": str(json_error),
                            "error_position": error_pos,
                            "response_preview": raw[:500] if raw else "empty",
                            "response_length": len(raw),
                            "cleaned_preview": cleaned[:500] if cleaned else "empty",
                        },
                        level=logging.WARNING,
                    )
                    
                    # Return empty structure to prevent crash
                    analysis = {
                        "issues": [],
                        "summary": {
                            "issue_count": 0,
                            "critical_count": 0,
                            "major_count": 0,
                            "minor_count": 0
                        }
                    }
        
        if analysis is None:
            # Final fallback
            analysis = {
                "issues": [],
                "summary": {
                    "issue_count": 0,
                    "critical_count": 0,
                    "major_count": 0,
                    "minor_count": 0
                }
            }

        project_path = Path(project_dir)
        issues_dir = project_path / "analysis"
        issues_dir.mkdir(parents=True, exist_ok=True)

        json_path = issues_dir / f"{project_name}_issues.json"
        md_path = issues_dir / f"{project_name}_issues.md"

        json_path.write_text(json.dumps(analysis, indent=2), encoding="utf-8")

        markdown_lines = ["# Issues Analysis", ""]
        markdown_lines.append(f"Total issues: {analysis.get('summary', {}).get('issue_count', 0)}")
        markdown_lines.append("")
        for issue in analysis.get("issues", []):
            lines = issue.get("lines", [])
            markdown_lines.append(f"## {issue.get('summary', 'Issue')}")
            markdown_lines.append(f"- Lines: {lines if lines else 'N/A'}")
            markdown_lines.append(f"- Category: {issue.get('category')}")
            markdown_lines.append(f"- Type: {issue.get('type')} ({issue.get('severity')})")
            markdown_lines.append(f"- Details: {issue.get('details')}")
            markdown_lines.append(f"- Recommendation: {issue.get('recommendation')}")
            markdown_lines.append("")
        md_path.write_text("\n".join(markdown_lines), encoding="utf-8")

        return {
            "json_path": str(json_path),
            "markdown_path": str(md_path),
            "analysis": analysis,
        }
