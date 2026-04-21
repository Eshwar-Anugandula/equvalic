"""
Java Structural Validation

Main entry point for structural filtering of Java files.
"""

from __future__ import annotations

import json
from typing import Dict, Any, Optional
from pathlib import Path

from core.java_structural_filter import (
    filter_java_structure,
    save_filter_report,
    StructuralFilterReport
)


def validate_java_structure(
    java_files_dir: Path,
    conversion_id: str,
    blueprint_path: Optional[Path] = None,
    output_dir: Optional[Path] = None
) -> Dict[str, Any]:
    """
    Validate Java files for structural issues.
    
    Args:
        java_files_dir: Directory containing Java source files
        conversion_id: Conversion ID for traceability
        blueprint_path: Optional path to blueprint.json for required classes check
        output_dir: Optional output directory (defaults to java_files_dir)
        
    Returns:
        Dictionary with success status, report path, and summary
    """
    from utils.stage_execution import stage_execution, StageStatus
    
    if output_dir is None:
        output_dir = java_files_dir
    
    # Use observability for stage execution
    input_artifacts = [str(java_files_dir)]
    if blueprint_path:
        input_artifacts.append(str(blueprint_path))
    
    with stage_execution(
        stage_name="validate_java_structure",
        output_dir=output_dir,
        conversion_id=conversion_id,
        input_artifacts=input_artifacts,
        metadata={}
    ) as obs:
    
        # Find all Java files
        java_files: Dict[str, str] = {}
        java_file_paths = list(java_files_dir.rglob("*.java"))
        
        if not java_file_paths:
            obs.log_stage_end(
                "validate_java_structure",
                StageStatus.FAILED,
                error=f"No Java files found in {java_files_dir}"
            )
            return {
                "success": False,
                "error": f"No Java files found in {java_files_dir}",
                "conversion_id": conversion_id,
                "stage": "java_structural_validation"
            }
        
        # Read all Java files
        for java_path in java_file_paths:
            try:
                with open(java_path, 'r', encoding='utf-8') as f:
                    source_code = f.read()
                # Use relative path from java_files_dir
                rel_path = java_path.relative_to(java_files_dir)
                java_files[str(rel_path)] = source_code
            except Exception as e:
                obs.log_stage_end(
                    "validate_java_structure",
                    StageStatus.FAILED,
                    error=f"Failed to read Java file {java_path}: {str(e)}"
                )
                return {
                    "success": False,
                    "error": f"Failed to read Java file {java_path}: {str(e)}",
                    "conversion_id": conversion_id,
                    "stage": "java_structural_validation",
                    "file_path": str(java_path)
                }
        
        # Load blueprint if provided
        blueprint = None
        if blueprint_path and blueprint_path.exists():
            try:
                with open(blueprint_path, 'r', encoding='utf-8') as f:
                    blueprint = json.load(f)
            except Exception as e:
                # Log but don't fail - blueprint is optional
                print(f"Warning: Failed to load blueprint from {blueprint_path}: {e}")
        
        # Run structural filter
        try:
            report = filter_java_structure(
                java_files=java_files,
                conversion_id=conversion_id,
                blueprint=blueprint
            )
            
            # Save report using conversion_id-based path
            report_path = obs.get_artifact_path("structural_filter_report.json")
            save_filter_report(report, report_path.parent)
            
            # Log successful completion
            obs.log_stage_end(
                "validate_java_structure",
                StageStatus.COMPLETED,
                output_artifacts=[str(report_path)],
                metadata={
                    "passed": report.passed,
                    "total_issues": report.total_issues,
                    "error_count": report.error_count,
                    "warning_count": report.warning_count
                }
            )
            
            # Return result
            return {
                "success": True,
                "conversion_id": conversion_id,
                "report_path": str(report_path),
                "passed": report.passed,
                "total_issues": report.total_issues,
                "error_count": report.error_count,
                "warning_count": report.warning_count,
                "info_count": report.info_count,
                "summary": report.summary
            }
            
        except Exception as e:
            obs.log_stage_end(
                "validate_java_structure",
                StageStatus.FAILED,
                error=f"Structural validation failed: {str(e)}"
            )
            return {
                "success": False,
                "error": f"Structural validation failed: {str(e)}",
                "conversion_id": conversion_id,
                "stage": "java_structural_validation"
            }

