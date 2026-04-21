"""
Pipeline context and stage management for Stage 5 Reviewer Agent.

This module defines the context and stage tracking for method validation
within the COBOL-to-Java conversion pipeline.
"""

from dataclasses import dataclass, field
from typing import Optional, Dict, Any, List
from datetime import datetime
from enum import Enum
import uuid

from ..models import MethodValidationRequest, ValidationResult, FeedbackJSON


class PipelineStage(Enum):
    """Pipeline stages for method processing."""
    PHASE_2_GENERATION = "phase_2_generation"
    GATE_B2_VALIDATION = "gate_b2_validation"
    GATE_B2_CORRECTION = "gate_b2_correction"
    GATE_C_COMPILATION = "gate_c_compilation"
    COMPLETED = "completed"
    FAILED = "failed"
    ESCALATED = "escalated"


class MethodStatus(Enum):
    """Status of method processing."""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    VALIDATED = "validated"
    NEEDS_CORRECTION = "needs_correction"
    CORRECTING = "correcting"
    READY_FOR_GATE_C = "ready_for_gate_c"
    COMPLETED = "completed"
    FAILED = "failed"
    ESCALATED = "escalated"


@dataclass
class StageTransition:
    """Represents a transition between pipeline stages."""
    from_stage: PipelineStage
    to_stage: PipelineStage
    timestamp: datetime
    duration_ms: Optional[int] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class MethodContext:
    """
    Context for a single method being processed through the pipeline.
    
    This tracks the complete lifecycle of a method from Phase 2 generation
    through Gate B.2 validation to Gate C compilation readiness.
    """
    
    # Unique identifiers
    method_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    class_name: str = ""
    method_signature: str = ""
    
    # Current state
    current_stage: PipelineStage = PipelineStage.PHASE_2_GENERATION
    status: MethodStatus = MethodStatus.PENDING
    
    # Timing information
    created_at: datetime = field(default_factory=datetime.now)
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    
    # Stage transitions
    stage_transitions: List[StageTransition] = field(default_factory=list)
    
    # Validation context
    validation_request: Optional[MethodValidationRequest] = None
    validation_results: List[ValidationResult] = field(default_factory=list)
    correction_cycle_count: int = 0
    
    # Pipeline integration data
    phase_2_completion_data: Dict[str, Any] = field(default_factory=dict)
    gate_c_handoff_data: Dict[str, Any] = field(default_factory=dict)
    
    # Error and escalation tracking
    errors: List[Dict[str, Any]] = field(default_factory=list)
    escalation_reason: Optional[str] = None
    
    # Custom metadata
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def transition_to_stage(self, new_stage: PipelineStage, metadata: Optional[Dict[str, Any]] = None) -> None:
        """
        Transition to a new pipeline stage.
        
        Args:
            new_stage: The stage to transition to
            metadata: Optional metadata for the transition
        """
        if metadata is None:
            metadata = {}
        
        # Calculate duration if we have a previous transition
        duration_ms = None
        if self.stage_transitions:
            last_transition = self.stage_transitions[-1]
            duration_ms = int((datetime.now() - last_transition.timestamp).total_seconds() * 1000)
        
        # Create transition record
        transition = StageTransition(
            from_stage=self.current_stage,
            to_stage=new_stage,
            timestamp=datetime.now(),
            duration_ms=duration_ms,
            metadata=metadata
        )
        
        self.stage_transitions.append(transition)
        self.current_stage = new_stage
        
        # Update status based on stage
        self._update_status_from_stage(new_stage)
    
    def _update_status_from_stage(self, stage: PipelineStage) -> None:
        """Update method status based on current stage."""
        stage_to_status = {
            PipelineStage.PHASE_2_GENERATION: MethodStatus.PENDING,
            PipelineStage.GATE_B2_VALIDATION: MethodStatus.IN_PROGRESS,
            PipelineStage.GATE_B2_CORRECTION: MethodStatus.CORRECTING,
            PipelineStage.GATE_C_COMPILATION: MethodStatus.READY_FOR_GATE_C,
            PipelineStage.COMPLETED: MethodStatus.COMPLETED,
            PipelineStage.FAILED: MethodStatus.FAILED,
            PipelineStage.ESCALATED: MethodStatus.ESCALATED,
        }
        
        self.status = stage_to_status.get(stage, MethodStatus.IN_PROGRESS)
    
    def add_validation_result(self, result: ValidationResult) -> None:
        """Add a validation result to the context."""
        self.validation_results.append(result)
        
        # Update status based on validation result
        if result.is_valid:
            if self.current_stage == PipelineStage.GATE_B2_VALIDATION:
                self.status = MethodStatus.VALIDATED
        else:
            if self.current_stage == PipelineStage.GATE_B2_VALIDATION:
                self.status = MethodStatus.NEEDS_CORRECTION
    
    def increment_correction_cycle(self) -> None:
        """Increment the correction cycle count."""
        self.correction_cycle_count += 1
    
    def add_error(self, error_type: str, error_message: str, error_data: Optional[Dict[str, Any]] = None) -> None:
        """Add an error to the context."""
        error_record = {
            "type": error_type,
            "message": error_message,
            "timestamp": datetime.now().isoformat(),
            "data": error_data or {}
        }
        self.errors.append(error_record)
    
    def escalate(self, reason: str) -> None:
        """Escalate the method for manual review."""
        self.escalation_reason = reason
        self.transition_to_stage(PipelineStage.ESCALATED, {"reason": reason})
    
    def mark_completed(self) -> None:
        """Mark the method as completed."""
        self.completed_at = datetime.now()
        self.transition_to_stage(PipelineStage.COMPLETED)
    
    def mark_failed(self, reason: str) -> None:
        """Mark the method as failed."""
        self.completed_at = datetime.now()
        self.add_error("PIPELINE_FAILURE", reason)
        self.transition_to_stage(PipelineStage.FAILED, {"reason": reason})
    
    def get_total_processing_time_ms(self) -> Optional[int]:
        """Get total processing time in milliseconds."""
        if self.started_at and self.completed_at:
            return int((self.completed_at - self.started_at).total_seconds() * 1000)
        elif self.started_at:
            return int((datetime.now() - self.started_at).total_seconds() * 1000)
        return None
    
    def get_stage_duration_ms(self, stage: PipelineStage) -> Optional[int]:
        """Get duration spent in a specific stage."""
        stage_transitions = [t for t in self.stage_transitions if t.to_stage == stage]
        if not stage_transitions:
            return None
        
        # Find the transition that entered this stage
        enter_transition = stage_transitions[0]
        
        # Find the transition that exited this stage (if any)
        exit_transitions = [t for t in self.stage_transitions 
                          if t.from_stage == stage and t.timestamp > enter_transition.timestamp]
        
        if exit_transitions:
            exit_transition = exit_transitions[0]
            return int((exit_transition.timestamp - enter_transition.timestamp).total_seconds() * 1000)
        elif self.current_stage == stage:
            # Still in this stage
            return int((datetime.now() - enter_transition.timestamp).total_seconds() * 1000)
        
        return None
    
    def get_latest_validation_result(self) -> Optional[ValidationResult]:
        """Get the most recent validation result."""
        return self.validation_results[-1] if self.validation_results else None
    
    def has_validation_errors(self) -> bool:
        """Check if the latest validation has errors."""
        latest_result = self.get_latest_validation_result()
        return latest_result is not None and not latest_result.is_valid
    
    def is_ready_for_gate_c(self) -> bool:
        """Check if the method is ready for Gate C."""
        return (
            self.status == MethodStatus.READY_FOR_GATE_C or
            self.current_stage == PipelineStage.GATE_C_COMPILATION
        )
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert context to dictionary for serialization."""
        return {
            "method_id": self.method_id,
            "class_name": self.class_name,
            "method_signature": self.method_signature,
            "current_stage": self.current_stage.value,
            "status": self.status.value,
            "created_at": self.created_at.isoformat(),
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "correction_cycle_count": self.correction_cycle_count,
            "total_processing_time_ms": self.get_total_processing_time_ms(),
            "stage_transitions": [
                {
                    "from_stage": t.from_stage.value,
                    "to_stage": t.to_stage.value,
                    "timestamp": t.timestamp.isoformat(),
                    "duration_ms": t.duration_ms,
                    "metadata": t.metadata
                }
                for t in self.stage_transitions
            ],
            "validation_results_count": len(self.validation_results),
            "errors_count": len(self.errors),
            "escalation_reason": self.escalation_reason,
            "metadata": self.metadata
        }


@dataclass
class PipelineContext:
    """
    Overall context for pipeline processing.
    
    This manages the state of all methods being processed through
    the pipeline and provides coordination between components.
    """
    
    # Pipeline identification
    pipeline_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: datetime = field(default_factory=datetime.now)
    
    # Method contexts
    method_contexts: Dict[str, MethodContext] = field(default_factory=dict)
    
    # Pipeline statistics
    total_methods_processed: int = 0
    successful_methods: int = 0
    failed_methods: int = 0
    escalated_methods: int = 0
    
    # Configuration and metadata
    pipeline_config: Optional[Dict[str, Any]] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def add_method_context(self, context: MethodContext) -> None:
        """Add a method context to the pipeline."""
        self.method_contexts[context.method_id] = context
        self.total_methods_processed += 1
    
    def get_method_context(self, method_id: str) -> Optional[MethodContext]:
        """Get a method context by ID."""
        return self.method_contexts.get(method_id)
    
    def get_methods_by_status(self, status: MethodStatus) -> List[MethodContext]:
        """Get all methods with a specific status."""
        return [ctx for ctx in self.method_contexts.values() if ctx.status == status]
    
    def get_methods_by_stage(self, stage: PipelineStage) -> List[MethodContext]:
        """Get all methods in a specific stage."""
        return [ctx for ctx in self.method_contexts.values() if ctx.current_stage == stage]
    
    def update_statistics(self) -> None:
        """Update pipeline statistics based on current method states."""
        self.successful_methods = len(self.get_methods_by_status(MethodStatus.COMPLETED))
        self.failed_methods = len(self.get_methods_by_status(MethodStatus.FAILED))
        self.escalated_methods = len(self.get_methods_by_status(MethodStatus.ESCALATED))
    
    def get_pipeline_summary(self) -> Dict[str, Any]:
        """Get a summary of pipeline processing."""
        self.update_statistics()
        
        return {
            "pipeline_id": self.pipeline_id,
            "created_at": self.created_at.isoformat(),
            "total_methods": self.total_methods_processed,
            "successful_methods": self.successful_methods,
            "failed_methods": self.failed_methods,
            "escalated_methods": self.escalated_methods,
            "active_methods": len(self.get_methods_by_status(MethodStatus.IN_PROGRESS)),
            "pending_methods": len(self.get_methods_by_status(MethodStatus.PENDING)),
            "methods_needing_correction": len(self.get_methods_by_status(MethodStatus.NEEDS_CORRECTION)),
            "methods_ready_for_gate_c": len(self.get_methods_by_status(MethodStatus.READY_FOR_GATE_C)),
        }