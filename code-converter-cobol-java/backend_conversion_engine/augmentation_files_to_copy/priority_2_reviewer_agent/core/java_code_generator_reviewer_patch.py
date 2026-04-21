"""
Patch for JavaCodeGenerator to integrate Reviewer Agent (Gate B.2)

This module provides the integration patch that adds Reviewer Agent validation
between LLM method generation (Gate B.1) and compilation validation (Gate C).

Usage:
    from core.java_code_generator_reviewer_patch import patch_java_code_generator
    
    # Apply patch to enable Reviewer Agent
    patch_java_code_generator(enable_validation=True)
"""

import sys
from pathlib import Path
from typing import Dict, Any, Optional
import re

# Import the integration module
from core.reviewer_agent_integration import get_reviewer_agent_integration


def patch_java_code_generator(
    enable_validation: bool = True,
    enable_correction_cycles: bool = True,  # ← ENABLED BY DEFAULT
    max_concurrent_validations: int = 4,
    validation_timeout_seconds: int = 30,
    max_correction_iterations: int = 5,     # ← NEW: Up to 5 iterations
    correction_timeout_seconds: int = 120   # ← NEW: 2 minutes for corrections
):
    """
    Patch the JavaCodeGenerator to integrate Reviewer Agent validation.
    
    This function monkey-patches the _fill_method_bodies method to add
    Reviewer Agent validation after LLM generation.
    
    Args:
        enable_validation: Whether to enable reviewer agent validation
        enable_correction_cycles: Whether to enable multi-pass correction
        max_concurrent_validations: Maximum concurrent method validations
        validation_timeout_seconds: Timeout for each validation
        max_correction_iterations: Maximum correction iterations (default: 5)
        correction_timeout_seconds: Timeout for entire correction cycle (default: 120s)
    """
    try:
        from core.java_code_generator import JavaCodeGenerator
        
        # Get the integration instance
        integration = get_reviewer_agent_integration(
            enable_validation=enable_validation,
            enable_correction_cycles=enable_correction_cycles,
            max_concurrent_validations=max_concurrent_validations,
            validation_timeout_seconds=validation_timeout_seconds,
            max_correction_iterations=max_correction_iterations,
            correction_timeout_seconds=correction_timeout_seconds
        )
        
        # Store original method
        original_fill_method_bodies = JavaCodeGenerator._fill_method_bodies
        
        def patched_fill_method_bodies(
            self,
            template_code: str,
            file_path: str,
            ir_program: Dict[str, Any],
            blueprint: Dict[str, Any],
            program_summary: Dict[str, Any],
            conversion_id: Optional[str],
            templates: Dict[str, str] = None
        ) -> str:
            """
            Patched version of _fill_method_bodies with Reviewer Agent integration.
            
            Flow:
            1. Call original LLM method generation (Gate B.1)
            2. Apply Reviewer Agent validation (Gate B.2) ← NEW
            3. Return validated code for Gate C
            """
            # Step 1: Call original LLM generation
            filled_code = original_fill_method_bodies(
                self,
                template_code,
                file_path,
                ir_program,
                blueprint,
                program_summary,
                conversion_id,
                templates
            )
            
            # Step 2: Apply Reviewer Agent validation (Gate B.2)
            if integration.enable_validation:
                print(f"\n[GATE B.2] Reviewer Agent validation for {file_path}")
                
                try:
                    # Extract variable registry from blueprint
                    variable_registry = _extract_variable_registry(blueprint, ir_program)
                    
                    if integration.enable_correction_cycles:
                        # Use correction cycles for automatic improvement
                        print(f"[GATE B.2] Starting correction cycles (max {max_correction_iterations} iterations)")
                        
                        correction_result = integration.validate_method_with_correction(
                            file_path=file_path,
                            java_code=filled_code,
                            ir_program=ir_program,
                            blueprint=blueprint,
                            variable_registry=variable_registry
                        )
                        
                        # Report correction cycle results
                        if correction_result["status"] == "completed":
                            print(f"[GATE B.2] ✅ Method corrected successfully after {correction_result['iteration_count']} iterations")
                            filled_code = correction_result.get("corrected_method_body", filled_code)
                        elif correction_result["status"] == "escalated":
                            print(f"[GATE B.2] ⚠️  Method escalated to manual review: {correction_result.get('escalation_reason', 'Unknown')}")
                            # Continue with original code but log the escalation
                        else:
                            print(f"[GATE B.2] ❌ Correction cycle failed: {correction_result.get('escalation_reason', 'Unknown')}")
                    
                    else:
                        # Standard validation without correction cycles
                        validation_result = integration.validate_file(
                            file_path=file_path,
                            java_code=filled_code,
                            ir_program=ir_program,
                            blueprint=blueprint,
                            variable_registry=variable_registry
                        )
                        
                        # Report validation results
                        if validation_result["is_valid"]:
                            print(f"[GATE B.2] ✅ Validation passed for {file_path}")
                        else:
                            print(f"[GATE B.2] ⚠️  Validation issues found for {file_path}:")
                            for issue in validation_result["issues"]:
                                # ValidationIssue is a dataclass, access attributes not dict keys
                                issue_type = getattr(issue, "issue_type", "unknown")
                                severity = getattr(issue, "severity", "warning")
                                description = getattr(issue, "description", "")
                                suggested_fix = getattr(issue, "suggested_fix", "")
                                print(f"  - [{severity.upper()}] {issue_type}: {description}")
                                if suggested_fix:
                                    print(f"    Fix: {suggested_fix}")
                            
                            # Log metrics
                            metrics = validation_result.get("metrics", {})
                            print(f"[GATE B.2] Metrics: {metrics.get('issues_found', 0)} issues in {metrics.get('method_count', 0)} methods")
                        
                        # Use validated code (could include corrections in future)
                        filled_code = validation_result.get("validated_code", filled_code)
                    
                except Exception as e:
                    print(f"[GATE B.2] ⚠️  Validation error for {file_path}: {e}")
                    # Continue with original code if validation fails
                    import traceback
                    traceback.print_exc()
            
            return filled_code
        
        # Apply the patch
        JavaCodeGenerator._fill_method_bodies = patched_fill_method_bodies
        
        print("[INFO] JavaCodeGenerator patched with Reviewer Agent integration")
        print(f"[INFO] Reviewer Agent validation: {'ENABLED' if enable_validation else 'DISABLED'}")
        print(f"[INFO] Correction cycles: {'ENABLED' if enable_correction_cycles else 'DISABLED'}")
        if enable_correction_cycles:
            print(f"[INFO] Max correction iterations: {max_correction_iterations}")
            print(f"[INFO] Correction timeout: {correction_timeout_seconds}s")
        
        return True
        
    except Exception as e:
        print(f"[ERROR] Failed to patch JavaCodeGenerator: {e}")
        import traceback
        traceback.print_exc()
        return False


