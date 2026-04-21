"""
IR Fix Planner

Generates fix plans from IR differences with priorities and strategies.
Part of Phase 2: IR Comparison & Fix Strategy.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional
from enum import Enum

from core.ir_comparison import IRDifference, DifferenceSeverity, RootCauseModule
from core.ir_conversion import IRProgram, IRField, IRParagraph
from core.java_ir_models import JavaIRProgram, JavaIRClass


class FixType(str, Enum):
    """Types of fixes"""
    REGENERATE = "REGENERATE"  # Regenerate missing element from COBOL IR
    UPDATE_PARSER = "UPDATE_PARSER"  # Improve Java IR parser
    CORRECT_MAPPING = "CORRECT_MAPPING"  # Fix type/name mapping
    PRESERVE_STRUCTURE = "PRESERVE_STRUCTURE"  # Preserve hierarchical structure
    IMPROVE_TRANSLATION = "IMPROVE_TRANSLATION"  # Better statement translation
    ADD_ELEMENT = "ADD_ELEMENT"  # Add missing element to Java code
    UPDATE_ELEMENT = "UPDATE_ELEMENT"  # Update existing element
    REMOVE_ELEMENT = "REMOVE_ELEMENT"  # Remove extra element (rare)


@dataclass
class IRFix:
    """Individual fix to apply"""
    
    fix_id: str  # Unique identifier
    difference_id: int  # Index of IRDifference in report
    fix_type: FixType
    target_element: str  # Java element to fix (class, method, field)
    cobol_source_element: Optional[str] = None  # COBOL source element
    strategy: str = ""  # Human-readable strategy description
    priority: int = 0  # Lower number = higher priority (0 = critical)
    estimated_effort: int = 1  # Effort score (1=easy, 5=complex)
    code_patch: Optional[str] = None  # Suggested code change
    requires_llm: bool = False  # True if needs LLM assistance
    dependencies: List[str] = field(default_factory=list)  # Other fix IDs this depends on
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class IRFixPlan:
    """Complete fix plan with prioritized fixes"""
    
    total_fixes: int
    fixes: List[IRFix] = field(default_factory=list)
    priority_order: List[str] = field(default_factory=list)  # Fix IDs in priority order
    estimated_total_effort: int = 0
    metadata: Dict[str, Any] = field(default_factory=dict)


class IRFixPlanner:
    """
    Generates fix plans from IR comparison differences.
    
    Analyzes IRDifference objects and creates prioritized fix plans.
    """
    
    def __init__(self):
        self.fix_counter = 0
    
    def generate_plan(
        self,
        comparison_report: Any,  # IRComparisonReport
        cobol_ir: IRProgram,
        java_ir: JavaIRProgram
    ) -> IRFixPlan:
        """
        Generate fix plan from IR comparison report.
        
        Args:
            comparison_report: IRComparisonReport with differences
            cobol_ir: COBOL IR program
            java_ir: Java IR program
            
        Returns:
            IRFixPlan with prioritized fixes
        """
        fixes = []
        
        # Process each difference
        for idx, difference in enumerate(comparison_report.differences):
            # Skip INFO differences (they're just informational)
            if difference.severity == DifferenceSeverity.INFO:
                continue
            
            # Generate fix for this difference
            fix = self._create_fix_for_difference(
                difference, idx, cobol_ir, java_ir
            )
            
            if fix:
                fixes.append(fix)
        
        # Prioritize fixes
        prioritized_fixes = self._prioritize_fixes(fixes)
        priority_order = [fix.fix_id for fix in prioritized_fixes]
        
        # Calculate total effort
        total_effort = sum(fix.estimated_effort for fix in prioritized_fixes)
        
        return IRFixPlan(
            total_fixes=len(prioritized_fixes),
            fixes=prioritized_fixes,
            priority_order=priority_order,
            estimated_total_effort=total_effort,
            metadata={
                "critical_count": sum(1 for f in prioritized_fixes if f.priority == 0),
                "major_count": sum(1 for f in prioritized_fixes if f.priority == 1),
                "minor_count": sum(1 for f in prioritized_fixes if f.priority >= 2),
            }
        )
    
    def _create_fix_for_difference(
        self,
        difference: IRDifference,
        difference_idx: int,
        cobol_ir: IRProgram,
        java_ir: JavaIRProgram
    ) -> Optional[IRFix]:
        """
        Create a fix for a single difference.
        
        Returns None if difference doesn't require fixing.
        """
        self.fix_counter += 1
        fix_id = f"fix_{self.fix_counter:04d}"
        
        # Determine fix type based on difference type
        fix_type = self._determine_fix_type(difference)
        if not fix_type:
            return None
        
        # Determine priority based on severity
        priority = self._severity_to_priority(difference.severity)
        
        # Determine strategy and code patch
        strategy, code_patch, requires_llm = self._determine_strategy(
            difference, fix_type, cobol_ir, java_ir
        )
        
        # Determine estimated effort
        effort = self._estimate_effort(difference, fix_type, requires_llm)
        
        return IRFix(
            fix_id=fix_id,
            difference_id=difference_idx,
            fix_type=fix_type,
            target_element=difference.java_element or "unknown",
            cobol_source_element=difference.cobol_element,
            strategy=strategy,
            priority=priority,
            estimated_effort=effort,
            code_patch=code_patch,
            requires_llm=requires_llm,
            metadata={
                "difference_type": difference.difference_type,
                "severity": difference.severity.value,
                "root_causes": [rc.value for rc in difference.suspected_root_cause],
                "details": difference.details
            }
        )
    
    def _determine_fix_type(self, difference: IRDifference) -> Optional[FixType]:
        """Determine fix type from difference type"""
        diff_type = difference.difference_type
        
        if "MISSING" in diff_type:
            if "FIELD" in diff_type:
                return FixType.ADD_ELEMENT
            elif "METHOD" in diff_type or "PARAGRAPH" in diff_type:
                return FixType.REGENERATE
            else:
                return FixType.ADD_ELEMENT
        
        elif "TYPE" in diff_type or "MISMATCH" in diff_type:
            return FixType.CORRECT_MAPPING
        
        elif "MAP" in diff_type or "MAPPING" in diff_type:
            if "PARAGRAPH" in diff_type or "METHOD" in diff_type:
                return FixType.IMPROVE_TRANSLATION
            else:
                return FixType.CORRECT_MAPPING
        
        elif "STATEMENT" in diff_type:
            if "NOT_MAPPED" in diff_type or "MISSING" in diff_type:
                return FixType.UPDATE_PARSER  # May need parser fix, but likely code generation
            else:
                return FixType.IMPROVE_TRANSLATION
        
        elif "EXPRESSION" in diff_type or "TREE" in diff_type:
            return FixType.UPDATE_PARSER
        
        elif "PRECISION" in diff_type or "SCALE" in diff_type:
            return FixType.CORRECT_MAPPING
        
        elif "ARRAY" in diff_type or "OCCURS" in diff_type:
            return FixType.CORRECT_MAPPING
        
        elif "EXTRA" in diff_type:
            # Extra elements are usually OK (helper methods), but can be removed if needed
            return None  # Don't fix extra elements by default
        
        return FixType.REGENERATE  # Default fallback
    
    def _severity_to_priority(self, severity: DifferenceSeverity) -> int:
        """Convert severity to priority (lower = more urgent)"""
        priority_map = {
            DifferenceSeverity.CRITICAL: 0,
            DifferenceSeverity.MAJOR: 1,
            DifferenceSeverity.MINOR: 2,
            DifferenceSeverity.INFO: 3
        }
        return priority_map.get(severity, 3)
    
    def _determine_strategy(
        self,
        difference: IRDifference,
        fix_type: FixType,
        cobol_ir: IRProgram,
        java_ir: JavaIRProgram
    ) -> tuple[str, Optional[str], bool]:
        """
        Determine fix strategy, code patch, and whether LLM is needed.
        
        Returns:
            (strategy_description, code_patch, requires_llm)
        """
        diff_type = difference.difference_type
        details = difference.details
        
        # Missing field fix
        if fix_type == FixType.ADD_ELEMENT and "FIELD" in diff_type:
            cobol_field_name = difference.cobol_element or "unknown"
            java_field_name = self._to_camel_case(cobol_field_name)
            
            # Try to find COBOL field in IR
            cobol_field = self._find_field_in_cobol_ir(cobol_ir, cobol_field_name)
            
            if cobol_field:
                java_type = self._map_cobol_type_to_java(cobol_field.type, details.get("cobol_usage"))
                code_patch = f"    private {java_type} {java_field_name};"
                
                strategy = f"Add missing field '{java_field_name}' of type {java_type} to Java class"
                return strategy, code_patch, False
            else:
                strategy = f"Add missing field '{java_field_name}' to Java class (need to determine type from COBOL IR)"
                return strategy, None, True
        
        # Missing method/paragraph fix
        elif fix_type == FixType.REGENERATE and ("METHOD" in diff_type or "PARAGRAPH" in diff_type):
            para_name = difference.cobol_element or "unknown"
            method_name = self._to_camel_case(para_name)
            
            strategy = f"Regenerate missing method '{method_name}' from COBOL paragraph '{para_name}'"
            return strategy, None, True  # Requires LLM to generate method from paragraph
        
        # Type mapping fix
        elif fix_type == FixType.CORRECT_MAPPING:
            field_name = difference.java_element or difference.cobol_element or "unknown"
            cobol_type = details.get("cobol_type") or details.get("cobol_usage", "unknown")
            java_type = details.get("java_type", "unknown")
            expected_java_type = self._get_expected_java_type(details)
            
            if expected_java_type:
                java_field_name = self._to_camel_case(field_name)
                code_patch = f"    private {expected_java_type} {java_field_name};"  # Simplified
                
                strategy = f"Correct type mapping for '{field_name}': change from {java_type} to {expected_java_type} (COBOL: {cobol_type})"
                return strategy, code_patch, True  # May need LLM for full method update
            else:
                strategy = f"Correct type mapping for '{field_name}' based on COBOL type {cobol_type}"
                return strategy, None, True
        
        # Statement translation fix
        elif fix_type == FixType.IMPROVE_TRANSLATION:
            element_name = difference.cobol_element or difference.java_element or "unknown"
            strategy = f"Improve statement translation for '{element_name}' to preserve logic from COBOL"
            return strategy, None, True  # Requires LLM
        
        # Parser improvement fix
        elif fix_type == FixType.UPDATE_PARSER:
            strategy = "Improve Java IR parser to extract more details (this is a parser enhancement, not a code fix)"
            return strategy, None, False  # Not a code fix - parser improvement
        
        # Default strategy
        strategy = f"Fix {difference.difference_type}: {difference.message}"
        return strategy, None, True
    
    def _prioritize_fixes(self, fixes: List[IRFix]) -> List[IRFix]:
        """Prioritize fixes: critical first, then by effort"""
        # Sort by priority (lower = more urgent), then by effort (lower = easier)
        return sorted(fixes, key=lambda f: (f.priority, f.estimated_effort))
    
    def _estimate_effort(
        self,
        difference: IRDifference,
        fix_type: FixType,
        requires_llm: bool
    ) -> int:
        """Estimate effort for fix (1=easy, 5=complex)"""
        base_effort = 1
        
        # Add effort based on fix type
        if fix_type == FixType.ADD_ELEMENT:
            base_effort = 1  # Simple field addition
        elif fix_type == FixType.CORRECT_MAPPING:
            base_effort = 2  # Type change, may affect multiple places
        elif fix_type == FixType.REGENERATE:
            base_effort = 3  # Method generation
        elif fix_type == FixType.IMPROVE_TRANSLATION:
            base_effort = 4  # Complex logic translation
        
        # Add effort if LLM required
        if requires_llm:
            base_effort += 1
        
        # Add effort based on severity (critical fixes may be more complex)
        if difference.severity == DifferenceSeverity.CRITICAL:
            base_effort += 1
        
        return min(base_effort, 5)  # Cap at 5
    
    def _find_field_in_cobol_ir(self, cobol_ir: IRProgram, field_name: str) -> Optional[IRField]:
        """Find field in COBOL IR by name"""
        # Check all records in all sections
        for section_name in ["working_storage", "file_section", "linkage_section"]:
            records = getattr(cobol_ir, section_name, [])
            for record in records:
                if hasattr(record, 'fields'):
                    for field in record.fields:
                        if field.name == field_name or field.name.replace("-", "") == field_name.replace("-", ""):
                            return field
        return None
    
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
            usage_upper = usage.upper()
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
        """Get expected Java type from difference details"""
        cobol_type = details.get("cobol_type")
        cobol_usage = details.get("cobol_usage")
        
        if cobol_usage:
            usage_upper = str(cobol_usage).upper()
            if "COMP-3" in usage_upper:
                return "BigDecimal"
            elif usage_upper == "COMP":
                return "int"
        
        if cobol_type:
            return self._map_cobol_type_to_java(cobol_type, cobol_usage)
        
        return None
    
    def _to_camel_case(self, name: str) -> str:
        """Convert COBOL name (with hyphens) to Java camelCase"""
        # Remove hyphens and convert to camelCase
        parts = name.split("-")
        if not parts:
            return name
        
        # First part lowercase, rest capitalized
        result = parts[0].lower()
        for part in parts[1:]:
            if part:
                result += part.capitalize()
        
        return result

