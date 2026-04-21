"""
Main ReviewerAgent orchestrator for Stage 5 validation.

This module implements the core ReviewerAgent class that coordinates method validation
workflow, manages processing queues, and integrates with the error handling system.
"""

import asyncio
import time
import os
from typing import List, Optional, Dict, Any, Callable
from dataclasses import dataclass
from loguru import logger

from ..models import (
    MethodValidationRequest,
    ValidationResult,
    ValidationMetrics,
    ValidationIssue,
    FeedbackJSON,
)
from ..error import ErrorHandler, CircuitBreakerManager, OperatorNotificationSystem
from ..performance import (
    ResourceManager,
    PerformanceMonitor,
    ConcurrentProcessor,
    MetricsCollector,
    ResourceLimits,
    ProcessingConfig,
    ProcessingStrategy,
)
from .validation_manager import ValidationManager
from .correction_cycle_manager import (
    CorrectionCycleManager,
    JavaCodeGeneratorInterface,
    GateCProgressionSignal,
    CorrectionCycleResult,
)


@dataclass
class ValidationListener:
    """Listener interface for validation events."""
    
    on_validation_started: Optional[Callable[[MethodValidationRequest], None]] = None
    on_validation_completed: Optional[Callable[[ValidationResult], None]] = None
    on_validation_failed: Optional[Callable[[Exception], None]] = None