def _extract_variable_registry(
    blueprint: Dict[str, Any],
    ir_program: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Extract variable registry from blueprint and IR program.
    
    The variable registry maps field names to their types and metadata.
    
    Args:
        blueprint: Blueprint containing entity definitions
        ir_program: COBOL IR program data
    
    Returns:
        Variable registry dictionary
    """
    registry = {}
    
    # Extract from blueprint entities
    entities = blueprint.get("entities", [])
    for entity in entities:
        entity_name = entity.get("name", "")
        fields = entity.get("fields", [])
        
        for field in fields:
            field_name = field.get("name", "")
            field_type = field.get("type", "String")
            cobol_name = field.get("cobol_name", field_name)
            
            registry[field_name] = {
                "type": field_type,
                "cobol_name": cobol_name,
                "entity": entity_name,
                "java_type": _map_to_java_type(field_type),
                "is_flag": field.get("cobol_flag", False) or "FLAG" in field_name.upper()
            }
    
    # Extract from IR program working storage
    working_storage = ir_program.get("working_storage", {})
    for var_name, var_data in working_storage.items():
        if var_name not in registry:
            registry[var_name] = {
                "type": var_data.get("type", "String"),
                "cobol_name": var_name,
                "entity": "WorkingStorage",
                "java_type": _map_to_java_type(var_data.get("type", "String")),
                "is_flag": var_data.get("is_flag", False)
            }
    
    return registry


def _map_to_java_type(cobol_type: str) -> str:
    """
    Map COBOL type to Java type.
    
    Args:
        cobol_type: COBOL type string
    
    Returns:
        Java type string
    """
    type_mapping = {
        "PIC X": "String",
        "PIC 9": "BigDecimal",
        "PIC S9": "BigDecimal",
        "COMP": "Integer",
        "COMP-3": "BigDecimal",
        "String": "String",
        "Integer": "Integer",
        "BigDecimal": "BigDecimal",
        "Boolean": "String",  # COBOL flags are String in Java
        "boolean": "String"   # COBOL flags are String in Java
    }
    
    return type_mapping.get(cobol_type, "String")


# Auto-patch on import (optional - can be disabled)
AUTO_PATCH_ON_IMPORT = False

if AUTO_PATCH_ON_IMPORT:
    print("[INFO] Auto-patching JavaCodeGenerator with Reviewer Agent...")
    patch_java_code_generator(enable_validation=True)
