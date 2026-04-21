"""
IR-Based Refinement Service

Refines Java code based on IR comparison between COBOL IR and Java IR.
Part of Phase 2: IR Comparison & Fix Strategy.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Dict, Any, Optional, List, Tuple

from core.ir_comparison import IRComparator, IRComparisonReport
from core.ir_fix_planner import IRFixPlanner, IRFixPlan
from core.ir_difference_fixer import IRDifferenceFixer
from core.ir_conversion import IRProgram, CobolIrBuilder
from core.ir_builder_factory import IRBuilderFactory
from core.java_ir_models import JavaIRProgram
from core.java_ir_builder import build_java_ir_from_files
from utils.system_logging import log_system_event
from utils.project_logging import log_project_event
from llm_config import get_llm


class IRBasedRefinementService:
    """
    Refines Java code based on IR comparison differences.
    
    Process:
    1. Build COBOL IR from COBOL AST or code
    2. Build Java IR from Java code
    3. Compare IRs to find differences
    4. Generate fix plan
    5. Apply fixes (rule-based + LLM)
    6. Return refined code
    """
    
    def __init__(self, llm_client=None):
        self.llm_client = get_llm(llm_client=llm_client)
        self.comparator = IRComparator()
        self.fix_planner = IRFixPlanner()
        self.fix_applier = IRDifferenceFixer(llm_client=self.llm_client)
    
    def refine_based_on_ir(
        self,
        cobol_code: str,
        cobol_ast: Optional[Dict[str, Any]],
        java_code: str,
        project_dir: str,
        project_name: str,
        conversion_id: Optional[str] = None,
        max_iterations: int = 3
    ) -> Dict[str, Any]:
        """
        Refine Java code based on IR comparison.
        
        Args:
            cobol_code: Original COBOL source code
            cobol_ast: Optional COBOL AST (if available)
            java_code: Current Java code to refine
            project_dir: Project directory
            project_name: Project name
            conversion_id: Conversion ID for traceability
            max_iterations: Maximum fix iterations
            
        Returns:
            Dictionary with:
            - success: bool
            - refined_code: str
            - comparison_report: IRComparisonReport
            - fix_plan: IRFixPlan
            - fixes_applied: List[Dict]
            - fixes_failed: List[Dict]
        """
        start_time = time.time()
        
        if not conversion_id:
            conversion_id = f"ir_refine_{project_name}_{int(time.time())}"
        
        log_system_event(
            component="services.ir_refinement",
            event_type="IR_REFINEMENT_STARTED",
            message="Starting IR-based refinement",
            metadata={
                "project_name": project_name,
                "conversion_id": conversion_id,
                "java_code_size": len(java_code),
            },
        )
        
        try:
            # Step 1: Build COBOL IR
            log_system_event(
                component="services.ir_refinement",
                event_type="IR_BUILD_STARTED",
                message="Building COBOL IR",
            )
            
            cobol_ir = self._build_cobol_ir(cobol_ast, cobol_code, project_dir, project_name)
            
            if not cobol_ir:
                return {
                    "success": False,
                    "error": "Failed to build COBOL IR",
                    "refined_code": java_code
                }
            
            log_system_event(
                component="services.ir_refinement",
                event_type="IR_BUILD_COMPLETED",
                message="COBOL IR built successfully",
                metadata={
                    "program_name": cobol_ir.program_name,
                    "records_count": len(getattr(cobol_ir, 'data_model', {}).get('records', [])),
                },
            )
            
            # Step 2: Build Java IR
            log_system_event(
                component="services.ir_refinement",
                event_type="IR_BUILD_STARTED",
                message="Building Java IR",
            )
            
            java_ir = self._build_java_ir(java_code, project_name)
            
            if not java_ir:
                return {
                    "success": False,
                    "error": "Failed to build Java IR",
                    "refined_code": java_code
                }
            
            log_system_event(
                component="services.ir_refinement",
                event_type="IR_BUILD_COMPLETED",
                message="Java IR built successfully",
                metadata={
                    "program_name": java_ir.program_name,
                    "classes_count": len(java_ir.data_model.get("classes", [])),
                },
            )
            
            # Step 3: Compare IRs
            log_system_event(
                component="services.ir_refinement",
                event_type="IR_COMPARISON_STARTED",
                message="Comparing COBOL IR and Java IR",
            )
            
            comparison_report = self.comparator.compare(cobol_ir, java_ir, conversion_id)
            
            log_system_event(
                component="services.ir_refinement",
                event_type="IR_COMPARISON_COMPLETED",
                message="IR comparison completed",
                metadata={
                    "total_differences": comparison_report.total_differences,
                    "critical_count": comparison_report.critical_count,
                    "major_count": comparison_report.major_count,
                    "is_ok": comparison_report.is_ok,
                },
            )
            
            # Step 4: Generate fix plan
            fix_plan = self.fix_planner.generate_plan(comparison_report, cobol_ir, java_ir)
            
            log_system_event(
                component="services.ir_refinement",
                event_type="FIX_PLAN_GENERATED",
                message="Fix plan generated",
                metadata={
                    "total_fixes": fix_plan.total_fixes,
                    "estimated_effort": fix_plan.estimated_total_effort,
                },
            )
            
            # Step 5: Apply fixes
            fix_result = self.fix_applier.apply_fixes(
                fix_plan=fix_plan,
                java_code=java_code,
                comparison_report=comparison_report,
                cobol_ir=cobol_ir,
                java_ir=java_ir,
                project_dir=project_dir,
                project_name=project_name,
                max_iterations=max_iterations
            )
            
            processing_time = time.time() - start_time
            
            # Save comparison report and fix plan
            output_dir = Path(project_dir) / "ir_refinement"
            output_dir.mkdir(parents=True, exist_ok=True)
            
            comparison_report_path = output_dir / f"{project_name}_ir_comparison.json"
            fix_plan_path = output_dir / f"{project_name}_fix_plan.json"
            
            # Save comparison report
            from core.ir_comparison import save_comparison_report
            save_comparison_report(comparison_report, output_dir)
            
            # Save fix plan
            fix_plan_dict = {
                "total_fixes": fix_plan.total_fixes,
                "priority_order": fix_plan.priority_order,
                "estimated_total_effort": fix_plan.estimated_total_effort,
                "fixes": [
                    {
                        "fix_id": f.fix_id,
                        "fix_type": f.fix_type.value,
                        "target_element": f.target_element,
                        "strategy": f.strategy,
                        "priority": f.priority,
                        "estimated_effort": f.estimated_effort,
                        "requires_llm": f.requires_llm,
                    }
                    for f in fix_plan.fixes
                ],
                "metadata": fix_plan.metadata
            }
            
            with open(fix_plan_path, 'w', encoding='utf-8') as f:
                json.dump(fix_plan_dict, f, indent=2, ensure_ascii=False)
            
            log_system_event(
                component="services.ir_refinement",
                event_type="IR_REFINEMENT_COMPLETED",
                message="IR-based refinement completed",
                metadata={
                    "success": fix_result["success"],
                    "fixes_applied": len(fix_result.get("fixes_applied", [])),
                    "fixes_failed": len(fix_result.get("fixes_failed", [])),
                    "iterations": fix_result.get("iterations", 0),
                    "processing_time": round(processing_time, 4),
                    "comparison_report_path": str(comparison_report_path),
                    "fix_plan_path": str(fix_plan_path),
                },
            )
            
            return {
                "success": fix_result["success"],
                "refined_code": fix_result["fixed_code"],
                "comparison_report": comparison_report,
                "fix_plan": fix_plan,
                "fixes_applied": fix_result.get("fixes_applied", []),
                "fixes_failed": fix_result.get("fixes_failed", []),
                "iterations": fix_result.get("iterations", 0),
                "processing_time": processing_time,
                "comparison_report_path": str(comparison_report_path),
                "fix_plan_path": str(fix_plan_path),
            }
        
        except Exception as e:
            processing_time = time.time() - start_time
            log_system_event(
                component="services.ir_refinement",
                event_type="IR_REFINEMENT_FAILED",
                message="IR-based refinement failed",
                metadata={
                    "error": str(e),
                    "processing_time": round(processing_time, 4),
                },
                level=40,  # ERROR
            )
            return {
                "success": False,
                "error": str(e),
                "refined_code": java_code
            }
    
    def _build_cobol_ir(
        self,
        cobol_ast: Optional[Dict[str, Any]],
        cobol_code: str,
        project_dir: str,
        project_name: str
    ) -> Optional[IRProgram]:
        """Build COBOL IR from AST or code"""
        try:
            if cobol_ast:
                # Build from AST using appropriate IR builder
                # The factory will automatically select AntlrIrBuilder or CobolIrBuilder
                # based on the AST structure and parser metadata
                ir_program, _ = IRBuilderFactory.build_ir(cobol_ast)
                return ir_program
            else:
                # Would need to parse COBOL code first
                # For now, return None if AST not available
                # TODO: Add COBOL parsing capability here
                log_system_event(
                    component="services.ir_refinement",
                    event_type="IR_BUILD_WARNING",
                    message="COBOL AST not available, cannot build COBOL IR",
                    metadata={"project_name": project_name},
                    level=30,  # WARNING
                )
                return None
        except Exception as e:
            log_system_event(
                component="services.ir_refinement",
                event_type="IR_BUILD_ERROR",
                message="Failed to build COBOL IR",
                metadata={"error": str(e)},
                level=40,  # ERROR
            )
            return None
    
    def _build_java_ir(self, java_code: str, project_name: str) -> Optional[JavaIRProgram]:
        """Build Java IR from Java code"""
        try:
            # Create temporary file mapping
            java_files = {
                f"{project_name}.java": java_code
            }
            
            ir_program, _, errors = build_java_ir_from_files(
                java_files=java_files,
                conversion_id=f"ir_refine_{project_name}"
            )
            
            if errors:
                log_system_event(
                    component="services.ir_refinement",
                    event_type="IR_BUILD_WARNING",
                    message="Java IR build had parse errors",
                    metadata={
                        "error_count": len(errors),
                        "errors": errors[:3]  # First 3 errors
                    },
                    level=30,  # WARNING
                )
            
            return ir_program
        
        except Exception as e:
            log_system_event(
                component="services.ir_refinement",
                event_type="IR_BUILD_ERROR",
                message="Failed to build Java IR",
                metadata={"error": str(e)},
                level=40,  # ERROR
            )
            return None

