"""
Parser Factory Module
Provides unified interface for selecting and using COBOL parsers
"""
import os
from typing import Dict, Any, Optional
from pathlib import Path
import sys

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from parsers.base_parser import BaseCobolParser
from utils.system_logging import SystemLogger

logger = SystemLogger("parsers.__init__")


class ParserFactory:
    """Factory for creating COBOL parser instances"""
    
    _parsers = {}
    _initialized = False
    
    @classmethod
    def initialize(cls, config: Dict[str, Any]):
        """
        Initialize parser factory with configuration
        
        Args:
            config: Configuration dictionary with parser settings
        """
        if cls._initialized:
            return
        
        parser_config = config.get('parser', {})
        parsers_config = parser_config.get('parsers', {})
        
        # Register available parsers
        for parser_id, parser_settings in parsers_config.items():
            if parser_settings.get('enabled', True):
                cls._parsers[parser_id] = parser_settings
                logger.info(f"Registered parser: {parser_id} - {parser_settings.get('name')}")
        
        cls._initialized = True
    
    @classmethod
    def get_parser(cls, parser_id: Optional[str] = None, config: Optional[Dict[str, Any]] = None) -> BaseCobolParser:
        """
        Get parser instance by ID
        
        Args:
            parser_id: Parser identifier (antlr_proleap, tree_sitter)
                      If None, uses active parser from config or environment
            config: Configuration dictionary (required if not initialized)
            
        Returns:
            Parser instance
            
        Raises:
            ValueError: If parser not found or not enabled
        """
        # Initialize if needed
        if not cls._initialized and config:
            cls.initialize(config)
        
        # Determine which parser to use
        if parser_id is None:
            # Check environment variable first
            parser_id = os.getenv('CONVERSION_PARSER_ACTIVE')
            
            # Fall back to config
            if parser_id is None and config:
                parser_id = config.get('parser', {}).get('active', 'tree_sitter')
            
            # Final fallback
            if parser_id is None:
                parser_id = 'tree_sitter'
        
        # Print parser selection info
        env_override = os.getenv('CONVERSION_PARSER_ACTIVE')
        if env_override:
            # Avoid emoji/unicode in stdout to keep Windows cp1252 console stable.
            logger.info(
                f"Parser set via environment: CONVERSION_PARSER_ACTIVE={env_override}"
            )
        
        # Validate parser exists
        if parser_id not in cls._parsers:
            available = ', '.join(cls._parsers.keys())
            raise ValueError(
                f"Parser '{parser_id}' not found or not enabled. "
                f"Available parsers: {available}"
            )
        
        parser_config = cls._parsers[parser_id]
        
        # Create parser instance based on type
        if parser_id == 'tree_sitter':
            from parsers.tree_sitter_parser_wrapper import TreeSitterParserWrapper
            return TreeSitterParserWrapper(parser_config)
        elif parser_id == 'antlr_proleap':
            from parsers.antlr_proleap_parser_wrapper import AntlrProleapParserWrapper
            return AntlrProleapParserWrapper(parser_config)
        else:
            raise ValueError(f"Unknown parser type: {parser_id}")
    
    @classmethod
    def list_parsers(cls) -> Dict[str, Dict[str, Any]]:
        """
        List all registered parsers
        
        Returns:
            Dictionary of parser configurations
        """
        return cls._parsers.copy()
    
    @classmethod
    def get_active_parser_id(cls, config: Optional[Dict[str, Any]] = None) -> str:
        """
        Get the ID of the currently active parser
        
        Args:
            config: Configuration dictionary
            
        Returns:
            Active parser ID
        """
        # Check environment variable first
        parser_id = os.getenv('CONVERSION_PARSER_ACTIVE')
        
        # Fall back to config
        if parser_id is None and config:
            parser_id = config.get('parser', {}).get('active', 'tree_sitter')
        
        # Final fallback
        if parser_id is None:
            parser_id = 'tree_sitter'
        
        return parser_id


# Convenience functions for backward compatibility
def get_parser(parser_id: Optional[str] = None, config: Optional[Dict[str, Any]] = None) -> BaseCobolParser:
    """Get parser instance (convenience function)"""
    return ParserFactory.get_parser(parser_id, config)


def list_parsers() -> Dict[str, Dict[str, Any]]:
    """List all registered parsers (convenience function)"""
    return ParserFactory.list_parsers()
