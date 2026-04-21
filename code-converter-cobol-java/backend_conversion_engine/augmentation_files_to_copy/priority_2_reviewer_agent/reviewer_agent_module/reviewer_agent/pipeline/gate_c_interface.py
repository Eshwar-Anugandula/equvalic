"""
Interface for Gate C integration with Stage 5 Reviewer Agent.

This module defines the interface for communicating with Gate C (Compilation)
to signal method readiness and coordinate the handoff from Gate B.2.
"""

from abc import ABC, abstractmethod
from typing import Optional, Dict, Any, List
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from ..models import ValidationResult, MethodValidationRequest
from .pipeline_context import MethodContext


class GateCReadinessStatus(Enum):
    """Status of method readiness for Gate C."""
    READY = "ready"
    NOT_READY = "not_ready"
    PENDING_VALIDATION = "pending_validation"
    VALIDATION_FAILED = "validation_failed"
    ESCALATED = "escalated"


@dataclass
class MethodReadinessSignal:
    """Signal sent to Gate C indicating method readiness for compilation."""
    
    # Method identification
    class_name: str
    method_signature: str
    method_body: str
    
    # Readiness status
    readiness_status: GateCReadinessStatus
    
    # Validation context
    validation_result: ValidationResult
    validation_timestamp: datetime
    
    # Pipeline context
    method_context: MethodContext
    correction_cycles_completed: int
    
    # Gate B.2 certification
    gate_b2_certification: Dict[str, Any]
    
    # Additional metadata
    metadata: Dict[str, Any] = None
    
    def __post_init__(self):
        if self.metadata is None:
            self.metadata = {}
        
        # Add Gate B.2 certification details
        self.gate_b2_certification = {
            "certified_by": "Stage5ReviewerAgent",
            "certification_timestamp": self.validation_timestamp.isoformat(),
            "validation_passed": self.validation_result.is_valid,
            "correction_cycles": self.correction_cycles_completed,
            "issues_resolved": len([issue for issue in self.validation_result.issues if issue.severity == "error"]) == 0,
            "method_id": self.method_context.method_id
        }


@dataclass
class CompilationRequest:
    """Request to Gate C to compile a validated method."""
    
    # Method details
    class_name: str
    method_signature: str
    method_body: str
    
    # Dependencies
    required_imports: List[str]
    class_dependencies: List[str]
    
    # Gate B.2 context
    gate_b2_validation_result: ValidationResult
    gate_b2_method_context: MethodContext
    
    # Compilation context
    compilation_priority: int = 0  # 0 = normal, higher = more urgent
    compilation_timeout_seconds: int = 30


@dataclass
class CompilationResponse:
    """Response from Gate C after compilation attempt."""
    
    # Compilation result
    success: bool
    compilation_errors: List[Dict[str, Any]] = None
    compilation_warnings: List[Dict[str, Any]] = None
    
    # Compilation metadata
    compilation_duration_ms: int = 0
    bytecode_size_bytes: Optional[int] = None
    
    # Error details (if compilation failed)
    error_message: Optional[str] = None
    error_details: Optional[Dict[str, Any]] = None
    
    def __post_init__(self):
        if self.compilation_errors is None:
            self.compilation_errors = []
        if self.compilation_warnings is None:
            self.compilation_warnings = []


class GateCInterface(ABC):
    """
    Abstract interface for communicating with Gate C (Compilation).
    
    This interface defines the contract for signaling method readiness
    and coordinating the handoff from Gate B.2 to Gate C.
    """
    
    @abstractmethod
    async def signal_method_ready(self, readiness_signal: MethodReadinessSignal) -> bool:
        """
        Signal to Gate C that a method is ready for compilation.
        
        Args:
            readiness_signal: Details of the method ready for compilation
            
        Returns:
            True if signal was accepted, False otherwise
        """
        pass
    
    @abstractmethod
    async def request_compilation(self, compilation_request: CompilationRequest) -> CompilationResponse:
        """
        Request Gate C to compile a method.
        
        Args:
            compilation_request: Details of the compilation request
            
        Returns:
            CompilationResponse with compilation results
        """
        pass
    
    @abstractmethod
    async def get_compilation_queue_status(self) -> Dict[str, Any]:
        """
        Get the current status of Gate C's compilation queue.
        
        Returns:
            Queue status information including pending methods and processing times
        """
        pass
    
    @abstractmethod
    async def is_available(self) -> bool:
        """
        Check if Gate C is available for compilation requests.
        
        Returns:
            True if available, False otherwise
        """
        pass
    
    @abstractmethod
    async def get_compilation_capacity(self) -> Dict[str, Any]:
        """
        Get Gate C's current compilation capacity and load.
        
        Returns:
            Capacity information including concurrent compilation limits
        """
        pass
    
    @abstractmethod
    async def cancel_compilation_request(self, class_name: str, method_signature: str) -> bool:
        """
        Cancel a pending compilation request.
        
        Args:
            class_name: Name of the class
            method_signature: Signature of the method
            
        Returns:
            True if cancellation was successful, False otherwise
        """
        pass


