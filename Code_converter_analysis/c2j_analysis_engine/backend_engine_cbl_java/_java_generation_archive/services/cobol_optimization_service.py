"""
COBOL Code Optimization Service
Optimizes COBOL code by removing bugs and improving performance
"""
import json
import time
from typing import Dict, Any, List
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent.parent))
from llm_config import get_llm
from config.config_loader import get_config


class CobolOptimizationService:
    """Service for optimizing COBOL code"""

    def __init__(self, llm_client=None):
        """Initialize the optimization service"""
        self.llm = get_llm(llm_client=llm_client, fast=True)

    def optimize_code(self, cobol_code: str, project_dir: str, project_name: str) -> Dict[str, Any]:
        """
        Optimize COBOL code by removing bugs and improving performance
        
        Args:
            cobol_code: The COBOL source code
            project_dir: Project directory path
            project_name: Project name
            
        Returns:
            Dictionary containing optimized code and metrics
        """
        start_time = time.time()
        
        # First, analyze code for issues
        issues = self._analyze_issues(cobol_code)
        
        # Optimize code using LLM
        system_prompt = """You are an expert COBOL code optimizer. Analyze the COBOL code and optimize it by:
1. Fixing bugs and errors
2. Improving performance
3. Following best practices
4. Maintaining functionality

Return the optimized code and a list of issues fixed."""

        user_prompt = f"""Optimize the following COBOL code. Fix bugs, improve performance, and follow best practices while maintaining the same functionality.

ORIGINAL CODE:
{cobol_code}

ISSUES FOUND:
{json.dumps(issues, indent=2)}

Return STRICT JSON only with the following schema:
{{
  "optimized_code": "<optimized COBOL code>",
  "issues_fixed": [
    {{
      "severity": "critical|major|minor",
      "category": "<category>",
      "problem": "<description>",
      "fix": "<what was fixed>",
      "line": <line_number>
    }}
  ]
}}"""

        from langchain_core.messages import HumanMessage, SystemMessage
        
        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_prompt)
        ]
        
        response = self.llm.invoke(messages)
        raw = response.content if hasattr(response, 'content') else str(response)
        raw = raw.strip()
        
        # Parse JSON response
        try:
            optimization_data = json.loads(raw)
        except json.JSONDecodeError:
            # Try to extract JSON from markdown code blocks
            if raw.startswith("```"):
                raw = raw.split("\n", 1)[1]
            if raw.endswith("```"):
                raw = raw.rsplit("\n", 1)[0]
            optimization_data = json.loads(raw)

        optimized_code = optimization_data.get("optimized_code", cobol_code)
        issues_fixed = optimization_data.get("issues_fixed", [])
        
        # Calculate metrics
        bugs_fixed = len([i for i in issues_fixed if i.get("severity") == "critical"])
        issues_resolved = len(issues_fixed)
        
        # Save optimized code
        project_path = Path(project_dir)
        optimization_dir = project_path / "optimization"
        optimization_dir.mkdir(parents=True, exist_ok=True)
        
        optimized_file = optimization_dir / f"{project_name}_optimized.cob"
        optimized_file.write_text(optimized_code, encoding="utf-8")
        
        # Save optimization report
        report = {
            "original_code": cobol_code,
            "optimized_code": optimized_code,
            "issues_fixed": issues_fixed,
            "bugs_fixed": bugs_fixed,
            "issues_resolved": issues_resolved,
            "timestamp": time.time()
        }
        
        report_json = optimization_dir / f"{project_name}_optimization_report.json"
        report_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
        
        processing_time = time.time() - start_time
        
        return {
            "success": True,
            "optimized_code": optimized_code,
            "bugs_fixed": bugs_fixed,
            "performance_improvement": 0.0,  # Placeholder - could be calculated
            "quality_score": "Improved",  # Placeholder
            "issues_resolved": issues_resolved,
            "issues": issues_fixed,
            "processing_time": processing_time
        }

    def _analyze_issues(self, cobol_code: str) -> List[Dict[str, Any]]:
        """
        Analyze COBOL code for potential issues
        
        Args:
            cobol_code: The COBOL source code
            
        Returns:
            List of issues found
        """
        issues = []
        lines = cobol_code.split('\n')
        
        # Basic static analysis
        for i, line in enumerate(lines, 1):
            line_upper = line.upper().strip()
            
            # Check for common issues
            if 'GO TO' in line_upper and 'DEPENDING' not in line_upper:
                issues.append({
                    "severity": "major",
                    "category": "Code Quality",
                    "problem": "Use of GO TO statement (consider using PERFORM instead)",
                    "fix": "Replace GO TO with PERFORM",
                    "line": i
                })
            
            if line_upper.startswith('*') and len(line_upper) > 80:
                issues.append({
                    "severity": "minor",
                    "category": "Style",
                    "problem": "Comment line exceeds 80 characters",
                    "fix": "Split comment into multiple lines",
                    "line": i
                })
        
        return issues

