"""
Unified Parser Service
Provides a single interface for parsing COBOL files using the configured parser
"""
from typing import Dict, Any, Optional
from pathlib import Path
import sys

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from parsers import ParserFactory
from config.config_loader import get_config_loader
from utils.system_logging import SystemLogger

logger = SystemLogger("services.unified_parser_service")


class UnifiedParserService:
    """Unified service for parsing COBOL files using the configured parser"""
    
    def __init__(self, parser_id: Optional[str] = None, config: Optional[Dict[str, Any]] = None):
        """
        Initialize unified parser service
        
        Args:
            parser_id: Optional parser ID to use (overrides config/env)
            config: Optional configuration dictionary (loads from file if not provided)
        """
        # Load config if not provided
        if config is None:
            config = get_config_loader().load_config()
        
        self.config = config
        
        # Initialize parser factory
        ParserFactory.initialize(config)
        
        # Get parser instance
        self.parser_id = parser_id or ParserFactory.get_active_parser_id(config)
        self.parser = ParserFactory.get_parser(self.parser_id, config)
        
        # Print prominent parser selection message
        print(f"\n{'='*80}")
        print(f"🔧 PARSER SELECTED: {self.parser.name}")
        print(f"   Parser ID: {self.parser_id}")
        print(f"   Description: {self.parser.description}")
        print(f"{'='*80}\n")
        
        logger.info(f"Initialized UnifiedParserService with parser: {self.parser.name}")
    
    def parse_cobol_file(
        self,
        cobol_file_path: str,
        source_format: str = "VARIABLE",
        output_path: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Parse COBOL file using the configured parser
        
        Args:
            cobol_file_path: Path to COBOL source file
            source_format: COBOL source format (FIXED, VARIABLE, TANDEM)
            output_path: Optional path to save AST JSON
            
        Returns:
            Dictionary with AST and metadata
        """
        print(f"\n🔄 Parsing with {self.parser.name}: {Path(cobol_file_path).name}")
        logger.info(f"Parsing COBOL file with {self.parser.name}: {cobol_file_path}")
        
        result = self.parser.parse_cobol_file(
            cobol_file_path=cobol_file_path,
            source_format=source_format,
            output_path=output_path
        )
        
        # Print result
        if result.get('success'):
            print(f"✅ Parsing completed successfully with {self.parser.name}\n")
        else:
            print(f"❌ Parsing failed with {self.parser.name}\n")
        
        return result
    
    def parse_cobol_code(
        self,
        cobol_code: str,
        file_name: str = "temp.cob",
        source_format: str = "VARIABLE",
        output_path: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Parse COBOL code string using the configured parser
        
        Args:
            cobol_code: COBOL source code as string
            file_name: Temporary file name
            source_format: COBOL source format
            output_path: Optional path to save AST JSON
            
        Returns:
            Dictionary with AST and metadata
        """
        logger.info(f"Parsing COBOL code with {self.parser.name}: {file_name}")
        
        return self.parser.parse_cobol_code(
            cobol_code=cobol_code,
            file_name=file_name,
            source_format=source_format,
            output_path=output_path
        )
    
    def get_parser_info(self) -> Dict[str, Any]:
        """
        Get information about the current parser
        
        Returns:
            Dictionary with parser metadata
        """
        return self.parser.get_info()
    
    def is_parser_available(self) -> bool:
        """
        Check if the current parser is available
        
        Returns:
            True if parser is available, False otherwise
        """
        return self.parser.is_available()
    
    def list_available_parsers(self) -> Dict[str, Dict[str, Any]]:
        """
        List all available parsers
        
        Returns:
            Dictionary of parser configurations
        """
        return ParserFactory.list_parsers()
    
    def switch_parser(self, parser_id: str):
        """
        Switch to a different parser
        
        Args:
            parser_id: Parser ID to switch to
            
        Raises:
            ValueError: If parser not found or not enabled
        """
        logger.info(f"Switching parser from {self.parser_id} to {parser_id}")
        
        self.parser = ParserFactory.get_parser(parser_id, self.config)
        self.parser_id = parser_id
        
        logger.info(f"Switched to parser: {self.parser.name}")


# Convenience functions for backward compatibility
def parse_cobol_file(
    cobol_file_path: str,
    source_format: str = "VARIABLE",
    output_path: Optional[str] = None,
    parser_id: Optional[str] = None
) -> Dict[str, Any]:
    """
    Parse COBOL file using the configured parser
    
    Args:
        cobol_file_path: Path to COBOL source file
        source_format: COBOL source format
        output_path: Optional path to save AST JSON
        parser_id: Optional parser ID to use
        
    Returns:
        Dictionary with AST and metadata
    """
    service = UnifiedParserService(parser_id=parser_id)
    return service.parse_cobol_file(cobol_file_path, source_format, output_path)


def parse_cobol_code(
    cobol_code: str,
    file_name: str = "temp.cob",
    source_format: str = "VARIABLE",
    output_path: Optional[str] = None,
    parser_id: Optional[str] = None
) -> Dict[str, Any]:
    """
    Parse COBOL code string using the configured parser
    
    Args:
        cobol_code: COBOL source code as string
        file_name: Temporary file name
        source_format: COBOL source format
        output_path: Optional path to save AST JSON
        parser_id: Optional parser ID to use
        
    Returns:
        Dictionary with AST and metadata
    """
    service = UnifiedParserService(parser_id=parser_id)
    return service.parse_cobol_code(cobol_code, file_name, source_format, output_path)
