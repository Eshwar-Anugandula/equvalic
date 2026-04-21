"""
Shared Module

Common utilities, interfaces, and data models used across modules.
"""
from .exceptions import (
    ModuleError,
    AnalysisError,
    GenerationError,
    TestingError,
    ValidationError
)
from .models import (
    ModuleResult,
    ArtifactInfo,
    ConversionMetadata
)
from .interfaces import (
    IModule,
    IObservable,
    ICacheable
)

__all__ = [
    # Exceptions
    'ModuleError',
    'AnalysisError',
    'GenerationError',
    'TestingError',
    'ValidationError',
    # Models
    'ModuleResult',
    'ArtifactInfo',
    'ConversionMetadata',
    # Interfaces
    'IModule',
    'IObservable',
    'ICacheable'
]

