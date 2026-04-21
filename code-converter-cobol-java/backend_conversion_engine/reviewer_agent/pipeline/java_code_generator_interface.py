"""
Interface for JavaCodeGenerator integration with Stage 5 Reviewer Agent.

This module defines the interface for communicating with Phase 2 JavaCodeGenerator
to receive method generation events and send correction feedback.
"""

from abc import ABC, abstractmethod
from typing import Optional, Dict, Any, Callable, List
from dataclasses import dataclass
from datetime import datetime
import asyncio

from ..models import MethodValidationRequest, FeedbackJSON, ValidationResult
from .pipeline_context import MethodContext


@dataclass
class MethodGenerationEvent:
    """Event fired when JavaCodeGenerator completes method generation."""
    
    # Method identification
    class_name: str
    method_signature: str
    method_body: str
    
    # COBOL context
    cobol_ir_paragraph: Dict[str, Any]
    
    # Java context
    class_level_imports: List[str]
    existing_class_fields: List[str]
    method_parameters: List[str]
    
    # Generation metadata
    generation_timestamp: datetime
    generation_duration_ms: int
    generator_version: str
    
    # Pipeline context
    pipeline_context: Optional[Dict[str, Any]] = None
    
    def to_validation_request(self, variable_registry: Dict[str, Any]) -> MethodValidationRequest:
        """Convert to a MethodValidationRequest for validation."""
        return MethodValidationRequest(
            method_signature=self.method_signature,
            method_body=self.method_body,
            cobol_ir_paragraph=self.cobol_ir_paragraph,
            variable_registry=variable_registry,
            class_level_imports=self.class_level_imports,
            class_name=self.class_name,
            iteration_count=0,
            existing_class_fields=self.existing_class_fields,
            method_parameters=self.method_parameters,
            pipeline_context=self.pipeline_context or {}
        )


@dataclass
class CorrectionRequest:
    """Request to JavaCodeGenerator to apply corrections to a method."""
    
    # Method identification
    class_name: str
    method_signature: str
    original_method_body: str
    
    # Correction feedback
    feedback_json: FeedbackJSON
    validation_result: ValidationResult
    
    # Correction context
    correction_iteration: int
    max_iterations: int
    
    # Pipeline context
    method_context: MethodContext
    
    # Timing constraints
    correction_timeout_seconds: int = 30


@dataclass
class CorrectionResponse:
    """Response from JavaCodeGenerator after applying corrections."""
    
    # Correction result
    success: bool
    corrected_method_body: Optional[str] = None
    
    # Error information (if correction failed)
    error_message: Optional[str] = None
    error_details: Optional[Dict[str, Any]] = None
    
    # Correction metadata
    correction_duration_ms: int = 0
    changes_applied: List[str] = None
    
    def __post_init__(self):
        if self.changes_applied is None:
            self.changes_applied = []


class JavaCodeGeneratorInterface(ABC):
    """
    Abstract interface for communicating with Phase 2 JavaCodeGenerator.
    
    This interface defines the contract for receiving method generation events
    and sending correction requests back to the JavaCodeGenerator.
    """
    
    @abstractmethod
    async def register_method_generation_listener(
        self, 
        listener: Callable[[MethodGenerationEvent], None]
    ) -> None:
        """
        Register a listener for method generation completion events.
        
        Args:
            listener: Callback function to handle method generation events
        """
        pass
    
    @abstractmethod
    async def request_method_correction(
        self, 
        correction_request: CorrectionRequest
    ) -> CorrectionResponse:
        """
        Request JavaCodeGenerator to apply corrections to a method.
        
        Args:
            correction_request: Details of the correction to apply
            
        Returns:
            CorrectionResponse with the result of the correction attempt
        """
        pass
    
    @abstractmethod
    async def signal_method_validation_complete(
        self, 
        class_name: str, 
        method_signature: str, 
        validation_result: ValidationResult
    ) -> None:
        """
        Signal to JavaCodeGenerator that method validation is complete.
        
        Args:
            class_name: Name of the class containing the method
            method_signature: Signature of the validated method
            validation_result: Final validation result
        """
        pass
    
    @abstractmethod
    async def get_variable_registry(self, class_name: str) -> Dict[str, Any]:
        """
        Get the variable registry for a specific class.
        
        Args:
            class_name: Name of the class
            
        Returns:
            Variable registry data for the class
        """
        pass
    
    @abstractmethod
    async def get_cobol_ir_paragraph(
        self, 
        class_name: str, 
        method_signature: str
    ) -> Dict[str, Any]:
        """
        Get the COBOL IR paragraph corresponding to a method.
        
        Args:
            class_name: Name of the class
            method_signature: Signature of the method
            
        Returns:
            COBOL IR paragraph data
        """
        pass
    
    @abstractmethod
    async def is_available(self) -> bool:
        """
        Check if JavaCodeGenerator is available for communication.
        
        Returns:
            True if available, False otherwise
        """
        pass
    
    @abstractmethod
    async def get_generation_status(self, class_name: str) -> Dict[str, Any]:
        """
        Get the current generation status for a class.
        
        Args:
            class_name: Name of the class
            
        Returns:
            Generation status information
        """
        pass


