"""
Validators Package
Contains validation and analysis tools for code generation
"""

from .project_structure_analyzer import (
    ProjectStructureAnalyzer,
    ProjectContext,
    PackageInfo,
    ClassInfo,
    MethodInfo
)
from .project_structure_awareness import (
    ProjectStructureAwareness,
    ImportStatement,
    ValidationResult
)
from .dependency_tracker import (
    CompleteDependencyTracker,
    ClassUsage,
    DependencyResult
)
from .api_signature_validator import (
    APISignatureValidator,
    MethodCall,
    VariableDeclaration,
    APIValidationResult
)
from .dead_code_detector import (
    DeadCodeDetector,
    UnreachableCodeIssue,
    UnreachableReason,
    DeadCodeResult
)
from .class_definition_checker import (
    ClassDefinitionChecker,
    FalseAssumption,
    ClassDefinitionResult
)
from .object_reference_validator import (
    ObjectReferenceValidator,
    ObjectReferenceIssue,
    ObjectReferenceResult
)
from .validation_orchestrator import (
    ValidationOrchestrator,
    validate_and_fix_java_code
)

__all__ = [
    'ProjectStructureAnalyzer',
    'ProjectContext',
    'PackageInfo',
    'ClassInfo',
    'MethodInfo',
    'ProjectStructureAwareness',
    'ImportStatement',
    'ValidationResult',
    'CompleteDependencyTracker',
    'ClassUsage',
    'DependencyResult',
    'APISignatureValidator',
    'MethodCall',
    'VariableDeclaration',
    'APIValidationResult',
    'DeadCodeDetector',
    'UnreachableCodeIssue',
    'UnreachableReason',
    'DeadCodeResult',
    'ClassDefinitionChecker',
    'FalseAssumption',
    'ClassDefinitionResult',
    'ObjectReferenceValidator',
    'ObjectReferenceIssue',
    'ObjectReferenceResult',
    'ValidationOrchestrator',
    'validate_and_fix_java_code'
]
