"""
Concurrent Processor for managing concurrent method validation.

This module provides concurrent processing capabilities with resource-aware
scheduling, graceful queuing, and adaptive concurrency control.
"""

import asyncio
import os
import time
from typing import Dict, Any, Optional, Callable, List, Tuple
from dataclasses import dataclass
from enum import Enum
from loguru import logger

from ..models import MethodValidationRequest, ValidationResult
from .resource_manager import ResourceManager, ResourceUsage
from .performance_monitor import PerformanceMonitor


class ProcessingStrategy(Enum):
    """Processing strategy for concurrent validation."""
    
    FIXED_CONCURRENCY = "fixed"
    ADAPTIVE_CONCURRENCY = "adaptive"
    RESOURCE_AWARE = "resource_aware"


@dataclass
class ProcessingConfig:
    """Configuration for concurrent processing."""
    
    strategy: ProcessingStrategy = ProcessingStrategy.RESOURCE_AWARE
    base_concurrency: Optional[int] = None  # None = auto-detect from CPU cores
    max_concurrency: int = 16
    min_concurrency: int = 1
    queue_timeout_seconds: float = 30.0
    processing_timeout_seconds: float = 300.0  # 5 minutes
    adaptive_adjustment_interval_seconds: float = 10.0
    resource_check_interval_seconds: float = 5.0


@dataclass
class ProcessingTask:
    """Represents a processing task in the queue."""
    
    task_id: str
    request: MethodValidationRequest
    future: asyncio.Future
    queued_time: float
    priority: int = 0  # Higher number = higher priority
    
    @property
    def queue_wait_time_ms(self) -> float:
        """Calculate how long this task has been waiting in queue."""
        return (time.time() - self.queued_time) * 1000
    
    def __lt__(self, other):
        """Less than comparison for priority queue (higher priority = lower value for min-heap)."""
        if not isinstance(other, ProcessingTask):
            return NotImplemented
        # Reverse priority for min-heap (higher priority should come first)
        return self.priority > other.priority
    
    def __eq__(self, other):
        """Equality comparison."""
        if not isinstance(other, ProcessingTask):
            return NotImplemented
        return self.task_id == other.task_id


