"""
IR Rule-Based Fixer

Deterministic fixes for common IR differences using rules.
Part of Phase 2: IR Comparison & Fix Strategy.
"""

from __future__ import annotations

import re
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass

from core.ir_fix_planner import IRFix, FixType
from core.ir_conversion import IRProgram, IRField, IRRecord
from core.java_ir_models import JavaIRProgram, JavaIRClass, JavaIRField


class IRRuleBasedFixer:
    """
    Rule-based fixes for common IR differences.
    
    Handles deterministic fixes that don't require LLM:
    - Adding missing fields
    - Type corrections (simple cases)
    - Name transformations
    """
    
    def __init__(self):
        self.fixes_applied = []
    
    def can_fix(self, fix: IRFix) -> bool:
        """
        Check if this fix can be handled by rule-based fixer.
        
        Returns True if fix doesn't require LLM assistance.
        """
        return not fix.requires_llm and fix.fix_type in [
            FixType.ADD_ELEMENT,
            FixType.CORRECT_MAPPING
        ]
    
    def apply_fix(
        self,
        fix: IRFix,
        java_code: str,
        cobol_ir: IRProgram,
        java_ir: JavaIRProgram
    ) -> Tuple[str, bool]:
        """
        Apply a rule-based fix to Java code.
        
        Args:
            fix: IRFix to apply
            java_code: Current Java code
            cobol_ir: COBOL IR for reference
            java_ir: Java IR for context
            
        Returns:
            (updated_code, success)
        """
        try:
            if fix.fix_type == FixType.ADD_ELEMENT:
                # Add missing field/method
                return self._add_missing_element(fix, java_code, cobol_ir, java_ir)
            
            elif fix.fix_type == FixType.CORRECT_MAPPING:
                # Fix type mapping
                return self._correct_type_mapping(fix, java_code, cobol_ir, java_ir)
            
            else:
                return java_code, False
        
        except Exception as e:
            # If rule-based fix fails, return original code
            return java_code, False
    
    def _add_missing_element(
        self,
        fix: IRFix,
        java_code: str,
        cobol_ir: IRProgram,
        java_ir: JavaIRProgram
    ) -> Tuple[str, bool]:
        """Add missing field or method to Java code"""
        target_element = fix.target_element
        cobol_source = fix.cobol_source_element
        
        # Determine if it's a field or method based on difference type
        if "FIELD" in fix.metadata.get("difference_type", ""):
            return self._add_missing_field(fix, java_code, cobol_ir, java_ir)
        elif "METHOD" in fix.metadata.get("difference_type", "") or "PARAGRAPH" in fix.metadata.get("difference_type", ""):
            # Methods require LLM, so skip
            return java_code, False
        else:
            return java_code, False
    
    def _add_missing_field(
        self,
        fix: IRFix,
        java_code: str,
        cobol_ir: IRProgram,
        java_ir: JavaIRProgram
    ) -> Tuple[str, bool]:
        """Add missing field to Java class"""
        field_name = fix.target_element or fix.cobol_source_element or "unknown"
        java_field_name = self._to_camel_case(field_name)
        
        # Find COBOL field in IR
        cobol_field = self._find_field_in_ir(cobol_ir, field_name)
        
        if not cobol_field:
            return java_code, False
        
        # Determine Java type
        java_type = self._map_cobol_type_to_java(
            cobol_field.type,
            getattr(cobol_field, 'usage', None)
        )
        
        # Determine which Java class to add field to
        target_class = self._find_target_class(java_code, java_ir, fix)
        
        if not target_class:
            return java_code, False
        
        # Generate field declaration
        field_declaration = f"    private {java_type} {java_field_name};"
        
        # Find insertion point in class (after other fields, before methods)
        insertion_point = self._find_field_insertion_point(java_code, target_class)
        
        if insertion_point == -1:
            return java_code, False
        
        # Insert field
        updated_code = (
            java_code[:insertion_point] +
            field_declaration + "\n" +
            java_code[insertion_point:]
        )
        
        self.fixes_applied.append(f"Added field {java_field_name} to class {target_class}")
        return updated_code, True
    
    def _correct_type_mapping(
        self,
        fix: IRFix,
        java_code: str,
        cobol_ir: IRProgram,
        java_ir: JavaIRProgram
    ) -> Tuple[str, bool]:
        """Correct type mapping in Java code"""
        field_name = fix.target_element or fix.cobol_source_element or "unknown"
        java_field_name = self._to_camel_case(field_name)
        
        # Get expected type from fix details
        details = fix.metadata.get("details", {})
        expected_type = self._get_expected_java_type(details)
        current_type = details.get("java_type", "")
        
        if not expected_type or expected_type == current_type:
            return java_code, False
        
        # Find field declaration in Java code
        # Pattern: private/public/protected Type fieldName;
        pattern = rf'(private|public|protected)\s+{re.escape(current_type)}\s+{re.escape(java_field_name)}\s*;'
        
        replacement = rf'\1 {expected_type} {java_field_name};'
        
        if re.search(pattern, java_code):
            updated_code = re.sub(pattern, replacement, java_code)
            self.fixes_applied.append(f"Changed type of {java_field_name} from {current_type} to {expected_type}")
            return updated_code, True
        
        return java_code, False
    
    def _find_field_in_ir(self, cobol_ir: IRProgram, field_name: str) -> Optional[IRField]:
        """Find field in COBOL IR"""
        # Check all sections
        for section_attr in ["working_storage", "file_section", "linkage_section", "local_storage"]:
            records = getattr(cobol_ir, section_attr, [])
            for record in records:
                if hasattr(record, 'fields'):
                    for field in record.fields:
                        if (field.name == field_name or 
                            field.name.replace("-", "") == field_name.replace("-", "")):
                            return field
        return None
    
    def _find_target_class(self, java_code: str, java_ir: JavaIRProgram, fix: IRFix) -> Optional[str]:
        """Find target Java class name for adding element"""
        # Use main class if available
        if java_ir.data_model.get("classes"):
            return java_ir.data_model["classes"][0].name if java_ir.data_model["classes"] else None
        
        # Try to find class name from code
        class_match = re.search(r'public\s+class\s+(\w+)', java_code)
        if class_match:
            return class_match.group(1)
        
        return java_ir.program_name if hasattr(java_ir, 'program_name') else None
    
    def _find_field_insertion_point(self, java_code: str, class_name: str) -> int:
        """Find where to insert field in Java class (after fields, before methods)"""
        # Find class declaration
        class_pattern = rf'public\s+class\s+{re.escape(class_name)}[^{{]*{{'
        class_match = re.search(class_pattern, java_code)
        
        if not class_match:
            return -1
        
        class_start = class_match.end()
        
        # Find first method (starts with public/private/protected and ends with {)
        method_pattern = r'(public|private|protected)\s+(static\s+)?[\w<>\[\]]+\s+\w+\s*\([^)]*\)\s*{'
        method_match = re.search(method_pattern, java_code[class_start:])
        
        if method_match:
            # Insert before first method
            return class_start + method_match.start()
        else:
            # Find closing brace of class
            brace_pos = java_code.find('}', class_start)
            if brace_pos != -1:
                return brace_pos
            else:
                # Fallback: after class opening
                return class_start
    
    def _map_cobol_type_to_java(self, cobol_type: Any, usage: Optional[str] = None) -> str:
        """Map COBOL type to Java type"""
        type_map = {
            "STRING": "String",
            "INTEGER": "int",
            "DECIMAL": "BigDecimal",
            "BOOLEAN": "boolean",
            "DATE": "LocalDate",
            "TIME": "LocalTime",
            "DATETIME": "LocalDateTime",
            "BINARY": "byte[]"
        }
        
        # Check usage clause
        if usage:
            usage_upper = str(usage).upper()
            if "COMP-3" in usage_upper:
                return "BigDecimal"
            elif usage_upper == "COMP" and "COMP-1" not in usage_upper and "COMP-2" not in usage_upper:
                return "int"
            elif "COMP-1" in usage_upper:
                return "float"
            elif "COMP-2" in usage_upper:
                return "double"
        
        # Map by type
        if hasattr(cobol_type, 'value'):
            return type_map.get(cobol_type.value, "Object")
        elif isinstance(cobol_type, str):
            return type_map.get(cobol_type, "Object")
        else:
            return "Object"
    
    def _get_expected_java_type(self, details: Dict[str, Any]) -> Optional[str]:
        """Get expected Java type from details"""
        cobol_type = details.get("cobol_type")
        cobol_usage = details.get("cobol_usage")
        
        return self._map_cobol_type_to_java(cobol_type, cobol_usage)
    
    def _to_camel_case(self, name: str) -> str:
        """Convert COBOL name to Java camelCase"""
        parts = name.split("-")
        if not parts:
            return name
        
        result = parts[0].lower()
        for part in parts[1:]:
            if part:
                result += part.capitalize()
        
        return result