class MockJavaCodeGeneratorInterface(JavaCodeGeneratorInterface):
    """
    Mock implementation of JavaCodeGeneratorInterface for testing and development.
    
    This implementation provides simulated responses and can be used when
    the actual JavaCodeGenerator is not available.
    """
    
    def __init__(self):
        self._listeners: List[Callable[[MethodGenerationEvent], None]] = []
        self._is_available = True
        self._mock_variable_registry = {}
        self._mock_cobol_ir = {}
        self._correction_success_rate = 0.8  # 80% success rate for corrections
    
    async def register_method_generation_listener(
        self, 
        listener: Callable[[MethodGenerationEvent], None]
    ) -> None:
        """Register a mock listener."""
        self._listeners.append(listener)
    
    async def request_method_correction(
        self, 
        correction_request: CorrectionRequest
    ) -> CorrectionResponse:
        """Simulate method correction."""
        # Simulate processing time
        await asyncio.sleep(0.1)
        
        # Simulate success/failure based on success rate
        import random
        success = random.random() < self._correction_success_rate
        
        if success:
            # Generate a "corrected" method body (simplified simulation)
            corrected_body = correction_request.original_method_body + "\n// Corrected by mock generator"
            
            return CorrectionResponse(
                success=True,
                corrected_method_body=corrected_body,
                correction_duration_ms=100,
                changes_applied=["Added mock correction comment"]
            )
        else:
            return CorrectionResponse(
                success=False,
                error_message="Mock correction failure",
                error_details={"reason": "Simulated failure"},
                correction_duration_ms=50
            )
    
    async def signal_method_validation_complete(
        self, 
        class_name: str, 
        method_signature: str, 
        validation_result: ValidationResult
    ) -> None:
        """Mock validation completion signal."""
        # In a real implementation, this would notify JavaCodeGenerator
        pass
    
    async def get_variable_registry(self, class_name: str) -> Dict[str, Any]:
        """Return mock variable registry."""
        return self._mock_variable_registry.get(class_name, {
            "fields": {
                "wsTemperature": {
                    "cobol_name": "ws-temperature",
                    "java_name": "wsTemperature",
                    "data_type": "BigDecimal",
                    "precision": 9,
                    "scale": 2
                }
            }
        })
    
    async def get_cobol_ir_paragraph(
        self, 
        class_name: str, 
        method_signature: str
    ) -> Dict[str, Any]:
        """Return mock COBOL IR paragraph."""
        return self._mock_cobol_ir.get(f"{class_name}::{method_signature}", {
            "paragraph_name": "MOCK-PARAGRAPH",
            "statements": [
                {
                    "type": "COMPUTE",
                    "target": "ws-temperature",
                    "expression": "ws-fahrenheit - 32",
                    "rounded": True
                }
            ]
        })
    
    async def is_available(self) -> bool:
        """Return mock availability status."""
        return self._is_available
    
    async def get_generation_status(self, class_name: str) -> Dict[str, Any]:
        """Return mock generation status."""
        return {
            "class_name": class_name,
            "status": "completed",
            "methods_generated": 5,
            "last_generation_time": datetime.now().isoformat()
        }
    
    def set_available(self, available: bool) -> None:
        """Set mock availability status."""
        self._is_available = available
    
    def set_correction_success_rate(self, rate: float) -> None:
        """Set the success rate for mock corrections."""
        self._correction_success_rate = max(0.0, min(1.0, rate))
    
    def add_mock_variable_registry(self, class_name: str, registry: Dict[str, Any]) -> None:
        """Add mock variable registry for a class."""
        self._mock_variable_registry[class_name] = registry
    
    def add_mock_cobol_ir(self, class_name: str, method_signature: str, ir_data: Dict[str, Any]) -> None:
        """Add mock COBOL IR for a method."""
        self._mock_cobol_ir[f"{class_name}::{method_signature}"] = ir_data
    
    async def simulate_method_generation(
        self, 
        class_name: str, 
        method_signature: str, 
        method_body: str
    ) -> None:
        """
        Simulate a method generation event for testing.
        
        Args:
            class_name: Name of the class
            method_signature: Signature of the method
            method_body: Generated method body
        """
        event = MethodGenerationEvent(
            class_name=class_name,
            method_signature=method_signature,
            method_body=method_body,
            cobol_ir_paragraph=await self.get_cobol_ir_paragraph(class_name, method_signature),
            class_level_imports=["java.math.BigDecimal", "java.math.RoundingMode"],
            existing_class_fields=["wsTemperature", "wsFahrenheit"],
            method_parameters=["input"],
            generation_timestamp=datetime.now(),
            generation_duration_ms=150,
            generator_version="mock-1.0.0"
        )
        
        # Notify all listeners
        for listener in self._listeners:
            try:
                if asyncio.iscoroutinefunction(listener):
                    await listener(event)
                else:
                    listener(event)
            except Exception as e:
                # In a real implementation, this would be logged properly
                print(f"Error notifying listener: {e}")


