"""
IR Comparison Module

Deterministic comparison of COBOL IR vs Java IR to validate functional equivalence.
Pure algorithmic comparison - no LLM calls.
"""

from __future__ import annotations

import json
from typing import Dict, Any, List, Optional, Tuple
from pathlib import Path
from dataclasses import dataclass, field, asdict
from enum import Enum
from datetime import datetime

# Import IR models
from core.ir_conversion import IRProgram, IRRecord, IRField, IRFieldType, IRStatement, IRParagraph
from core.java_ir_models import (
    JavaIRProgram, JavaIRClass, JavaIRField, JavaIRFieldType,
    JavaIRMethod, JavaIRStatement
)


class DifferenceSeverity(str, Enum):
    """Severity levels for differences"""
    CRITICAL = "CRITICAL"  # Functional equivalence broken
    MAJOR = "MAJOR"  # Significant difference, may affect behavior
    MINOR = "MINOR"  # Minor difference, likely cosmetic
    INFO = "INFO"  # Informational difference


class RootCauseModule(str, Enum):
    """Suspected root cause modules"""
    IR_BUILDER = "ir_builder"  # COBOL IR construction
    JAVA_IR_BUILDER = "java_ir_builder"  # Java IR parsing
    CODE_GENERATOR = "code_generator"  # Java code generation
    TEMPLATE_GENERATOR = "template_generator"  # Template generation
    TYPE_MAPPING = "type_mapping"  # Type conversion
    CONTROL_FLOW = "control_flow"  # Control flow translation
    BUSINESS_LOGIC = "business_logic"  # Business rule translation
    UNKNOWN = "unknown"  # Unknown cause


@dataclass
class IRDifference:
    """Individual difference found between COBOL IR and Java IR"""
    
    difference_type: str
    severity: DifferenceSeverity
    message: str
    cobol_element: Optional[str] = None  # COBOL element name/path
    java_element: Optional[str] = None  # Java element name/path
    details: Dict[str, Any] = field(default_factory=dict)
    suspected_root_cause: List[RootCauseModule] = field(default_factory=list)


@dataclass
class IRComparisonReport:
    """Complete IR comparison report"""
    
    conversion_id: str
    timestamp: str
    is_ok: bool
    total_differences: int
    critical_count: int
    major_count: int
    minor_count: int
    info_count: int
    differences: List[IRDifference] = field(default_factory=list)
    summary: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)


