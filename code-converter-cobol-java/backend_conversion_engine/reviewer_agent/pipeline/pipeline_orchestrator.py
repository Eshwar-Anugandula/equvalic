"""
Pipeline orchestrator for Stage 5 Reviewer Agent integration.

This module implements the main orchestrator that integrates the ReviewerAgent
into the COBOL-to-Java conversion pipeline as Gate B.2, managing the flow
between Phase 2 (JavaCodeGenerator) and Gate C (Compilation).
"""

import asyncio
import time
from typing import Optional, Dict, Any, List, Callable
from dataclasses import dataclass
from datetime import datetime
from loguru import logger

from ..core import ReviewerAgent
from ..models import MethodValidationRequest, ValidationResult, FeedbackJSON
from ..error import ErrorHandler, OperatorNotificationSystem
from .pipeline_config import PipelineConfig, PipelineMode, ValidationStrategy
from .pipeline_context import (
    PipelineContext, 
    MethodContext, 
    PipelineStage, 
    MethodStatus
)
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
    CompilationRequest
)


@dataclass
class PipelineMetrics:
    """Metrics for pipeline processing."""
    
    # Processing counts
    total_methods_received: int = 0
    methods_validated_successfully: int = 0
    methods_failed_validation: int = 0
    methods_escalated: int = 0
    methods_sent_to_gate_c: int = 0
    
    # Timing metrics
    average_validation_time_ms: float = 0.0
    average_correction_cycle_time_ms: float = 0.0
    average_end_to_end_time_ms: float = 0.0
    
    # Queue metrics
    current_queue_size: int = 0
    max_queue_size_reached: int = 0
    
    # Error metrics
    validation_errors: int = 0
    correction_failures: int = 0
    gate_c_handoff_failures: int = 0
    
    # Performance metrics
    throughput_methods_per_minute: float = 0.0
    resource_utilization_percent: float = 0.0