class ConcurrentProcessor:
    """
    Manages concurrent processing of method validations.
    
    Provides resource-aware scheduling, adaptive concurrency control,
    and graceful handling of resource constraints.
    """
    
    def __init__(
        self,
        config: Optional[ProcessingConfig] = None,
        resource_manager: Optional[ResourceManager] = None,
        performance_monitor: Optional[PerformanceMonitor] = None,
        validation_handler: Optional[Callable[[MethodValidationRequest], ValidationResult]] = None
    ):
        """
        Initialize the ConcurrentProcessor.
        
        Args:
            config: Processing configuration
            resource_manager: Resource manager for monitoring constraints
            performance_monitor: Performance monitor for metrics collection
            validation_handler: Function to handle actual validation
        """
        self.config = config or ProcessingConfig()
        self.resource_manager = resource_manager
        self.performance_monitor = performance_monitor
        self.validation_handler = validation_handler
        
        # Determine base concurrency
        if self.config.base_concurrency is None:
            self.config.base_concurrency = os.cpu_count() or 4
        
        # Processing state
        self._current_concurrency = self.config.base_concurrency
        self._processing_queue: asyncio.PriorityQueue = asyncio.PriorityQueue()
        self._active_tasks: Dict[str, asyncio.Task] = {}
        self._processing_semaphore = asyncio.Semaphore(self._current_concurrency)
        
        # Control flags
        self._is_running = False
        self._shutdown_event = asyncio.Event()
        
        # Background tasks
        self._processor_task: Optional[asyncio.Task] = None
        self._adaptive_task: Optional[asyncio.Task] = None
        self._resource_monitor_task: Optional[asyncio.Task] = None
        
        # Statistics
        self._stats = {
            "total_processed": 0,
            "successful_processed": 0,
            "failed_processed": 0,
            "queue_full_rejections": 0,
            "timeout_failures": 0,
            "concurrency_adjustments": 0,
            "last_concurrency_adjustment": 0.0,
        }
        
        logger.info(
            f"ConcurrentProcessor initialized with strategy={self.config.strategy.value}, "
            f"base_concurrency={self.config.base_concurrency}, "
            f"max_concurrency={self.config.max_concurrency}"
        )
    
    async def start(self) -> None:
        """Start the concurrent processor."""
        if self._is_running:
            logger.warning("ConcurrentProcessor is already running")
            return
        
        self._is_running = True
        self._shutdown_event.clear()
        
        # Start background tasks
        self._processor_task = asyncio.create_task(self._processing_loop())
        
        if self.config.strategy == ProcessingStrategy.ADAPTIVE_CONCURRENCY:
            self._adaptive_task = asyncio.create_task(self._adaptive_concurrency_loop())
        
        if self.config.strategy == ProcessingStrategy.RESOURCE_AWARE and self.resource_manager:
            self._resource_monitor_task = asyncio.create_task(self._resource_monitoring_loop())
        
        logger.info("ConcurrentProcessor started")
    
    async def stop(self) -> None:
        """Stop the concurrent processor and wait for active tasks."""
        if not self._is_running:
            logger.warning("ConcurrentProcessor is not running")
            return
        
        logger.info("Stopping ConcurrentProcessor...")
        self._is_running = False
        self._shutdown_event.set()
        
        # Cancel background tasks
        for task in [self._processor_task, self._adaptive_task, self._resource_monitor_task]:
            if task:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        
        # Wait for active processing tasks
        if self._active_tasks:
            logger.info(f"Waiting for {len(self._active_tasks)} active tasks to complete")
            await asyncio.gather(*self._active_tasks.values(), return_exceptions=True)
        
        logger.info("ConcurrentProcessor stopped")
    
    async def submit_validation(
        self,
        request: MethodValidationRequest,
        priority: int = 0,
        timeout_seconds: Optional[float] = None
    ) -> ValidationResult:
        """
        Submit a validation request for concurrent processing.
        
        Args:
            request: Method validation request
            priority: Task priority (higher = more important)
            timeout_seconds: Timeout for this specific request
            
        Returns:
            ValidationResult when processing completes
            
        Raises:
            asyncio.TimeoutError: If processing times out
            asyncio.QueueFull: If queue is full and cannot accept new tasks
        """
        if not self._is_running:
            await self.start()
        
        # Create task
        task_id = f"{request.class_name}::{request.method_signature}::{int(time.time() * 1000)}"
        future = asyncio.Future()
        
        processing_task = ProcessingTask(
            task_id=task_id,
            request=request,
            future=future,
            queued_time=time.time(),
            priority=priority
        )
        
        try:
            # Add to queue (ProcessingTask now handles priority comparison)
            await asyncio.wait_for(
                self._processing_queue.put(processing_task),
                timeout=1.0  # Quick timeout for queue operations
            )
            
            logger.debug(f"Queued validation task: {task_id} (priority: {priority})")
            
            # Update performance metrics
            if self.performance_monitor:
                await self.performance_monitor.record_queue_event(
                    "queue_size_update",
                    queue_size=self._processing_queue.qsize()
                )
            
            # Wait for result
            timeout = timeout_seconds or self.config.processing_timeout_seconds
            result = await asyncio.wait_for(future, timeout=timeout)
            
            return result
            
        except asyncio.TimeoutError:
            self._stats["timeout_failures"] += 1
            error_msg = f"Validation timed out after {timeout}s: {task_id}"
            logger.error(error_msg)
            
            if self.performance_monitor:
                await self.performance_monitor.record_queue_event("timeout", task_id=task_id)
            
            raise
        
        except Exception as e:
            logger.error(f"Error submitting validation task: {task_id} - {e}")
            raise
    
    async def get_queue_status(self) -> Dict[str, Any]:
        """Get current queue and processing status."""
        return {
            "queue_size": self._processing_queue.qsize(),
            "active_tasks": len(self._active_tasks),
            "current_concurrency": self._current_concurrency,
            "max_concurrency": self.config.max_concurrency,
            "processing_strategy": self.config.strategy.value,
            "is_running": self._is_running,
            "statistics": self._stats.copy()
        }
    
    def set_validation_handler(
        self,
        handler: Callable[[MethodValidationRequest], ValidationResult]
    ) -> None:
        """Set the validation handler function."""
        self.validation_handler = handler
        logger.info("Validation handler configured")
    
    async def adjust_concurrency(self, new_concurrency: int, reason: str = "manual") -> None:
        """
        Manually adjust concurrency level.
        
        Args:
            new_concurrency: New concurrency level
            reason: Reason for adjustment
        """
        new_concurrency = max(
            self.config.min_concurrency,
            min(new_concurrency, self.config.max_concurrency)
        )
        
        if new_concurrency != self._current_concurrency:
            old_concurrency = self._current_concurrency
            self._current_concurrency = new_concurrency
            
            # Update semaphore
            # NOTE: tasks already inside the old semaphore continue until they exit.
            # During the transition, actual concurrency may briefly exceed new_concurrency.
            # The cooldown in ResourceManager (10s) limits how often this occurs.
            self._processing_semaphore = asyncio.Semaphore(new_concurrency)
            
            self._stats["concurrency_adjustments"] += 1
            self._stats["last_concurrency_adjustment"] = time.time()
            
            logger.info(
                f"Adjusted concurrency: {old_concurrency} -> {new_concurrency} "
                f"(reason: {reason}, note: in-flight tasks use old semaphore until completion)"
            )
    
    async def _processing_loop(self) -> None:
        """Main processing loop that handles queued validation tasks."""
        logger.info("Started concurrent processing loop")
        
        while self._is_running:
            try:
                # Wait for either a new task or shutdown signal
                done, pending = await asyncio.wait(
                    [
                        asyncio.create_task(self._processing_queue.get()),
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
                
                # Get the processing task
                processing_task = await done.pop()
                
                # Check resource availability if using resource-aware strategy
                if (self.config.strategy == ProcessingStrategy.RESOURCE_AWARE and 
                    self.resource_manager):
                    
                    resource_available = await self.resource_manager.check_validation_resources(
                        processing_task.task_id
                    )
                    
                    if not resource_available:
                        # Put task back in queue and wait
                        await self._processing_queue.put(processing_task)
                        await asyncio.sleep(self.config.resource_check_interval_seconds)
                        continue
                
                # Process the task asynchronously
                task = asyncio.create_task(
                    self._process_single_validation(processing_task)
                )
                self._active_tasks[processing_task.task_id] = task
                
            except Exception as e:
                logger.error(f"Error in processing loop: {e}")
                await asyncio.sleep(1.0)  # Brief pause on error
        
        logger.info("Concurrent processing loop stopped")
    
    async def _process_single_validation(self, processing_task: ProcessingTask) -> None:
        """
        Process a single validation task.
        
        Args:
            processing_task: The task to process
        """
        task_id = processing_task.task_id
        start_time = time.time()
        
        try:
            # Acquire semaphore for concurrency control
            async with self._processing_semaphore:
                logger.debug(f"Processing validation task: {task_id}")
                
                # Track resource usage if available
                if self.resource_manager:
                    await self.resource_manager.track_validation_start(task_id)
                
                # Track performance if available
                if self.performance_monitor:
                    await self.performance_monitor.start_validation_tracking(
                        task_id,
                        processing_task.request,
                        processing_task.queue_wait_time_ms
                    )
                
                # Perform the actual validation
                if not self.validation_handler:
                    raise ValueError("No validation handler configured")
                
                # Call validation handler (may be sync or async)
                if asyncio.iscoroutinefunction(self.validation_handler):
                    result = await self.validation_handler(processing_task.request)
                else:
                    result = self.validation_handler(processing_task.request)
                
                # Update statistics
                self._stats["total_processed"] += 1
                self._stats["successful_processed"] += 1
                
                # Set the result
                if not processing_task.future.done():
                    processing_task.future.set_result(result)
                
                # Track completion
                if self.performance_monitor:
                    await self.performance_monitor.end_validation_tracking(
                        task_id, result, success=True
                    )
                
                if self.resource_manager:
                    await self.resource_manager.track_validation_end(task_id)
                
                logger.debug(f"Completed validation task: {task_id}")
                
        except Exception as e:
            logger.error(f"Validation task failed: {task_id} - {e}")
            
            # Update statistics
            self._stats["total_processed"] += 1
            self._stats["failed_processed"] += 1
            
            # Set the exception on the future
            if not processing_task.future.done():
                processing_task.future.set_exception(e)
            
            # Track failure
            if self.performance_monitor:
                await self.performance_monitor.end_validation_tracking(
                    task_id, None, success=False, error_type=type(e).__name__
                )
            
            if self.resource_manager:
                await self.resource_manager.track_validation_end(task_id)
        
        finally:
            # Remove from active tasks
            self._active_tasks.pop(task_id, None)
    
    async def _adaptive_concurrency_loop(self) -> None:
        """Background loop for adaptive concurrency adjustment."""
        logger.info("Started adaptive concurrency loop")
        
        while self._is_running:
            try:
                await asyncio.sleep(self.config.adaptive_adjustment_interval_seconds)
                
                if not self._is_running:
                    break
                
                # Get performance metrics
                if self.performance_monitor:
                    metrics = await self.performance_monitor.get_current_metrics()
                    
                    # Simple adaptive algorithm based on queue size and success rate
                    queue_size = self._processing_queue.qsize()
                    success_rate = (
                        metrics.successful_validations / max(1, metrics.total_validations) * 100
                    )
                    
                    # Increase concurrency if queue is backing up and success rate is good
                    if queue_size > 5 and success_rate > 90:
                        new_concurrency = min(
                            self._current_concurrency + 1,
                            self.config.max_concurrency
                        )
                        if new_concurrency != self._current_concurrency:
                            await self.adjust_concurrency(new_concurrency, "adaptive_increase")
                    
                    # Decrease concurrency if success rate is poor
                    elif success_rate < 80:
                        new_concurrency = max(
                            self._current_concurrency - 1,
                            self.config.min_concurrency
                        )
                        if new_concurrency != self._current_concurrency:
                            await self.adjust_concurrency(new_concurrency, "adaptive_decrease")
                
            except Exception as e:
                logger.error(f"Error in adaptive concurrency loop: {e}")
        
        logger.info("Adaptive concurrency loop stopped")
    
    async def _resource_monitoring_loop(self) -> None:
        """Background loop for resource-aware concurrency adjustment."""
        logger.info("Started resource monitoring loop")
        
        while self._is_running:
            try:
                await asyncio.sleep(self.config.resource_check_interval_seconds)
                
                if not self._is_running or not self.resource_manager:
                    break
                
                # Get optimal concurrency based on resources
                optimal_concurrency = await self.resource_manager.get_optimal_concurrency_level()
                
                # Only adjust if significantly different AND not in cooldown
                # The resource_manager handles cooldown internally, so if it returns
                # a value different from current, it means cooldown has passed
                current_diff = abs(optimal_concurrency - self._current_concurrency)
                
                # Only adjust if difference is significant (more than 1)
                # This prevents micro-adjustments that cause oscillation
                if current_diff > 1:
                    logger.debug(f"Resource-aware adjustment: {self._current_concurrency} -> {optimal_concurrency} (diff: {current_diff})")
                    await self.adjust_concurrency(optimal_concurrency, "resource_aware")
                else:
                    logger.debug(f"Concurrency stable: {self._current_concurrency} (optimal: {optimal_concurrency}, diff: {current_diff})")
                
            except Exception as e:
                logger.error(f"Error in resource monitoring loop: {e}")
        
        logger.info("Resource monitoring loop stopped")