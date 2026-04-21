"""
Resource Manager for monitoring and controlling system resources.

This module provides memory usage monitoring, resource limits enforcement,
and graceful handling of resource-constrained scenarios.
"""

import asyncio
import os
import psutil
import time
from collections import deque
from typing import Dict, Any, Optional, Callable
from dataclasses import dataclass
from loguru import logger

from ..models import ValidationResult
from ..error import OperatorNotificationSystem


@dataclass
class ResourceLimits:
    """Configuration for resource limits."""
    
    max_memory_per_validation_mb: int = 128
    max_total_memory_usage_percent: float = 85.0  # Increased from 80% to give more headroom
    max_cpu_usage_percent: float = 80.0  # 80% of normalised single-core equivalent
    memory_check_interval_seconds: float = 1.0
    
    # HYSTERESIS: Separate thresholds for scaling up vs down to prevent oscillation
    resource_warning_threshold_percent: float = 85.0  # Triggers scale DOWN (increased from 80%)
    resource_recovery_threshold_percent: float = 65.0  # Allows scale UP (decreased from 70%)
    # This creates a 20% buffer zone (65-85%) to prevent rapid toggling
    
    # Cooldown to prevent rapid adjustments
    adjustment_cooldown_seconds: float = 10.0  # Minimum time between adjustments


@dataclass
class ResourceUsage:
    """Current resource usage metrics."""
    
    memory_usage_mb: float
    memory_usage_percent: float
    cpu_usage_percent: float
    active_validations: int
    total_system_memory_mb: float
    available_memory_mb: float
    timestamp: float


