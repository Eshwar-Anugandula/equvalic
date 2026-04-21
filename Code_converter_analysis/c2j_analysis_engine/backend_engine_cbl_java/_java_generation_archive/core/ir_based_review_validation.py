"""
IR-Based Review Validation

Validates that patched Java files still parse to valid Java IR.
"""

from __future__ import annotations

from typing import Dict, Any, Optional
from pathlib import Path

from core.java_ir_builder import build_java_ir_from_files, JavaParseError


def validate_patched_java_ir(
    patched_java_files: Dict[str, str],
    conversion_id: str
) -> Dict[str, Any]:
    """
    Validate that patched Java files still parse to valid Java IR.
    
    Args:
        patched_java_files: Dictionary mapping file paths to patched Java code
        conversion_id: Conversion ID for traceability
        
    Returns:
        Dictionary with validation results
    """
    if not patched_java_files:
        return {
            "success": True,
            "valid": True,
            "message": "No patched files to validate"
        }
    
    try:
        # Try to parse patched files into Java IR
        ir_program, dep_graph, parse_errors = build_java_ir_from_files(
            patched_java_files,
            conversion_id=conversion_id
        )
        
        # Check for parse errors
        if parse_errors:
            error_count = len(parse_errors)
            return {
                "success": True,
                "valid": False,
                "error_count": error_count,
                "parse_errors": parse_errors[:10],  # Limit to first 10
                "message": f"Patched files have {error_count} parse error(s)"
            }
        
        # Success
        return {
            "success": True,
            "valid": True,
            "classes_found": len(ir_program.data_model.get("classes", [])),
            "methods_found": len(ir_program.control_flow.methods),
            "message": "Patched files parse successfully"
        }
        
    except JavaParseError as e:
        return {
            "success": True,
            "valid": False,
            "parse_error": e.to_dict(),
            "message": f"Parse error: {e.message}"
        }
    except Exception as e:
        return {
            "success": False,
            "valid": False,
            "error": str(e),
            "message": f"Validation failed: {str(e)}"
        }

