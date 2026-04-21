"""
Shared Exception Classes

Custom exceptions for the modular system.
All modules should use these exceptions for consistent error handling.
"""


class ModuleError(Exception):
    """Base exception for module errors"""
    
    def __init__(self, message: str, module_name: str = None, conversion_id: str = None, **kwargs):
        super().__init__(message)
        self.module_name = module_name
        self.conversion_id = conversion_id
        self.metadata = kwargs
    
    def __str__(self):
        base_msg = super().__str__()
        if self.module_name:
            base_msg = f"[{self.module_name}] {base_msg}"
        if self.conversion_id:
            base_msg = f"{base_msg} (conversion_id: {self.conversion_id})"
        return base_msg


class AnalysisError(ModuleError):
    """Analysis module specific errors"""
    
    def __init__(self, message: str, conversion_id: str = None, **kwargs):
        super().__init__(message, module_name="Analysis", conversion_id=conversion_id, **kwargs)


class GenerationError(ModuleError):
    """Generation module specific errors"""
    
    def __init__(self, message: str, conversion_id: str = None, **kwargs):
        super().__init__(message, module_name="Generation", conversion_id=conversion_id, **kwargs)


class TestingError(ModuleError):
    """Testing module specific errors"""
    
    def __init__(self, message: str, conversion_id: str = None, **kwargs):
        super().__init__(message, module_name="Testing", conversion_id=conversion_id, **kwargs)


class ValidationError(ModuleError):
    """Validation errors that can occur in any module"""
    
    def __init__(self, message: str, module_name: str = None, conversion_id: str = None, **kwargs):
        super().__init__(message, module_name=module_name, conversion_id=conversion_id, **kwargs)