class HttpJavaCodeGeneratorInterface(JavaCodeGeneratorInterface):
    """
    HTTP-based implementation of JavaCodeGeneratorInterface.
    
    This implementation communicates with JavaCodeGenerator via HTTP/REST API.
    """
    
    def __init__(self, base_url: str, timeout_seconds: int = 30):
        self.base_url = base_url.rstrip('/')
        self.timeout_seconds = timeout_seconds
        self._listeners: List[Callable[[MethodGenerationEvent], None]] = []
    
    async def register_method_generation_listener(
        self, 
        listener: Callable[[MethodGenerationEvent], None]
    ) -> None:
        """Register listener (HTTP implementation would use webhooks or polling)."""
        self._listeners.append(listener)
        # In a real implementation, this would register a webhook endpoint
        # or start a polling mechanism to receive generation events
    
    async def request_method_correction(
        self, 
        correction_request: CorrectionRequest
    ) -> CorrectionResponse:
        """Send correction request via HTTP."""
        # This would make an HTTP POST request to JavaCodeGenerator
        # For now, this is a placeholder implementation
        raise NotImplementedError("HTTP implementation not yet available")
    
    async def signal_method_validation_complete(
        self, 
        class_name: str, 
        method_signature: str, 
        validation_result: ValidationResult
    ) -> None:
        """Signal validation completion via HTTP."""
        # This would make an HTTP POST request to notify JavaCodeGenerator
        raise NotImplementedError("HTTP implementation not yet available")
    
    async def get_variable_registry(self, class_name: str) -> Dict[str, Any]:
        """Get variable registry via HTTP."""
        # This would make an HTTP GET request to retrieve the registry
        raise NotImplementedError("HTTP implementation not yet available")
    
    async def get_cobol_ir_paragraph(
        self, 
        class_name: str, 
        method_signature: str
    ) -> Dict[str, Any]:
        """Get COBOL IR paragraph via HTTP."""
        # This would make an HTTP GET request to retrieve the IR data
        raise NotImplementedError("HTTP implementation not yet available")
    
    async def is_available(self) -> bool:
        """Check availability via HTTP health check."""
        # This would make an HTTP GET request to a health check endpoint
        raise NotImplementedError("HTTP implementation not yet available")
    
    async def get_generation_status(self, class_name: str) -> Dict[str, Any]:
        """Get generation status via HTTP."""
        # This would make an HTTP GET request to retrieve status
        raise NotImplementedError("HTTP implementation not yet available")