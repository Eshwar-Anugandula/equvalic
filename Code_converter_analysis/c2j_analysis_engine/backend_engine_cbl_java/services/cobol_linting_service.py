"""
Cobol Linting Service
Provides style/lint feedback for Java code produced from COBOL.
This is an LLM-backed lint pass focusing on Java best practices when static tools are unavailable.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Dict, Any, Optional

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))
from llm_config import get_llm
from config.config_loader import get_config


class CobolLintingService:
    """LLM-powered linting fallback for COBOL-derived Java code."""

    def __init__(self, llm_client=None):
        self.llm = get_llm(llm_client=llm_client, fast=True)

    def lint_java_code(
        self,
        java_code: str,
        project_dir: str,
        project_name: str,
        extra_context: str = "",
    ) -> Dict[str, Any]:
        """Produce lint/style feedback and persist a markdown summary."""
        numbered = "\n".join(f"{idx+1:04d}: {line}" for idx, line in enumerate(java_code.splitlines()))
        system_prompt = (
            "You are a senior Java static analysis tool. Provide STRICT JSON output; no markdown/prose."
        )
        user_prompt = f"""
Review the Java code below. Return JSON with schema:
{{
  "findings": [
    {{
      "lines": [<int>, ...],
      "rule": "naming|formatting|immutability|error_handling|logging|performance|legacy_pattern",
      "severity": "major|minor|info",
      "summary": "<ONE sentence>",
      "recommendation": "<ONE sentence>",
      "example_fix": "<short code snippet or guidance>"
    }}
  ],
  "summary": {{
    "issue_count": <int>,
    "major_count": <int>,
    "minor_count": <int>
  }}
}}

Focus on:
- Java naming conventions (classes, methods, constants).
- Resource management (try-with-resources, closing readers/writers).
- Logging vs System.out.
- Mutable static fields copied from COBOL.
- Magic numbers, non-null-safe string compares, missing braces.
- Retain behaviour; suggest idiomatic Java replacements.
If no issues, return {{"findings": [], "summary": {{"issue_count": 0, "major_count": 0, "minor_count": 0}}}} exactly.

CODE (numbered):
{numbered}

EXTRA CONTEXT:
{extra_context}
"""
        from langchain_core.messages import HumanMessage, SystemMessage
        
        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_prompt)
        ]
        
        response = self.llm.invoke(messages)
        raw = response.content if hasattr(response, 'content') else str(response)
        raw = raw.strip()
        try:
            findings = json.loads(raw)
        except json.JSONDecodeError:
            cleaned = raw
            if cleaned.startswith("```"):
                cleaned = cleaned.split("\n", 1)[1]
            if cleaned.endswith("```"):
                cleaned = cleaned.rsplit("\n", 1)[0]
            findings = json.loads(cleaned)

        out_dir = Path(project_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        json_path = out_dir / f"{project_name}_lint_results.json"
        md_path = out_dir / f"{project_name}_lint_report.md"

        json_path.write_text(json.dumps(findings, indent=2), encoding="utf-8")
        md_path.write_text(self._build_markdown(findings, project_name), encoding="utf-8")

        return {
            "json_path": str(json_path),
            "markdown_path": str(md_path),
            "analysis": findings,
        }

    def _build_markdown(self, findings: Dict[str, Any], project_name: str) -> str:
        lines = ["# Java Lint Report", ""]
        summary = findings.get("summary", {})
        lines.append(f"**Project:** {project_name}")
        lines.append(f"**Issues Found:** {summary.get('issue_count', 0)}")
        lines.append(f"**Major:** {summary.get('major_count', 0)} | **Minor:** {summary.get('minor_count', 0)}")
        lines.append("")
        for finding in findings.get("findings", []):
            lines.append(f"## {finding.get('summary', 'Issue')}")
            lines.append(f"- Lines: {finding.get('lines', [])}")
            lines.append(f"- Rule: {finding.get('rule')} ({finding.get('severity')})")
            lines.append(f"- Recommendation: {finding.get('recommendation')}")
            if finding.get("example_fix"):
                lines.append(f"- Example Fix: `{finding['example_fix']}`")
            lines.append("")
        return "\n".join(lines)
