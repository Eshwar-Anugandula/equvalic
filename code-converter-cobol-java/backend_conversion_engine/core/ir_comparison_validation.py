"""
IR Comparison Validation

Main entry point for comparing COBOL IR and Java IR.
"""

from __future__ import annotations

from typing import Dict, Any, Optional
from pathlib import Path

from core.ir_comparison import compare_ir, save_comparison_report, IRComparisonReport


def validate_ir_equivalence(
    cobol_ir_path: Path,
    java_ir_path: Path,
    conversion_id: str,
    output_dir: Optional[Path] = None
) -> Dict[str, Any]:
    """
    Compare COBOL IR and Java IR for functional equivalence.
    
    Args:
        cobol_ir_path: Path to COBOL IR JSON file
        java_ir_path: Path to Java IR JSON file
        conversion_id: Conversion ID for traceability
        output_dir: Optional output directory (defaults to java_ir_path parent)
        
    Returns:
        Dictionary with success status, report path, and summary
    """
    from utils.stage_execution import stage_execution, StageStatus
    
    if output_dir is None:
        output_dir = java_ir_path.parent
    
    # Use observability for stage execution
    with stage_execution(
        stage_name="validate_ir_equivalence",
        output_dir=output_dir,
        conversion_id=conversion_id,
        input_artifacts=[str(cobol_ir_path), str(java_ir_path)],
        metadata={}
    ) as obs:
    
        # Check if files exist
        if not cobol_ir_path.exists():
            obs.log_stage_end(
                "validate_ir_equivalence",
                StageStatus.FAILED,
                error=f"COBOL IR file not found: {cobol_ir_path}"
            )
            return {
                "success": False,
                "error": f"COBOL IR file not found: {cobol_ir_path}",
                "conversion_id": conversion_id,
                "stage": "ir_comparison"
            }
        
        if not java_ir_path.exists():
            obs.log_stage_end(
                "validate_ir_equivalence",
                StageStatus.FAILED,
                error=f"Java IR file not found: {java_ir_path}"
            )
            return {
                "success": False,
                "error": f"Java IR file not found: {java_ir_path}",
                "conversion_id": conversion_id,
                "stage": "ir_comparison"
            }
        
        # Run comparison
        try:
            report = compare_ir(
                cobol_ir_path=cobol_ir_path,
                java_ir_path=java_ir_path,
                conversion_id=conversion_id
            )
            
            # Save report using conversion_id-based path
            report_path = obs.get_artifact_path("ir_comparison_diff.json")
            save_comparison_report(report, report_path.parent)
            
            # Log successful completion
            obs.log_stage_end(
                "validate_ir_equivalence",
                StageStatus.COMPLETED,
                output_artifacts=[str(report_path)],
                metadata={
                    "is_ok": report.is_ok,
                    "total_differences": report.total_differences,
                    "critical_count": report.critical_count,
                    "major_count": report.major_count
                }
            )
            
            # Return result
            return {
                "success": True,
                "conversion_id": conversion_id,
                "report_path": str(report_path),
                "is_ok": report.is_ok,
                "total_differences": report.total_differences,
                "critical_count": report.critical_count,
                "major_count": report.major_count,
                "minor_count": report.minor_count,
                "info_count": report.info_count,
                "summary": report.summary
            }
            
        except Exception as e:
            obs.log_stage_end(
                "validate_ir_equivalence",
                StageStatus.FAILED,
                error=f"IR comparison failed: {str(e)}"
            )
            return {
                "success": False,
                "error": f"IR comparison failed: {str(e)}",
                "conversion_id": conversion_id,
                "stage": "ir_comparison"
            }

