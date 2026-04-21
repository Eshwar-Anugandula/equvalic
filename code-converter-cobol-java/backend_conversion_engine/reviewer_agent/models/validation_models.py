"""Core validation data models."""

from dataclasses import dataclass
from typing import List, Optional, Dict, Any
from dataclasses_json import dataclass_json


@dataclass_json
@dataclass
class ValidationIssue:
    """Represents a validation issue found in Java code."""
    
    issue_type: str
    severity: str  # "error", "warning", "suggestion"
    description: str
    suggested_fix: str
    

@dataclass_json
@dataclass
class ValidationMetrics:
    """Performance and timing metrics for validation."""
    
    validation_time_ms: int
    issues_found: int
    iteration_count: int
    status: str


@dataclass_json
@dataclass
class ValidationResult:
    """Result of a validation operation."""
    
    is_valid: bool
    issues: List[ValidationIssue]
    feedback: Optional['FeedbackJSON']
    metrics: ValidationMetrics


@dataclass_json
@dataclass
class MethodIssue:
    """Represents an issue found in a specific method."""
    
    line_number: int
    issue_type: str
    severity: str
    description: str
    suggested_fix: str
    context_snippet: str
    cobol_reference: str


@dataclass_json
@dataclass
class ValidationSummary:
    """Summary of validation results."""
    
    total_issues: int
    error_count: int
    warning_count: int
    suggestion_count: int
    validation_time_ms: int
    iteration_count: int


@dataclass_json
@dataclass
class FeedbackJSON:
    """Structured feedback in JSON format for JavaCodeGenerator."""
    
    method_signature: str
    is_valid: bool
    issues: List[MethodIssue]
    summary: ValidationSummary


@dataclass_json
@dataclass
class MethodValidationRequest:
    """Request for method validation containing all necessary context."""
    
    method_signature: str
    method_body: str
    cobol_ir_paragraph: 'CobolIRParagraph'
    variable_registry: 'VariableRegistry'
    class_level_imports: List[str]
    class_name: str
    iteration_count: int
    existing_class_fields: List[str] = None
    method_parameters: List[str] = None
    pipeline_context: Dict[str, Any] = None
    
    def __post_init__(self):
        if self.existing_class_fields is None:
            self.existing_class_fields = []
        if self.method_parameters is None:
            self.method_parameters = []
        if self.pipeline_context is None:
            self.pipeline_context = {}