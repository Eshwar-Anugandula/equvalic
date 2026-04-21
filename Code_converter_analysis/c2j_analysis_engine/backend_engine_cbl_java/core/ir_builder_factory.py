"""
IR Builder Factory
Automatically selects the correct IR builder based on parser metadata
"""
from typing import Dict, Any, Tuple

from core.ir_conversion import IRProgram, DependencyGraph, CobolIrBuilder
from core.antlr_ir_builder import AntlrIrBuilder
from utils.system_logging import SystemLogger

logger = SystemLogger("core.ir_builder_factory")


class IRBuilderFactory:
    """
    Factory for creating the appropriate IR builder based on parser type.
    Ensures that ANTLR ASTs use AntlrIrBuilder and tree-sitter ASTs use CobolIrBuilder.
    """
    
    @staticmethod
    def get_builder(ast: Dict[str, Any], parser_metadata: Dict[str, Any] = None) -> Any:
        """
        Get the appropriate IR builder for the given AST.
        
        Args:
            ast: The AST dictionary
            parser_metadata: Optional metadata from parser (contains 'parser' field)
            
        Returns:
            IR builder instance (AntlrIrBuilder or CobolIrBuilder)
        """
        # Determine parser type from metadata
        parser_type = None
        
        if parser_metadata:
            parser_type = parser_metadata.get('parser', '').lower()
        
        # If no metadata, try to infer from AST structure
        if not parser_type:
            parser_type = IRBuilderFactory._infer_parser_from_ast(ast)
        
        # Select appropriate builder
        if 'antlr' in parser_type:
            logger.info("🔧 Using AntlrIrBuilder (ANTLR parser detected)")
            return AntlrIrBuilder()
        else:
            logger.info("🔧 Using CobolIrBuilder (tree-sitter parser detected)")
            return CobolIrBuilder()
    
    @staticmethod
    def _infer_parser_from_ast(ast: Dict[str, Any]) -> str:
        """
        Infer parser type from AST structure.
        
        ANTLR uses snake_case node types (program_unit, identification_division)
        Tree-sitter uses PascalCase node types (CobolProgram, IdentificationDivision)
        
        Args:
            ast: The AST dictionary
            
        Returns:
            Parser type string ('antlr' or 'tree_sitter')
        """
        # Check root node type
        root_type = ast.get('type', '')
        
        # ANTLR characteristics:
        # - snake_case node types
        # - 'start_rule' or 'compilation_unit' as root
        # - Has 'startLine', 'startColumn' fields
        if '_' in root_type or root_type in ['start_rule', 'compilation_unit']:
            return 'antlr'
        
        # Tree-sitter characteristics:
        # - PascalCase node types
        # - 'CobolProgram' or 'sourceUnit' as root
        # - Has 'startPosition', 'endPosition' fields
        if root_type.startswith('Cobol') or 'startPosition' in ast:
            return 'tree_sitter'
        
        # Default to tree-sitter for backward compatibility
        logger.warning(f"Could not determine parser type from AST (root: {root_type}), defaulting to tree-sitter")
        return 'tree_sitter'
    
    @staticmethod
    def build_ir(ast: Dict[str, Any], parser_metadata: Dict[str, Any] = None) -> Tuple[IRProgram, DependencyGraph]:
        """
        Convenience method to build IR using the appropriate builder.
        
        Args:
            ast: The AST dictionary
            parser_metadata: Optional metadata from parser
            
        Returns:
            Tuple of (IRProgram, DependencyGraph)
        """
        builder = IRBuilderFactory.get_builder(ast, parser_metadata)
        return builder.build(ast)