class PipelineOrchestrator:
    """
    Main orchestrator for Stage 5 Reviewer Agent pipeline integration.
    
    This class implements Gate B.2 as a mandatory validation checkpoint
    between Phase 2 (JavaCodeGenerator) and Gate C (Compilation).
    
    Key responsibilities:
    - Receive method generation events from Phase 2
    - Coordinate validation through ReviewerAgent
    - Manage correction cycles with JavaCodeGenerator
    - Signal method readiness to Gate C
    - Track pipeline metrics and performance
    """
    
    def __init__(
        self,
        config: PipelineConfig,
        reviewer_agent: Optional[ReviewerAgent] = None,
        java_code_generator: Optional[JavaCodeGeneratorInterface] = None,
        gate_c_interface: Optional[GateCInterface] = None
    ):
        """
        Initialize the pipeline orchestrator.
        
        Args:
            config: Pipeline configuration
            reviewer_agent: ReviewerAgent instance (will create if None)
            java_code_generator: JavaCodeGenerator interface (will create mock if None)
            gate_c_interface: Gate C interface (will create mock if None)
        """
        self.config = config
        
        # Core components
        self.reviewer_agent = reviewer_agent or self._create_reviewer_agent()
        self.java_code_generator = java_code_generator or self._create_java_code_generator()
        self.gate_c_interface = gate_c_interface or self._create_gate_c_interface()
        
        # Pipeline state
        self.pipeline_context = PipelineContext()
        self.pipeline_context.pipeline_config = config.__dict__
        
        # Error handling
        self.error_handler = ErrorHandler()
        self.notification_system = OperatorNotificationSystem()
        
        # Metrics and monitoring
        self.metrics = PipelineMetrics()
        self._start_time = datetime.now()
        
        # Control flags
        self._is_running = False
        self._shutdown_event = asyncio.Event()
        
        # Processing queue for method contexts
        self._method_queue: asyncio.Queue[MethodContext] = asyncio.Queue(
            maxsize=config.max_pipeline_queue_size
        )
        
        # Active processing tasks
        self._active_tasks: Dict[str, asyncio.Task] = {}
        
        logger.info(
            f"PipelineOrchestrator initialized - Mode: {config.mode.value}, "
            f"Strategy: {config.validation_strategy.value}, "
            f"Mandatory: {config.is_validation_mandatory()}"
        )
    
    def _create_reviewer_agent(self) -> ReviewerAgent:
        """Create ReviewerAgent with pipeline configuration."""
        return ReviewerAgent(
            max_concurrent_validations=self.config.get_effective_concurrency(),
            validation_timeout_seconds=self.config.max_validation_timeout_seconds,
            max_queue_size=self.config.max_pipeline_queue_size,
            enable_performance_monitoring=self.config.enable_performance_metrics,
            enable_correction_cycles=self.config.enable_correction_cycles,
            max_correction_iterations=self.config.max_correction_iterations,
            correction_timeout_seconds=self.config.max_correction_cycle_timeout_seconds,
            memory_limit_per_validation_mb=self.config.memory_limit_per_validation_mb
        )
    
    def _create_java_code_generator(self) -> JavaCodeGeneratorInterface:
        """Create JavaCodeGenerator interface based on configuration."""
        if self.config.enable_mock_java_code_generator or self.config.mode != PipelineMode.PRODUCTION:
            return MockJavaCodeGeneratorInterface()
        else:
            # In production, this would create an HTTP or other interface
            # For now, fall back to mock
            logger.warning("Production JavaCodeGenerator interface not implemented, using mock")
            return MockJavaCodeGeneratorInterface()
    
    def _create_gate_c_interface(self) -> GateCInterface:
        """Create Gate C interface based on configuration."""
        if self.config.enable_mock_gate_c or self.config.mode != PipelineMode.PRODUCTION:
            return MockGateCInterface()
        else:
            # In production, this would create an HTTP or other interface
            # For now, fall back to mock
            logger.warning("Production Gate C interface not implemented, using mock")
            return MockGateCInterface()
    
    async def start(self) -> None:
        """Start the pipeline orchestrator."""
        if self._is_running:
            logger.warning("Pipeline orchestrator is already running")
            return
        
        logger.info("Starting pipeline orchestrator...")
        
        # Validate configuration
        config_issues = self.config.validate_endpoints()
        if config_issues and self.config.mode == PipelineMode.PRODUCTION:
            error_msg = f"Configuration validation failed: {config_issues}"
            logger.error(error_msg)
            raise ValueError(error_msg)
        
        self._is_running = True
        self._shutdown_event.clear()
        
        # Start core components
        await self.reviewer_agent.start()
        
        # Set up JavaCodeGenerator integration
        self.reviewer_agent.set_java_code_generator(self.java_code_generator)
        
        # Register for method generation events
        await self.java_code_generator.register_method_generation_listener(
            self._handle_method_generation_event
        )
        
        # Register Gate C callback
        self.reviewer_agent.register_gate_c_callback(self._handle_gate_c_progression)
        
        # Start processing loop
        asyncio.create_task(self._processing_loop())
        
        logger.info("Pipeline orchestrator started successfully")
    
    async def stop(self) -> None:
        """Stop the pipeline orchestrator."""
        if not self._is_running:
            logger.warning("Pipeline orchestrator is not running")
            return
        
        logger.info("Stopping pipeline orchestrator...")
        
        self._is_running = False
        self._shutdown_event.set()
        
        # Wait for active tasks to complete
        if self._active_tasks:
            logger.info(f"Waiting for {len(self._active_tasks)} active tasks to complete")
            await asyncio.gather(*self._active_tasks.values(), return_exceptions=True)
        
        # Stop core components
        await self.reviewer_agent.stop()
        
        logger.info("Pipeline orchestrator stopped")
    
    async def process_method_generation(
        self, 
        class_name: str, 
        method_signature: str, 
        method_body: str,
        cobol_ir_paragraph: Dict[str, Any],
        class_level_imports: List[str],
        existing_class_fields: List[str] = None,
        method_parameters: List[str] = None
    ) -> MethodContext:
        """
        Process a method generation event through the pipeline.
        
        This is the main entry point for method processing, implementing
        the mandatory Gate B.2 validation checkpoint.
        
        Args:
            class_name: Name of the class containing the method
            method_signature: Signature of the generated method
            method_body: Generated method body
            cobol_ir_paragraph: Corresponding COBOL IR paragraph
            class_level_imports: Existing class-level imports
            existing_class_fields: Existing class fields (for shadowing detection)
            method_parameters: Method parameters (for shadowing detection)
            
        Returns:
            MethodContext with processing results
        """
        # Create method context
        method_context = MethodContext(
            class_name=class_name,
            method_signature=method_signature
        )
        method_context.started_at = datetime.now()
        
        # Add to pipeline context
        self.pipeline_context.add_method_context(method_context)
        
        # Update metrics
        self.metrics.total_methods_received += 1
        
        logger.info(f"Processing method generation: {class_name}::{method_signature}")
        
        try:
            # Check if validation is mandatory
            if not self.config.is_validation_mandatory():
                logger.warning("Validation bypass enabled - skipping Gate B.2")
                method_context.transition_to_stage(PipelineStage.GATE_C_COMPILATION)
                await self._signal_gate_c_ready(method_context, bypass=True)
                return method_context
            
            # Transition to Gate B.2 validation stage
            method_context.transition_to_stage(PipelineStage.GATE_B2_VALIDATION)
            
            # Get variable registry
            variable_registry = await self.java_code_generator.get_variable_registry(class_name)
            
            # Create validation request
            validation_request = MethodValidationRequest(
                method_signature=method_signature,
                method_body=method_body,
                cobol_ir_paragraph=cobol_ir_paragraph,
                variable_registry=variable_registry,
                class_level_imports=class_level_imports or [],
                class_name=class_name,
                iteration_count=0,
                existing_class_fields=existing_class_fields or [],
                method_parameters=method_parameters or []
            )
            
            method_context.validation_request = validation_request
            
            # Perform validation with correction cycles
            if self.config.enable_correction_cycles:
                correction_result = await self.reviewer_agent.validate_method_with_correction(
                    validation_request
                )
                
                method_context.correction_cycle_count = correction_result.iteration_count
                final_validation = correction_result.final_validation_result
            else:
                # Single validation pass
                final_validation = await self.reviewer_agent.validate_method(validation_request)
            
            # Add validation result to context
            method_context.add_validation_result(final_validation)
            
            # Process validation result
            await self._process_validation_result(method_context, final_validation)
            
            return method_context
            
        except Exception as e:
            logger.error(f"Error processing method generation: {e}")
            method_context.add_error("PROCESSING_ERROR", str(e))
            method_context.mark_failed(f"Processing error: {e}")
            
            # Handle error
            error_result = self.error_handler.execute_with_error_handling(
                operation=lambda: ValidationResult(
                    is_valid=False,
                    issues=[ValidationIssue(
                        issue_type="PROCESSING_ERROR",
                        severity="error",
                        description=str(e),
                        suggested_fix="Check method generation parameters and retry"
                    )],
                    feedback=None,
                    metrics=ValidationMetrics(
                        validation_time_ms=0,
                        issues_found=1,
                        iteration_count=0,
                        status="error"
                    )
                ),
                request=MethodValidationRequest(
                    method_signature=method_signature,
                    method_body=method_body,
                    cobol_ir_paragraph=cobol_ir_paragraph,
                    variable_registry={},
                    class_level_imports=class_level_imports or [],
                    class_name=class_name,
                    iteration_count=0
                ),
                operation_name="method_generation_processing"
            )
            
            # Update metrics
            self.metrics.validation_errors += 1
            
            return method_context
    
    async def _handle_method_generation_event(self, event: MethodGenerationEvent) -> None:
        """
        Handle method generation events from JavaCodeGenerator.
        
        Args:
            event: Method generation event
        """
        logger.debug(f"Received method generation event: {event.class_name}::{event.method_signature}")
        
        try:
            # Process the method through the pipeline
            method_context = await self.process_method_generation(
                class_name=event.class_name,
                method_signature=event.method_signature,
                method_body=event.method_body,
                cobol_ir_paragraph=event.cobol_ir_paragraph,
                class_level_imports=event.class_level_imports,
                existing_class_fields=event.existing_class_fields,
                method_parameters=event.method_parameters
            )
            
            logger.debug(f"Method processing completed: {method_context.method_id} - Status: {method_context.status.value}")
            
        except Exception as e:
            logger.error(f"Error handling method generation event: {e}")
            # Log the error but continue processing
            await self.notification_system.notify_error(
                "METHOD_GENERATION_EVENT_ERROR",
                f"Error handling method generation event: {e}",
                {
                    "event": {
                        "class_name": event.class_name,
                        "method_signature": event.method_signature,
                        "generation_timestamp": event.generation_timestamp.isoformat()
                    }
                }
            )
    
    async def _process_validation_result(
        self, 
        method_context: MethodContext, 
        validation_result: ValidationResult
    ) -> None:
        """
        Process the validation result and determine next steps.
        
        Args:
            method_context: Method context
            validation_result: Validation result from ReviewerAgent
        """
        if validation_result.is_valid:
            # Method passed validation - ready for Gate C
            logger.info(f"Method validation passed: {method_context.method_signature}")
            
            method_context.transition_to_stage(PipelineStage.GATE_C_COMPILATION)
            await self._signal_gate_c_ready(method_context)
            
            # Update metrics
            self.metrics.methods_validated_successfully += 1
            
        else:
            # Method failed validation
            logger.warning(f"Method validation failed: {method_context.method_signature}")
            
            # Check validation strategy
            if self.config.validation_strategy == ValidationStrategy.LENIENT:
                # In lenient mode, allow warnings but block errors
                has_errors = any(issue.severity == "error" for issue in validation_result.issues)
                
                if not has_errors:
                    logger.info("Lenient mode: allowing method with warnings to proceed")
                    method_context.transition_to_stage(PipelineStage.GATE_C_COMPILATION)
                    await self._signal_gate_c_ready(method_context, warnings_only=True)
                    self.metrics.methods_validated_successfully += 1
                    return
            
            # Handle validation failure
            if self.config.enable_escalation_to_manual_review:
                method_context.escalate("Validation failed after maximum correction cycles")
                self.metrics.methods_escalated += 1
            else:
                method_context.mark_failed("Validation failed")
                self.metrics.methods_failed_validation += 1
    
    async def _signal_gate_c_ready(
        self, 
        method_context: MethodContext, 
        bypass: bool = False,
        warnings_only: bool = False
    ) -> None:
        """
        Signal to Gate C that a method is ready for compilation.
        
        Args:
            method_context: Method context
            bypass: Whether validation was bypassed
            warnings_only: Whether method has warnings but no errors
        """
        try:
            # Determine readiness status
            if bypass:
                readiness_status = GateCReadinessStatus.READY  # Bypassed validation
            elif warnings_only:
                readiness_status = GateCReadinessStatus.READY  # Warnings only
            else:
                readiness_status = GateCReadinessStatus.READY  # Fully validated
            
            # Get latest validation result
            validation_result = method_context.get_latest_validation_result()
            if not validation_result:
                # Create a dummy validation result for bypass cases
                from ..models import ValidationMetrics
                validation_result = ValidationResult(
                    is_valid=True,
                    issues=[],
                    feedback=FeedbackJSON(
                        method_signature=method_context.method_signature,
                        is_valid=True,
                        issues=[],
                        summary={"status": "bypassed" if bypass else "validated"}
                    ),
                    metrics=ValidationMetrics(
                        validation_time_ms=0,
                        issues_found=0,
                        iteration_count=0,
                        status="bypassed" if bypass else "completed"
                    )
                )
            
            # Create readiness signal
            readiness_signal = MethodReadinessSignal(
                class_name=method_context.class_name,
                method_signature=method_context.method_signature,
                method_body=method_context.validation_request.method_body if method_context.validation_request else "",
                readiness_status=readiness_status,
                validation_result=validation_result,
                validation_timestamp=datetime.now(),
                method_context=method_context,
                correction_cycles_completed=method_context.correction_cycle_count,
                gate_b2_certification={}  # Will be populated by MethodReadinessSignal.__post_init__
            )
            
            # Signal to Gate C
            success = await self.gate_c_interface.signal_method_ready(readiness_signal)
            
            if success:
                logger.info(f"Successfully signaled Gate C readiness: {method_context.method_signature}")
                method_context.mark_completed()
                self.metrics.methods_sent_to_gate_c += 1
            else:
                logger.error(f"Failed to signal Gate C readiness: {method_context.method_signature}")
                method_context.add_error("GATE_C_SIGNAL_FAILED", "Failed to signal readiness to Gate C")
                self.metrics.gate_c_handoff_failures += 1
                
        except Exception as e:
            logger.error(f"Error signaling Gate C readiness: {e}")
            method_context.add_error("GATE_C_SIGNAL_ERROR", str(e))
            self.metrics.gate_c_handoff_failures += 1
            
            await self.notification_system.notify_error(
                "GATE_C_SIGNAL_ERROR",
                f"Error signaling Gate C readiness: {e}",
                {
                    "method_context": method_context.to_dict(),
                    "stage": "gate_c_signaling"
                }
            )
    
    def _handle_gate_c_progression(self, signal: Any) -> None:
        """
        Handle Gate C progression signals from ReviewerAgent.
        
        Args:
            signal: Gate C progression signal
        """
        # This is called when ReviewerAgent wants to signal Gate C progression
        # In this implementation, we handle Gate C signaling in _signal_gate_c_ready
        logger.debug(f"Received Gate C progression signal: {signal}")
    
    async def _processing_loop(self) -> None:
        """Main processing loop for pipeline orchestration."""
        logger.info("Started pipeline processing loop")
        
        while self._is_running:
            try:
                # Update metrics periodically
                await self._update_metrics()
                
                # Check system health
                await self._check_system_health()
                
                # Sleep briefly to avoid busy waiting
                await asyncio.sleep(1.0)
                
            except Exception as e:
                logger.error(f"Error in processing loop: {e}")
                await self.notification_system.notify_error(
                    "PROCESSING_LOOP_ERROR",
                    f"Error in processing loop: {e}",
                    {"component": "processing_loop"}
                )
        
        logger.info("Pipeline processing loop stopped")
    
    async def _update_metrics(self) -> None:
        """Update pipeline metrics."""
        # Update queue metrics
        self.metrics.current_queue_size = self._method_queue.qsize()
        self.metrics.max_queue_size_reached = max(
            self.metrics.max_queue_size_reached, 
            self.metrics.current_queue_size
        )
        
        # Calculate throughput
        elapsed_minutes = (datetime.now() - self._start_time).total_seconds() / 60.0
        if elapsed_minutes > 0:
            self.metrics.throughput_methods_per_minute = (
                self.metrics.total_methods_received / elapsed_minutes
            )
        
        # Get resource utilization from ReviewerAgent
        try:
            resource_status = await self.reviewer_agent.get_resource_status()
            if "current_usage" in resource_status:
                usage = resource_status["current_usage"]
                self.metrics.resource_utilization_percent = usage.get("memory_usage_percent", 0.0)
        except Exception:
            # Ignore errors in metrics collection
            pass
    
    async def _check_system_health(self) -> None:
        """Check system health and availability of components."""
        try:
            # Check JavaCodeGenerator availability
            jcg_available = await self.java_code_generator.is_available()
            if not jcg_available:
                await self.notification_system.notify_warning(
                    "JAVA_CODE_GENERATOR_UNAVAILABLE",
                    "JavaCodeGenerator is not available",
                    {"component": "java_code_generator"}
                )
            
            # Check Gate C availability
            gate_c_available = await self.gate_c_interface.is_available()
            if not gate_c_available:
                await self.notification_system.notify_warning(
                    "GATE_C_UNAVAILABLE",
                    "Gate C is not available",
                    {"component": "gate_c"}
                )
                
        except Exception as e:
            logger.error(f"Error checking system health: {e}")
    
    def get_pipeline_status(self) -> Dict[str, Any]:
        """Get current pipeline status and metrics."""
        return {
            "pipeline_id": self.pipeline_context.pipeline_id,
            "is_running": self._is_running,
            "config": {
                "mode": self.config.mode.value,
                "validation_strategy": self.config.validation_strategy.value,
                "mandatory_validation": self.config.is_validation_mandatory()
            },
            "metrics": {
                "total_methods_received": self.metrics.total_methods_received,
                "methods_validated_successfully": self.metrics.methods_validated_successfully,
                "methods_failed_validation": self.metrics.methods_failed_validation,
                "methods_escalated": self.metrics.methods_escalated,
                "methods_sent_to_gate_c": self.metrics.methods_sent_to_gate_c,
                "current_queue_size": self.metrics.current_queue_size,
                "throughput_methods_per_minute": self.metrics.throughput_methods_per_minute,
                "resource_utilization_percent": self.metrics.resource_utilization_percent
            },
            "pipeline_summary": self.pipeline_context.get_pipeline_summary(),
            "uptime_seconds": (datetime.now() - self._start_time).total_seconds()
        }
    
    async def get_method_status(self, method_id: str) -> Optional[Dict[str, Any]]:
        """
        Get status of a specific method.
        
        Args:
            method_id: Method ID to query
            
        Returns:
            Method status information or None if not found
        """
        method_context = self.pipeline_context.get_method_context(method_id)
        if method_context:
            return method_context.to_dict()
        return None
    
    async def simulate_method_generation(
        self,
        class_name: str,
        method_signature: str,
        method_body: str
    ) -> MethodContext:
        """
        Simulate a method generation for testing purposes.
        
        Args:
            class_name: Name of the class
            method_signature: Signature of the method
            method_body: Generated method body
            
        Returns:
            MethodContext with processing results
        """
        if not isinstance(self.java_code_generator, MockJavaCodeGeneratorInterface):
            raise ValueError("Simulation only available with MockJavaCodeGeneratorInterface")
        
        # Trigger simulation
        await self.java_code_generator.simulate_method_generation(
            class_name=class_name,
            method_signature=method_signature,
            method_body=method_body
        )
        
        # Wait a bit for processing
        await asyncio.sleep(0.1)
        
        # Find the method context
        for context in self.pipeline_context.method_contexts.values():
            if (context.class_name == class_name and 
                context.method_signature == method_signature):
                return context
        
        raise ValueError("Method context not found after simulation")