class ReviewerAgent:
    """
    Main orchestrator for Stage 5 method validation.
    
    Coordinates validation workflow across all validation engines,
    manages concurrent processing, and handles multi-pass correction cycles.
    """
    
    def __init__(
        self,
        max_concurrent_validations: Optional[int] = None,
        validation_timeout_seconds: int = 5,
        max_queue_size: int = 100,
        enable_performance_monitoring: bool = True,
        enable_correction_cycles: bool = True,
        max_correction_iterations: int = 5,      # ← UPDATED: 5 iterations
        correction_timeout_seconds: int = 120,   # ← UPDATED: 2 minutes
        memory_limit_per_validation_mb: int = 128,
        processing_strategy: ProcessingStrategy = ProcessingStrategy.RESOURCE_AWARE,
        enable_metrics_collection: bool = True,
        metrics_collection_interval: float = 30.0
    ):
        """
        Initialize the ReviewerAgent.
        
        Args:
            max_concurrent_validations: Maximum number of concurrent method validations (None = auto-detect)
            validation_timeout_seconds: Timeout for individual method validation
            max_queue_size: Maximum size of the processing queue
            enable_performance_monitoring: Whether to collect performance metrics
            enable_correction_cycles: Whether to enable multi-pass correction cycles
            max_correction_iterations: Maximum correction iterations per method (default: 5)
            correction_timeout_seconds: Timeout for entire correction cycle (default: 120s)
            memory_limit_per_validation_mb: Memory limit per validation in MB
            processing_strategy: Strategy for concurrent processing
            enable_metrics_collection: Whether to enable comprehensive metrics collection
            metrics_collection_interval: Interval for metrics collection in seconds
        """
        # Auto-detect concurrency if not specified
        if max_concurrent_validations is None:
            max_concurrent_validations = os.cpu_count() or 4
        
        self.max_concurrent_validations = max_concurrent_validations
        self.validation_timeout_seconds = validation_timeout_seconds
        self.max_queue_size = max_queue_size
        self.enable_performance_monitoring = enable_performance_monitoring
        self.enable_correction_cycles = enable_correction_cycles
        self.enable_metrics_collection = enable_metrics_collection
        
        # Core components
        self.validation_manager = ValidationManager()
        self.error_handler = ErrorHandler()
        self.circuit_breaker = CircuitBreakerManager()
        self.notification_system = OperatorNotificationSystem()
        
        # Performance and resource management components
        self.resource_manager = ResourceManager(
            limits=ResourceLimits(
                max_memory_per_validation_mb=memory_limit_per_validation_mb,
                max_total_memory_usage_percent=85.0,  # Increased from 80%
                max_cpu_usage_percent=90.0,
                memory_check_interval_seconds=1.0,
                resource_warning_threshold_percent=85.0,  # Scale DOWN threshold (increased from 80%)
                resource_recovery_threshold_percent=65.0,  # Scale UP threshold (decreased from 70%)
                adjustment_cooldown_seconds=10.0  # Cooldown between adjustments
            ),
            notification_system=self.notification_system,
            enable_monitoring=enable_performance_monitoring
        )
        
        self.performance_monitor = PerformanceMonitor(
            enable_detailed_tracking=enable_performance_monitoring,
            metrics_history_size=1000,
            throughput_window_seconds=60,
            enable_performance_alerts=True
        ) if enable_performance_monitoring else None
        
        # Configure concurrent processor
        processing_config = ProcessingConfig(
            strategy=processing_strategy,
            base_concurrency=max_concurrent_validations,
            max_concurrency=max_concurrent_validations * 2,
            min_concurrency=1,
            queue_timeout_seconds=30.0,
            processing_timeout_seconds=validation_timeout_seconds,
            adaptive_adjustment_interval_seconds=10.0,
            resource_check_interval_seconds=5.0
        )
        
        self.concurrent_processor = ConcurrentProcessor(
            config=processing_config,
            resource_manager=self.resource_manager,
            performance_monitor=self.performance_monitor,
            validation_handler=self._perform_validation_async
        )
        
        # Metrics collection
        self.metrics_collector = MetricsCollector(
            performance_monitor=self.performance_monitor,
            resource_manager=self.resource_manager,
            concurrent_processor=self.concurrent_processor,
            collection_interval_seconds=metrics_collection_interval,
            enable_file_logging=enable_metrics_collection,
            max_history_entries=1000
        ) if enable_metrics_collection else None
        
        # Correction cycle management
        if enable_correction_cycles:
            self.correction_cycle_manager = CorrectionCycleManager(
                max_iterations=max_correction_iterations,
                correction_timeout_seconds=correction_timeout_seconds,
                enable_escalation=True,
                validation_manager=self.validation_manager
            )
        else:
            self.correction_cycle_manager = None
        
        # Legacy queue and concurrency control (for backward compatibility)
        self._validation_queue: asyncio.Queue = asyncio.Queue(maxsize=max_queue_size)
        self._processing_semaphore = asyncio.Semaphore(max_concurrent_validations)
        self._active_validations: Dict[str, asyncio.Task] = {}
        
        # Listeners and metrics
        self._listeners: List[ValidationListener] = []
        self._performance_metrics: Dict[str, Any] = {
            "total_validations": 0,
            "successful_validations": 0,
            "failed_validations": 0,
            "average_validation_time_ms": 0.0,
            "queue_size": 0,
            "active_validations": 0,
            "correction_cycles_started": 0,
            "correction_cycles_completed": 0,
            "correction_cycles_escalated": 0,
        }
        
        # Control flags
        self._is_running = False
        self._shutdown_event = asyncio.Event()
        
        # Setup performance callbacks
        if self.performance_monitor:
            self.performance_monitor.register_performance_alert_callback(
                self._handle_performance_alert
            )
        
        if self.resource_manager:
            self.resource_manager.register_resource_warning_callback(
                self._handle_resource_warning
            )
            self.resource_manager.register_resource_critical_callback(
                self._handle_resource_critical
            )
        
        if self.metrics_collector:
            self.metrics_collector.register_alert_callback(
                self._handle_metrics_alert
            )
        
        logger.info(
            f"ReviewerAgent initialized with max_concurrent={max_concurrent_validations}, "
            f"timeout={validation_timeout_seconds}s, queue_size={max_queue_size}, "
            f"correction_cycles={enable_correction_cycles}, "
            f"strategy={processing_strategy.value}, "
            f"memory_limit={memory_limit_per_validation_mb}MB"
        )
    
    async def start(self) -> None:
        """Start the ReviewerAgent processing loop."""
        if self._is_running:
            logger.warning("ReviewerAgent is already running")
            return
        
        self._is_running = True
        self._shutdown_event.clear()
        
        logger.info("Starting ReviewerAgent processing loop")
        
        # Start performance and resource management components
        if self.resource_manager:
            await self.resource_manager.start_monitoring()
        
        if self.performance_monitor:
            # Performance monitor doesn't need explicit start, it's event-driven
            pass
        
        if self.concurrent_processor:
            await self.concurrent_processor.start()
        
        if self.metrics_collector:
            await self.metrics_collector.start_collection()
        
        # Start the main processing loop (legacy support)
        asyncio.create_task(self._processing_loop())
    
    async def stop(self) -> None:
        """Stop the ReviewerAgent and wait for active validations to complete."""
        if not self._is_running:
            logger.warning("ReviewerAgent is not running")
            return
        
        logger.info("Stopping ReviewerAgent...")
        self._is_running = False
        self._shutdown_event.set()
        
        # Stop performance and resource management components
        if self.metrics_collector:
            await self.metrics_collector.stop_collection()
        
        if self.concurrent_processor:
            await self.concurrent_processor.stop()
        
        if self.resource_manager:
            await self.resource_manager.stop_monitoring()
        
        # Wait for active validations to complete
        if self._active_validations:
            logger.info(f"Waiting for {len(self._active_validations)} active validations to complete")
            await asyncio.gather(*self._active_validations.values(), return_exceptions=True)
        
        logger.info("ReviewerAgent stopped")
    
    async def validate_method(self, request: MethodValidationRequest) -> ValidationResult:
        """
        Validate a Java method against COBOL IR and registry.
        
        This is the main entry point for method validation. It uses the concurrent
        processor for resource-aware processing and returns the validation result.
        
        Args:
            request: Method validation request containing all necessary context
            
        Returns:
            ValidationResult with validation status, issues, and feedback
            
        Raises:
            asyncio.QueueFull: If the processing queue is full
            asyncio.TimeoutError: If validation times out
        """
        if not self._is_running:
            await self.start()
        
        # Use concurrent processor for resource-aware validation
        if self.concurrent_processor:
            return await self.concurrent_processor.submit_validation(
                request=request,
                priority=0,  # Default priority
                timeout_seconds=self.validation_timeout_seconds
            )
        else:
            # Fallback to legacy processing
            return await self._legacy_validate_method(request)
    
    def register_validation_listener(self, listener: ValidationListener) -> None:
        """Register a listener for validation events."""
        self._listeners.append(listener)
        logger.debug(f"Registered validation listener: {listener}")
    
    async def validate_method_with_correction(self, request: MethodValidationRequest) -> CorrectionCycleResult:
        """
        Validate a method with multi-pass correction cycles.
        
        This method performs initial validation and, if issues are found,
        initiates correction cycles with the JavaCodeGenerator until the method
        is valid or maximum iterations are reached.
        
        Args:
            request: Method validation request containing all necessary context
            
        Returns:
            CorrectionCycleResult with final status and corrected method
        """
        if not self.enable_correction_cycles or not self.correction_cycle_manager:
            # Fall back to single validation
            validation_result = await self.validate_method(request)
            return CorrectionCycleResult(
                status="completed" if validation_result.is_valid else "failed",
                final_validation_result=validation_result,
                iteration_count=0,
                total_time_ms=validation_result.metrics.validation_time_ms
            )
        
        logger.info(f"Starting validation with correction cycles: {request.method_signature}")
        
        # Perform initial validation
        initial_validation = await self.validate_method(request)
        
        # Update metrics
        self._performance_metrics["correction_cycles_started"] += 1
        
        # Start correction cycle
        correction_result = await self.correction_cycle_manager.start_correction_cycle(
            initial_request=request,
            initial_validation_result=initial_validation
        )
        
        # Update metrics based on result
        if correction_result.status.value == "completed":
            self._performance_metrics["correction_cycles_completed"] += 1
        elif correction_result.status.value == "escalated":
            self._performance_metrics["correction_cycles_escalated"] += 1
        
        logger.info(
            f"Correction cycle completed: {request.method_signature} - "
            f"Status: {correction_result.status.value}, Iterations: {correction_result.iteration_count}"
        )
        
        return correction_result
    
    def set_java_code_generator(self, java_code_generator: JavaCodeGeneratorInterface) -> None:
        """
        Set the JavaCodeGenerator interface for correction cycles.
        
        Args:
            java_code_generator: Interface to JavaCodeGenerator for applying corrections
        """
        if self.correction_cycle_manager:
            self.correction_cycle_manager.set_java_code_generator(java_code_generator)
            logger.info("JavaCodeGenerator interface configured for correction cycles")
        else:
            logger.warning("Correction cycles not enabled, JavaCodeGenerator interface ignored")
    
    def register_gate_c_callback(self, callback: Callable[[GateCProgressionSignal], None]) -> None:
        """
        Register a callback for Gate C progression signals.
        
        Args:
            callback: Function to call when signaling Gate C progression
        """
        if self.correction_cycle_manager:
            self.correction_cycle_manager.register_gate_c_callback(callback)
            logger.info("Gate C callback registered")
        else:
            logger.warning("Correction cycles not enabled, Gate C callback ignored")
    
    def get_performance_metrics(self) -> ValidationMetrics:
        """Get current performance metrics (sync-safe)."""
        # NOTE: self.performance_monitor.get_current_metrics() is async.
        # We intentionally skip it here — callers in sync context (e.g.
        # generator._collect_reviewer_metrics) cannot await.  The async
        # version is available via get_comprehensive_metrics().
            
        # Update legacy metrics for backward compatibility
        self._performance_metrics["queue_size"] = self._validation_queue.qsize()
        self._performance_metrics["active_validations"] = len(self._active_validations)
        
        return ValidationMetrics(
            validation_time_ms=int(self._performance_metrics["average_validation_time_ms"]),
            issues_found=0,  # This will be updated per validation
            iteration_count=0,  # This will be updated per validation
            status="running" if self._is_running else "stopped"
        )
    
    async def get_comprehensive_metrics(self) -> Dict[str, Any]:
        """Get comprehensive performance and resource metrics."""
        metrics = {}
        
        if self.performance_monitor:
            metrics["performance"] = await self.performance_monitor.get_current_metrics()
        
        if self.resource_manager:
            metrics["resources"] = await self.resource_manager.get_current_usage()
        
        if self.concurrent_processor:
            metrics["processing"] = await self.concurrent_processor.get_queue_status()
        
        if self.metrics_collector:
            metrics["system"] = self.metrics_collector.get_current_metrics()
            metrics["summary"] = self.metrics_collector.get_performance_summary(60)  # Last hour
        
        return metrics
    
    async def get_resource_status(self) -> Dict[str, Any]:
        """Get current resource usage and limits."""
        if self.resource_manager:
            current_usage = await self.resource_manager.get_current_usage()
            optimal_concurrency = await self.resource_manager.get_optimal_concurrency_level()
            
            return {
                "current_usage": current_usage,
                "optimal_concurrency": optimal_concurrency,
                "resource_history": self.resource_manager.get_resource_history(10)
            }
        else:
            return {"message": "Resource monitoring not enabled"}
    
    async def adjust_concurrency(self, new_level: int, reason: str = "manual") -> None:
        """
        Adjust the concurrency level for processing.
        
        Args:
            new_level: New concurrency level
            reason: Reason for adjustment
        """
        if self.concurrent_processor:
            await self.concurrent_processor.adjust_concurrency(new_level, reason)
            logger.info(f"Adjusted concurrency to {new_level} (reason: {reason})")
        else:
            logger.warning("Concurrent processor not available for concurrency adjustment")
    
    def export_metrics(self, file_path: str, format_type: str = "json", hours: int = 24) -> None:
        """
        Export performance metrics to file.
        
        Args:
            file_path: Path for export file
            format_type: Export format ("json" or "csv")
            hours: Number of hours of data to export
        """
        if self.metrics_collector:
            self.metrics_collector.export_metrics(
                file_path=file_path,
                format_type=format_type,
                time_window_minutes=hours * 60
            )
            logger.info(f"Exported metrics to {file_path}")
        else:
            logger.warning("Metrics collection not enabled")
    
    async def _perform_validation_async(self, request: MethodValidationRequest) -> ValidationResult:
        """
        Async wrapper for validation that integrates with performance monitoring.
        
        Args:
            request: Method validation request
            
        Returns:
            ValidationResult
        """
        return await self._perform_validation(request)
    
    async def _legacy_validate_method(self, request: MethodValidationRequest) -> ValidationResult:
        """
        Legacy validation method for backward compatibility.
        
        Args:
            request: Method validation request
            
        Returns:
            ValidationResult
        """
        # Create a future to track this validation
        validation_future = asyncio.Future()
        validation_id = f"{request.class_name}::{request.method_signature}::{int(time.time() * 1000)}"
        
        try:
            # Add to queue with timeout
            await asyncio.wait_for(
                self._validation_queue.put((validation_id, request, validation_future)),
                timeout=1.0  # Quick timeout for queue operations
            )
            
            logger.debug(f"Queued validation request: {validation_id}")
            
            # Wait for validation to complete
            result = await asyncio.wait_for(
                validation_future,
                timeout=self.validation_timeout_seconds
            )
            
            return result
            
        except asyncio.QueueFull:
            error_msg = f"Validation queue is full (size: {self.max_queue_size})"
            logger.error(error_msg)
            await self.notification_system.notify_error(
                "QUEUE_FULL",
                error_msg,
                {"queue_size": self.max_queue_size, "method": request.method_signature}
            )
            raise
            
        except asyncio.TimeoutError:
            error_msg = f"Validation timed out after {self.validation_timeout_seconds}s: {validation_id}"
            logger.error(error_msg)
            await self.notification_system.notify_error(
                "VALIDATION_TIMEOUT",
                error_msg,
                {"timeout_seconds": self.validation_timeout_seconds, "method": request.method_signature}
            )
            raise
    
    def _handle_performance_alert(self, alert_type: str, alert_data: Dict[str, Any]) -> None:
        """Handle performance alerts from the performance monitor."""
        logger.warning(f"Performance alert: {alert_type} - {alert_data}")
        
        # Could trigger automatic adjustments here
        if alert_type == "SLOW_VALIDATION" and self.concurrent_processor:
            # Consider reducing concurrency if validations are slow
            asyncio.create_task(self.concurrent_processor.adjust_concurrency(
                max(1, self.max_concurrent_validations // 2),
                "performance_alert"
            ))
    
    def _handle_resource_warning(self, usage: Any) -> None:
        """Handle resource warnings from the resource manager."""
        logger.warning(f"Resource warning: {usage}")
        
        # NOTE: Do NOT adjust concurrency here - let get_optimal_concurrency_level() handle it
        # with proper cooldown logic. These callbacks are just for logging/monitoring.
        # Adjusting here causes oscillation by bypassing cooldown.
    
    def _handle_resource_critical(self, usage: Any) -> None:
        """Handle critical resource conditions from the resource manager."""
        logger.error(f"Critical resource condition: {usage}")
        
        # NOTE: Do NOT adjust concurrency here - let get_optimal_concurrency_level() handle it
        # with proper cooldown logic. These callbacks are just for logging/monitoring.
        # Adjusting here causes oscillation by bypassing cooldown.
    
    def _handle_metrics_alert(self, alert_type: str, metrics: Any) -> None:
        """Handle alerts from the metrics collector."""
        logger.warning(f"Metrics alert: {alert_type} - {metrics}")
        
        # Could trigger system-wide adjustments based on comprehensive metrics
    
    async def get_correction_cycle_metrics(self) -> Dict[str, Any]:
        """Get correction cycle metrics."""
        if self.correction_cycle_manager:
            return self.correction_cycle_manager.get_cycle_metrics()
        else:
            return {}
    
    async def _processing_loop(self) -> None:
        """Main processing loop that handles queued validation requests."""
        logger.info("Started validation processing loop")
        
        while self._is_running:
            try:
                # Wait for either a new request or shutdown signal
                done, pending = await asyncio.wait(
                    [
                        asyncio.create_task(self._validation_queue.get()),
                        asyncio.create_task(self._shutdown_event.wait())
                    ],
                    return_when=asyncio.FIRST_COMPLETED
                )
                
                # Cancel pending tasks
                for task in pending:
                    task.cancel()
                
                # Check if we're shutting down
                if self._shutdown_event.is_set():
                    break
                
                # Get the validation request
                validation_id, request, future = await done.pop()
                
                # Process the validation asynchronously
                task = asyncio.create_task(
                    self._process_validation(validation_id, request, future)
                )
                self._active_validations[validation_id] = task
                
            except Exception as e:
                logger.error(f"Error in processing loop: {e}")
                await self.error_handler.handle_error(e, {"component": "processing_loop"})
        
        logger.info("Validation processing loop stopped")
    
    async def _process_validation(
        self,
        validation_id: str,
        request: MethodValidationRequest,
        future: asyncio.Future
    ) -> None:
        """
        Process a single validation request.
        
        Args:
            validation_id: Unique identifier for this validation
            request: The validation request
            future: Future to set the result on
        """
        start_time = time.time()
        
        try:
            # Acquire semaphore for concurrency control
            async with self._processing_semaphore:
                logger.debug(f"Processing validation: {validation_id}")
                
                # Notify listeners
                await self._notify_listeners("validation_started", request)
                
                # Perform the actual validation
                result = await self._perform_validation(request)
                
                # Update metrics
                if self.enable_performance_monitoring:
                    await self._update_performance_metrics(start_time, True)
                
                # Set the result
                if not future.done():
                    future.set_result(result)
                
                # Notify listeners
                await self._notify_listeners("validation_completed", result)
                
                logger.debug(f"Completed validation: {validation_id}")
                
        except Exception as e:
            logger.error(f"Validation failed: {validation_id} - {e}")
            
            # Update metrics
            if self.enable_performance_monitoring:
                await self._update_performance_metrics(start_time, False)
            
            # Handle the error
            await self.error_handler.handle_error(e, {
                "validation_id": validation_id,
                "method_signature": request.method_signature,
                "class_name": request.class_name
            })
            
            # Set the exception on the future
            if not future.done():
                future.set_exception(e)
            
            # Notify listeners
            await self._notify_listeners("validation_failed", e)
        
        finally:
            # Remove from active validations
            self._active_validations.pop(validation_id, None)
    
    async def _perform_validation(self, request: MethodValidationRequest) -> ValidationResult:
        """
        Perform the actual validation using the ValidationManager.
        
        Args:
            request: The validation request
            
        Returns:
            ValidationResult with validation status and feedback
        """
        # Use the ValidationManager to coordinate all validation engines
        # This will be implemented in the ValidationManager class
        return await self.validation_manager.validate_method(request)
    
    async def _notify_listeners(self, event_type: str, data: Any) -> None:
        """Notify all registered listeners of an event."""
        for listener in self._listeners:
            try:
                callback = getattr(listener, f"on_{event_type}", None)
                if callback:
                    if asyncio.iscoroutinefunction(callback):
                        await callback(data)
                    else:
                        callback(data)
            except Exception as e:
                logger.error(f"Error notifying listener: {e}")
    
    async def _update_performance_metrics(self, start_time: float, success: bool) -> None:
        """Update performance metrics after a validation."""
        validation_time_ms = (time.time() - start_time) * 1000
        
        self._performance_metrics["total_validations"] += 1
        
        if success:
            self._performance_metrics["successful_validations"] += 1
        else:
            self._performance_metrics["failed_validations"] += 1
        
        # Update rolling average
        total = self._performance_metrics["total_validations"]
        current_avg = self._performance_metrics["average_validation_time_ms"]
        self._performance_metrics["average_validation_time_ms"] = (
            (current_avg * (total - 1) + validation_time_ms) / total
        )