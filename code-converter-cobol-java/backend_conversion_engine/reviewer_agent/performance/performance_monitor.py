"""
Performance Monitor for collecting and analyzing validation metrics.

This module provides comprehensive performance monitoring, timing analysis,
and metrics collection for the validation pipeline.
"""

import asyncio
import time
from typing import Dict, Any, Optional, List, Callable
from dataclasses import dataclass, field
from collections import defaultdict, deque
from loguru import logger

from ..models import ValidationResult, ValidationMetrics, MethodValidationRequest


@dataclass
class PerformanceMetrics:
    """Comprehensive performance metrics."""
    
    # Timing metrics
    total_validations: int = 0
    successful_validations: int = 0
    failed_validations: int = 0
    average_validation_time_ms: float = 0.0
    min_validation_time_ms: float = float('inf')
    max_validation_time_ms: float = 0.0
    
    # Throughput metrics
    validations_per_second: float = 0.0
    peak_validations_per_second: float = 0.0
    
    # Queue metrics
    current_queue_size: int = 0
    max_queue_size_reached: int = 0
    average_queue_wait_time_ms: float = 0.0
    
    # Concurrency metrics
    active_validations: int = 0
    max_concurrent_validations: int = 0
    concurrency_utilization_percent: float = 0.0
    
    # Error metrics
    timeout_count: int = 0
    queue_full_count: int = 0
    validation_error_count: int = 0
    
    # Resource metrics
    memory_usage_mb: float = 0.0
    cpu_usage_percent: float = 0.0
    
    # Correction cycle metrics
    correction_cycles_started: int = 0
    correction_cycles_completed: int = 0
    correction_cycles_escalated: int = 0
    average_correction_iterations: float = 0.0
    
    # Timestamp
    timestamp: float = field(default_factory=time.time)


@dataclass
class ValidationTiming:
    """Timing information for a single validation."""
    
    validation_id: str
    method_signature: str
    start_time: float
    end_time: Optional[float] = None
    queue_wait_time_ms: float = 0.0
    validation_time_ms: float = 0.0
    success: bool = False
    error_type: Optional[str] = None