class MockGateCInterface(GateCInterface):
    """
    Mock implementation of GateCInterface for testing and development.
    
    This implementation provides simulated responses and can be used when
    the actual Gate C is not available.
    """
    
    def __init__(self):
        self._is_available = True
        self._compilation_success_rate = 0.9  # 90% success rate
        self._pending_compilations: List[CompilationRequest] = []
        self._compilation_queue_size = 0
        self._max_concurrent_compilations = 4
    
    async def signal_method_ready(self, readiness_signal: MethodReadinessSignal) -> bool:
        """Accept method readiness signal."""
        # Simulate processing time
        await asyncio.sleep(0.05)
        
        # Always accept signals in mock implementation
        return True
    
    async def request_compilation(self, compilation_request: CompilationRequest) -> CompilationResponse:
        """Simulate method compilation."""
        # Add to pending queue
        self._pending_compilations.append(compilation_request)
        self._compilation_queue_size += 1
        
        # Simulate compilation time
        import asyncio
        await asyncio.sleep(0.2)
        
        # Remove from queue
        self._compilation_queue_size = max(0, self._compilation_queue_size - 1)
        
        # Simulate success/failure based on success rate
        import random
        success = random.random() < self._compilation_success_rate
        
        if success:
            return CompilationResponse(
                success=True,
                compilation_duration_ms=200,
                bytecode_size_bytes=1024
            )
        else:
            return CompilationResponse(
                success=False,
                compilation_errors=[
                    {
                        "line": 10,
                        "column": 5,
                        "message": "Mock compilation error",
                        "error_code": "MOCK_ERROR"
                    }
                ],
                error_message="Mock compilation failure",
                compilation_duration_ms=150
            )
    
    async def get_compilation_queue_status(self) -> Dict[str, Any]:
        """Return mock queue status."""
        return {
            "queue_size": self._compilation_queue_size,
            "max_concurrent": self._max_concurrent_compilations,
            "active_compilations": min(self._compilation_queue_size, self._max_concurrent_compilations),
            "average_compilation_time_ms": 200,
            "estimated_wait_time_ms": self._compilation_queue_size * 50
        }
    
    async def is_available(self) -> bool:
        """Return mock availability status."""
        return self._is_available
    
    async def get_compilation_capacity(self) -> Dict[str, Any]:
        """Return mock capacity information."""
        return {
            "max_concurrent_compilations": self._max_concurrent_compilations,
            "current_load_percent": (self._compilation_queue_size / self._max_concurrent_compilations) * 100,
            "available_slots": max(0, self._max_concurrent_compilations - self._compilation_queue_size),
            "memory_usage_percent": 45.0,
            "cpu_usage_percent": 60.0
        }
    
    async def cancel_compilation_request(self, class_name: str, method_signature: str) -> bool:
        """Simulate compilation cancellation."""
        # In a real implementation, this would find and cancel the specific request
        if self._compilation_queue_size > 0:
            self._compilation_queue_size -= 1
            return True
        return False
    
    def set_available(self, available: bool) -> None:
        """Set mock availability status."""
        self._is_available = available
    
    def set_compilation_success_rate(self, rate: float) -> None:
        """Set the success rate for mock compilations."""
        self._compilation_success_rate = max(0.0, min(1.0, rate))
    
    def set_max_concurrent_compilations(self, max_concurrent: int) -> None:
        """Set the maximum concurrent compilations."""
        self._max_concurrent_compilations = max(1, max_concurrent)


class HttpGateCInterface(GateCInterface):
    """
    HTTP-based implementation of GateCInterface.
    
    This implementation communicates with Gate C via HTTP/REST API.
    """
    
    def __init__(self, base_url: str, timeout_seconds: int = 30):
        self.base_url = base_url.rstrip('/')
        self.timeout_seconds = timeout_seconds
    
    async def signal_method_ready(self, readiness_signal: MethodReadinessSignal) -> bool:
        """Signal method readiness via HTTP."""
        # This would make an HTTP POST request to Gate C
        # For now, this is a placeholder implementation
        raise NotImplementedError("HTTP implementation not yet available")
    
    async def request_compilation(self, compilation_request: CompilationRequest) -> CompilationResponse:
        """Request compilation via HTTP."""
        # This would make an HTTP POST request to Gate C
        raise NotImplementedError("HTTP implementation not yet available")
    
    async def get_compilation_queue_status(self) -> Dict[str, Any]:
        """Get queue status via HTTP."""
        # This would make an HTTP GET request to Gate C
        raise NotImplementedError("HTTP implementation not yet available")
    
    async def is_available(self) -> bool:
        """Check availability via HTTP health check."""
        # This would make an HTTP GET request to a health check endpoint
        raise NotImplementedError("HTTP implementation not yet available")
    
    async def get_compilation_capacity(self) -> Dict[str, Any]:
        """Get capacity via HTTP."""
        # This would make an HTTP GET request to Gate C
        raise NotImplementedError("HTTP implementation not yet available")
    
    async def cancel_compilation_request(self, class_name: str, method_signature: str) -> bool:
        """Cancel compilation via HTTP."""
        # This would make an HTTP DELETE request to Gate C
        raise NotImplementedError("HTTP implementation not yet available")


# Import asyncio for mock implementations
import asyncio