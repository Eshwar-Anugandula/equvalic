"""
IR LLM-Based Fixer

Uses LLM to fix complex IR differences that require intelligent code generation.
Part of Phase 2: IR Comparison & Fix Strategy.
"""

from __future__ import annotations

import json
import time
from typing import Dict, Any, List, Optional, Tuple
from pathlib import Path

from core.ir_fix_planner import IRFix, FixType
from core.ir_comparison import IRDifference, IRComparisonReport
from core.ir_conversion import IRProgram
from core.java_ir_models import JavaIRProgram
from llm_config import get_llm
from utils.system_logging import log_system_event
from utils.detailed_trace_logging import add_file_to_details


class IRLLMFixer:
    """
    LLM-based fixes for complex IR differences.
    
    Handles fixes that require understanding context and generating code:
    - Missing methods/paragraphs
    - Complex type corrections
    - Statement translation improvements
    - Logic equivalence fixes
    """
    
    def __init__(self, llm_client=None):
        self.llm = get_llm(llm_client=llm_client)
        self.fixes_applied = []
    
    def apply_fix(
        self,
        fix: IRFix,
        java_code: str,
        comparison_report: IRComparisonReport,
        cobol_ir: IRProgram,
        java_ir: JavaIRProgram,
        project_dir: Optional[str] = None,
        project_name: Optional[str] = None
    ) -> Tuple[str, bool]:
        """
        Apply LLM-based fix to Java code.
        
        Args:
            fix: IRFix to apply
            java_code: Current Java code
            comparison_report: Full comparison report for context
            cobol_ir: COBOL IR for reference
            java_ir: Java IR for context
            project_dir: Project directory for logging
            project_name: Project name for logging
            
        Returns:
            (updated_code, success)
        """
        try:
            # Get the specific difference for this fix
            if fix.difference_id >= len(comparison_report.differences):
                return java_code, False
            
            difference = comparison_report.differences[fix.difference_id]
            
            # Build fix prompt
            system_prompt = (
                "You are an expert Java engineer specializing in COBOL-to-Java migrations. "
                "Fix the specific difference while preserving all existing functionality. "
                "Return ONLY the complete updated Java code, no explanations."
            )
            
            user_prompt = self._build_fix_prompt(fix, difference, java_code, cobol_ir, java_ir)
            
            # Save prompt for logging
            prompt_path = None
            if project_dir and project_name:
                debug_dir = Path(project_dir) / "debug"
                debug_dir.mkdir(parents=True, exist_ok=True)
                prompt_path = debug_dir / f"{project_name}_ir_fix_{fix.fix_id}_prompt.txt"
                prompt_path.write_text(f"SYSTEM:\n{system_prompt}\n\nUSER:\n{user_prompt}", encoding="utf-8")
            
            # Log LLM call
            log_system_event(
                component="services.ir_fixer",
                event_type="LLM_FIX_STARTED",
                message=f"LLM fix started for {fix.fix_type.value}",
                metadata={
                    "fix_id": fix.fix_id,
                    "fix_type": fix.fix_type.value,
                    "difference_type": difference.difference_type,
                    "target_element": fix.target_element,
                    "project_name": project_name,
                },
                file_details=[
                    add_file_to_details(str(prompt_path), role="llm_prompt", include_content=True),
                ] if prompt_path else None,
            )
            
            # Call LLM
            from langchain_core.messages import HumanMessage, SystemMessage
            messages = [
                SystemMessage(content=system_prompt),
                HumanMessage(content=user_prompt)
            ]
            
            llm_start_time = time.time()
            response = self.llm.invoke(messages)
            llm_time = time.time() - llm_start_time
            
            fixed_code = response.content if hasattr(response, 'content') else str(response)
            fixed_code = fixed_code.strip()
            
            # Remove code fences if present
            if fixed_code.startswith("```java"):
                fixed_code = fixed_code[7:]
            elif fixed_code.startswith("```"):
                fixed_code = fixed_code[3:]
            if fixed_code.endswith("```"):
                fixed_code = fixed_code[:-3]
            fixed_code = fixed_code.strip()
            
            # Save response for logging
            response_path = None
            if prompt_path:
                response_path = prompt_path.parent / f"{project_name}_ir_fix_{fix.fix_id}_response.txt"
                response_path.write_text(fixed_code, encoding="utf-8")
            
            # Log completion
            log_system_event(
                component="services.ir_fixer",
                event_type="LLM_FIX_COMPLETED",
                message=f"LLM fix completed for {fix.fix_type.value}",
                metadata={
                    "fix_id": fix.fix_id,
                    "fix_type": fix.fix_type.value,
                    "llm_time": round(llm_time, 4),
                    "response_size_chars": len(fixed_code),
                    "project_name": project_name,
                },
                file_details=[
                    add_file_to_details(str(response_path), role="llm_response", include_content=True),
                ] if response_path else None,
            )
            
            self.fixes_applied.append(f"Applied LLM fix for {fix.fix_type.value}: {fix.target_element}")
            return fixed_code, True
        
        except Exception as e:
            log_system_event(
                component="services.ir_fixer",
                event_type="LLM_FIX_FAILED",
                message=f"LLM fix failed for {fix.fix_id}",
                metadata={
                    "fix_id": fix.fix_id,
                    "error": str(e),
                },
                level=30,  # WARNING
            )
            return java_code, False
    
    def _build_fix_prompt(
        self,
        fix: IRFix,
        difference: IRDifference,
        java_code: str,
        cobol_ir: IRProgram,
        java_ir: JavaIRProgram
    ) -> str:
        """Build LLM prompt for fixing a difference"""
        
        prompt_parts = []
        
        # Describe the issue
        prompt_parts.append(f"FIX REQUEST: {difference.message}")
        prompt_parts.append(f"FIX TYPE: {fix.fix_type.value}")
        prompt_parts.append(f"STRATEGY: {fix.strategy}")
        prompt_parts.append("")
        
        # Add difference details
        if difference.details:
            prompt_parts.append("DIFFERENCE DETAILS:")
            prompt_parts.append(json.dumps(difference.details, indent=2))
            prompt_parts.append("")
        
        # Add COBOL context if available
        if difference.cobol_element:
            cobol_context = self._get_cobol_element_context(difference.cobol_element, cobol_ir)
            if cobol_context:
                prompt_parts.append("COBOL SOURCE CONTEXT:")
                prompt_parts.append(cobol_context)
                prompt_parts.append("")
        
        # Add current Java code
        prompt_parts.append("CURRENT JAVA CODE:")
        prompt_parts.append(java_code)
        prompt_parts.append("")
        
        # Add fix instructions based on type
        if fix.fix_type == FixType.REGENERATE:
            prompt_parts.append("INSTRUCTIONS:")
            prompt_parts.append("1. Add the missing method/paragraph from COBOL")
            prompt_parts.append("2. Preserve all existing functionality")
            prompt_parts.append("3. Maintain Java best practices")
            prompt_parts.append("4. Return the complete updated Java code")
        
        elif fix.fix_type == FixType.ADD_ELEMENT:
            if fix.code_patch:
                prompt_parts.append("INSTRUCTIONS:")
                prompt_parts.append(f"1. Add the following field to the appropriate class: {fix.code_patch}")
                prompt_parts.append("2. Place it with other fields (before methods)")
                prompt_parts.append("3. Return the complete updated Java code")
        
        elif fix.fix_type == FixType.CORRECT_MAPPING:
            prompt_parts.append("INSTRUCTIONS:")
            prompt_parts.append(f"1. Change the type of '{fix.target_element}' as specified")
            prompt_parts.append("2. Update all references to use the new type")
            prompt_parts.append("3. Ensure type compatibility throughout the code")
            prompt_parts.append("4. Return the complete updated Java code")
        
        elif fix.fix_type == FixType.IMPROVE_TRANSLATION:
            prompt_parts.append("INSTRUCTIONS:")
            prompt_parts.append("1. Improve the translation to preserve COBOL logic")
            prompt_parts.append("2. Ensure functional equivalence")
            prompt_parts.append("3. Maintain Java best practices")
            prompt_parts.append("4. Return the complete updated Java code")
        
        return "\n".join(prompt_parts)
    
    def _get_cobol_element_context(self, element_name: str, cobol_ir: IRProgram) -> Optional[str]:
        """Get context for COBOL element (paragraph or field)"""
        # Try to find paragraph
        if hasattr(cobol_ir, 'control_flow'):
            for para in getattr(cobol_ir.control_flow, 'paragraphs', []):
                if para.name == element_name or para.name.replace("-", "") == element_name.replace("-", ""):
                    # Return paragraph summary (we don't have full code here)
                    stmt_count = len(para.statements) if hasattr(para, 'statements') else 0
                    return f"COBOL Paragraph: {para.name} ({stmt_count} statements)"
        
        # Try to find field
        for section_attr in ["working_storage", "file_section", "linkage_section"]:
            records = getattr(cobol_ir, section_attr, [])
            for record in records:
                if hasattr(record, 'fields'):
                    for field in record.fields:
                        if (field.name == element_name or 
                            field.name.replace("-", "") == element_name.replace("-", "")):
                            pic = getattr(field, 'pic', '')
                            usage = getattr(field, 'usage', '')
                            return f"COBOL Field: {field.name}, Type: {field.type.value}, PIC: {pic}, USAGE: {usage}"
        
        return None

