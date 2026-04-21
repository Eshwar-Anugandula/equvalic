"""Import analysis data models."""

from dataclasses import dataclass
from typing import List, Dict, Optional
from dataclasses_json import dataclass_json


@dataclass_json
@dataclass
class FrameworkMethodUsage:
    """Represents usage of a framework method in code."""
    
    method_call: str  # e.g., "CobolMath.add()"
    return_type: str  # e.g., "BigDecimal"
    required_imports: List[str]  # e.g., ["java.math.BigDecimal"]
    line_number: int


@dataclass_json
@dataclass
class ImportIssue:
    """Represents an import-related issue."""
    
    issue_type: str  # "missing", "redundant", "shadowing", "framework"
    description: str
    suggested_import: str
    line_number: int
    severity: str  # "error", "warning", "suggestion"


@dataclass_json
@dataclass
class ImportAnalysisResult:
    """Result of import analysis."""
    
    required_imports: List[str]
    missing_imports: List[str]  # Only imports not in existing class imports
    import_issues: List[ImportIssue]
    framework_usages: List[FrameworkMethodUsage]  # Detected framework method calls


@dataclass_json
@dataclass
class MethodSignature:
    """Represents a method signature with return type and parameters."""
    
    method_name: str
    return_type: str
    parameters: List[str]
    required_imports: List[str]


@dataclass_json
@dataclass
class StaticKnowledgeBase:
    """Static knowledge base for framework methods and their requirements."""
    
    cobol_math_methods: Dict[str, MethodSignature]
    data_serialization_methods: Dict[str, MethodSignature]
    framework_class_imports: Dict[str, List[str]]