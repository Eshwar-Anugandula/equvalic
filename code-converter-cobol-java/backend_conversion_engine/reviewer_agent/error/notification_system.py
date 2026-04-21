"""Operator notification system for error reporting and alerting."""

import time
from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, Optional, Any
from loguru import logger


class NotificationType(Enum):
    """Types of operator notifications."""
    CRITICAL_ERROR = "CRITICAL_ERROR"
    REGISTRY_UNAVAILABLE = "REGISTRY_UNAVAILABLE"
    COBOL_IR_UNAVAILABLE = "COBOL_IR_UNAVAILABLE"
    CIRCUIT_BREAKER_STATE_CHANGE = "CIRCUIT_BREAKER_STATE_CHANGE"
    RESOURCE_CONSTRAINT = "RESOURCE_CONSTRAINT"
    PERFORMANCE_DEGRADATION = "PERFORMANCE_DEGRADATION"


@dataclass
class NotificationRecord:
    """Record of a sent notification."""
    notification_type: NotificationType
    timestamp: int
    operation_name: str
    method_signature: str
    message: str
    error_details: Optional[str] = None


class OperatorNotificationSystem:
    """System for sending notifications to operators with throttling."""
    
    def __init__(self, throttle_window_ms: int = 300000):  # 5 minutes
        self.throttle_window_ms = throttle_window_ms
        self.notification_history: List[NotificationRecord] = []
        self.last_notification_times: Dict[str, int] = {}
        logger.info("OperatorNotificationSystem initialized with {}ms throttle window", 
                   throttle_window_ms)
    
    def notify_critical_error(self, operation_name: str, method_signature: str, 
                            error: Exception) -> None:
        """Sends a critical error notification."""
        message = f"CRITICAL ERROR in {operation_name} for method {method_signature}: {str(error)}"
        
        if self._should_send_notification(NotificationType.CRITICAL_ERROR, operation_name):
            self._send_notification(
                NotificationType.CRITICAL_ERROR,
                operation_name,
                method_signature,
                message,
                str(error)
            )
            logger.error("Critical error notification sent for operation: {} method: {}", 
                        operation_name, method_signature, exc_info=error)
    
    def notify_registry_unavailable(self, method_signature: str, error: Exception) -> None:
        """Sends a registry unavailable notification."""
        message = f"Variable Registry UNAVAILABLE for method {method_signature}: {str(error)}. Registry validation will be skipped."
        
        if self._should_send_notification(NotificationType.REGISTRY_UNAVAILABLE, "REGISTRY"):
            self._send_notification(
                NotificationType.REGISTRY_UNAVAILABLE,
                "REGISTRY",
                method_signature,
                message,
                str(error)
            )
            logger.warning("Registry unavailable notification sent for method: {}", method_signature)
    
    def notify_cobol_ir_unavailable(self, method_signature: str, error: Exception) -> None:
        """Sends a COBOL IR unavailable notification."""
        message = f"COBOL IR Store UNAVAILABLE for method {method_signature}: {str(error)}. Intent validation will be skipped."
        
        if self._should_send_notification(NotificationType.COBOL_IR_UNAVAILABLE, "COBOL_IR"):
            self._send_notification(
                NotificationType.COBOL_IR_UNAVAILABLE,
                "COBOL_IR",
                method_signature,
                message,
                str(error)
            )
            logger.warning("COBOL IR unavailable notification sent for method: {}", method_signature)
    
    def notify_circuit_breaker_state_change(self, operation_name: str, new_state: str, 
                                          reason: str) -> None:
        """Sends a circuit breaker state change notification."""
        message = f"Circuit breaker for {operation_name} changed to {new_state}: {reason}"
        
        if self._should_send_notification(NotificationType.CIRCUIT_BREAKER_STATE_CHANGE, operation_name):
            self._send_notification(
                NotificationType.CIRCUIT_BREAKER_STATE_CHANGE,
                operation_name,
                "",
                message
            )
            logger.info("Circuit breaker state change notification sent for {}: {}", 
                       operation_name, new_state)
    
    def notify_resource_constraint(self, resource_type: str, utilization: float, 
                                 threshold: float) -> None:
        """Sends a resource constraint notification."""
        message = f"RESOURCE CONSTRAINT: {resource_type.upper()} utilization at {utilization}% (threshold: {threshold}%). Validation performance may be degraded."
        
        if self._should_send_notification(NotificationType.RESOURCE_CONSTRAINT, resource_type):
            self._send_notification(
                NotificationType.RESOURCE_CONSTRAINT,
                resource_type,
                "",
                message
            )
            logger.warning("Resource constraint notification sent for {}: {}%", 
                          resource_type, utilization)
    
    def notify_performance_degradation(self, operation_name: str, actual_time_ms: int, 
                                     expected_time_ms: int) -> None:
        """Sends a performance degradation notification."""
        message = f"PERFORMANCE DEGRADATION: {operation_name} took {actual_time_ms}ms (expected: {expected_time_ms}ms). System may be under load."
        
        if self._should_send_notification(NotificationType.PERFORMANCE_DEGRADATION, operation_name):
            self._send_notification(
                NotificationType.PERFORMANCE_DEGRADATION,
                operation_name,
                "",
                message
            )
            logger.warning("Performance degradation notification sent for {}: {}ms vs {}ms expected", 
                          operation_name, actual_time_ms, expected_time_ms)
    
    async def notify_error(self, error_code: str, message: str, details: Optional[Dict[str, Any]] = None) -> None:
        """
        Generic error notification method.
        
        This method provides a generic interface for sending error notifications
        when the specific notification type is not known or when called from
        async contexts like resource_manager.
        
        Args:
            error_code: Error code or type identifier (e.g., "VALIDATION_MEMORY_EXCEEDED")
            message: Human-readable error message
            details: Optional dictionary with error details
        """
        # Map common error codes to notification types
        notification_type_map = {
            "VALIDATION_MEMORY_EXCEEDED": NotificationType.RESOURCE_CONSTRAINT,
            "VALIDATION_TIMEOUT": NotificationType.PERFORMANCE_DEGRADATION,
            "RESOURCE_WARNING": NotificationType.RESOURCE_CONSTRAINT,
            "CPU_HIGH": NotificationType.RESOURCE_CONSTRAINT,
            "MEMORY_HIGH": NotificationType.RESOURCE_CONSTRAINT,
            "CIRCUIT_BREAKER": NotificationType.CIRCUIT_BREAKER_STATE_CHANGE,
        }
        
        # Determine notification type from error code
        notification_type = notification_type_map.get(
            error_code, 
            NotificationType.CRITICAL_ERROR
        )
        
        # Extract operation name from error code or details
        operation_name = error_code.lower().replace("_", " ")
        if details and "validation_id" in details:
            operation_name = f"validation_{details['validation_id']}"
        
        # Format error details as string
        error_details = None
        if details:
            error_details = ", ".join(f"{k}={v}" for k, v in details.items())
        
        if self._should_send_notification(notification_type, operation_name):
            self._send_notification(
                notification_type,
                operation_name,
                "",  # method_signature
                message,
                error_details
            )
            logger.warning("Generic error notification sent for {}: {}", 
                          operation_name, error_code)
    
    def get_notification_history(self) -> List[NotificationRecord]:
        """Gets the complete notification history."""
        return self.notification_history.copy()
    
    def get_recent_notifications(self, since_ms: int) -> List[NotificationRecord]:
        """Gets notifications since a specific timestamp."""
        return [record for record in self.notification_history 
                if record.timestamp >= since_ms]
    
    def clear_notification_history(self) -> None:
        """Clears the notification history and resets throttling."""
        self.notification_history.clear()
        self.last_notification_times.clear()
        logger.info("Notification history cleared and throttling reset")
    
    def _should_send_notification(self, notification_type: NotificationType, 
                                operation_name: str) -> bool:
        """Determines if a notification should be sent based on throttling rules."""
        current_time = int(time.time() * 1000)
        throttle_key = f"{notification_type.value}:{operation_name}"
        
        last_sent = self.last_notification_times.get(throttle_key, 0)
        
        if current_time - last_sent >= self.throttle_window_ms:
            self.last_notification_times[throttle_key] = current_time
            return True
        
        return False
    
    def _send_notification(self, notification_type: NotificationType, operation_name: str,
                         method_signature: str, message: str, error_details: str = None) -> None:
        """Sends a notification and records it in history."""
        current_time = int(time.time() * 1000)
        
        # Create notification record
        record = NotificationRecord(
            notification_type=notification_type,
            timestamp=current_time,
            operation_name=operation_name,
            method_signature=method_signature,
            message=message,
            error_details=error_details
        )
        
        # Add to history
        self.notification_history.append(record)
        
        # Send to operator alerts (in real implementation, this would integrate with 
        # monitoring systems like PagerDuty, Slack, etc.)
        alert_logger = logger.bind(alert_type=notification_type.value)
        
        if notification_type == NotificationType.CRITICAL_ERROR:
            alert_logger.error("OPERATOR_ALERTS - [{}] {}: {}", 
                             self._format_timestamp(current_time), 
                             notification_type.value, message)
        else:
            alert_logger.warning("OPERATOR_ALERTS - [{}] {}: {}", 
                                self._format_timestamp(current_time), 
                                notification_type.value, message)
        
        logger.info("Operator alert sent: {}", notification_type.value)
    
    def _format_timestamp(self, timestamp_ms: int) -> str:
        """Formats timestamp for logging."""
        import datetime
        dt = datetime.datetime.fromtimestamp(timestamp_ms / 1000.0)
        return dt.isoformat()