"""Error handling and validation result models."""

from dataclasses import dataclass
from typing import List, Optional
from dataclasses_json import dataclass_json


@dataclass_json
@dataclass
class MissingImplementation:
    """Represents a missing implementation in Java code."""
    
    cobol_statement: str
    expected_java_pattern: str
    severity: str = "error"


@dataclass_json
@dataclass
class FieldMismatch:
    """Represents a field name mismatch between COBOL and Java."""
    
    cobol_field: str
    java_field: str
    expected_java_field: str
    line_number: int


@dataclass_json
@dataclass
class TypeInconsistency:
    """Represents a type inconsistency between registry and usage."""
    
    field_name: str
    registry_type: str
    usage_type: str
    line_number: int


@dataclass_json
@dataclass
class IntentValidationResult:
    """Result of intent validation comparing COBOL IR to Java implementation."""
    
    is_consistent: bool
    missing_implementations: List[MissingImplementation]
    logic_discrepancies: List[str]
    rounded_flag_issues: List[str]


@dataclass_json
@dataclass
class RegistryValidationResult:
    """Result of variable registry validation."""
    
    is_valid: bool
    field_mismatches: List[FieldMismatch]
    type_inconsistencies: List[TypeInconsistency]
    missing_fields: List[str]
    naming_violations: List[str]


@dataclass_json
@dataclass
class SyntaxError:
    """Represents a syntax error in Java code."""
    
    line_number: int
    error_type: str
    description: str
    suggested_fix: str


@dataclass_json
@dataclass
class ConstructorIssue:
    """Represents an issue with constructor usage."""
    
    class_name: str
    line_number: int
    issue_type: str  # "missing_properties", "incorrect_parameters", "pattern_violation"
    description: str
    suggested_fix: str


@dataclass_json
@dataclass
class VariableShadowingIssue:
    """Represents a variable shadowing issue."""
    
    local_variable_name: str
    shadowed_type: str  # "class_field" or "method_parameter"
    shadowed_name: str
    suggested_rename: str
    line_number: int


@dataclass_json
@dataclass
class MethodVisibilityIssue:
    """Represents a method visibility access issue."""
    
    method_call: str
    called_class: str
    visibility_level: str  # "private", "protected", "package"
    line_number: int
    suggested_fix: str


@dataclass_json
@dataclass
class LoggerClassNameIssue:
    """Represents a logger class name mismatch issue."""
    
    actual_class_name: str
    logger_class_name: str
    line_number: int
    suggested_fix: str


@dataclass_json
@dataclass
class CompilationValidationResult:
    """Result of compilation validation."""
    
    is_compilation_ready: bool
    syntax_errors: List[SyntaxError]
    constructor_issues: List[ConstructorIssue]
    shadowing_issues: List[VariableShadowingIssue]
    visibility_issues: List[MethodVisibilityIssue]
    logger_issues: List[LoggerClassNameIssue]
    error_categories: List[str]  # ["import", "registry", "constructor", "syntax", "logic", "shadowing", "logger"]