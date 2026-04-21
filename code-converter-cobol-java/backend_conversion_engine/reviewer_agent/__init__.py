"""
Stage 5 Reviewer Agent - Python Implementation

A method-level validation agent that sits between JavaCodeGenerator (Phase 2) 
and Gate C (Compilation) in the COBOL-to-Java conversion pipeline.
"""

from .core import ReviewerAgent, ValidationManager
from .models import (
    MethodValidationRequest,
    ValidationResult,
    ValidationIssue,
    ValidationMetrics,
    FeedbackJSON,
)
from .error import ErrorHandler, CircuitBreakerManager, OperatorNotificationSystem
from .validation import IntentValidator
from .feedback import FeedbackGenerator

__version__ = "1.0.0"

__all__ = [
    "ReviewerAgent",
    "ValidationManager",
    "MethodValidationRequest",
    "ValidationResult",
    "ValidationIssue",
    "ValidationMetrics",
    "FeedbackJSON",
    "ErrorHandler",
    "CircuitBreakerManager",
    "OperatorNotificationSystem",
    "IntentValidator",
    "FeedbackGenerator",
]