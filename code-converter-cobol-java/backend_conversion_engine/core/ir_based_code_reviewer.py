"""
IR-Based Code Reviewer

Uses LLM to review Java code with IR comparison diff and structural filter context.
Proposes small, localized fixes focused on reported issues.
"""

from __future__ import annotations

import json
import logging
from typing import Dict, Any, List, Optional
from pathlib import Path
from datetime import datetime

from utils.path_utils import safe_mkdir, safe_open

# Adapted imports for new codebase LLM client
try:
    from langchain_core.language_models.chat_models import BaseChatModel
    from langchain_core.messages import SystemMessage, HumanMessage
    LANGCHAIN_AVAILABLE = True
except ImportError:
    BaseChatModel = None
    LANGCHAIN_AVAILABLE = False

try:
    from utils.llm import get_gpt5_client
    from utils.llm_observability import log_llm_call, log_llm_response, generate_prompt_id, get_model_name
except ImportError:
    get_gpt5_client = None
    log_llm_call = lambda *a, **kw: None
    log_llm_response = lambda *a, **kw: None
    generate_prompt_id = lambda: "unknown"
    get_model_name = lambda *a: "unknown"

logger = logging.getLogger(__name__)


class IRBasedCodeReviewer:
    """
    LLM-powered code reviewer that uses IR comparison diff and structural filter reports
    to propose small, localized fixes.
    """
    
    def __init__(self, llm: Optional[BaseChatModel] = None):
        self.llm = llm or get_gpt5_client()
    
    def review_and_fix(
        self,
        java_files: Dict[str, str],
        ir_comparison_diff: Dict[str, Any],
        structural_filter_report: Dict[str, Any],
        conversion_id: str,
        output_dir: Path
    ) -> Dict[str, Any]:
        """
        Review Java code with IR diff and structural filter context, propose fixes.
        
        Args:
            java_files: Dictionary mapping file paths to Java source code
            ir_comparison_diff: IR comparison diff report
            structural_filter_report: Structural filter report
            conversion_id: Conversion ID for traceability
            output_dir: Output directory for patched files
            
        Returns:
            Dictionary with review results and patched files
        """
        # Extract critical and major issues
        ir_issues = self._extract_ir_issues(ir_comparison_diff)
        structural_issues = self._extract_structural_issues(structural_filter_report)
        
        # Group issues by file
        issues_by_file = self._group_issues_by_file(ir_issues, structural_issues, java_files)
        
        # Review and fix each file
        patched_files = {}
        review_decisions = []
        
        for file_path, issues in issues_by_file.items():
            if not issues:
                continue
            
            java_code = java_files.get(file_path, "")
            if not java_code:
                continue
            
            logger.info(f"Reviewing {file_path} with {len(issues)} issue(s)...")
            
            # Review and propose fixes
            review_result = self._review_file(
                java_code=java_code,
                file_path=file_path,
                issues=issues,
                conversion_id=conversion_id
            )
            
            if review_result.get("success"):
                fixed_code = review_result.get("fixed_code")
                decisions = review_result.get("decisions", [])
                
                if fixed_code and fixed_code != java_code:
                    patched_files[file_path] = fixed_code
                    review_decisions.extend(decisions)
                    
                    logger.info(f"[OK] Fixed {file_path}: {len(decisions)} change(s)")
                else:
                    logger.info(f"[WARN] No fixes applied to {file_path}")
            else:
                error = review_result.get("error", "Unknown error")
                logger.warning(f"[FAIL] Review failed for {file_path}: {error}")
        
        # Save patched files
        saved_files = []
        if patched_files:
            safe_mkdir(output_dir)
            for file_path, code in patched_files.items():
                # Save to same relative path structure
                full_path = output_dir / file_path
                safe_mkdir(full_path.parent)
                with safe_open(full_path, 'w') as f:
                    f.write(code)
                saved_files.append(str(full_path))
                logger.info(f"[OK] Saved patched file: {full_path}")
        
        # Log to observability
        self._log_to_observability(
            conversion_id=conversion_id,
            review_decisions=review_decisions,
            output_dir=output_dir
        )
        
        return {
            "success": True,
            "conversion_id": conversion_id,
            "files_reviewed": len(issues_by_file),
            "files_patched": len(patched_files),
            "patched_files": patched_files,
            "saved_files": saved_files,
            "review_decisions": review_decisions,
            "total_decisions": len(review_decisions)
        }
    
    def _extract_ir_issues(self, ir_comparison_diff: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Extract issues from IR comparison diff"""
        issues = []
        
        differences = ir_comparison_diff.get("differences", [])
        for diff in differences:
            severity = diff.get("severity", "INFO")
            # Only include CRITICAL and MAJOR issues
            if severity in ["CRITICAL", "MAJOR"]:
                issues.append({
                    "source": "ir_comparison",
                    "type": diff.get("difference_type", ""),
                    "severity": severity,
                    "message": diff.get("message", ""),
                    "cobol_element": diff.get("cobol_element"),
                    "java_element": diff.get("java_element"),
                    "details": diff.get("details", {}),
                    "suspected_root_cause": diff.get("suspected_root_cause", [])
                })
        
        return issues
    
    def _extract_structural_issues(self, structural_filter_report: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Extract issues from structural filter report"""
        issues = []
        
        filter_issues = structural_filter_report.get("issues", [])
        for issue in filter_issues:
            severity = issue.get("severity", "INFO")
            # Only include ERROR and WARNING issues
            if severity in ["ERROR", "WARNING"]:
                issues.append({
                    "source": "structural_filter",
                    "type": issue.get("issue_type", ""),
                    "severity": severity,
                    "message": issue.get("message", ""),
                    "file_path": issue.get("file_path", ""),
                    "line_number": issue.get("line_number"),
                    "code_snippet": issue.get("code_snippet"),
                    "rule_name": issue.get("rule_name"),
                    "details": issue.get("details", {})
                })
        
        return issues
    
    def _group_issues_by_file(
        self,
        ir_issues: List[Dict[str, Any]],
        structural_issues: List[Dict[str, Any]],
        java_files: Dict[str, str]
    ) -> Dict[str, List[Dict[str, Any]]]:
        """Group issues by Java file"""
        issues_by_file = {}
        
        # Add structural issues (they have file_path)
        for issue in structural_issues:
            file_path = issue.get("file_path", "")
            if file_path and file_path in java_files:
                if file_path not in issues_by_file:
                    issues_by_file[file_path] = []
                issues_by_file[file_path].append(issue)
        
        # Add IR issues (need to map to files based on java_element)
        for issue in ir_issues:
            java_element = issue.get("java_element")
            if java_element:
                # Try to find file containing this element
                # Simple heuristic: check if element name appears in file
                for file_path, code in java_files.items():
                    if java_element in code or java_element.split('.')[-1] in code:
                        if file_path not in issues_by_file:
                            issues_by_file[file_path] = []
                        issues_by_file[file_path].append(issue)
                        break
        
        return issues_by_file
    
    def _review_file(
        self,
        java_code: str,
        file_path: str,
        issues: List[Dict[str, Any]],
        conversion_id: str
    ) -> Dict[str, Any]:
        """Review a single file and propose fixes"""
        prompt_id = generate_prompt_id()
        model_name = get_model_name(self.llm)
        
        # Build system prompt
        system_prompt = self._build_system_prompt(issues)
        
        # Build user prompt
        user_prompt = self._build_user_prompt(java_code, file_path, issues)
        
        # Log LLM call
        log_llm_call(
            conversion_id=conversion_id,
            prompt_id=prompt_id,
            model_name=model_name,
            prompt_type="ir_based_code_review",
            prompt_size=len(system_prompt) + len(user_prompt),
            metadata={
                "file_path": file_path,
                "issue_count": len(issues)
            }
        )
        
        try:
            # Call LLM
            messages = [
                SystemMessage(content=system_prompt),
                HumanMessage(content=user_prompt)
            ]
            
            response = self.llm.invoke(messages)
            response_text = response.content if hasattr(response, 'content') else str(response)
            
            # Log response
            log_llm_response(
                conversion_id=conversion_id,
                prompt_id=prompt_id,
                model_name=model_name,
                response_size=len(response_text),
                processing_time=0.0,  # Would need timing
                metadata={
                    "file_path": file_path
                }
            )
            
            # Parse response
            result = self._parse_review_response(response_text, java_code, file_path, issues)
            return result
            
        except Exception as e:
            logger.error(f"Error reviewing {file_path}: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e)
            }
    
    def _build_system_prompt(self, issues: List[Dict[str, Any]]) -> str:
        """Build system prompt for code review"""
        return """You are an expert code reviewer specializing in COBOL to Java modernization.

Your task is to review Java code and propose SMALL, LOCALIZED fixes based on reported issues from:
1. IR comparison diff (functional equivalence issues)
2. Structural filter (naming, packaging, forbidden patterns)

CRITICAL RULES:
- Focus ONLY on the reported issues - do not refactor unrelated code
- Make MINIMAL changes - fix only what's necessary
- Preserve existing code structure and logic
- Ensure fixes maintain valid Java syntax
- Do NOT introduce new dependencies unless absolutely required
- Do NOT change method signatures or class structures unless required by the issue

For IR comparison issues:
- Missing fields: Add the field with appropriate type
- Type mismatches: Fix type declarations
- Missing methods: Add method stubs or implementations
- Missing operations: Add the missing operations

For structural filter issues:
- Naming violations: Fix names to follow conventions
- Forbidden patterns: Replace with allowed alternatives
- Missing annotations: Add required annotations
- Package issues: Fix package declarations

Output format (JSON only):
{
    "fixed_code": "complete fixed Java code",
    "decisions": [
        {
            "change_type": "FIELD_ADDED|TYPE_FIXED|METHOD_ADDED|PATTERN_REPLACED|NAME_FIXED|...",
            "description": "what was changed and why",
            "line_numbers": [int, ...],
            "issue_addressed": "issue type or message"
        }
    ]
}"""
    
    def _build_user_prompt(
        self,
        java_code: str,
        file_path: str,
        issues: List[Dict[str, Any]]
    ) -> str:
        """Build user prompt with code and issues"""
        # Format issues
        issues_text = []
        for i, issue in enumerate(issues, 1):
            source = issue.get("source", "unknown")
            issue_type = issue.get("type", "")
            severity = issue.get("severity", "")
            message = issue.get("message", "")
            details = issue.get("details", {})
            
            issue_str = f"Issue {i} ({source}, {severity}):\n"
            issue_str += f"  Type: {issue_type}\n"
            issue_str += f"  Message: {message}\n"
            if details:
                issue_str += f"  Details: {json.dumps(details, indent=2)}\n"
            if issue.get("line_number"):
                issue_str += f"  Line: {issue.get('line_number')}\n"
            if issue.get("code_snippet"):
                issue_str += f"  Code: {issue.get('code_snippet')[:200]}\n"
            
            issues_text.append(issue_str)
        
        return f"""Review and fix the following Java file based on the reported issues.

File: {file_path}

Reported Issues ({len(issues)}):
{chr(10).join(issues_text)}

Java Code:
```java
{java_code}
```

Propose SMALL, LOCALIZED fixes for the reported issues. Return JSON with fixed_code and decisions."""
    
    def _parse_review_response(
        self,
        response_text: str,
        original_code: str,
        file_path: str,
        issues: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """Parse LLM response and extract fixed code"""
        # Try to extract JSON from response
        json_match = None
        if "```json" in response_text:
            json_start = response_text.find("```json") + 7
            json_end = response_text.find("```", json_start)
            if json_end > json_start:
                json_match = response_text[json_start:json_end].strip()
        elif "```" in response_text:
            json_start = response_text.find("```") + 3
            json_end = response_text.find("```", json_start)
            if json_end > json_start:
                json_match = response_text[json_start:json_end].strip()
        else:
            # Try to find JSON object
            json_start = response_text.find("{")
            json_end = response_text.rfind("}") + 1
            if json_start >= 0 and json_end > json_start:
                json_match = response_text[json_start:json_end]
        
        if json_match:
            try:
                result = json.loads(json_match)
                fixed_code = result.get("fixed_code", original_code)
                decisions = result.get("decisions", [])
                
                # Add metadata to decisions
                for decision in decisions:
                    decision["file_path"] = file_path
                    decision["timestamp"] = datetime.now().isoformat()
                
                return {
                    "success": True,
                    "fixed_code": fixed_code,
                    "decisions": decisions
                }
            except json.JSONDecodeError as e:
                logger.warning(f"Failed to parse JSON response: {e}")
                return {
                    "success": False,
                    "error": f"Invalid JSON response: {str(e)}",
                    "raw_response": response_text[:500]
                }
        else:
            # No JSON found - return original code
            logger.warning(f"No JSON found in response for {file_path}")
            return {
                "success": False,
                "error": "No JSON found in response",
                "raw_response": response_text[:500]
            }
    
    def _log_to_observability(
        self,
        conversion_id: str,
        review_decisions: List[Dict[str, Any]],
        output_dir: Path
    ):
        """Log review decisions to pipeline_observability.json"""
        from utils.pipeline_observability import get_observability_manager
        
        obs_manager = get_observability_manager(output_dir, conversion_id)
        
        for decision in review_decisions:
            obs_manager.add_review_decision(decision)
        
        logger.info(f"[OK] Logged {len(review_decisions)} review decisions to observability")


def review_and_fix_java_code(
    java_files_dir: Path,
    ir_comparison_diff_path: Path,
    structural_filter_report_path: Path,
    conversion_id: str,
    output_dir: Path,
    llm: Optional[BaseChatModel] = None
) -> Dict[str, Any]:
    """
    Main entry point for IR-based code review and fixing.
    
    Args:
        java_files_dir: Directory containing Java source files
        ir_comparison_diff_path: Path to ir_comparison_diff.json
        structural_filter_report_path: Path to structural_filter_report.json
        conversion_id: Conversion ID for traceability
        output_dir: Output directory for patched files
        llm: Optional LLM client
        
    Returns:
        Dictionary with review results
    """
    from utils.stage_execution import stage_execution, StageStatus
    
    # Use observability for stage execution
    with stage_execution(
        stage_name="review_and_fix_java_code",
        output_dir=output_dir,
        conversion_id=conversion_id,
        input_artifacts=[str(java_files_dir), str(ir_comparison_diff_path), str(structural_filter_report_path)],
        metadata={}
    ) as obs:
        # Load Java files
        java_files = {}
        java_file_paths = list(java_files_dir.rglob("*.java"))
        
        if not java_file_paths:
            obs.log_stage_end(
                "review_and_fix_java_code",
                StageStatus.FAILED,
                error=f"No Java files found in {java_files_dir}"
            )
            return {
                "success": False,
                "error": f"No Java files found in {java_files_dir}",
                "conversion_id": conversion_id,
                "stage": "ir_based_code_review"
            }
        
        for java_path in java_file_paths:
            try:
                with open(java_path, 'r', encoding='utf-8') as f:
                    source_code = f.read()
                rel_path = java_path.relative_to(java_files_dir)
                java_files[str(rel_path)] = source_code
            except Exception as e:
                obs.log_stage_end(
                    "review_and_fix_java_code",
                    StageStatus.FAILED,
                    error=f"Failed to read Java file {java_path}: {str(e)}"
                )
                return {
                    "success": False,
                    "error": f"Failed to read Java file {java_path}: {str(e)}",
                    "conversion_id": conversion_id,
                    "stage": "ir_based_code_review"
                }
        
        # Load IR comparison diff
        if not ir_comparison_diff_path.exists():
            obs.log_stage_end(
                "review_and_fix_java_code",
                StageStatus.FAILED,
                error=f"IR comparison diff not found: {ir_comparison_diff_path}"
            )
            return {
                "success": False,
                "error": f"IR comparison diff not found: {ir_comparison_diff_path}",
                "conversion_id": conversion_id,
                "stage": "ir_based_code_review"
            }
        
        try:
            with open(ir_comparison_diff_path, 'r', encoding='utf-8') as f:
                ir_comparison_diff = json.load(f)
        except Exception as e:
            obs.log_stage_end(
                "review_and_fix_java_code",
                StageStatus.FAILED,
                error=f"Failed to load IR comparison diff: {str(e)}"
            )
            return {
                "success": False,
                "error": f"Failed to load IR comparison diff: {str(e)}",
                "conversion_id": conversion_id,
                "stage": "ir_based_code_review"
            }
        
        # Load structural filter report
        if not structural_filter_report_path.exists():
            obs.log_stage_end(
                "review_and_fix_java_code",
                StageStatus.FAILED,
                error=f"Structural filter report not found: {structural_filter_report_path}"
            )
            return {
                "success": False,
                "error": f"Structural filter report not found: {structural_filter_report_path}",
                "conversion_id": conversion_id,
                "stage": "ir_based_code_review"
            }
        
        try:
            with open(structural_filter_report_path, 'r', encoding='utf-8') as f:
                structural_filter_report = json.load(f)
        except Exception as e:
            obs.log_stage_end(
                "review_and_fix_java_code",
                StageStatus.FAILED,
                error=f"Failed to load structural filter report: {str(e)}"
            )
            return {
                "success": False,
                "error": f"Failed to load structural filter report: {str(e)}",
                "conversion_id": conversion_id,
                "stage": "ir_based_code_review"
            }
        
        # Run review and fix
        try:
            # Use conversion_id-based output directory
            patched_output_dir = obs.get_artifact_path("patched_java", subdir="").parent / "patched_java"
            safe_mkdir(patched_output_dir)
            
            reviewer = IRBasedCodeReviewer(llm)
            result = reviewer.review_and_fix(
                java_files=java_files,
                ir_comparison_diff=ir_comparison_diff,
                structural_filter_report=structural_filter_report,
                conversion_id=conversion_id,
                output_dir=patched_output_dir
            )
            
            # Log successful completion
            output_artifacts = []
            if result.get('saved_files'):
                output_artifacts.extend(result['saved_files'])
            
            obs.log_stage_end(
                "review_and_fix_java_code",
                StageStatus.COMPLETED,
                output_artifacts=output_artifacts,
                metadata={
                    "files_reviewed": result.get('files_reviewed', 0),
                    "files_patched": result.get('files_patched', 0),
                    "total_decisions": result.get('total_decisions', 0)
                }
            )
            
            return result
        except Exception as e:
            obs.log_stage_end(
                "review_and_fix_java_code",
                StageStatus.FAILED,
                error=f"Code review failed: {str(e)}"
            )
            return {
                "success": False,
                "error": f"Code review failed: {str(e)}",
                "conversion_id": conversion_id,
                "stage": "ir_based_code_review"
            }

