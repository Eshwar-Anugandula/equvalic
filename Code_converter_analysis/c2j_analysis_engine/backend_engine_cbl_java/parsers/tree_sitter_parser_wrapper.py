"""
Tree-sitter Parser Wrapper
Wraps the existing tree-sitter COBOL parser to implement BaseCobolParser interface
"""
from typing import Dict, Any, Optional
from pathlib import Path
import sys

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from parsers.base_parser import BaseCobolParser
from utils.system_logging import SystemLogger

logger = SystemLogger("parsers.tree_sitter_parser_wrapper")


class TreeSitterParserWrapper(BaseCobolParser):
    """Wrapper for Tree-sitter COBOL parser"""
    
    def __init__(self, config: Dict[str, Any]):
        """
        Initialize Tree-sitter parser wrapper
        
        Args:
            config: Parser configuration dictionary
        """
        super().__init__(config)
        
        # Import the actual tree-sitter parser service
        from services.cobol_parser_service import CobolParserService
        
        # Create parser service instance with docker image from config
        docker_image = config.get('docker_image', 'tree-sitter-cobol-parser')
        self.parser_service = CobolParserService(docker_image=docker_image)
        
        logger.info(f"Initialized Tree-sitter parser: {self.name}")
    
    def parse_cobol_file(
        self,
        cobol_file_path: str,
        source_format: str = "VARIABLE",
        output_path: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Parse COBOL file using Tree-sitter parser
        
        Args:
            cobol_file_path: Path to COBOL source file
            source_format: COBOL source format (FIXED, VARIABLE, TANDEM)
            output_path: Optional path to save AST JSON
            
        Returns:
            Dictionary with AST and metadata
        """
        print(f"   Using Docker image: {self.docker_image}")
        logger.info(f"Parsing with Tree-sitter: {cobol_file_path}")
        
        result = self.parser_service.parse_cobol_file(
            cobol_file_path=cobol_file_path,
            source_format=source_format,
            output_path=output_path
        )
        
        # Add parser info to metadata (EXPLICIT ROUTING)
        if 'metadata' not in result:
            result['metadata'] = {}
        result['metadata']['parser'] = 'tree_sitter'
        result['metadata']['parser_type'] = 'tree_sitter'  # Explicit: for routing decisions
        result['metadata']['parser_name'] = self.name
        result['metadata']['ast_format'] = 'camelCase'  # Tree-sitter uses camelCase
        result['metadata']['ir_builder_type'] = 'tree_sitter'  # Explicit: use CobolIrBuilder
        
        return result
    
    def parse_cobol_code(
        self,
        cobol_code: str,
        file_name: str = "temp.cob",
        source_format: str = "VARIABLE",
        output_path: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Parse COBOL code string using Tree-sitter parser
        
        Args:
            cobol_code: COBOL source code as string
            file_name: Temporary file name
            source_format: COBOL source format
            output_path: Optional path to save AST JSON
            
        Returns:
            Dictionary with AST and metadata
        """
        logger.info(f"Parsing COBOL code with Tree-sitter: {file_name}")
        
        result = self.parser_service.parse_cobol_code(
            cobol_code=cobol_code,
            file_name=file_name,
            source_format=source_format,
            output_path=output_path
        )
        
        # Add parser info to metadata (EXPLICIT ROUTING)
        if 'metadata' not in result:
            result['metadata'] = {}
        result['metadata']['parser'] = 'tree_sitter'
        result['metadata']['parser_type'] = 'tree_sitter'  # Explicit: for routing decisions
        result['metadata']['parser_name'] = self.name
        result['metadata']['ast_format'] = 'camelCase'  # Tree-sitter uses camelCase
        result['metadata']['ir_builder_type'] = 'tree_sitter'  # Explicit: use CobolIrBuilder
        
        return result
    
    def is_available(self) -> bool:
        """
        Check if Tree-sitter parser is available
        
        Returns:
            True if parser is available, False otherwise
        """
        if not self.enabled:
            return False
        
        # Check if Docker is available
        docker_check = self.parser_service._check_docker_available()
        return docker_check.get('available', False) and docker_check.get('image_exists', False)
