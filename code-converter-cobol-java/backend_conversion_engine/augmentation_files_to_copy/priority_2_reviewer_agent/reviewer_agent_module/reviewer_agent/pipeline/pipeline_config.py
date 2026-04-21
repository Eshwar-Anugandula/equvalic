"""
Pipeline configuration for Stage 5 Reviewer Agent integration.

This module defines configuration settings for integrating the ReviewerAgent
into the COBOL-to-Java conversion pipeline as Gate B.2.
"""

from dataclasses import dataclass
from typing import Optional, Dict, Any
from enum import Enum


class PipelineMode(Enum):
    """Pipeline operation modes."""
    DEVELOPMENT = "development"
    PRODUCTION = "production"
    TESTING = "testing"


class ValidationStrategy(Enum):
    """Validation strategy options."""
    STRICT = "strict"  # All validations must pass
    LENIENT = "lenient"  # Allow warnings, fail only on errors
    BYPASS = "bypass"  # Skip validation (for emergency use)


@dataclass
class PipelineConfig:
    """
    Configuration for pipeline integration.
    
    This configuration controls how the ReviewerAgent integrates with
    the conversion pipeline and manages the flow between Phase 2 and Gate C.
    """
    
    # Pipeline operation mode
    mode: PipelineMode = PipelineMode.PRODUCTION
    
    # Validation strategy
    validation_strategy: ValidationStrategy = ValidationStrategy.STRICT
    
    # Timing configuration
    max_validation_timeout_seconds: int = 5
    max_correction_cycle_timeout_seconds: int = 30
    phase_2_completion_timeout_seconds: int = 10
    gate_c_handoff_timeout_seconds: int = 5
    
    # Concurrency and performance
    max_concurrent_method_validations: Optional[int] = None  # Auto-detect based on CPU cores
    enable_parallel_method_processing: bool = True
    max_pipeline_queue_size: int = 1000
    
    # Correction cycle configuration
    enable_correction_cycles: bool = True
    max_correction_iterations: int = 3
    enable_escalation_to_manual_review: bool = True
    
    # Resource management
    memory_limit_per_validation_mb: int = 128
    enable_resource_monitoring: bool = True
    enable_performance_metrics: bool = True
    
    # Integration points
    java_code_generator_endpoint: Optional[str] = None
    gate_c_endpoint: Optional[str] = None
    variable_registry_endpoint: Optional[str] = None
    cobol_ir_store_endpoint: Optional[str] = None
    
    # Error handling and recovery
    enable_circuit_breaker: bool = True
    circuit_breaker_failure_threshold: int = 5
    circuit_breaker_recovery_timeout_seconds: int = 30
    enable_retry_logic: bool = True
    max_retry_attempts: int = 3
    retry_backoff_multiplier: float = 2.0
    
    # Monitoring and alerting
    enable_operator_notifications: bool = True
    notification_throttle_seconds: int = 300  # 5 minutes
    enable_metrics_export: bool = True
    metrics_export_interval_seconds: int = 60
    
    # Pipeline orchestration
    mandatory_gate_b2_validation: bool = True  # Cannot be disabled in production
    enable_gate_c_progression_signaling: bool = True
    enable_method_readiness_tracking: bool = True
    
    # Development and testing options
    enable_mock_java_code_generator: bool = False
    enable_mock_gate_c: bool = False
    enable_validation_bypass_for_testing: bool = False
    
    # Custom configuration
    custom_settings: Dict[str, Any] = None
    
    def __post_init__(self):
        """Validate configuration after initialization."""
        if self.custom_settings is None:
            self.custom_settings = {}
        
        # Enforce mandatory validation in production
        if self.mode == PipelineMode.PRODUCTION:
            self.mandatory_gate_b2_validation = True
            self.enable_validation_bypass_for_testing = False
            self.enable_mock_java_code_generator = False
            self.enable_mock_gate_c = False
        
        # Validate timeout values
        if self.max_validation_timeout_seconds <= 0:
            raise ValueError("max_validation_timeout_seconds must be positive")
        
        if self.max_correction_cycle_timeout_seconds <= self.max_validation_timeout_seconds:
            raise ValueError("max_correction_cycle_timeout_seconds must be greater than max_validation_timeout_seconds")
        
        # Validate concurrency settings
        if self.max_pipeline_queue_size <= 0:
            raise ValueError("max_pipeline_queue_size must be positive")
        
        # Validate retry settings
        if self.max_retry_attempts < 0:
            raise ValueError("max_retry_attempts must be non-negative")
        
        if self.retry_backoff_multiplier <= 1.0:
            raise ValueError("retry_backoff_multiplier must be greater than 1.0")
    
    @classmethod
    def for_development(cls) -> "PipelineConfig":
        """Create a development configuration with relaxed settings."""
        return cls(
            mode=PipelineMode.DEVELOPMENT,
            validation_strategy=ValidationStrategy.LENIENT,
            max_validation_timeout_seconds=10,
            max_correction_cycle_timeout_seconds=60,
            enable_mock_java_code_generator=True,
            enable_mock_gate_c=True,
            enable_validation_bypass_for_testing=True,
            max_pipeline_queue_size=100,
            notification_throttle_seconds=60,
        )
    
    @classmethod
    def for_testing(cls) -> "PipelineConfig":
        """Create a testing configuration with minimal timeouts."""
        return cls(
            mode=PipelineMode.TESTING,
            validation_strategy=ValidationStrategy.STRICT,
            max_validation_timeout_seconds=2,
            max_correction_cycle_timeout_seconds=10,
            enable_mock_java_code_generator=True,
            enable_mock_gate_c=True,
            enable_validation_bypass_for_testing=True,
            max_pipeline_queue_size=50,
            enable_performance_metrics=False,
            enable_operator_notifications=False,
        )
    
    @classmethod
    def for_production(cls) -> "PipelineConfig":
        """Create a production configuration with strict settings."""
        return cls(
            mode=PipelineMode.PRODUCTION,
            validation_strategy=ValidationStrategy.STRICT,
            max_validation_timeout_seconds=5,
            max_correction_cycle_timeout_seconds=30,
            enable_correction_cycles=True,
            enable_escalation_to_manual_review=True,
            enable_resource_monitoring=True,
            enable_performance_metrics=True,
            enable_operator_notifications=True,
            max_pipeline_queue_size=1000,
        )
    
    def is_validation_mandatory(self) -> bool:
        """Check if validation is mandatory (cannot be bypassed)."""
        return (
            self.mandatory_gate_b2_validation and 
            self.validation_strategy != ValidationStrategy.BYPASS and
            not self.enable_validation_bypass_for_testing
        )
    
    def get_effective_concurrency(self) -> int:
        """Get the effective concurrency level."""
        if self.max_concurrent_method_validations is not None:
            return self.max_concurrent_method_validations
        
        # Auto-detect based on CPU cores
        import os
        cpu_cores = os.cpu_count() or 4
        
        if self.mode == PipelineMode.PRODUCTION:
            return cpu_cores
        elif self.mode == PipelineMode.DEVELOPMENT:
            return max(2, cpu_cores // 2)
        else:  # TESTING
            return 2
    
    def get_retry_delays(self) -> list[float]:
        """Get retry delay sequence based on configuration."""
        delays = []
        delay = 1.0  # Start with 1 second
        
        for i in range(self.max_retry_attempts):
            delays.append(delay)
            delay *= self.retry_backoff_multiplier
        
        return delays
    
    def validate_endpoints(self) -> list[str]:
        """Validate endpoint configurations and return any issues."""
        issues = []
        
        if self.mode == PipelineMode.PRODUCTION:
            if not self.java_code_generator_endpoint:
                issues.append("java_code_generator_endpoint is required in production mode")
            
            if not self.gate_c_endpoint:
                issues.append("gate_c_endpoint is required in production mode")
            
            if not self.variable_registry_endpoint:
                issues.append("variable_registry_endpoint is required in production mode")
            
            if not self.cobol_ir_store_endpoint:
                issues.append("cobol_ir_store_endpoint is required in production mode")
        
        return issues