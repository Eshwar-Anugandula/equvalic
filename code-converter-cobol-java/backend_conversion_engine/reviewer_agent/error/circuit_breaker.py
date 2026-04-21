"""Circuit breaker pattern implementation for external dependencies."""

import time
from dataclasses import dataclass
from enum import Enum
from typing import Dict
from loguru import logger


class CircuitBreakerState(Enum):
    """Circuit breaker states."""
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"


@dataclass
class CircuitBreakerConfig:
    """Configuration for circuit breaker."""
    failure_threshold: int = 5
    recovery_timeout_ms: int = 60000  # 1 minute
    success_threshold: int = 3  # For half-open state


@dataclass
class CircuitBreakerStats:
    """Statistics for a circuit breaker."""
    state: CircuitBreakerState = CircuitBreakerState.CLOSED
    failure_count: int = 0
    success_count: int = 0
    last_failure_time: int = 0
    last_state_change: int = 0


class CircuitBreakerManager:
    """Manages circuit breakers for external dependencies."""
    
    def __init__(self, config: CircuitBreakerConfig = None):
        self.config = config or CircuitBreakerConfig()
        self.circuit_breakers: Dict[str, CircuitBreakerStats] = {}
        logger.info("CircuitBreakerManager initialized with failure threshold: {}", 
                   self.config.failure_threshold)
    
    def is_circuit_open(self, operation_name: str) -> bool:
        """Checks if the circuit breaker is open for an operation."""
        stats = self._get_or_create_stats(operation_name)
        
        if stats.state == CircuitBreakerState.OPEN:
            # Check if recovery timeout has passed
            current_time = int(time.time() * 1000)
            if current_time - stats.last_failure_time >= self.config.recovery_timeout_ms:
                # Transition to half-open
                stats.state = CircuitBreakerState.HALF_OPEN
                stats.success_count = 0
                stats.last_state_change = current_time
                logger.info("Circuit breaker for {} transitioned to HALF_OPEN", operation_name)
                return False
            return True
        
        return False
    
    def record_success(self, operation_name: str) -> None:
        """Records a successful operation."""
        stats = self._get_or_create_stats(operation_name)
        current_time = int(time.time() * 1000)
        
        if stats.state == CircuitBreakerState.HALF_OPEN:
            stats.success_count += 1
            if stats.success_count >= self.config.success_threshold:
                # Transition to closed
                stats.state = CircuitBreakerState.CLOSED
                stats.failure_count = 0
                stats.success_count = 0
                stats.last_state_change = current_time
                logger.info("Circuit breaker for {} transitioned to CLOSED", operation_name)
        elif stats.state == CircuitBreakerState.CLOSED:
            # Reset failure count on success
            stats.failure_count = 0
    
    def record_failure(self, operation_name: str) -> None:
        """Records a failed operation."""
        stats = self._get_or_create_stats(operation_name)
        current_time = int(time.time() * 1000)
        
        stats.failure_count += 1
        stats.last_failure_time = current_time
        
        if stats.state == CircuitBreakerState.CLOSED:
            if stats.failure_count >= self.config.failure_threshold:
                # Transition to open
                stats.state = CircuitBreakerState.OPEN
                stats.last_state_change = current_time
                logger.warning("Circuit breaker OPENED for operation: {} after {} consecutive failures",
                             operation_name, stats.failure_count)
        elif stats.state == CircuitBreakerState.HALF_OPEN:
            # Transition back to open
            stats.state = CircuitBreakerState.OPEN
            stats.success_count = 0
            stats.last_state_change = current_time
            logger.warning("Circuit breaker for {} transitioned back to OPEN", operation_name)
    
    def get_circuit_state(self, operation_name: str) -> CircuitBreakerState:
        """Gets the current state of a circuit breaker."""
        stats = self._get_or_create_stats(operation_name)
        return stats.state
    
    def get_failure_count(self, operation_name: str) -> int:
        """Gets the current failure count for an operation."""
        stats = self._get_or_create_stats(operation_name)
        return stats.failure_count
    
    def reset_circuit_breaker(self, operation_name: str) -> None:
        """Manually resets a circuit breaker to closed state."""
        if operation_name in self.circuit_breakers:
            stats = self.circuit_breakers[operation_name]
            stats.state = CircuitBreakerState.CLOSED
            stats.failure_count = 0
            stats.success_count = 0
            stats.last_state_change = int(time.time() * 1000)
            logger.info("Circuit breaker for {} manually reset to CLOSED", operation_name)
    
    def get_all_circuit_states(self) -> Dict[str, CircuitBreakerState]:
        """Gets the states of all circuit breakers."""
        return {name: stats.state for name, stats in self.circuit_breakers.items()}
    
    def _get_or_create_stats(self, operation_name: str) -> CircuitBreakerStats:
        """Gets or creates circuit breaker stats for an operation."""
        if operation_name not in self.circuit_breakers:
            self.circuit_breakers[operation_name] = CircuitBreakerStats()
        return self.circuit_breakers[operation_name]