class PerformanceMonitor:
    """
    Monitors and collects performance metrics for the validation pipeline.
    
    Tracks timing, throughput, resource usage, and provides performance analysis.
    """
    
    def __init__(
        self,
        enable_detailed_tracking: bool = True,
        metrics_history_size: int = 1000,
        throughput_window_seconds: int = 60,
        enable_performance_alerts: bool = True
    ):
        """
        Initialize the PerformanceMonitor.
        
        Args:
            enable_detailed_tracking: Whether to track detailed per-validation metrics
            metrics_history_size: Maximum number of validation timings to keep
            throughput_window_seconds: Time window for throughput calculations
            enable_performance_alerts: Whether to generate performance alerts
        """
        self.enable_detailed_tracking = enable_detailed_tracking
        self.metrics_history_size = metrics_history_size
        self.throughput_window_seconds = throughput_window_seconds
        self.enable_performance_alerts = enable_performance_alerts
        
        # Current metrics
        self._current_metrics = PerformanceMetrics()
        
        # Detailed tracking
        self._validation_timings: Dict[str, ValidationTiming] = {}
        self._completed_timings: deque = deque(maxlen=metrics_history_size)
        
        # Throughput tracking
        self._throughput_window: deque = deque()
        
        # Performance thresholds for alerts
        self._performance_thresholds = {
            "max_validation_time_ms": 5000,  # 5 seconds
            "max_queue_wait_time_ms": 2000,  # 2 seconds
            "min_success_rate_percent": 95.0,
            "max_timeout_rate_percent": 5.0,
        }
        
        # Alert callbacks
        self._performance_alert_callbacks: List[Callable[[str, Dict[str, Any]], None]] = []
        
        # Metrics update lock
        self._metrics_lock = asyncio.Lock()
        
        # Dedicated counter for queue wait average (only counts validations that actually waited)
        self._queue_wait_count: int = 0
        
        logger.info(
            f"PerformanceMonitor initialized with detailed_tracking={enable_detailed_tracking}, "
            f"history_size={metrics_history_size}, throughput_window={throughput_window_seconds}s"
        )
    
    async def start_validation_tracking(
        self,
        validation_id: str,
        request: MethodValidationRequest,
        queue_wait_time_ms: float = 0.0
    ) -> None:
        """
        Start tracking a validation.
        
        Args:
            validation_id: Unique identifier for the validation
            request: The validation request
            queue_wait_time_ms: Time spent waiting in queue
        """
        if not self.enable_detailed_tracking:
            return
        
        timing = ValidationTiming(
            validation_id=validation_id,
            method_signature=request.method_signature,
            start_time=time.time(),
            queue_wait_time_ms=queue_wait_time_ms
        )
        
        self._validation_timings[validation_id] = timing
        
        # Update active validations count
        async with self._metrics_lock:
            self._current_metrics.active_validations += 1
            self._current_metrics.max_concurrent_validations = max(
                self._current_metrics.max_concurrent_validations,
                self._current_metrics.active_validations
            )
        
        logger.debug(f"Started tracking validation: {validation_id}")
    
    async def end_validation_tracking(
        self,
        validation_id: str,
        result: Optional[ValidationResult],
        success: bool = True,
        error_type: Optional[str] = None
    ) -> None:
        """
        End tracking a validation and update metrics.
        
        Args:
            validation_id: Unique identifier for the validation
            result: The validation result (None on failure paths)
            success: Whether the validation was successful
            error_type: Type of error if validation failed
        """
        if not self.enable_detailed_tracking or validation_id not in self._validation_timings:
            return
        
        timing = self._validation_timings.pop(validation_id)
        timing.end_time = time.time()
        timing.validation_time_ms = (timing.end_time - timing.start_time) * 1000
        timing.success = success
        timing.error_type = error_type
        
        # Add to completed timings
        self._completed_timings.append(timing)
        
        # Update throughput tracking
        self._throughput_window.append(timing.end_time)
        self._cleanup_throughput_window()
        
        # Update metrics
        await self._update_metrics(timing, result)
        
        # Check for performance alerts
        if self.enable_performance_alerts:
            await self._check_performance_alerts(timing)
        
        logger.debug(
            f"Ended tracking validation: {validation_id} "
            f"(time: {timing.validation_time_ms:.1f}ms, success: {success})"
        )
    
    async def record_queue_event(self, event_type: str, **kwargs) -> None:
        """
        Record a queue-related event.
        
        Args:
            event_type: Type of event (queue_full, timeout, etc.)
            **kwargs: Additional event data
        """
        async with self._metrics_lock:
            if event_type == "queue_full":
                self._current_metrics.queue_full_count += 1
            elif event_type == "timeout":
                self._current_metrics.timeout_count += 1
            elif event_type == "validation_error":
                self._current_metrics.validation_error_count += 1
            elif event_type == "queue_size_update":
                queue_size = kwargs.get("queue_size", 0)
                self._current_metrics.current_queue_size = queue_size
                self._current_metrics.max_queue_size_reached = max(
                    self._current_metrics.max_queue_size_reached,
                    queue_size
                )
        
        logger.debug(f"Recorded queue event: {event_type} - {kwargs}")
    
    async def record_correction_cycle(
        self,
        cycle_type: str,
        iteration_count: int = 0,
        **kwargs
    ) -> None:
        """
        Record correction cycle metrics.
        
        Args:
            cycle_type: Type of cycle event (started, completed, escalated)
            iteration_count: Number of iterations in the cycle
            **kwargs: Additional cycle data
        """
        async with self._metrics_lock:
            if cycle_type == "started":
                self._current_metrics.correction_cycles_started += 1
            elif cycle_type == "completed":
                self._current_metrics.correction_cycles_completed += 1
                # Update average iterations
                total_completed = self._current_metrics.correction_cycles_completed
                current_avg = self._current_metrics.average_correction_iterations
                self._current_metrics.average_correction_iterations = (
                    (current_avg * (total_completed - 1) + iteration_count) / total_completed
                )
            elif cycle_type == "escalated":
                self._current_metrics.correction_cycles_escalated += 1
        
        logger.debug(f"Recorded correction cycle: {cycle_type} - iterations: {iteration_count}")
    
    async def update_resource_metrics(self, memory_mb: float, cpu_percent: float) -> None:
        """
        Update resource usage metrics.
        
        Args:
            memory_mb: Current memory usage in MB
            cpu_percent: Current CPU usage percentage
        """
        async with self._metrics_lock:
            self._current_metrics.memory_usage_mb = memory_mb
            self._current_metrics.cpu_usage_percent = cpu_percent
    
    async def get_current_metrics(self) -> PerformanceMetrics:
        """Get current performance metrics."""
        async with self._metrics_lock:
            # Calculate throughput
            self._current_metrics.validations_per_second = self._calculate_current_throughput()
            
            # Calculate concurrency utilization (if we know max concurrent)
            if self._current_metrics.max_concurrent_validations > 0:
                self._current_metrics.concurrency_utilization_percent = (
                    self._current_metrics.active_validations / 
                    self._current_metrics.max_concurrent_validations * 100
                )
            
            # Update timestamp
            self._current_metrics.timestamp = time.time()
            
            return self._current_metrics
    
    def get_validation_history(self, max_entries: Optional[int] = None) -> List[ValidationTiming]:
        """
        Get validation timing history.
        
        Args:
            max_entries: Maximum number of entries to return
            
        Returns:
            List of ValidationTiming entries, most recent first
        """
        history = list(reversed(self._completed_timings))
        if max_entries:
            history = history[:max_entries]
        return history
    
    def get_performance_summary(self, time_window_minutes: Optional[int] = None) -> Dict[str, Any]:
        """
        Get a performance summary for analysis.
        
        Args:
            time_window_minutes: Time window for analysis (None for all time)
            
        Returns:
            Dictionary with performance summary
        """
        # Filter timings by time window if specified
        timings = list(self._completed_timings)
        if time_window_minutes:
            cutoff_time = time.time() - (time_window_minutes * 60)
            timings = [t for t in timings if t.end_time and t.end_time >= cutoff_time]
        
        if not timings:
            return {"message": "No validation data available"}
        
        # Calculate summary statistics
        successful_timings = [t for t in timings if t.success]
        failed_timings = [t for t in timings if not t.success]
        
        validation_times = [t.validation_time_ms for t in timings]
        queue_wait_times = [t.queue_wait_time_ms for t in timings]
        
        summary = {
            "total_validations": len(timings),
            "successful_validations": len(successful_timings),
            "failed_validations": len(failed_timings),
            "success_rate_percent": len(successful_timings) / len(timings) * 100,
            
            "validation_time_stats": {
                "average_ms": sum(validation_times) / len(validation_times),
                "min_ms": min(validation_times),
                "max_ms": max(validation_times),
                "median_ms": sorted(validation_times)[len(validation_times) // 2]
            },
            
            "queue_wait_stats": {
                "average_ms": sum(queue_wait_times) / len(queue_wait_times) if queue_wait_times else 0,
                "max_ms": max(queue_wait_times) if queue_wait_times else 0
            },
            
            "error_breakdown": self._get_error_breakdown(failed_timings),
            "time_window_minutes": time_window_minutes or "all_time"
        }
        
        return summary
    
    def register_performance_alert_callback(
        self,
        callback: Callable[[str, Dict[str, Any]], None]
    ) -> None:
        """Register a callback for performance alerts."""
        self._performance_alert_callbacks.append(callback)
    
    async def _update_metrics(self, timing: ValidationTiming, result: Optional[ValidationResult]) -> None:
        """Update metrics based on completed validation."""
        async with self._metrics_lock:
            # Update counts
            self._current_metrics.total_validations += 1
            self._current_metrics.active_validations = max(0, self._current_metrics.active_validations - 1)
            
            if timing.success:
                self._current_metrics.successful_validations += 1
            else:
                self._current_metrics.failed_validations += 1
            
            # Update timing statistics
            validation_time = timing.validation_time_ms
            
            # Update average (rolling average)
            total = self._current_metrics.total_validations
            current_avg = self._current_metrics.average_validation_time_ms
            self._current_metrics.average_validation_time_ms = (
                (current_avg * (total - 1) + validation_time) / total
            )
            
            # Update min/max
            self._current_metrics.min_validation_time_ms = min(
                self._current_metrics.min_validation_time_ms,
                validation_time
            )
            self._current_metrics.max_validation_time_ms = max(
                self._current_metrics.max_validation_time_ms,
                validation_time
            )
            
            # Update queue wait time average (only count validations that actually waited)
            if timing.queue_wait_time_ms > 0:
                self._queue_wait_count += 1
                current_queue_avg = self._current_metrics.average_queue_wait_time_ms
                self._current_metrics.average_queue_wait_time_ms = (
                    (current_queue_avg * (self._queue_wait_count - 1) + timing.queue_wait_time_ms)
                    / self._queue_wait_count
                )
    
    def _calculate_current_throughput(self) -> float:
        """Calculate current throughput (validations per second)."""
        if len(self._throughput_window) < 2:
            return 0.0
        
        time_span = self._throughput_window[-1] - self._throughput_window[0]
        if time_span <= 0:
            return 0.0
        
        return len(self._throughput_window) / time_span
    
    def _cleanup_throughput_window(self) -> None:
        """Remove old entries from throughput window."""
        current_time = time.time()
        cutoff_time = current_time - self.throughput_window_seconds
        
        while self._throughput_window and self._throughput_window[0] < cutoff_time:
            self._throughput_window.popleft()
    
    def _get_error_breakdown(self, failed_timings: List[ValidationTiming]) -> Dict[str, int]:
        """Get breakdown of error types."""
        error_counts = defaultdict(int)
        for timing in failed_timings:
            error_type = timing.error_type or "unknown"
            error_counts[error_type] += 1
        return dict(error_counts)
    
    async def _check_performance_alerts(self, timing: ValidationTiming) -> None:
        """Check if performance thresholds are exceeded and send alerts."""
        alerts = []
        
        # Check validation time
        if timing.validation_time_ms > self._performance_thresholds["max_validation_time_ms"]:
            alerts.append({
                "type": "SLOW_VALIDATION",
                "message": f"Validation took {timing.validation_time_ms:.1f}ms (threshold: {self._performance_thresholds['max_validation_time_ms']}ms)",
                "validation_id": timing.validation_id,
                "method_signature": timing.method_signature,
                "validation_time_ms": timing.validation_time_ms
            })
        
        # Check queue wait time
        if timing.queue_wait_time_ms > self._performance_thresholds["max_queue_wait_time_ms"]:
            alerts.append({
                "type": "HIGH_QUEUE_WAIT",
                "message": f"Queue wait time was {timing.queue_wait_time_ms:.1f}ms (threshold: {self._performance_thresholds['max_queue_wait_time_ms']}ms)",
                "validation_id": timing.validation_id,
                "queue_wait_time_ms": timing.queue_wait_time_ms
            })
        
        # Send alerts
        for alert in alerts:
            for callback in self._performance_alert_callbacks:
                try:
                    callback(alert["type"], alert)
                except Exception as e:
                    logger.error(f"Error in performance alert callback: {e}")