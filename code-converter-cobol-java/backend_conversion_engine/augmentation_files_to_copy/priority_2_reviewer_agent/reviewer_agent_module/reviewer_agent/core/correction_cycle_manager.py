"""
Correction Cycle Manager for multi-pass validation and correction.

This module implements the feedback loop coordination between the Reviewer Agent
and JavaCodeGenerator (Phase 2), managing iteration limits and escalation logic.
"""

import asyncio
import time
from typing import Dict, List, Optional, Callable, Any, Tuple
from dataclasses import dataclass
from enum import Enum
from loguru import logger

from ..models import (
    MethodValidationRequest,
    ValidationResult,
    FeedbackJSON,
    ValidationMetrics,
    MethodIssue,
)
from ..error import ErrorHandler


class CorrectionStatus(Enum):
    """Status of correction cycle."""
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    ESCALATED = "escalated"
    FAILED = "failed"


@dataclass
class CorrectionCycleResult:
    """Result of a complete correction cycle."""
    
    status: CorrectionStatus
    final_validation_result: ValidationResult
    iteration_count: int
    total_time_ms: int
    escalation_reason: Optional[str] = None
    corrected_method_body: Optional[str] = None


@dataclass
class JavaCodeGeneratorInterface:
    """Interface for communicating with JavaCodeGenerator (Phase 2)."""
    
    apply_corrections: Callable[[str, FeedbackJSON], str]  # Returns corrected method body
    is_available: Callable[[], bool]
    get_status: Callable[[], str]


@dataclass
class GateCProgressionSignal:
    """Signal for Gate C progression readiness."""
    
    method_signature: str
    class_name: str
    is_ready: bool
    validation_result: ValidationResult
    corrected_method_body: Optional[str] = None
    escalation_required: bool = False
    escalation_reason: Optional[str] = None


