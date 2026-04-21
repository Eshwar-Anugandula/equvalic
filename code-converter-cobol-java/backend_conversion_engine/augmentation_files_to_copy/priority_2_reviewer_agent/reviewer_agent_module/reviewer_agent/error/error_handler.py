"""Comprehensive error handling system for the Stage 5 Reviewer Agent."""

import asyncio
import time
from typing import Callable, TypeVar, Any, Optional
from tenacity import (
    retry, 
    stop_after_attempt, 
    wait_exponential, 
    retry_if_exception_type,
    RetryError
)
from loguru import logger

from ..models import (
    ValidationResult, 
    ValidationIssue, 
    ValidationMetrics, 
    MethodValidationRequest,
    FeedbackJSON,
    ValidationSummary,
    MethodIssue
)
from .circuit_breaker import CircuitBreakerManager
from .notification_system import OperatorNotificationSystem

T = TypeVar('T')


class ErrorHandler:
    """Comprehensive error handling system with retry logic and graceful degradation."""
    
    def __init__(self, max_retry_attempts: int = 3, 
                 initial_retry_delay_ms: int = 1000,
                 backoff_multiplier: float = 2.0):
        self.max_retry_attempts = max_retry_attempts
        self.initial_retry_delay_ms = initial_retry_delay_ms
        self.backoff_multiplier = backoff_multiplier
        
        self.circuit_breaker_manager = CircuitBreakerManager()
        self.notification_system = OperatorNotificationSystem()
        
        logger.info("ErrorHandler initialized with retry logic and circuit breaker patterns")
    
    def execute_with_error_handling(
        self, 
        operation: Callable[[], ValidationResult],
        request: MethodValidationRequest,
        operation_name: str
    ) -> ValidationResult:
        """
        Executes a validation operation with comprehensive error handling.
        Includes retry logic, circuit breaker protection, and graceful degradation.
        """
        logger.debug("Executing {} with error handling for method: {}", 
                    operation_name, request.method_signature)
        
        # Check circuit breaker state
        if self.circuit_breaker_manager.is_circuit_open(operation_name):
            logger.warning("Circuit breaker is OPEN for operation: {}, returning degraded result", 
                          operation_name)
            return self._create_circuit_breaker_result(request, operation_name)
        
        # Execute with retry logic
        try:
            return self._execute_with_retry(operation, request, operation_name)
        except Exception as e:
            # Handle thread interruption
            if isinstance(e, KeyboardInterrupt):
                logger.error("Thread interrupted during operation {}, re-raising exception", 
                           operation_name)
                raise RuntimeError("Operation interrupted") from e
            
            # Final fallback
            logger.error("Operation {} failed permanently", operation_name, exc_info=e)
            self.notification_system.notify_critical_error(operation_name, request.method_signature, e)
            return self._create_failure_result(request, operation_name, e, self.max_retry_attempts)
    
    def handle_registry_unavailable(self, request: MethodValidationRequest, 
                                  original_error: Exception) -> ValidationResult:
        """Handles Variable Registry unavailability with graceful degradation."""
        logger.warning("Variable Registry unavailable for method: {}, skipping registry validation", 
                      request.method_signature, exc_info=original_error)
        
        # Notify operators about registry unavailability
        self.notification_system.notify_registry_unavailable(request.method_signature, original_error)
        
        registry_issue = ValidationIssue(
            issue_type="REGISTRY_UNAVAILABLE",
            severity="warning",
            description=f"Variable Registry is unavailable, registry validation skipped: {str(original_error)}",
            suggested_fix="Ensure Variable Registry service is running and accessible"
        )
        
        metrics = ValidationMetrics(
            validation_time_ms=0,
            issues_found=1,
            iteration_count=request.iteration_count,
            status="REGISTRY_UNAVAILABLE"
        )
        
        feedback = self._create_degraded_feedback(request, [registry_issue], "Registry validation skipped")
        
        return ValidationResult(
            is_valid=False,
            issues=[registry_issue],
            feedback=feedback,
            metrics=metrics
        )
    
    def handle_cobol_ir_unavailable(self, request: MethodValidationRequest, 
                                   original_error: Exception) -> ValidationResult:
        """Handles COBOL IR unavailability with graceful degradation."""
        logger.warning("COBOL IR unavailable for method: {}, skipping intent validation", 
                      request.method_signature, exc_info=original_error)
        
        # Notify operators about IR unavailability
        self.notification_system.notify_cobol_ir_unavailable(request.method_signature, original_error)
        
        ir_issue = ValidationIssue(
            issue_type="COBOL_IR_UNAVAILABLE",
            severity="warning",
            description=f"COBOL IR is unavailable, intent validation skipped: {str(original_error)}",
            suggested_fix="Ensure COBOL IR Store service is running and accessible"
        )
        
        metrics = ValidationMetrics(
            validation_time_ms=0,
            issues_found=1,
            iteration_count=request.iteration_count,
            status="IR_UNAVAILABLE"
        )
        
        feedback = self._create_degraded_feedback(request, [ir_issue], "Intent validation skipped")
        
        return ValidationResult(
            is_valid=False,
            issues=[ir_issue],
            feedback=feedback,
            metrics=metrics
        )
    
    def handle_malformed_code(self, request: MethodValidationRequest, 
                            parse_error: Exception) -> ValidationResult:
        """Handles malformed Java method code with detailed error reporting."""
        logger.error("Malformed Java code detected for method: {}", 
                    request.method_signature, exc_info=parse_error)
        
        # Extract specific location information if available
        location_info = self._extract_location_info(parse_error)
        
        parse_issue = ValidationIssue(
            issue_type="MALFORMED_CODE",
            severity="error",
            description=f"Malformed Java code detected{' at ' + location_info if location_info else ''}: {str(parse_error)}",
            suggested_fix="Fix syntax errors in the generated method code"
        )
        
        metrics = ValidationMetrics(
            validation_time_ms=0,
            issues_found=1,
            iteration_count=request.iteration_count,
            status="PARSE_ERROR"
        )
        
        feedback = self._create_degraded_feedback(request, [parse_issue], "Code parsing failed")
        
        return ValidationResult(
            is_valid=False,
            issues=[parse_issue],
            feedback=feedback,
            metrics=metrics
        )
    
    @property
    def circuit_breaker_manager(self) -> CircuitBreakerManager:
        """Gets the circuit breaker manager."""
        return self._circuit_breaker_manager
    
    @circuit_breaker_manager.setter
    def circuit_breaker_manager(self, value: CircuitBreakerManager) -> None:
        """Sets the circuit breaker manager."""
        self._circuit_breaker_manager = value
    
    @property
    def notification_system(self) -> OperatorNotificationSystem:
        """Gets the operator notification system."""
        return self._notification_system
    
    @notification_system.setter
    def notification_system(self, value: OperatorNotificationSystem) -> None:
        """Sets the operator notification system."""
        self._notification_system = value
    
    def _execute_with_retry(self, operation: Callable[[], ValidationResult],
                          request: MethodValidationRequest, 
                          operation_name: str) -> ValidationResult:
        """Executes operation with exponential backoff retry logic."""
        
        @retry(
            stop=stop_after_attempt(self.max_retry_attempts),
            wait=wait_exponential(
                multiplier=self.initial_retry_delay_ms / 1000.0,
                max=10.0
            ),
            retry=retry_if_exception_type((ConnectionError, TimeoutError, RuntimeError)),
            reraise=True
        )
        def _retry_operation() -> ValidationResult:
            try:
                logger.debug("Executing {} for method: {}", operation_name, request.method_signature)
                
                # Execute the operation
                result = operation()
                
                # Record successful execution
                self.circuit_breaker_manager.record_success(operation_name)
                
                logger.debug("Operation {} completed successfully", operation_name)
                return result
                
            except Exception as e:
                logger.warning("Operation {} failed for method: {}", 
                             operation_name, request.method_signature, exc_info=e)
                
                # Record failure for circuit breaker
                self.circuit_breaker_manager.record_failure(operation_name)
                
                # Check if error is retryable
                if self._is_transient_error(e):
                    logger.info("Retrying {} due to transient error", operation_name)
                    raise  # Let tenacity handle the retry
                else:
                    # Non-retryable error, don't retry
                    logger.error("Non-retryable error in {}, failing immediately", operation_name)
                    raise RetryError(f"Non-retryable error: {str(e)}") from e
        
        try:
            return _retry_operation()
        except RetryError as e:
            # Max retries exceeded or non-retryable error
            original_error = e.last_attempt.exception() if e.last_attempt else e
            logger.error("Operation {} failed permanently after retries", operation_name)
            
            # Notify operators of critical failure
            self.notification_system.notify_critical_error(operation_name, request.method_signature, original_error)
            
            return self._create_failure_result(request, operation_name, original_error, self.max_retry_attempts)
    
    def _is_transient_error(self, error: Exception) -> bool:
        """Checks if an error is transient and retryable."""
        error_message = str(error).lower()
        
        # Network-related transient errors
        transient_keywords = [
            "connection", "timeout", "network", "socket",
            "service unavailable", "temporarily unavailable", "server error",
            "resource", "memory", "capacity"
        ]
        
        return any(keyword in error_message for keyword in transient_keywords)
    
    def _extract_location_info(self, error: Exception) -> str:
        """Extracts location information from parsing errors."""
        message = str(error)
        
        # Look for line/column information in error message
        if "line" in message.lower() or "column" in message.lower():
            # Extract line/column info - this is a simple heuristic
            parts = message.split()
            for i, part in enumerate(parts[:-1]):
                if "line" in part.lower() and i + 1 < len(parts):
                    return f"line {parts[i + 1]}"
        
        return ""
    
    def _create_circuit_breaker_result(self, request: MethodValidationRequest, 
                                     operation_name: str) -> ValidationResult:
        """Creates a result for circuit breaker open state."""
        circuit_issue = ValidationIssue(
            issue_type="CIRCUIT_BREAKER_OPEN",
            severity="error",
            description=f"Circuit breaker is OPEN for operation: {operation_name}. Service is temporarily unavailable due to repeated failures.",
            suggested_fix="Wait for circuit breaker to reset or check service health"
        )
        
        metrics = ValidationMetrics(
            validation_time_ms=0,
            issues_found=1,
            iteration_count=request.iteration_count,
            status="CIRCUIT_OPEN"
        )
        
        feedback = self._create_degraded_feedback(request, [circuit_issue], "Service temporarily unavailable")
        
        return ValidationResult(
            is_valid=False,
            issues=[circuit_issue],
            feedback=feedback,
            metrics=metrics
        )
    
    def _create_failure_result(self, request: MethodValidationRequest, operation_name: str,
                             error: Exception, attempt_count: int) -> ValidationResult:
        """Creates a result for permanent operation failures."""
        failure_issue = ValidationIssue(
            issue_type="OPERATION_FAILED",
            severity="error",
            description=f"Operation {operation_name} failed permanently after {attempt_count} attempts: {str(error)}",
            suggested_fix="Check system health and retry validation"
        )
        
        metrics = ValidationMetrics(
            validation_time_ms=0,
            issues_found=1,
            iteration_count=request.iteration_count,
            status="FAILED"
        )
        
        feedback = self._create_degraded_feedback(request, [failure_issue], "Operation failed permanently")
        
        return ValidationResult(
            is_valid=False,
            issues=[failure_issue],
            feedback=feedback,
            metrics=metrics
        )
    
    def _create_degraded_feedback(self, request: MethodValidationRequest,
                                issues: list[ValidationIssue], 
                                summary_message: str) -> FeedbackJSON:
        """Creates degraded feedback JSON for error scenarios."""
        method_issues = []
        error_count = 0
        warning_count = 0
        
        for issue in issues:
            method_issue = MethodIssue(
                line_number=0,  # Line number not available for system errors
                issue_type=issue.issue_type,
                severity=issue.severity,
                description=issue.description,
                suggested_fix=issue.suggested_fix,
                context_snippet="",  # Context snippet not available for system errors
                cobol_reference=""   # COBOL reference not available for system errors
            )
            method_issues.append(method_issue)
            
            if issue.severity == "error":
                error_count += 1
            elif issue.severity == "warning":
                warning_count += 1
        
        summary = ValidationSummary(
            total_issues=len(issues),
            error_count=error_count,
            warning_count=warning_count,
            suggestion_count=0,
            validation_time_ms=0,
            iteration_count=request.iteration_count
        )
        
        return FeedbackJSON(
            method_signature=request.method_signature,
            is_valid=False,
            issues=method_issues,
            summary=summary
        )