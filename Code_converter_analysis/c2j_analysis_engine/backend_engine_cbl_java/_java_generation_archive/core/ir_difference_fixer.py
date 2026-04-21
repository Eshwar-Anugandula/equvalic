"""
IR Difference Fixer - Orchestrator

Orchestrates rule-based and LLM-based fixes to apply IR differences.
Part of Phase 2: IR Comparison & Fix Strategy.
"""

from __future__ import annotations

import json
from typing import Dict, Any, List, Optional, Tuple
from pathlib import Path

from core.ir_fix_planner import IRFixPlan, IRFix
from core.ir_comparison import IRComparisonReport, IRComparator
from core.ir_conversion import IRProgram
from core.java_ir_models import JavaIRProgram
from core.ir_rule_based_fixer import IRRuleBasedFixer
from core.ir_llm_fixer import IRLLMFixer
from utils.system_logging import log_system_event


class IRDifferenceFixer:
    """
    Orchestrates application of fixes based on IR differences.
    
    Uses rule-based fixes for simple cases and LLM fixes for complex cases.
    """
    
    def __init__(self, llm_client=None):
        self.rule_fixer = IRRuleBasedFixer()
        self.llm_fixer = IRLLMFixer(llm_client=llm_client)
        self.fixes_applied = []
        self.fixes_failed = []
    
    def apply_fixes(
        self,
        fix_plan: IRFixPlan,
        java_code: str,
        comparison_report: IRComparisonReport,
        cobol_ir: IRProgram,
        java_ir: JavaIRProgram,
        project_dir: Optional[str] = None,
        project_name: Optional[str] = None,
        max_iterations: int = 5,
        rule_based_iterations: int = 3,
        llm_based_iterations: int = 2
    ) -> Dict[str, Any]:
        """
        Apply fixes from fix plan to Java code.
        
        Args:
            fix_plan: IRFixPlan with prioritized fixes
            java_code: Current Java code
            comparison_report: IR comparison report
            cobol_ir: COBOL IR for reference
            java_ir: Java IR for context
            project_dir: Project directory for logging
            project_name: Project name for logging
            max_iterations: Maximum number of fix iterations (total)
            rule_based_iterations: Maximum iterations for rule-based fixes (default: 3)
            llm_based_iterations: Maximum iterations for LLM-based fixes (default: 2)
            
        Returns:
            Dictionary with:
            - success: bool
            - fixed_code: str (updated Java code)
            - fixes_applied: List[str] (descriptions)
            - fixes_failed: List[str] (descriptions)
            - iteration: int (number of iterations)
        """
        current_code = java_code
        iteration = 0
        rule_based_iteration = 0
        llm_based_iteration = 0
        
        # Group fixes: rule-based first, then LLM
        rule_based_fixes = [f for f in fix_plan.fixes if self.rule_fixer.can_fix(f)]
        llm_fixes = [f for f in fix_plan.fixes if f.requires_llm]
        
        log_system_event(
            component="services.ir_fixer",
            event_type="IR_FIX_STARTED",
            message="Starting IR-based fix application",
            metadata={
                "total_fixes": len(fix_plan.fixes),
                "rule_based_count": len(rule_based_fixes),
                "llm_based_count": len(llm_fixes),
                "max_iterations": max_iterations,
                "rule_based_iterations": rule_based_iterations,
                "llm_based_iterations": llm_based_iterations,
                "project_name": project_name,
            },
        )
        
        # Apply rule-based fixes first (deterministic, fast)
        for fix in rule_based_fixes:
            if iteration >= max_iterations or rule_based_iteration >= rule_based_iterations:
                break
            
            try:
                updated_code, success = self.rule_fixer.apply_fix(
                    fix, current_code, cobol_ir, java_ir
                )
                
                if success:
                    current_code = updated_code
                    self.fixes_applied.append({
                        "fix_id": fix.fix_id,
                        "type": "rule_based",
                        "description": fix.strategy
                    })
                    log_system_event(
                        component="services.ir_fixer",
                        event_type="IR_FIX_APPLIED",
                        message=f"Rule-based fix applied: {fix.fix_id}",
                        metadata={
                            "fix_id": fix.fix_id,
                            "fix_type": fix.fix_type.value,
                            "target": fix.target_element,
                        },
                    )
                else:
                    self.fixes_failed.append({
                        "fix_id": fix.fix_id,
                        "type": "rule_based",
                        "reason": "Rule-based fixer could not apply fix"
                    })
            
            except Exception as e:
                self.fixes_failed.append({
                    "fix_id": fix.fix_id,
                    "type": "rule_based",
                    "reason": str(e)
                })
            
            iteration += 1
            rule_based_iteration += 1
        
        # Apply LLM fixes (may need multiple passes for complex fixes)
        for fix in llm_fixes:
            if iteration >= max_iterations or llm_based_iteration >= llm_based_iterations:
                break
            
            try:
                updated_code, success = self.llm_fixer.apply_fix(
                    fix, current_code, comparison_report, cobol_ir, java_ir,
                    project_dir=project_dir,
                    project_name=project_name
                )
                
                if success and updated_code != current_code:
                    current_code = updated_code
                    self.fixes_applied.append({
                        "fix_id": fix.fix_id,
                        "type": "llm_based",
                        "description": fix.strategy
                    })
                    log_system_event(
                        component="services.ir_fixer",
                        event_type="IR_FIX_APPLIED",
                        message=f"LLM-based fix applied: {fix.fix_id}",
                        metadata={
                            "fix_id": fix.fix_id,
                            "fix_type": fix.fix_type.value,
                            "target": fix.target_element,
                        },
                    )
                else:
                    self.fixes_failed.append({
                        "fix_id": fix.fix_id,
                        "type": "llm_based",
                        "reason": "LLM fix did not produce valid code or failed"
                    })
            
            except Exception as e:
                self.fixes_failed.append({
                    "fix_id": fix.fix_id,
                    "type": "llm_based",
                    "reason": str(e)
                })
            
            iteration += 1
            llm_based_iteration += 1
        
        log_system_event(
            component="services.ir_fixer",
            event_type="IR_FIX_COMPLETED",
            message="IR-based fix application completed",
            metadata={
                "fixes_applied_count": len(self.fixes_applied),
                "fixes_failed_count": len(self.fixes_failed),
                "total_iterations": iteration,
                "rule_based_iterations": rule_based_iteration,
                "llm_based_iterations": llm_based_iteration,
                "project_name": project_name,
            },
        )
        
        return {
            "success": len(self.fixes_applied) > 0,
            "fixed_code": current_code,
            "fixes_applied": self.fixes_applied,
            "fixes_failed": self.fixes_failed,
            "iterations": iteration,
            "rule_based_iterations": rule_based_iteration,
            "llm_based_iterations": llm_based_iteration,
            "original_code_length": len(java_code),
            "fixed_code_length": len(current_code),
        }