class ResourceManager:
    """
    Manages system resources for concurrent method validation.
    
    Monitors memory usage, enforces limits, and provides graceful
    degradation when resources are constrained.
    """
    
    def __init__(
        self,
        limits: Optional[ResourceLimits] = None,
        notification_system: Optional[OperatorNotificationSystem] = None,
        enable_monitoring: bool = True
    ):
        """
        Initialize the ResourceManager.
        
        Args:
            limits: Resource limits configuration
            notification_system: System for operator notifications
            enable_monitoring: Whether to enable continuous monitoring
        """
        self.limits = limits or ResourceLimits()
        self.notification_system = notification_system or OperatorNotificationSystem()
        self.enable_monitoring = enable_monitoring
        
        # Resource tracking
        self._process = psutil.Process()
        self._validation_memory_usage: Dict[str, float] = {}
        self._resource_usage_history: deque = deque(maxlen=100)
        
        # Control flags
        self._monitoring_task: Optional[asyncio.Task] = None
        self._is_monitoring = False
        self._resource_warning_sent = False
        self._last_warning_time = 0.0
        self._warning_cooldown_seconds = 60.0
        self._last_adjustment_time = 0.0  # Track last concurrency adjustment
        self._last_optimal_concurrency = max(1, (os.cpu_count() or 4))  # Track last calculated value
        
        # Callbacks
        self._resource_warning_callbacks: list[Callable[[ResourceUsage], None]] = []
        self._resource_critical_callbacks: list[Callable[[ResourceUsage], None]] = []
        
        logger.info(
            f"ResourceManager initialized with limits: "
            f"memory_per_validation={self.limits.max_memory_per_validation_mb}MB, "
            f"total_memory={self.limits.max_total_memory_usage_percent}%, "
            f"cpu={self.limits.max_cpu_usage_percent}%"
        )
    
    async def start_monitoring(self) -> None:
        """Start continuous resource monitoring."""
        if self._is_monitoring:
            logger.warning("Resource monitoring is already running")
            return
        
        if not self.enable_monitoring:
            logger.info("Resource monitoring is disabled")
            return
        
        self._is_monitoring = True
        self._monitoring_task = asyncio.create_task(self._monitoring_loop())
        logger.info("Started resource monitoring")
    
    async def stop_monitoring(self) -> None:
        """Stop resource monitoring."""
        if not self._is_monitoring:
            return
        
        self._is_monitoring = False
        
        if self._monitoring_task:
            self._monitoring_task.cancel()
            try:
                await self._monitoring_task
            except asyncio.CancelledError:
                pass
        
        logger.info("Stopped resource monitoring")
    
    async def check_validation_resources(self, validation_id: str) -> bool:
        """
        Check if resources are available for a new validation.
        
        Args:
            validation_id: Unique identifier for the validation
            
        Returns:
            True if resources are available, False otherwise
        """
        current_usage = await self.get_current_usage()
        
        # Check memory limits
        if current_usage.memory_usage_percent > self.limits.max_total_memory_usage_percent:
            logger.warning(
                f"Memory usage too high for new validation: {current_usage.memory_usage_percent:.1f}% "
                f"(limit: {self.limits.max_total_memory_usage_percent}%)"
            )
            await self._send_resource_warning(current_usage, "MEMORY_LIMIT_EXCEEDED")
            return False
        
        # Check CPU limits
        if current_usage.cpu_usage_percent > self.limits.max_cpu_usage_percent:
            logger.warning(
                f"CPU usage too high for new validation: {current_usage.cpu_usage_percent:.1f}% "
                f"(limit: {self.limits.max_cpu_usage_percent}%)"
            )
            await self._send_resource_warning(current_usage, "CPU_LIMIT_EXCEEDED")
            return False
        
        # Check if we have enough memory for this validation
        estimated_memory_needed = self.limits.max_memory_per_validation_mb
        if current_usage.available_memory_mb < estimated_memory_needed:
            logger.warning(
                f"Insufficient available memory for validation: {current_usage.available_memory_mb:.1f}MB "
                f"(needed: {estimated_memory_needed}MB)"
            )
            await self._send_resource_warning(current_usage, "INSUFFICIENT_MEMORY")
            return False
        
        logger.debug(f"Resources available for validation: {validation_id}")
        return True
    
    async def track_validation_start(self, validation_id: str) -> None:
        """
        Track the start of a validation for resource monitoring.
        
        Args:
            validation_id: Unique identifier for the validation
        """
        current_memory = self._get_process_memory_mb()
        self._validation_memory_usage[validation_id] = current_memory
        
        logger.debug(f"Started tracking validation: {validation_id} (memory: {current_memory:.1f}MB)")
    
    async def track_validation_end(self, validation_id: str) -> Optional[float]:
        """
        Track the end of a validation and calculate memory usage.
        
        Args:
            validation_id: Unique identifier for the validation
            
        Returns:
            Memory usage in MB for this validation, or None if not tracked
        """
        if validation_id not in self._validation_memory_usage:
            logger.warning(f"Validation not tracked: {validation_id}")
            return None
        
        start_memory = self._validation_memory_usage.pop(validation_id)
        current_memory = self._get_process_memory_mb()
        memory_used = max(0, current_memory - start_memory)
        
        # Check if validation exceeded memory limit
        if memory_used > self.limits.max_memory_per_validation_mb:
            logger.warning(
                f"Validation exceeded memory limit: {validation_id} "
                f"used {memory_used:.1f}MB (limit: {self.limits.max_memory_per_validation_mb}MB)"
            )
            await self.notification_system.notify_error(
                "VALIDATION_MEMORY_EXCEEDED",
                f"Validation {validation_id} exceeded memory limit",
                {
                    "validation_id": validation_id,
                    "memory_used_mb": memory_used,
                    "memory_limit_mb": self.limits.max_memory_per_validation_mb
                }
            )
        
        logger.debug(f"Finished tracking validation: {validation_id} (memory used: {memory_used:.1f}MB)")
        return memory_used
    
    async def get_current_usage(self) -> ResourceUsage:
        """Get current resource usage metrics."""
        # Get memory info
        memory_info = self._process.memory_info()
        memory_mb = memory_info.rss / (1024 * 1024)
        
        # Get system memory info
        system_memory = psutil.virtual_memory()
        total_memory_mb = system_memory.total / (1024 * 1024)
        available_memory_mb = system_memory.available / (1024 * 1024)
        memory_percent = system_memory.percent
        
        # Get CPU usage — normalise to 0-100% across all cores
        cpu_count = os.cpu_count() or 1
        cpu_percent = self._process.cpu_percent() / cpu_count
        
        # Count active validations
        active_validations = len(self._validation_memory_usage)
        
        return ResourceUsage(
            memory_usage_mb=memory_mb,
            memory_usage_percent=memory_percent,
            cpu_usage_percent=cpu_percent,
            active_validations=active_validations,
            total_system_memory_mb=total_memory_mb,
            available_memory_mb=available_memory_mb,
            timestamp=time.time()
        )
    
    def get_resource_history(self, max_entries: Optional[int] = None) -> list[ResourceUsage]:
        """
        Get resource usage history.
        
        Args:
            max_entries: Maximum number of entries to return
            
        Returns:
            List of ResourceUsage entries, most recent first
        """
        history = list(reversed(self._resource_usage_history))
        if max_entries:
            history = history[:max_entries]
        return history
    
    def register_resource_warning_callback(self, callback: Callable[[ResourceUsage], None]) -> None:
        """Register a callback for resource warnings."""
        self._resource_warning_callbacks.append(callback)
    
    def register_resource_critical_callback(self, callback: Callable[[ResourceUsage], None]) -> None:
        """Register a callback for critical resource conditions."""
        self._resource_critical_callbacks.append(callback)
    
    async def get_optimal_concurrency_level(self) -> int:
        """
        Calculate optimal concurrency level based on current resources.
        
        Uses HYSTERESIS to prevent oscillation:
        - Scale DOWN when usage > warning_threshold (85%)
        - Scale UP only when usage < recovery_threshold (65%)
        - Buffer zone (65-85%): maintain current level
        - Cooldown period: minimum 10s between adjustments
        
        Returns:
            Recommended number of concurrent validations
        """
        current_usage = await self.get_current_usage()
        current_time = time.time()
        
        # Check cooldown period
        time_since_last_adjustment = current_time - self._last_adjustment_time
        if time_since_last_adjustment < self.limits.adjustment_cooldown_seconds:
            # Still in cooldown - return last calculated value to prevent oscillation
            cooldown_remaining = self.limits.adjustment_cooldown_seconds - time_since_last_adjustment
            logger.debug(
                f"Adjustment cooldown active: {cooldown_remaining:.1f}s remaining, "
                f"returning last optimal: {self._last_optimal_concurrency}"
            )
            return self._last_optimal_concurrency
        
        # Base concurrency on CPU cores
        cpu_cores = os.cpu_count() or 4
        base_concurrency = cpu_cores
        
        # Adjust based on memory availability
        memory_per_validation = self.limits.max_memory_per_validation_mb
        max_by_memory = int(current_usage.available_memory_mb / memory_per_validation)
        
        # HYSTERESIS: Use different thresholds for scaling up vs down
        memory_pct = current_usage.memory_usage_percent
        adjustment_made = False
        
        if memory_pct > self.limits.resource_warning_threshold_percent:
            # Above warning threshold (85%) - scale DOWN
            base_concurrency = max(1, base_concurrency // 2)
            logger.debug(f"Scaling DOWN: memory {memory_pct:.1f}% > {self.limits.resource_warning_threshold_percent}%")
            adjustment_made = True
        elif memory_pct < self.limits.resource_recovery_threshold_percent:
            # Below recovery threshold (65%) - can scale UP
            base_concurrency = cpu_cores  # Return to normal
            logger.debug(f"Scaling UP: memory {memory_pct:.1f}% < {self.limits.resource_recovery_threshold_percent}%")
            adjustment_made = True
        else:
            # In buffer zone (65-85%) - maintain current level
            logger.debug(f"Buffer zone: memory {memory_pct:.1f}% between {self.limits.resource_recovery_threshold_percent}% and {self.limits.resource_warning_threshold_percent}%")
            # Don't adjust - keep stable
        
        # Same hysteresis for CPU
        cpu_pct = current_usage.cpu_usage_percent
        if cpu_pct > self.limits.resource_warning_threshold_percent:
            base_concurrency = max(1, base_concurrency // 2)
            logger.debug(f"Scaling DOWN: CPU {cpu_pct:.1f}% > {self.limits.resource_warning_threshold_percent}%")
            adjustment_made = True
        elif cpu_pct < self.limits.resource_recovery_threshold_percent:
            # Can scale up
            base_concurrency = cpu_cores
            logger.debug(f"CPU recovered: {cpu_pct:.1f}% < {self.limits.resource_recovery_threshold_percent}%")
            adjustment_made = True
        else:
            # Buffer zone
            logger.debug(f"Buffer zone: CPU {cpu_pct:.1f}% between {self.limits.resource_recovery_threshold_percent}% and {self.limits.resource_warning_threshold_percent}%")
        
        # Take the minimum of all constraints
        optimal_concurrency = min(base_concurrency, max_by_memory, cpu_cores * 2)
        
        # Update tracking
        if adjustment_made:
            self._last_adjustment_time = current_time
        self._last_optimal_concurrency = optimal_concurrency
        
        logger.debug(
            f"Calculated optimal concurrency: {optimal_concurrency} "
            f"(cpu_cores={cpu_cores}, memory_limit={max_by_memory}, "
            f"memory_usage={memory_pct:.1f}%, "
            f"cpu_usage={cpu_pct:.1f}%)"
        )
        
        return max(1, optimal_concurrency)
    
    def _get_process_memory_mb(self) -> float:
        """Get current process memory usage in MB."""
        return self._process.memory_info().rss / (1024 * 1024)
    
    async def _monitoring_loop(self) -> None:
        """Main monitoring loop that tracks resource usage."""
        logger.info("Started resource monitoring loop")
        
        while self._is_monitoring:
            try:
                # Get current usage
                current_usage = await self.get_current_usage()
                
                # Add to history (deque maxlen handles cap automatically)
                self._resource_usage_history.append(current_usage)
                
                # Check for warnings
                await self._check_resource_warnings(current_usage)
                
                # Wait for next check
                await asyncio.sleep(self.limits.memory_check_interval_seconds)
                
            except Exception as e:
                logger.error(f"Error in resource monitoring loop: {e}")
                await asyncio.sleep(self.limits.memory_check_interval_seconds)
        
        logger.info("Resource monitoring loop stopped")
    
    async def _check_resource_warnings(self, usage: ResourceUsage) -> None:
        """Check if resource usage warrants warnings."""
        current_time = time.time()
        
        # Check if we should send warnings (with cooldown)
        should_warn = (
            current_time - self._last_warning_time > self._warning_cooldown_seconds
        )
        
        # Memory warning
        if usage.memory_usage_percent > self.limits.resource_warning_threshold_percent:
            if should_warn:
                await self._send_resource_warning(usage, "HIGH_MEMORY_USAGE")
                self._last_warning_time = current_time
            
            # Call warning callbacks
            for callback in self._resource_warning_callbacks:
                try:
                    callback(usage)
                except Exception as e:
                    logger.error(f"Error in resource warning callback: {e}")
        
        # CPU warning
        if usage.cpu_usage_percent > self.limits.resource_warning_threshold_percent:
            if should_warn:
                await self._send_resource_warning(usage, "HIGH_CPU_USAGE")
                self._last_warning_time = current_time
        
        # Critical resource conditions
        if (usage.memory_usage_percent > self.limits.max_total_memory_usage_percent or
            usage.cpu_usage_percent > self.limits.max_cpu_usage_percent):
            
            # Call critical callbacks
            for callback in self._resource_critical_callbacks:
                try:
                    callback(usage)
                except Exception as e:
                    logger.error(f"Error in resource critical callback: {e}")
    
    async def _send_resource_warning(self, usage: ResourceUsage, warning_type: str) -> None:
        """Send a resource warning notification."""
        await self.notification_system.notify_error(
            warning_type,
            f"Resource usage warning: {warning_type}",
            {
                "memory_usage_percent": usage.memory_usage_percent,
                "cpu_usage_percent": usage.cpu_usage_percent,
                "memory_usage_mb": usage.memory_usage_mb,
                "available_memory_mb": usage.available_memory_mb,
                "active_validations": usage.active_validations,
                "timestamp": usage.timestamp
            }
        )