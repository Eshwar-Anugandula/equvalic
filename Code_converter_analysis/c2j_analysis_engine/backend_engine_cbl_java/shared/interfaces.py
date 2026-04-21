"""
Shared Interfaces

Common interfaces and protocols used across modules.
"""
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Dict, Any, Optional
from .models import ModuleResult


class IModule(ABC):
    """Base interface for all modules"""
    
    @abstractmethod
    def get_module_name(self) -> str:
        """Return the name of this module"""
        pass
    
    @abstractmethod
    def get_output_directory(self, output_dir: Path, conversion_id: str) -> Path:
        """Get the output directory for this module"""
        pass


class IObservable(ABC):
    """Interface for modules that support observability"""
    
    @abstractmethod
    def log_stage_start(self, stage_name: str, metadata: Optional[Dict[str, Any]] = None):
        """Log the start of a stage"""
        pass
    
    @abstractmethod
    def log_stage_end(self, stage_name: str, status: str, metadata: Optional[Dict[str, Any]] = None):
        """Log the end of a stage"""
        pass


class ICacheable(ABC):
    """Interface for modules that support caching"""
    
    @abstractmethod
    def get_cache_key(self, inputs: Dict[str, Any]) -> str:
        """Generate a cache key from inputs"""
        pass
    
    @abstractmethod
    def check_cache(self, cache_key: str) -> Optional[ModuleResult]:
        """Check if result is cached"""
        pass
    
    @abstractmethod
    def save_to_cache(self, cache_key: str, result: ModuleResult):
        """Save result to cache"""
        pass