class CorrectionCycleManager:
    """
    Manages multi-pass correction cycles between Reviewer Agent and JavaCodeGenerator.
    
    Coordinates feedback loops, enforces iteration limits, and handles escalation logic
    for methods that cannot be automatically corrected.
    """
    
    def __init__(
        self,
        max_iterations: int = 5,                # ← UPDATED: 5 iterations
        correction_timeout_seconds: int = 120,  # ← UPDATED: 2 minutes
        enable_escalation: bool = True,
        java_code_generator: Optional[JavaCodeGeneratorInterface] = None,
        validation_manager: Optional['ValidationManager'] = None
    ):
        """
        Initialize the CorrectionCycleManager.
        
        Args:
            max_iterations: Maximum number of correction iterations (default: 5)
            correction_timeout_seconds: Timeout for entire correction cycle (default: 120s)
            enable_escalation: Whether to enable escalation to manual review
            java_code_generator: Interface to JavaCodeGenerator for applying corrections
            validation_manager: ValidationManager for re-validation during cycles
        """
        self.max_iterations = max_iterations
        self.correction_timeout_seconds = correction_timeout_seconds
        self.enable_escalation = enable_escalation
        self.java_code_generator = java_code_generator
        self.validation_manager = validation_manager
        
        # Error handling
        self.error_handler = ErrorHandler()
        
        # Active correction cycles
        self._active_cycles: Dict[str, asyncio.Task] = {}
        
        # Metrics and monitoring
        self._cycle_metrics: Dict[str, Any] = {
            "total_cycles": 0,
            "successful_cycles": 0,
            "escalated_cycles": 0,
            "failed_cycles": 0,
            "average_iterations": 0.0,
            "average_cycle_time_ms": 0.0,
        }
        
        # Gate C progression callbacks
        self._gate_c_callbacks: List[Callable[[GateCProgressionSignal], None]] = []
        
        logger.info(
            f"CorrectionCycleManager initialized with max_iterations={max_iterations}, "
            f"timeout={correction_timeout_seconds}s, escalation_enabled={enable_escalation}"
        )
    
    async def start_correction_cycle(
        self,
        initial_request: MethodValidationRequest,
        initial_validation_result: ValidationResult
    ) -> CorrectionCycleResult:
        """
        Start a multi-pass correction cycle for a method.
        
        Args:
            initial_request: The initial validation request
            initial_validation_result: Result of initial validation
            
        Returns:
            CorrectionCycleResult with final status and results
        """
        cycle_id = f"{initial_request.class_name}::{initial_request.method_signature}::{int(time.time() * 1000)}"
        start_time = time.time()
        
        logger.info(f"Starting correction cycle: {cycle_id}")
        
        try:
            # Check if method is already valid
            if initial_validation_result.is_valid:
                logger.info(f"Method already valid, no correction needed: {cycle_id}")
                await self._signal_gate_c_progression(
                    initial_request,
                    initial_validation_result,
                    ready=True
                )
                return CorrectionCycleResult(
                    status=CorrectionStatus.COMPLETED,
                    final_validation_result=initial_validation_result,
                    iteration_count=0,
                    total_time_ms=int((time.time() - start_time) * 1000)
                )
            
            # Start the correction cycle with timeout
            cycle_task = asyncio.create_task(
                self._run_correction_cycle(cycle_id, initial_request, initial_validation_result)
            )
            self._active_cycles[cycle_id] = cycle_task
            
            try:
                result = await asyncio.wait_for(
                    cycle_task,
                    timeout=self.correction_timeout_seconds
                )
                
                # Update metrics
                await self._update_cycle_metrics(result, start_time)
                
                return result
                
            except asyncio.TimeoutError:
                logger.error(f"Correction cycle timed out: {cycle_id}")
                cycle_task.cancel()
                
                # Create escalation result
                escalation_result = CorrectionCycleResult(
                    status=CorrectionStatus.ESCALATED,
                    final_validation_result=initial_validation_result,
                    iteration_count=0,
                    total_time_ms=int((time.time() - start_time) * 1000),
                    escalation_reason=f"Correction cycle timed out after {self.correction_timeout_seconds}s"
                )
                
                await self._handle_escalation(initial_request, escalation_result)
                return escalation_result
        
        except Exception as e:
            logger.error(f"Error in correction cycle: {cycle_id} - {e}")
            await self.error_handler.handle_error(e, {
                "cycle_id": cycle_id,
                "method_signature": initial_request.method_signature,
                "class_name": initial_request.class_name
            })
            
            return CorrectionCycleResult(
                status=CorrectionStatus.FAILED,
                final_validation_result=initial_validation_result,
                iteration_count=0,
                total_time_ms=int((time.time() - start_time) * 1000),
                escalation_reason=f"Correction cycle failed: {str(e)}"
            )
        
        finally:
            # Clean up active cycle
            self._active_cycles.pop(cycle_id, None)
    
    async def _run_correction_cycle(
        self,
        cycle_id: str,
        initial_request: MethodValidationRequest,
        current_validation_result: ValidationResult
    ) -> CorrectionCycleResult:
        """
        Run the actual correction cycle with iteration management.
        
        Args:
            cycle_id: Unique identifier for this cycle
            initial_request: The initial validation request
            current_validation_result: Current validation result
            
        Returns:
            CorrectionCycleResult with final status
        """
        current_method_body = initial_request.method_body
        iteration_count = 0
        start_time = time.time()
        
        while iteration_count < self.max_iterations:
            iteration_count += 1
            logger.debug(f"Correction iteration {iteration_count}/{self.max_iterations}: {cycle_id}")
            
            # Check if we have a JavaCodeGenerator interface
            if not self.java_code_generator or not self.java_code_generator.is_available():
                logger.warning(f"JavaCodeGenerator not available for correction: {cycle_id}")
                return await self._create_escalation_result(
                    initial_request,
                    current_validation_result,
                    iteration_count,
                    start_time,
                    "JavaCodeGenerator not available"
                )
            
            # Apply corrections using JavaCodeGenerator
            try:
                corrected_method_body = await self._apply_corrections(
                    current_method_body,
                    current_validation_result.feedback
                )
                
                if corrected_method_body == current_method_body:
                    logger.warning(f"No changes applied by JavaCodeGenerator: {cycle_id}")
                    return await self._create_escalation_result(
                        initial_request,
                        current_validation_result,
                        iteration_count,
                        start_time,
                        "JavaCodeGenerator made no changes"
                    )
                
                current_method_body = corrected_method_body
                
            except Exception as e:
                logger.error(f"Error applying corrections: {cycle_id} - {e}")
                return await self._create_escalation_result(
                    initial_request,
                    current_validation_result,
                    iteration_count,
                    start_time,
                    f"Error applying corrections: {str(e)}"
                )
            
            # Re-validate the corrected method
            if not self.validation_manager:
                logger.warning(f"ValidationManager not available for re-validation: {cycle_id}")
                return await self._create_escalation_result(
                    initial_request,
                    current_validation_result,
                    iteration_count,
                    start_time,
                    "ValidationManager not available for re-validation"
                )
            
            # Create updated request for re-validation
            updated_request = MethodValidationRequest(
                method_signature=initial_request.method_signature,
                method_body=current_method_body,
                cobol_ir_paragraph=initial_request.cobol_ir_paragraph,
                variable_registry=initial_request.variable_registry,
                class_level_imports=initial_request.class_level_imports,
                class_name=initial_request.class_name,
                iteration_count=iteration_count
            )
            
            # Re-validate using ValidationManager
            try:
                current_validation_result = await self.validation_manager.re_validate_method(updated_request)
            except Exception as e:
                logger.error(f"Error during re-validation: {cycle_id} - {e}")
                return await self._create_escalation_result(
                    initial_request,
                    current_validation_result,
                    iteration_count,
                    start_time,
                    f"Re-validation failed: {str(e)}"
                )
            
            # Check if method is now valid
            if current_validation_result.is_valid:
                logger.info(f"Method corrected successfully after {iteration_count} iterations: {cycle_id}")
                
                final_result = CorrectionCycleResult(
                    status=CorrectionStatus.COMPLETED,
                    final_validation_result=current_validation_result,
                    iteration_count=iteration_count,
                    total_time_ms=int((time.time() - start_time) * 1000),
                    corrected_method_body=current_method_body
                )
                
                # Signal Gate C progression
                await self._signal_gate_c_progression(
                    updated_request,
                    current_validation_result,
                    ready=True,
                    corrected_method_body=current_method_body
                )
                
                return final_result
        
        # Maximum iterations reached without success
        logger.warning(f"Maximum iterations reached without success: {cycle_id}")
        return await self._create_escalation_result(
            initial_request,
            current_validation_result,
            iteration_count,
            start_time,
            f"Maximum iterations ({self.max_iterations}) reached without resolution"
        )
    
    async def _apply_corrections(self, method_body: str, feedback: FeedbackJSON) -> str:
        """
        Apply corrections to method body using JavaCodeGenerator.
        
        Args:
            method_body: Current method body
            feedback: Feedback with correction suggestions
            
        Returns:
            Corrected method body
        """
        if not self.java_code_generator:
            raise RuntimeError("JavaCodeGenerator interface not configured")
        
        try:
            # Use async wrapper if the JavaCodeGenerator interface is synchronous
            if asyncio.iscoroutinefunction(self.java_code_generator.apply_corrections):
                return await self.java_code_generator.apply_corrections(method_body, feedback)
            else:
                # Run in thread pool to avoid blocking
                loop = asyncio.get_event_loop()
                return await loop.run_in_executor(
                    None,
                    self.java_code_generator.apply_corrections,
                    method_body,
                    feedback
                )
        
        except Exception as e:
            logger.error(f"Error applying corrections via JavaCodeGenerator: {e}")
            raise
    
    async def _create_escalation_result(
        self,
        request: MethodValidationRequest,
        validation_result: ValidationResult,
        iteration_count: int,
        start_time: float,
        escalation_reason: str
    ) -> CorrectionCycleResult:
        """Create an escalation result and handle escalation process."""
        
        escalation_result = CorrectionCycleResult(
            status=CorrectionStatus.ESCALATED,
            final_validation_result=validation_result,
            iteration_count=iteration_count,
            total_time_ms=int((time.time() - start_time) * 1000),
            escalation_reason=escalation_reason
        )
        
        await self._handle_escalation(request, escalation_result)
        return escalation_result
    
    async def _handle_escalation(
        self,
        request: MethodValidationRequest,
        result: CorrectionCycleResult
    ) -> None:
        """
        Handle escalation to manual review queue.
        
        Args:
            request: The original validation request
            result: The escalation result
        """
        if not self.enable_escalation:
            logger.warning(f"Escalation disabled, marking as failed: {request.method_signature}")
            return
        
        logger.warning(
            f"Escalating method to manual review: {request.method_signature} - "
            f"Reason: {result.escalation_reason}"
        )
        
        # Signal Gate C with escalation
        await self._signal_gate_c_progression(
            request,
            result.final_validation_result,
            ready=False,
            escalation_required=True,
            escalation_reason=result.escalation_reason
        )
        
        # Update metrics
        self._cycle_metrics["escalated_cycles"] += 1
    
    async def _signal_gate_c_progression(
        self,
        request: MethodValidationRequest,
        validation_result: ValidationResult,
        ready: bool,
        corrected_method_body: Optional[str] = None,
        escalation_required: bool = False,
        escalation_reason: Optional[str] = None
    ) -> None:
        """
        Signal Gate C about method readiness for progression.
        
        Args:
            request: The validation request
            validation_result: Final validation result
            ready: Whether method is ready for Gate C
            corrected_method_body: Corrected method body if available
            escalation_required: Whether escalation is required
            escalation_reason: Reason for escalation if applicable
        """
        signal = GateCProgressionSignal(
            method_signature=request.method_signature,
            class_name=request.class_name,
            is_ready=ready,
            validation_result=validation_result,
            corrected_method_body=corrected_method_body,
            escalation_required=escalation_required,
            escalation_reason=escalation_reason
        )
        
        logger.info(
            f"Signaling Gate C progression: {request.method_signature} - "
            f"Ready: {ready}, Escalation: {escalation_required}"
        )
        
        # Notify all registered Gate C callbacks
        for callback in self._gate_c_callbacks:
            try:
                if asyncio.iscoroutinefunction(callback):
                    await callback(signal)
                else:
                    callback(signal)
            except Exception as e:
                logger.error(f"Error notifying Gate C callback: {e}")
                await self.error_handler.handle_error(e, {
                    "signal": signal,
                    "callback": str(callback)
                })
    
    def register_gate_c_callback(self, callback: Callable[[GateCProgressionSignal], None]) -> None:
        """
        Register a callback for Gate C progression signals.
        
        Args:
            callback: Function to call when signaling Gate C progression
        """
        self._gate_c_callbacks.append(callback)
        logger.debug(f"Registered Gate C callback: {callback}")
    
    def set_validation_manager(self, validation_manager: 'ValidationManager') -> None:
        """
        Set the ValidationManager for re-validation during correction cycles.
        
        Args:
            validation_manager: ValidationManager instance
        """
        self.validation_manager = validation_manager
        logger.info("ValidationManager configured for correction cycles")
    
    def set_java_code_generator(self, java_code_generator: JavaCodeGeneratorInterface) -> None:
        """
        Set the JavaCodeGenerator interface for applying corrections.
        
        Args:
            java_code_generator: Interface to JavaCodeGenerator
        """
        self.java_code_generator = java_code_generator
        logger.info("JavaCodeGenerator interface configured")
    
    async def _update_cycle_metrics(self, result: CorrectionCycleResult, start_time: float) -> None:
        """Update cycle metrics after completion."""
        
        self._cycle_metrics["total_cycles"] += 1
        
        if result.status == CorrectionStatus.COMPLETED:
            self._cycle_metrics["successful_cycles"] += 1
        elif result.status == CorrectionStatus.ESCALATED:
            self._cycle_metrics["escalated_cycles"] += 1
        else:
            self._cycle_metrics["failed_cycles"] += 1
        
        # Update rolling averages
        total = self._cycle_metrics["total_cycles"]
        
        # Average iterations
        current_avg_iterations = self._cycle_metrics["average_iterations"]
        self._cycle_metrics["average_iterations"] = (
            (current_avg_iterations * (total - 1) + result.iteration_count) / total
        )
        
        # Average cycle time
        cycle_time_ms = result.total_time_ms
        current_avg_time = self._cycle_metrics["average_cycle_time_ms"]
        self._cycle_metrics["average_cycle_time_ms"] = (
            (current_avg_time * (total - 1) + cycle_time_ms) / total
        )
    
    def get_cycle_metrics(self) -> Dict[str, Any]:
        """Get current cycle metrics."""
        return self._cycle_metrics.copy()
    
    async def get_active_cycles(self) -> List[str]:
        """Get list of currently active correction cycle IDs."""
        return list(self._active_cycles.keys())
    
    async def cancel_cycle(self, cycle_id: str) -> bool:
        """
        Cancel an active correction cycle.
        
        Args:
            cycle_id: ID of the cycle to cancel
            
        Returns:
            True if cycle was cancelled, False if not found
        """
        if cycle_id in self._active_cycles:
            task = self._active_cycles[cycle_id]
            task.cancel()
            self._active_cycles.pop(cycle_id, None)
            logger.info(f"Cancelled correction cycle: {cycle_id}")
            return True
        
        return False