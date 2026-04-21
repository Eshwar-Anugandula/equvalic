"""
Base Parser Interface
Abstract base class for COBOL parsers
"""
from abc import ABC, abstractmethod
from typing import Dict, Any, Optional
from pathlib import Path


class BaseCobolParser(ABC):
    """Abstract base class for COBOL parsers"""
    
    def __init__(self, config: Dict[str, Any]):
        """
        Initialize parser with configuration
        
        Args:
            config: Parser configuration dictionary
        """
        self.config = config
        self.name = config.get('name', 'Unknown Parser')
        self.description = config.get('description', '')
        self.enabled = config.get('enabled', True)
        self.docker_image = config.get('docker_image', '')
    
    @abstractmethod
    def parse_cobol_file(
        self,
        cobol_file_path: str,
        source_format: str = "VARIABLE",
        output_path: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Parse COBOL file to AST
        
        Args:
            cobol_file_path: Path to COBOL source file
            source_format: COBOL source format (FIXED, VARIABLE, TANDEM)
            output_path: Optional path to save AST JSON
            
        Returns:
            Dictionary with AST and metadata:
            {
                "success": bool,
                "ast": dict,
                "metadata": {
                    "parsed_successfully": bool,
                    "source_file": str,
                    "ast_file": str,
                    "parser": str,
                    ...
                }
            }
        """
        pass
    
    @abstractmethod
    def parse_cobol_code(
        self,
        cobol_code: str,
        file_name: str = "temp.cob",
        source_format: str = "VARIABLE",
        output_path: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Parse COBOL code string to AST
        
        Args:
            cobol_code: COBOL source code as string
            file_name: Temporary file name
            source_format: COBOL source format
            output_path: Optional path to save AST JSON
            
        Returns:
            Dictionary with AST and metadata (same format as parse_cobol_file)
        """
        pass
    
    def get_info(self) -> Dict[str, Any]:
        """
        Get parser information
        
        Returns:
            Dictionary with parser metadata
        """
        return {
            "name": self.name,
            "description": self.description,
            "enabled": self.enabled,
            "docker_image": self.docker_image,
            "features": self.config.get('features', [])
        }
    
    def is_available(self) -> bool:
        """
        Check if parser is available and ready to use
        
        Returns:
            True if parser is available, False otherwise
        """
        return self.enabled
