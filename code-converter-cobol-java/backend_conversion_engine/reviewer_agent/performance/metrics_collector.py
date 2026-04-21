"""
Metrics Collector for comprehensive performance data aggregation.

This module provides centralized metrics collection, aggregation, and reporting
for all aspects of the validation pipeline performance.
"""

import asyncio
import time
import json
from typing import Dict, Any, Optional, List, Callable
from dataclasses import dataclass, asdict
from pathlib import Path
from loguru import logger

from .performance_monitor import PerformanceMonitor, PerformanceMetrics
from .resource_manager import ResourceManager, ResourceUsage
from .concurrent_processor import ConcurrentProcessor


@dataclass
class SystemMetrics:
    """Comprehensive system metrics snapshot."""
    
    timestamp: float
    performance: PerformanceMetrics
    resource_usage: ResourceUsage
    queue_status: Dict[str, Any]
    system_info: Dict[str, Any]


class MetricsCollector:
    """
    Centralized metrics collection and reporting system.
    
    Aggregates metrics from all performance components and provides
    unified reporting, alerting, and historical analysis.
    """
    
    def __init__(
        self,
        performance_monitor: Optional[PerformanceMonitor] = None,
        resource_manager: Optional[ResourceManager] = None,
        concurrent_processor: Optional[ConcurrentProcessor] = None,
        collection_interval_seconds: float = 30.0,
        enable_file_logging: bool = True,
        metrics_file_path: Optional[str] = None,
        max_history_entries: int = 1000
    ):
        """
        Initialize the MetricsCollector.
        
        Args:
            performance_monitor: Performance monitor instance
            resource_manager: Resource manager instance
            concurrent_processor: Concurrent processor instance
            collection_interval_seconds: How often to collect metrics
            enable_file_logging: Whether to log metrics to file
            metrics_file_path: Path for metrics log file
            max_history_entries: Maximum metrics history to keep in memory
        """
        self.performance_monitor = performance_monitor
        self.resource_manager = resource_manager
        self.concurrent_processor = concurrent_processor
        self.collection_interval_seconds = collection_interval_seconds
        self.enable_file_logging = enable_file_logging
        self.max_history_entries = max_history_entries
        
        # Metrics file setup
        if metrics_file_path:
            self.metrics_file_path = Path(metrics_file_path)
        else:
            self.metrics_file_path = Path("reviewer_agent_metrics.jsonl")
        
        # Metrics storage
        self._metrics_history: List[SystemMetrics] = []
        self._current_metrics: Optional[SystemMetrics] = None
        
        # Collection control
        self._is_collecting = False
        self._collection_task: Optional[asyncio.Task] = None
        
        # Alert thresholds
        self._alert_thresholds = {
            "memory_usage_percent": 85.0,
            "cpu_usage_percent": 90.0,
            "queue_size": 50,
            "validation_time_ms": 10000,  # 10 seconds
            "success_rate_percent": 90.0,
        }
        
        # Alert callbacks
        self._alert_callbacks: List[Callable[[str, SystemMetrics], None]] = []
        
        # Statistics
        self._collection_stats = {
            "total_collections": 0,
            "failed_collections": 0,
            "alerts_sent": 0,
            "last_collection_time": 0.0,
        }
        
        logger.info(
            f"MetricsCollector initialized with interval={collection_interval_seconds}s, "
            f"file_logging={enable_file_logging}, max_history={max_history_entries}"
        )
    
    async def start_collection(self) -> None:
        """Start automatic metrics collection."""
        if self._is_collecting:
            logger.warning("Metrics collection is already running")
            return
        
        self._is_collecting = True
        self._collection_task = asyncio.create_task(self._collection_loop())
        
        logger.info("Started metrics collection")
    
    async def stop_collection(self) -> None:
        """Stop metrics collection."""
        if not self._is_collecting:
            return
        
        self._is_collecting = False
        
        if self._collection_task:
            self._collection_task.cancel()
            try:
                await self._collection_task
            except asyncio.CancelledError:
                pass
        
        logger.info("Stopped metrics collection")
    
    async def collect_metrics(self) -> SystemMetrics:
        """
        Collect current metrics from all components.
        
        Returns:
            SystemMetrics snapshot of current system state
        """
        timestamp = time.time()
        
        try:
            # Collect performance metrics
            performance_metrics = PerformanceMetrics()
            if self.performance_monitor:
                performance_metrics = await self.performance_monitor.get_current_metrics()
            
            # Collect resource usage
            resource_usage = ResourceUsage(
                memory_usage_mb=0.0,
                memory_usage_percent=0.0,
                cpu_usage_percent=0.0,
                active_validations=0,
                total_system_memory_mb=0.0,
                available_memory_mb=0.0,
                timestamp=timestamp
            )
            if self.resource_manager:
                resource_usage = await self.resource_manager.get_current_usage()
            
            # Collect queue status
            queue_status = {}
            if self.concurrent_processor:
                queue_status = await self.concurrent_processor.get_queue_status()
            
            # Collect system info
            system_info = {
                "collection_timestamp": timestamp,
                "collector_stats": self._collection_stats.copy(),
                "components_available": {
                    "performance_monitor": self.performance_monitor is not None,
                    "resource_manager": self.resource_manager is not None,
                    "concurrent_processor": self.concurrent_processor is not None,
                }
            }
            
            # Create metrics snapshot
            metrics = SystemMetrics(
                timestamp=timestamp,
                performance=performance_metrics,
                resource_usage=resource_usage,
                queue_status=queue_status,
                system_info=system_info
            )
            
            # Update current metrics
            self._current_metrics = metrics
            
            # Add to history
            self._metrics_history.append(metrics)
            if len(self._metrics_history) > self.max_history_entries:
                self._metrics_history.pop(0)
            
            # Update collection stats
            self._collection_stats["total_collections"] += 1
            self._collection_stats["last_collection_time"] = timestamp
            
            # Log to file if enabled
            if self.enable_file_logging:
                await self._log_metrics_to_file(metrics)
            
            # Check for alerts
            await self._check_alerts(metrics)
            
            logger.debug(f"Collected metrics: {len(self._metrics_history)} total entries")
            
            return metrics
            
        except Exception as e:
            logger.error(f"Error collecting metrics: {e}")
            self._collection_stats["failed_collections"] += 1
            raise
    
    def get_current_metrics(self) -> Optional[SystemMetrics]:
        """Get the most recent metrics snapshot."""
        return self._current_metrics
    
    def get_metrics_history(
        self,
        max_entries: Optional[int] = None,
        time_window_minutes: Optional[int] = None
    ) -> List[SystemMetrics]:
        """
        Get metrics history.
        
        Args:
            max_entries: Maximum number of entries to return
            time_window_minutes: Time window for filtering entries
            
        Returns:
            List of SystemMetrics, most recent first
        """
        history = list(reversed(self._metrics_history))
        
        # Filter by time window
        if time_window_minutes:
            cutoff_time = time.time() - (time_window_minutes * 60)
            history = [m for m in history if m.timestamp >= cutoff_time]
        
        # Limit entries
        if max_entries:
            history = history[:max_entries]
        
        return history
    
    def get_performance_summary(self, time_window_minutes: int = 60) -> Dict[str, Any]:
        """
        Get performance summary for the specified time window.
        
        Args:
            time_window_minutes: Time window for analysis
            
        Returns:
            Dictionary with performance summary
        """
        history = self.get_metrics_history(time_window_minutes=time_window_minutes)
        
        if not history:
            return {"message": "No metrics data available"}
        
        # Extract key metrics
        validation_times = [m.performance.average_validation_time_ms for m in history]
        memory_usage = [m.resource_usage.memory_usage_percent for m in history]
        cpu_usage = [m.resource_usage.cpu_usage_percent for m in history]
        queue_sizes = [m.queue_status.get("queue_size", 0) for m in history]
        success_rates = []
        
        for m in history:
            total = m.performance.total_validations
            successful = m.performance.successful_validations
            if total > 0:
                success_rates.append(successful / total * 100)
        
        summary = {
            "time_window_minutes": time_window_minutes,
            "data_points": len(history),
            "validation_performance": {
                "average_time_ms": sum(validation_times) / len(validation_times) if validation_times else 0,
                "max_time_ms": max(validation_times) if validation_times else 0,
                "min_time_ms": min(validation_times) if validation_times else 0,
            },
            "resource_usage": {
                "average_memory_percent": sum(memory_usage) / len(memory_usage) if memory_usage else 0,
                "peak_memory_percent": max(memory_usage) if memory_usage else 0,
                "average_cpu_percent": sum(cpu_usage) / len(cpu_usage) if cpu_usage else 0,
                "peak_cpu_percent": max(cpu_usage) if cpu_usage else 0,
            },
            "queue_performance": {
                "average_queue_size": sum(queue_sizes) / len(queue_sizes) if queue_sizes else 0,
                "max_queue_size": max(queue_sizes) if queue_sizes else 0,
            },
            "success_metrics": {
                "average_success_rate_percent": sum(success_rates) / len(success_rates) if success_rates else 0,
                "min_success_rate_percent": min(success_rates) if success_rates else 0,
            },
            "collection_stats": self._collection_stats.copy()
        }
        
        return summary
    
    def export_metrics(
        self,
        file_path: str,
        format_type: str = "json",
        time_window_minutes: Optional[int] = None
    ) -> None:
        """
        Export metrics to file.
        
        Args:
            file_path: Path for export file
            format_type: Export format ("json" or "csv")
            time_window_minutes: Time window for export
        """
        history = self.get_metrics_history(time_window_minutes=time_window_minutes)
        
        if format_type.lower() == "json":
            self._export_json(file_path, history)
        elif format_type.lower() == "csv":
            self._export_csv(file_path, history)
        else:
            raise ValueError(f"Unsupported export format: {format_type}")
        
        logger.info(f"Exported {len(history)} metrics entries to {file_path}")
    
    def register_alert_callback(self, callback: Callable[[str, SystemMetrics], None]) -> None:
        """Register a callback for performance alerts."""
        self._alert_callbacks.append(callback)
    
    def set_alert_threshold(self, metric_name: str, threshold_value: float) -> None:
        """Set alert threshold for a specific metric."""
        self._alert_thresholds[metric_name] = threshold_value
        logger.info(f"Set alert threshold: {metric_name} = {threshold_value}")
    
    async def _collection_loop(self) -> None:
        """Main metrics collection loop."""
        logger.info("Started metrics collection loop")
        
        while self._is_collecting:
            try:
                await self.collect_metrics()
                await asyncio.sleep(self.collection_interval_seconds)
                
            except Exception as e:
                logger.error(f"Error in metrics collection loop: {e}")
                await asyncio.sleep(self.collection_interval_seconds)
        
        logger.info("Metrics collection loop stopped")
    
    async def _log_metrics_to_file(self, metrics: SystemMetrics) -> None:
        """Log metrics to file in JSONL format."""
        try:
            # Convert to dict for JSON serialization
            metrics_dict = asdict(metrics)
            
            # Write to file
            with open(self.metrics_file_path, "a") as f:
                f.write(json.dumps(metrics_dict) + "\n")
                
        except Exception as e:
            logger.error(f"Error logging metrics to file: {e}")
    
    async def _check_alerts(self, metrics: SystemMetrics) -> None:
        """Check metrics against alert thresholds."""
        alerts = []
        
        # Memory usage alert
        if metrics.resource_usage.memory_usage_percent > self._alert_thresholds["memory_usage_percent"]:
            alerts.append(("HIGH_MEMORY_USAGE", f"Memory usage: {metrics.resource_usage.memory_usage_percent:.1f}%"))
        
        # CPU usage alert
        if metrics.resource_usage.cpu_usage_percent > self._alert_thresholds["cpu_usage_percent"]:
            alerts.append(("HIGH_CPU_USAGE", f"CPU usage: {metrics.resource_usage.cpu_usage_percent:.1f}%"))
        
        # Queue size alert
        queue_size = metrics.queue_status.get("queue_size", 0)
        if queue_size > self._alert_thresholds["queue_size"]:
            alerts.append(("HIGH_QUEUE_SIZE", f"Queue size: {queue_size}"))
        
        # Validation time alert
        if metrics.performance.average_validation_time_ms > self._alert_thresholds["validation_time_ms"]:
            alerts.append(("SLOW_VALIDATION", f"Average validation time: {metrics.performance.average_validation_time_ms:.1f}ms"))
        
        # Success rate alert
        if metrics.performance.total_validations > 0:
            success_rate = metrics.performance.successful_validations / metrics.performance.total_validations * 100
            if success_rate < self._alert_thresholds["success_rate_percent"]:
                alerts.append(("LOW_SUCCESS_RATE", f"Success rate: {success_rate:.1f}%"))
        
        # Send alerts
        for alert_type, message in alerts:
            self._collection_stats["alerts_sent"] += 1
            logger.warning(f"Performance alert: {alert_type} - {message}")
            
            for callback in self._alert_callbacks:
                try:
                    callback(alert_type, metrics)
                except Exception as e:
                    logger.error(f"Error in alert callback: {e}")
    
    def _export_json(self, file_path: str, history: List[SystemMetrics]) -> None:
        """Export metrics to JSON file."""
        data = [asdict(metrics) for metrics in history]
        
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    
    def _export_csv(self, file_path: str, history: List[SystemMetrics]) -> None:
        """Export metrics to CSV file."""
        import csv
        
        if not history:
            return
        
        # Define CSV columns
        columns = [
            "timestamp",
            "total_validations",
            "successful_validations",
            "failed_validations",
            "average_validation_time_ms",
            "memory_usage_percent",
            "cpu_usage_percent",
            "queue_size",
            "active_validations",
        ]
        
        with open(file_path, "w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(columns)
            
            for metrics in history:
                row = [
                    metrics.timestamp,
                    metrics.performance.total_validations,
                    metrics.performance.successful_validations,
                    metrics.performance.failed_validations,
                    metrics.performance.average_validation_time_ms,
                    metrics.resource_usage.memory_usage_percent,
                    metrics.resource_usage.cpu_usage_percent,
                    metrics.queue_status.get("queue_size", 0),
                    metrics.resource_usage.active_validations,
                ]
                writer.writerow(row)