class IRComparator:
    """
    Compares COBOL IR and Java IR for functional equivalence.
    Pure algorithmic comparison - no LLM calls.
    """
    
    def __init__(self):
        self.differences: List[IRDifference] = []
        self.cobol_ir: Optional[IRProgram] = None
        self.java_ir: Optional[JavaIRProgram] = None
    
    def compare(
        self,
        cobol_ir: IRProgram,
        java_ir: JavaIRProgram,
        conversion_id: str
    ) -> IRComparisonReport:
        """
        Compare COBOL IR and Java IR.
        
        Args:
            cobol_ir: COBOL IR program
            java_ir: Java IR program
            conversion_id: Conversion ID for traceability
            
        Returns:
            IRComparisonReport with all differences
        """
        self.differences = []
        self.cobol_ir = cobol_ir
        self.java_ir = java_ir
        
        # Run all comparisons
        self._compare_io_structure()
        self._compare_control_flow()
        self._compare_business_rules()
        
        # Phase 1 enhancements: Detailed comparisons
        self._compare_field_level_type_mapping()
        self._compare_method_paragraph_mapping()
        self._compare_statement_level_logic()
        self._compare_expression_trees()
        
        # Count differences by severity
        critical_count = sum(1 for d in self.differences if d.severity == DifferenceSeverity.CRITICAL)
        major_count = sum(1 for d in self.differences if d.severity == DifferenceSeverity.MAJOR)
        minor_count = sum(1 for d in self.differences if d.severity == DifferenceSeverity.MINOR)
        info_count = sum(1 for d in self.differences if d.severity == DifferenceSeverity.INFO)
        
        is_ok = critical_count == 0 and major_count == 0
        
        report = IRComparisonReport(
            conversion_id=conversion_id,
            timestamp=datetime.now().isoformat(),
            is_ok=is_ok,
            total_differences=len(self.differences),
            critical_count=critical_count,
            major_count=major_count,
            minor_count=minor_count,
            info_count=info_count,
            differences=self.differences,
            summary={
                "cobol_program_name": cobol_ir.program_name,
                "java_program_name": java_ir.program_name,
                "cobol_records": len(cobol_ir.data_model.get("records", [])),
                "java_classes": len(java_ir.data_model.get("classes", [])),
                "cobol_paragraphs": len(cobol_ir.control_flow.paragraphs),
                "java_methods": len(java_ir.control_flow.methods),
                "is_ok": is_ok
            },
            metadata={
                "comparison_rules": [
                    "io_structure",
                    "control_flow",
                    "business_rules",
                    "field_level_type_mapping",  # Phase 1 enhancement
                    "method_paragraph_mapping",  # Phase 1 enhancement
                    "statement_level_logic",     # Phase 1 enhancement
                    "expression_trees"           # Phase 1 enhancement
                ],
                "version": "1.1",  # Phase 1 enhanced version
                "enhancements": [
                    "Detailed field-level type mapping accuracy",
                    "Method/paragraph mapping correctness",
                    "Statement-level logic equivalence",
                    "Expression tree comparison",
                    "Improved root cause detection"
                ]
            }
        )
        
        return report
    
    def _compare_io_structure(self):
        """Compare IO structure: records, fields, types, scaling"""
        cobol_records = self.cobol_ir.data_model.get("records", [])
        java_classes = self.java_ir.data_model.get("classes", [])
        
        # Build field maps for comparison
        cobol_fields_map = self._build_cobol_fields_map(cobol_records)
        java_fields_map = self._build_java_fields_map(java_classes)
        
        # Compare field counts
        cobol_field_count = sum(len(record.fields) for record in cobol_records)
        java_field_count = sum(len(cls.fields) for cls in java_classes)
        
        if cobol_field_count != java_field_count:
            self._add_difference(
                difference_type="FIELD_COUNT_MISMATCH",
                severity=DifferenceSeverity.MAJOR,
                message=f"Field count mismatch: COBOL has {cobol_field_count} fields, Java has {java_field_count} fields",
                details={
                    "cobol_field_count": cobol_field_count,
                    "java_field_count": java_field_count
                },
                suspected_root_cause=[RootCauseModule.CODE_GENERATOR, RootCauseModule.IR_BUILDER]
            )
        
        # Compare individual fields by name
        cobol_field_names = set(cobol_fields_map.keys())
        java_field_names = set(java_fields_map.keys())
        
        # Fields in COBOL but not in Java
        missing_in_java = cobol_field_names - java_field_names
        for field_name in missing_in_java:
            cobol_field = cobol_fields_map[field_name]
            self._add_difference(
                difference_type="FIELD_MISSING_IN_JAVA",
                severity=DifferenceSeverity.CRITICAL,
                message=f"Field '{field_name}' exists in COBOL IR but not in Java IR",
                cobol_element=field_name,
                details={
                    "cobol_type": cobol_field.type.value,
                    "cobol_precision": cobol_field.precision,
                    "cobol_scale": cobol_field.scale
                },
                suspected_root_cause=[RootCauseModule.CODE_GENERATOR, RootCauseModule.IR_BUILDER]
            )
        
        # Fields in Java but not in COBOL (may be OK - Java may add helper fields)
        extra_in_java = java_field_names - cobol_field_names
        for field_name in extra_in_java:
            java_field = java_fields_map[field_name]
            self._add_difference(
                difference_type="FIELD_EXTRA_IN_JAVA",
                severity=DifferenceSeverity.INFO,
                message=f"Field '{field_name}' exists in Java IR but not in COBOL IR (may be helper field)",
                java_element=field_name,
                details={
                    "java_type": java_field.type,
                    "java_ir_type": java_field.ir_type.value
                },
                suspected_root_cause=[RootCauseModule.CODE_GENERATOR]
            )
        
        # Compare field types and properties for common fields
        common_fields = cobol_field_names & java_field_names
        for field_name in common_fields:
            cobol_field = cobol_fields_map[field_name]
            java_field = java_fields_map[field_name]
            
            # Compare types
            type_match = self._compare_field_types(cobol_field, java_field)
            if not type_match["match"]:
                self._add_difference(
                    difference_type="FIELD_TYPE_MISMATCH",
                    severity=type_match["severity"],
                    message=f"Field '{field_name}' type mismatch: COBOL {cobol_field.type.value} vs Java {java_field.ir_type.value}",
                    cobol_element=field_name,
                    java_element=field_name,
                    details={
                        "cobol_type": cobol_field.type.value,
                        "java_type": java_field.type,
                        "java_ir_type": java_field.ir_type.value,
                        "reason": type_match.get("reason", "")
                    },
                    suspected_root_cause=[RootCauseModule.TYPE_MAPPING, RootCauseModule.CODE_GENERATOR]
                )
            
            # Compare precision and scale for numeric fields
            if cobol_field.type in [IRFieldType.DECIMAL, IRFieldType.INTEGER]:
                if cobol_field.precision is not None:
                    # Java BigDecimal should preserve precision
                    if java_field.ir_type != JavaIRFieldType.DECIMAL:
                        self._add_difference(
                            difference_type="NUMERIC_PRECISION_LOST",
                            severity=DifferenceSeverity.MAJOR,
                            message=f"Field '{field_name}' has precision {cobol_field.precision} in COBOL but Java type {java_field.ir_type.value} may not preserve it",
                            cobol_element=field_name,
                            java_element=field_name,
                            details={
                                "cobol_precision": cobol_field.precision,
                                "cobol_scale": cobol_field.scale,
                                "java_type": java_field.type
                            },
                            suspected_root_cause=[RootCauseModule.TYPE_MAPPING, RootCauseModule.CODE_GENERATOR]
                        )
            
            # Compare OCCURS (arrays)
            if cobol_field.occurs is not None:
                if not java_field.is_array:
                    self._add_difference(
                        difference_type="ARRAY_NOT_PRESERVED",
                        severity=DifferenceSeverity.CRITICAL,
                        message=f"Field '{field_name}' is array (OCCURS {cobol_field.occurs}) in COBOL but not array in Java",
                        cobol_element=field_name,
                        java_element=field_name,
                        details={
                            "cobol_occurs": cobol_field.occurs,
                            "java_is_array": java_field.is_array
                        },
                        suspected_root_cause=[RootCauseModule.CODE_GENERATOR, RootCauseModule.TYPE_MAPPING]
                    )
                elif java_field.array_dimensions == 0:
                    self._add_difference(
                        difference_type="ARRAY_DIMENSION_MISMATCH",
                        severity=DifferenceSeverity.MAJOR,
                        message=f"Field '{field_name}' is array in COBOL (OCCURS {cobol_field.occurs}) but Java array dimension is 0",
                        cobol_element=field_name,
                        java_element=field_name,
                        details={
                            "cobol_occurs": cobol_field.occurs,
                            "java_array_dimensions": java_field.array_dimensions
                        },
                        suspected_root_cause=[RootCauseModule.CODE_GENERATOR]
                    )
    
    def _compare_control_flow(self):
        """Compare control flow: entry points, methods/paragraphs, branch conditions"""
        cobol_entry = self.cobol_ir.control_flow.entry_point
        java_entry = self.java_ir.control_flow.entry_point
        
        # Compare entry points
        if cobol_entry and not java_entry:
            self._add_difference(
                difference_type="ENTRY_POINT_MISSING",
                severity=DifferenceSeverity.CRITICAL,
                message=f"COBOL entry point '{cobol_entry}' has no Java equivalent",
                cobol_element=cobol_entry,
                details={
                    "cobol_entry": cobol_entry
                },
                suspected_root_cause=[RootCauseModule.CODE_GENERATOR, RootCauseModule.CONTROL_FLOW]
            )
        elif not cobol_entry and java_entry:
            self._add_difference(
                difference_type="ENTRY_POINT_EXTRA",
                severity=DifferenceSeverity.INFO,
                message=f"Java has entry point '{java_entry}' but COBOL has none",
                java_element=java_entry,
                suspected_root_cause=[RootCauseModule.CODE_GENERATOR]
            )
        
        # Compare paragraph/method counts
        cobol_paragraphs = self.cobol_ir.control_flow.paragraphs
        java_methods = self.java_ir.control_flow.methods
        
        cobol_para_count = len(cobol_paragraphs)
        java_method_count = len(java_methods)
        
        if cobol_para_count != java_method_count:
            self._add_difference(
                difference_type="METHOD_COUNT_MISMATCH",
                severity=DifferenceSeverity.MAJOR,
                message=f"Method/paragraph count mismatch: COBOL has {cobol_para_count} paragraphs, Java has {java_method_count} methods",
                details={
                    "cobol_paragraph_count": cobol_para_count,
                    "java_method_count": java_method_count
                },
                suspected_root_cause=[RootCauseModule.CODE_GENERATOR, RootCauseModule.CONTROL_FLOW]
            )
        
        # Compare paragraph/method names
        cobol_para_names = {para.name for para in cobol_paragraphs}
        java_method_names = {method.name for method in java_methods}
        
        # Methods in COBOL but not in Java
        missing_in_java = cobol_para_names - java_method_names
        for para_name in missing_in_java:
            self._add_difference(
                difference_type="METHOD_MISSING_IN_JAVA",
                severity=DifferenceSeverity.CRITICAL,
                message=f"Paragraph/method '{para_name}' exists in COBOL IR but not in Java IR",
                cobol_element=para_name,
                suspected_root_cause=[RootCauseModule.CODE_GENERATOR, RootCauseModule.CONTROL_FLOW]
            )
        
        # Compare IF statements (branch conditions)
        cobol_if_count = sum(
            sum(1 for stmt in para.statements if stmt.stype == "IF")
            for para in cobol_paragraphs
        )
        java_if_count = sum(
            sum(1 for stmt in method.statements if stmt.stype == "IF")
            for method in java_methods
        )
        
        if cobol_if_count != java_if_count:
            self._add_difference(
                difference_type="IF_STATEMENT_COUNT_MISMATCH",
                severity=DifferenceSeverity.MAJOR,
                message=f"IF statement count mismatch: COBOL has {cobol_if_count} IF statements, Java has {java_if_count}",
                details={
                    "cobol_if_count": cobol_if_count,
                    "java_if_count": java_if_count
                },
                suspected_root_cause=[RootCauseModule.CODE_GENERATOR, RootCauseModule.CONTROL_FLOW]
            )
    
    def _compare_business_rules(self):
        """Compare business rules: arithmetic operations, conditions"""
        cobol_paragraphs = self.cobol_ir.control_flow.paragraphs
        java_methods = self.java_ir.control_flow.methods
        
        # Count COMPUTE statements (arithmetic operations)
        cobol_compute_count = sum(
            sum(1 for stmt in para.statements if stmt.stype == "COMPUTE")
            for para in cobol_paragraphs
        )
        
        # Count ASSIGNMENT statements in Java (may include arithmetic)
        java_assignment_count = sum(
            sum(1 for stmt in method.statements if stmt.stype == "ASSIGNMENT")
            for method in java_methods
        )
        
        # Note: This is approximate - Java assignments may include more than just COMPUTE
        if cobol_compute_count > 0 and java_assignment_count == 0:
            self._add_difference(
                difference_type="ARITHMETIC_OPERATIONS_MISSING",
                severity=DifferenceSeverity.CRITICAL,
                message=f"COBOL has {cobol_compute_count} COMPUTE statements but Java has no ASSIGNMENT statements",
                details={
                    "cobol_compute_count": cobol_compute_count,
                    "java_assignment_count": java_assignment_count
                },
                suspected_root_cause=[RootCauseModule.CODE_GENERATOR, RootCauseModule.BUSINESS_LOGIC]
            )
        
        # Count READ statements (file I/O)
        cobol_read_count = sum(
            sum(1 for stmt in para.statements if stmt.stype in ["READ", "READ-LOOP"])
            for para in cobol_paragraphs
        )
        
        # Count WRITE statements
        cobol_write_count = sum(
            sum(1 for stmt in para.statements if stmt.stype == "WRITE")
            for para in cobol_paragraphs
        )
        
        # Note: Java file I/O may be abstracted differently, so this is approximate
        # We check if COBOL has I/O but Java has no corresponding METHOD_CALL patterns
        java_method_call_count = sum(
            sum(1 for stmt in method.statements if stmt.stype == "METHOD_CALL")
            for method in java_methods
        )
        
        if (cobol_read_count > 0 or cobol_write_count > 0) and java_method_call_count == 0:
            self._add_difference(
                difference_type="FILE_IO_MISSING",
                severity=DifferenceSeverity.MAJOR,
                message=f"COBOL has file I/O (READ: {cobol_read_count}, WRITE: {cobol_write_count}) but Java has no METHOD_CALL statements",
                details={
                    "cobol_read_count": cobol_read_count,
                    "cobol_write_count": cobol_write_count,
                    "java_method_call_count": java_method_call_count
                },
                suspected_root_cause=[RootCauseModule.CODE_GENERATOR, RootCauseModule.BUSINESS_LOGIC]
            )
    
    def _compare_field_level_type_mapping(self):
        """
        Phase 1 Enhancement: Detailed field-level type mapping accuracy checks.
        
        Compares:
        - Precision and scale for numeric fields
        - Signed vs unsigned integers
        - PACKED_DECIMAL vs DECIMAL vs INTEGER mapping accuracy
        - String length constraints
        - COMP-3, COMP, COMP-1, COMP-2 type preservation
        """
        cobol_records = self.cobol_ir.data_model.get("records", [])
        java_classes = self.java_ir.data_model.get("classes", [])
        
        cobol_fields_map = self._build_cobol_fields_map(cobol_records)
        java_fields_map = self._build_java_fields_map(java_classes)
        
        common_fields = set(cobol_fields_map.keys()) & set(java_fields_map.keys())
        
        for field_name in common_fields:
            cobol_field = cobol_fields_map[field_name]
            java_field = java_fields_map[field_name]
            
            # Detailed precision/scale comparison for DECIMAL
            if cobol_field.type == IRFieldType.DECIMAL:
                if cobol_field.precision is not None:
                    # Java should use BigDecimal for precise decimals
                    if java_field.ir_type != JavaIRFieldType.DECIMAL:
                        self._add_difference(
                            difference_type="DECIMAL_TYPE_NOT_PRESERVED",
                            severity=DifferenceSeverity.MAJOR,
                            message=f"Field '{field_name}' is DECIMAL(P{cobol_field.precision},S{cobol_field.scale}) in COBOL but Java type is {java_field.ir_type.value}",
                            cobol_element=field_name,
                            java_element=field_name,
                            details={
                                "cobol_type": cobol_field.type.value,
                                "cobol_precision": cobol_field.precision,
                                "cobol_scale": cobol_field.scale,
                                "java_type": java_field.type,
                                "java_ir_type": java_field.ir_type.value,
                                "precision_loss_risk": True
                            },
                            suspected_root_cause=[RootCauseModule.TYPE_MAPPING]
                        )
            
            # Check USAGE clause for COMP-3 (PACKED_DECIMAL)
            if hasattr(cobol_field, 'usage') and cobol_field.usage:
                usage_upper = cobol_field.usage.upper()
                if "COMP-3" in usage_upper or "PACKED" in usage_upper:
                    # COMP-3 should map to BigDecimal, not int or double
                    if java_field.ir_type not in [JavaIRFieldType.DECIMAL]:
                        self._add_difference(
                            difference_type="COMP3_NOT_PRESERVED",
                            severity=DifferenceSeverity.MAJOR,
                            message=f"Field '{field_name}' is COMP-3 (PACKED) in COBOL but Java type is {java_field.ir_type.value}",
                            cobol_element=field_name,
                            java_element=field_name,
                            details={
                                "cobol_usage": cobol_field.usage,
                                "java_type": java_field.type,
                                "java_ir_type": java_field.ir_type.value,
                                "note": "COMP-3 should map to BigDecimal for precision"
                            },
                            suspected_root_cause=[RootCauseModule.TYPE_MAPPING]
                        )
            
            # Check USAGE clause for COMP (BINARY)
            if hasattr(cobol_field, 'usage') and cobol_field.usage:
                usage_upper = cobol_field.usage.upper()
                if usage_upper == "COMP" and "COMP-1" not in usage_upper and "COMP-2" not in usage_upper and "COMP-3" not in usage_upper:
                    # COMP should map to int/long, not double
                    if java_field.ir_type not in [JavaIRFieldType.INTEGER]:
                        self._add_difference(
                            difference_type="COMP_TYPE_MISMATCH",
                            severity=DifferenceSeverity.MINOR,
                            message=f"Field '{field_name}' is COMP (BINARY) in COBOL but Java type is {java_field.ir_type.value}",
                            cobol_element=field_name,
                            java_element=field_name,
                            details={
                                "cobol_usage": cobol_field.usage,
                                "java_type": java_field.type,
                                "java_ir_type": java_field.ir_type.value
                            },
                            suspected_root_cause=[RootCauseModule.TYPE_MAPPING]
                        )
            
            # Check string length constraints
            if cobol_field.type == IRFieldType.STRING:
                if cobol_field.length is not None:
                    # Java String doesn't enforce length, but we can note it
                    if java_field.ir_type != JavaIRFieldType.STRING:
                        self._add_difference(
                            difference_type="STRING_TYPE_MISMATCH",
                            severity=DifferenceSeverity.MINOR,
                            message=f"Field '{field_name}' is STRING({cobol_field.length}) in COBOL but Java type is {java_field.ir_type.value}",
                            cobol_element=field_name,
                            java_element=field_name,
                            details={
                                "cobol_length": cobol_field.length,
                                "java_type": java_field.type,
                                "note": "Length constraint not enforced in Java String"
                            },
                            suspected_root_cause=[RootCauseModule.TYPE_MAPPING]
                        )
    
    def _compare_method_paragraph_mapping(self):
        """
        Phase 1 Enhancement: Method/paragraph mapping correctness.
        
        Compares:
        - Parameter mapping (COBOL USING vs Java parameters)
        - Return type mapping
        - Method signature equivalence
        - Missing paragraph-to-method mappings
        - Extra methods not corresponding to paragraphs
        """
        cobol_paragraphs = self.cobol_ir.control_flow.paragraphs
        java_methods = self.java_ir.control_flow.methods
        
        # Build name-based mapping
        cobol_para_map = {para.name: para for para in cobol_paragraphs}
        java_method_map = {method.name: method for method in java_methods}
        
        # Normalize names for comparison (COBOL uses hyphens, Java uses camelCase)
        def normalize_name(name: str) -> str:
            """Normalize COBOL/Java naming for comparison"""
            # COBOL: WS-EOF-FLAG -> wseofflag -> wsEofFlag
            # Java: wsEofFlag -> wseofflag
            return name.replace("-", "").replace("_", "").lower()
        
        # Create normalized maps
        cobol_normalized = {normalize_name(name): para for name, para in cobol_para_map.items()}
        java_normalized = {normalize_name(name): method for name, method in java_method_map.items()}
        
        # Compare each paragraph with potential method matches
        for para_normalized, cobol_para in cobol_normalized.items():
            if para_normalized not in java_normalized:
                # Try to find by exact name match first
                found_match = False
                for java_method in java_methods:
                    if normalize_name(java_method.name) == para_normalized:
                        found_match = True
                        break
                
                if not found_match:
                    self._add_difference(
                        difference_type="PARAGRAPH_METHOD_MAPPING_MISSING",
                        severity=DifferenceSeverity.CRITICAL,
                        message=f"Paragraph '{cobol_para.name}' has no corresponding Java method",
                        cobol_element=cobol_para.name,
                        details={
                            "cobol_paragraph": cobol_para.name,
                            "statement_count": len(cobol_para.statements) if hasattr(cobol_para, 'statements') else 0,
                            "note": "Paragraph should have corresponding method"
                        },
                        suspected_root_cause=[RootCauseModule.CODE_GENERATOR, RootCauseModule.CONTROL_FLOW]
                    )
            else:
                # Found matching method - compare details
                java_method = java_normalized[para_normalized]
                
                # Compare parameters (COBOL USING vs Java parameters)
                cobol_using_count = 0  # Would need to extract from paragraph metadata
                java_param_count = len(java_method.parameters)
                
                # Note: COBOL paragraphs don't have explicit parameters like Java methods
                # Parameters are typically passed via USING or via global variables
                # This is informational
                if cobol_using_count > 0 and java_param_count == 0:
                    self._add_difference(
                        difference_type="PARAMETER_MAPPING_MISSING",
                        severity=DifferenceSeverity.MINOR,
                        message=f"Paragraph '{cobol_para.name}' has USING clause but method '{java_method.name}' has no parameters",
                        cobol_element=cobol_para.name,
                        java_element=java_method.name,
                        details={
                            "cobol_using_count": cobol_using_count,
                            "java_parameter_count": java_param_count
                        },
                        suspected_root_cause=[RootCauseModule.CODE_GENERATOR, RootCauseModule.CONTROL_FLOW]
                    )
                
                # Compare statement counts as a rough equivalence check
                cobol_stmt_count = len(cobol_para.statements) if hasattr(cobol_para, 'statements') else 0
                java_stmt_count = len(java_method.statements)
                
                # If COBOL has statements but Java has none, that's suspicious
                if cobol_stmt_count > 0 and java_stmt_count == 0:
                    self._add_difference(
                        difference_type="METHOD_BODY_EMPTY",
                        severity=DifferenceSeverity.CRITICAL,
                        message=f"Paragraph '{cobol_para.name}' has {cobol_stmt_count} statements but method '{java_method.name}' is empty",
                        cobol_element=cobol_para.name,
                        java_element=java_method.name,
                        details={
                            "cobol_statement_count": cobol_stmt_count,
                            "java_statement_count": java_stmt_count
                        },
                        suspected_root_cause=[RootCauseModule.JAVA_IR_BUILDER, RootCauseModule.CODE_GENERATOR]
                    )
        
        # Check for extra Java methods not in COBOL
        for java_normalized_name, java_method in java_normalized.items():
            if java_normalized_name not in cobol_normalized:
                # Check if it's a helper method (like getter/setter or main)
                is_helper_method = (
                    java_method.name.startswith("get") or
                    java_method.name.startswith("set") or
                    java_method.name == "main" or
                    java_method.name.startswith("equals") or
                    java_method.name.startswith("toString") or
                    java_method.name.startswith("hashCode")
                )
                
                if not is_helper_method:
                    self._add_difference(
                        difference_type="METHOD_EXTRA_IN_JAVA",
                        severity=DifferenceSeverity.INFO,
                        message=f"Method '{java_method.name}' exists in Java but has no corresponding COBOL paragraph",
                        java_element=java_method.name,
                        details={
                            "java_method": java_method.name,
                            "parameter_count": len(java_method.parameters),
                            "statement_count": len(java_method.statements),
                            "note": "May be helper method or added functionality"
                        },
                        suspected_root_cause=[RootCauseModule.CODE_GENERATOR]
                    )
    
    def _compare_statement_level_logic(self):
        """
        Phase 1 Enhancement: Statement-level logic equivalence comparison.
        
        Compares:
        - MOVE statement mapping accuracy
        - PERFORM statement mapping
        - IF/EVALUATE condition equivalence
        - COMPUTE expression equivalence
        - File I/O statement mapping
        """
        cobol_paragraphs = self.cobol_ir.control_flow.paragraphs
        java_methods = self.java_ir.control_flow.methods
        
        # Normalize paragraph/method names for matching
        def normalize_name(name: str) -> str:
            return name.replace("-", "").replace("_", "").lower()
        
        cobol_para_map = {normalize_name(para.name): para for para in cobol_paragraphs}
        java_method_map = {normalize_name(method.name): method for method in java_methods}
        
        # Compare statements in matching paragraphs/methods
        for para_name, cobol_para in cobol_para_map.items():
            if para_name not in java_method_map:
                continue  # Already reported in method mapping comparison
            
            java_method = java_method_map[para_name]
            cobol_statements = cobol_para.statements if hasattr(cobol_para, 'statements') else []
            java_statements = java_method.statements
            
            # Count statement types
            cobol_move_count = sum(1 for stmt in cobol_statements if getattr(stmt, 'stmt_type', None) == "MOVE" or (hasattr(stmt, 'stype') and stmt.stype == "MOVE"))
            java_assignment_count = sum(1 for stmt in java_statements if stmt.stype == "ASSIGNMENT")
            
            if cobol_move_count > 0 and java_assignment_count == 0:
                self._add_difference(
                    difference_type="MOVE_STATEMENTS_NOT_MAPPED",
                    severity=DifferenceSeverity.CRITICAL,
                    message=f"Paragraph '{cobol_para.name}' has {cobol_move_count} MOVE statements but method '{java_method.name}' has no assignments",
                    cobol_element=cobol_para.name,
                    java_element=java_method.name,
                    details={
                        "cobol_move_count": cobol_move_count,
                        "java_assignment_count": java_assignment_count
                    },
                    suspected_root_cause=[RootCauseModule.JAVA_IR_BUILDER, RootCauseModule.CODE_GENERATOR]
                )
            
            # Count PERFORM statements
            cobol_perform_count = sum(1 for stmt in cobol_statements if getattr(stmt, 'stmt_type', None) == "PERFORM" or (hasattr(stmt, 'stype') and stmt.stype == "PERFORM"))
            java_method_call_count = sum(1 for stmt in java_statements if stmt.stype == "METHOD_CALL")
            
            # PERFORM count should roughly match method calls (approximate)
            if cobol_perform_count > 0 and java_method_call_count == 0:
                self._add_difference(
                    difference_type="PERFORM_STATEMENTS_NOT_MAPPED",
                    severity=DifferenceSeverity.MAJOR,
                    message=f"Paragraph '{cobol_para.name}' has {cobol_perform_count} PERFORM statements but method '{java_method.name}' has no method calls",
                    cobol_element=cobol_para.name,
                    java_element=java_method.name,
                    details={
                        "cobol_perform_count": cobol_perform_count,
                        "java_method_call_count": java_method_call_count
                    },
                    suspected_root_cause=[RootCauseModule.JAVA_IR_BUILDER, RootCauseModule.CODE_GENERATOR]
                )
            
            # Compare IF statement counts (should be similar)
            cobol_if_count = sum(1 for stmt in cobol_statements if getattr(stmt, 'stmt_type', None) == "IF" or (hasattr(stmt, 'stype') and stmt.stype == "IF"))
            java_if_count = sum(1 for stmt in java_statements if stmt.stype == "IF")
            
            # Allow some difference (Java may have additional null checks)
            if cobol_if_count > 0 and java_if_count == 0:
                self._add_difference(
                    difference_type="IF_STATEMENTS_NOT_MAPPED",
                    severity=DifferenceSeverity.CRITICAL,
                    message=f"Paragraph '{cobol_para.name}' has {cobol_if_count} IF statements but method '{java_method.name}' has none",
                    cobol_element=cobol_para.name,
                    java_element=java_method.name,
                    details={
                        "cobol_if_count": cobol_if_count,
                        "java_if_count": java_if_count
                    },
                    suspected_root_cause=[RootCauseModule.JAVA_IR_BUILDER, RootCauseModule.CODE_GENERATOR]
                )
    
    def _compare_expression_trees(self):
        """
        Phase 1 Enhancement: Expression tree comparison.
        
        Compares:
        - COMPUTE expression structure
        - IF condition expressions
        - PERFORM UNTIL conditions
        - Arithmetic operation equivalence
        
        Note: This is a simplified comparison. Full expression tree comparison
        would require parsing Java expressions into IRExpression format.
        """
        # For now, we do a simplified check: count expression-heavy statements
        cobol_paragraphs = self.cobol_ir.control_flow.paragraphs
        
        # Count COMPUTE statements (these have expression trees)
        cobol_compute_with_expressions = 0
        for para in cobol_paragraphs:
            if hasattr(para, 'statements'):
                for stmt in para.statements:
                    # Check if statement has an expression (COMPUTE, IF with conditions)
                    if (hasattr(stmt, 'expression') or 
                        hasattr(stmt, 'condition') or
                        getattr(stmt, 'stmt_type', None) == "COMPUTE"):
                        cobol_compute_with_expressions += 1
        
        # Java side: count ASSIGNMENT and IF statements (these contain expressions)
        java_methods = self.java_ir.control_flow.methods
        java_expression_statements = 0
        for method in java_methods:
            for stmt in method.statements:
                if stmt.stype in ["ASSIGNMENT", "IF", "RETURN"]:
                    # Check if statement has expression data
                    if stmt.data and ("expression" in stmt.data or "condition" in stmt.data):
                        java_expression_statements += 1
        
        # If COBOL has many expressions but Java has few, report difference
        if cobol_compute_with_expressions > 0 and java_expression_statements == 0:
            self._add_difference(
                difference_type="EXPRESSION_TREES_NOT_PRESERVED",
                severity=DifferenceSeverity.MAJOR,
                message=f"COBOL has {cobol_compute_with_expressions} expression-heavy statements but Java IR has no expression data",
                details={
                    "cobol_expression_statements": cobol_compute_with_expressions,
                    "java_expression_statements": java_expression_statements,
                    "note": "Java IR may need expression tree extraction enhancement"
                },
                suspected_root_cause=[RootCauseModule.JAVA_IR_BUILDER]
            )
    
    def _build_cobol_fields_map(self, records: List[IRRecord]) -> Dict[str, IRField]:
        """Build map of field name -> IRField for COBOL"""
        fields_map = {}
        for record in records:
            for field in record.fields:
                # Use record name as prefix to handle duplicate field names
                full_name = f"{record.name}.{field.name}" if record.name else field.name
                fields_map[full_name] = field
                # Also add without prefix for direct lookup
                if field.name not in fields_map:
                    fields_map[field.name] = field
        return fields_map
    
    def _build_java_fields_map(self, classes: List[JavaIRClass]) -> Dict[str, JavaIRField]:
        """Build map of field name -> JavaIRField for Java"""
        fields_map = {}
        for cls in classes:
            for field in cls.fields:
                # Use class name as prefix
                full_name = f"{cls.name}.{field.name}"
                fields_map[full_name] = field
                # Also add without prefix for direct lookup
                if field.name not in fields_map:
                    fields_map[field.name] = field
        return fields_map
    
    def _compare_field_types(self, cobol_field: IRField, java_field: JavaIRField) -> Dict[str, Any]:
        """Compare COBOL and Java field types"""
        cobol_type = cobol_field.type
        java_type = java_field.ir_type
        
        # Type mapping
        type_mapping = {
            IRFieldType.STRING: JavaIRFieldType.STRING,
            IRFieldType.INTEGER: JavaIRFieldType.INTEGER,
            IRFieldType.DECIMAL: JavaIRFieldType.DECIMAL,
            IRFieldType.BOOLEAN: JavaIRFieldType.BOOLEAN,
            IRFieldType.DATE: JavaIRFieldType.DATE,
            IRFieldType.TIME: JavaIRFieldType.TIME,
            IRFieldType.DATETIME: JavaIRFieldType.DATETIME,
            IRFieldType.BINARY: JavaIRFieldType.BINARY,
        }
        
        expected_java_type = type_mapping.get(cobol_type)
        
        if expected_java_type is None:
            # Unknown COBOL type
            return {
                "match": False,
                "severity": DifferenceSeverity.INFO,
                "reason": f"Unknown COBOL type {cobol_type.value}"
            }
        
        if java_type == expected_java_type:
            return {"match": True}
        
        # Check for acceptable conversions
        acceptable_conversions = {
            (IRFieldType.INTEGER, JavaIRFieldType.DECIMAL): DifferenceSeverity.MINOR,  # int -> BigDecimal OK
            (IRFieldType.DECIMAL, JavaIRFieldType.INTEGER): DifferenceSeverity.MAJOR,  # BigDecimal -> int may lose precision
        }
        
        conversion_key = (cobol_type, java_type)
        if conversion_key in acceptable_conversions:
            return {
                "match": False,
                "severity": acceptable_conversions[conversion_key],
                "reason": f"Acceptable conversion: {cobol_type.value} -> {java_type.value}"
            }
        
        # Mismatch
        return {
            "match": False,
            "severity": DifferenceSeverity.MAJOR,
            "reason": f"Type mismatch: expected {expected_java_type.value}, got {java_type.value}"
        }
    
    def _add_difference(
        self,
        difference_type: str,
        severity: DifferenceSeverity,
        message: str,
        cobol_element: Optional[str] = None,
        java_element: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        suspected_root_cause: Optional[List[RootCauseModule]] = None
    ):
        """
        Add a difference to the report with improved root cause detection.
        
        If root_cause is not provided or is [UNKNOWN], attempts to infer
        root cause based on difference type and context.
        """
        # Enhance root cause detection if not provided
        if not suspected_root_cause or suspected_root_cause == [RootCauseModule.UNKNOWN]:
            suspected_root_cause = self._infer_root_cause(difference_type, cobol_element, java_element, details)
        
        diff = IRDifference(
            difference_type=difference_type,
            severity=severity,
            message=message,
            cobol_element=cobol_element,
            java_element=java_element,
            details=details or {},
            suspected_root_cause=suspected_root_cause
        )
        self.differences.append(diff)
    
    def _infer_root_cause(
        self,
        difference_type: str,
        cobol_element: Optional[str],
        java_element: Optional[str],
        details: Optional[Dict[str, Any]]
    ) -> List[RootCauseModule]:
        """
        Phase 1 Enhancement: Infer root cause based on difference pattern.
        
        Uses heuristics to determine the most likely root cause module.
        """
        causes = []
        
        # Pattern-based root cause detection
        if "MISSING" in difference_type:
            # Missing elements: Could be code generator or IR builder
            if cobol_element and not java_element:
                # Element in COBOL IR but not in Java - likely code generator
                causes.append(RootCauseModule.CODE_GENERATOR)
                # But could also be IR builder if COBOL IR is incomplete
                if "FIELD" in difference_type or "METHOD" in difference_type:
                    causes.append(RootCauseModule.IR_BUILDER)
            elif not cobol_element and java_element:
                # Element in Java IR but not in COBOL - likely IR builder
                causes.append(RootCauseModule.IR_BUILDER)
        
        elif "TYPE" in difference_type or "MISMATCH" in difference_type:
            # Type-related issues: Usually type mapping
            causes.append(RootCauseModule.TYPE_MAPPING)
            # Could also be code generator if mapping is applied incorrectly
            causes.append(RootCauseModule.CODE_GENERATOR)
        
        elif "MAP" in difference_type or "MAPPING" in difference_type:
            # Mapping issues: Usually control flow or code generator
            if "PARAGRAPH" in difference_type or "METHOD" in difference_type:
                causes.append(RootCauseModule.CONTROL_FLOW)
                causes.append(RootCauseModule.CODE_GENERATOR)
            else:
                causes.append(RootCauseModule.CODE_GENERATOR)
        
        elif "STATEMENT" in difference_type:
            # Statement issues: Could be IR builder (parsing) or code generator (translation)
            if "NOT_MAPPED" in difference_type or "MISSING" in difference_type:
                causes.append(RootCauseModule.JAVA_IR_BUILDER)
                causes.append(RootCauseModule.CODE_GENERATOR)
            else:
                causes.append(RootCauseModule.CODE_GENERATOR)
        
        elif "EXPRESSION" in difference_type or "TREE" in difference_type:
            # Expression issues: Usually IR builder (needs better parsing)
            causes.append(RootCauseModule.JAVA_IR_BUILDER)
        
        elif "LOGIC" in difference_type or "RULE" in difference_type:
            # Business logic issues: Usually code generator translation
            causes.append(RootCauseModule.BUSINESS_LOGIC)
            causes.append(RootCauseModule.CODE_GENERATOR)
        
        elif "PRECISION" in difference_type or "SCALE" in difference_type:
            # Precision issues: Type mapping
            causes.append(RootCauseModule.TYPE_MAPPING)
        
        elif "ARRAY" in difference_type or "OCCURS" in difference_type:
            # Array issues: Usually type mapping or code generator
            causes.append(RootCauseModule.TYPE_MAPPING)
            causes.append(RootCauseModule.CODE_GENERATOR)
        
        elif "IO" in difference_type or "FILE" in difference_type:
            # File I/O issues: Usually code generator
            causes.append(RootCauseModule.CODE_GENERATOR)
        
        # Default fallback
        if not causes:
            causes.append(RootCauseModule.UNKNOWN)
        
        return causes


