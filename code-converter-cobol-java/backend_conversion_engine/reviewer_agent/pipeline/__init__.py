"""
Pipeline integration components for Stage 5 Reviewer Agent.

This module provides the integration layer between the ReviewerAgent and the
COBOL-to-Java conversion pipeline, implementing Gate B.2 as a mandatory
validation checkpoint between Phase 2 (JavaCodeGenerator) and Gate C (Compilation).
"""

from .pipeline_orchestrator import PipelineOrchestrator
from .java_code_generator_interface import (
    JavaCodeGeneratorInterface,
    MockJavaCodeGeneratorInterface,
    MethodGenerationEvent,
    CorrectionRequest,
    CorrectionResponse
)
from .gate_c_interface import (
    GateCInterface,
    MockGateCInterface,
    MethodReadinessSignal,
    GateCReadinessStatus,
    CompilationRequest,
    CompilationResponse
)
from .pipeline_context import (
    PipelineContext, 
    PipelineStage,
    MethodContext,
    MethodStatus,
    StageTransition
)
from .pipeline_config import (
    PipelineConfig,
    PipelineMode,
    ValidationStrategy
)

__all__ = [
    "PipelineOrchestrator",
    "JavaCodeGeneratorInterface", 
    "MockJavaCodeGeneratorInterface",
    "MethodGenerationEvent",
    "CorrectionRequest",
    "CorrectionResponse",
    "GateCInterface",
    "MockGateCInterface",
    "MethodReadinessSignal",
    "GateCReadinessStatus",
    "CompilationRequest",
    "CompilationResponse",
    "PipelineContext",
    "PipelineStage",
    "MethodContext",
    "MethodStatus",
    "StageTransition",
    "PipelineConfig",
    "PipelineMode",
    "ValidationStrategy",
]