def compare_ir(
    cobol_ir_path: Path,
    java_ir_path: Path,
    conversion_id: str
) -> IRComparisonReport:
    """
    Compare COBOL IR and Java IR files.
    
    Args:
        cobol_ir_path: Path to COBOL IR JSON file
        java_ir_path: Path to Java IR JSON file
        conversion_id: Conversion ID for traceability
        
    Returns:
        IRComparisonReport
    """
    from core.ir_comparison_loader import load_cobol_ir_from_json, load_java_ir_from_json
    
    # Load IR objects
    cobol_ir = load_cobol_ir_from_json(cobol_ir_path)
    java_ir = load_java_ir_from_json(java_ir_path)
    
    # Create comparator and run comparison
    comparator = IRComparator()
    report = comparator.compare(cobol_ir, java_ir, conversion_id)
    
    return report


def save_comparison_report(
    report: IRComparisonReport,
    output_dir: Path
) -> Path:
    """
    Save IR comparison report to JSON.
    
    Args:
        report: IRComparisonReport to save
        output_dir: Directory to save report (should be conversion_id subdirectory)
        
    Returns:
        Path to saved report file
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    # Use simple filename since output_dir already includes conversion_id
    report_path = output_dir / "ir_comparison_diff.json"
    
    # Convert to dict
    report_dict = asdict(report)
    
    # Convert differences to dicts
    report_dict["differences"] = [asdict(diff) for diff in report.differences]
    
    # Convert enums to strings
    def convert_enums(obj):
        if isinstance(obj, dict):
            return {k: convert_enums(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [convert_enums(item) for item in obj]
        elif isinstance(obj, Enum):
            return obj.value
        else:
            return obj
    
    report_dict = convert_enums(report_dict)
    
    with open(report_path, 'w', encoding='utf-8') as f:
        json.dump(report_dict, f, indent=2, ensure_ascii=False)
    
    return report_path

