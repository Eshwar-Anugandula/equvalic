"""
Copybook Resolver

Inline-expands copybooks into program ASTs.
"""
from pathlib import Path
from typing import Dict, Any, List, Optional
import copy
from utils.system_logging import SystemLogger

logger = SystemLogger("modules.batch.services.copybook_resolver")


class CopybookResolver:
    """Resolves COPY statements by inline-expanding copybooks."""
    
    def resolve_copybooks(
        self,
        program_ast: Dict[str, Any],
        copybook_asts: Dict[str, Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Inline-expand copybooks into program AST.
        
        Args:
            program_ast: Program AST dictionary
            copybook_asts: Dictionary of copybook ASTs {name: ast}
            
        Returns:
            {
                'success': bool,
                'updated_ast': Dict[str, Any],
                'copybooks_expanded': List[str],
                'error': Optional[str]
            }
        """
        try:
            logger.info(f"Resolving copybooks for program")
            
            # Deep copy to avoid modifying original
            updated_ast = copy.deepcopy(program_ast)
            copybooks_expanded = []
            
            # Find and replace COPY statements
            self._resolve_copy_statements(
                updated_ast,
                copybook_asts,
                copybooks_expanded
            )
            
            logger.info(f"Expanded {len(copybooks_expanded)} copybooks: {copybooks_expanded}")
            
            return {
                'success': True,
                'updated_ast': updated_ast,
                'copybooks_expanded': copybooks_expanded
            }
            
        except Exception as e:
            logger.error(f"Copybook resolution failed: {e}", exc_info=True)
            return {
                'success': False,
                'error': str(e)
            }
    
    def _resolve_copy_statements(
        self,
        node: Any,
        copybook_asts: Dict[str, Dict[str, Any]],
        copybooks_expanded: List[str]
    ):
        """
        Recursively find and replace COPY statements.
        
        Modifies node in-place.
        """
        if isinstance(node, dict):
            # Check if this is a COPY statement
            if self._is_copy_statement(node):
                copybook_name = self._extract_copybook_name(node)
                
                if copybook_name and copybook_name in copybook_asts:
                    # Get copybook AST
                    copybook_ast = copybook_asts[copybook_name]
                    
                    # Extract data definitions from copybook
                    data_definitions = self._extract_data_definitions(copybook_ast)
                    
                    # Replace COPY node with data definitions
                    # This is tricky - we need to replace in parent
                    # For now, mark it for replacement
                    node['_replace_with'] = data_definitions
                    node['_copybook_name'] = copybook_name
                    
                    if copybook_name not in copybooks_expanded:
                        copybooks_expanded.append(copybook_name)
                    
                    logger.debug(f"Marked COPY {copybook_name} for expansion")
            
            # Recursively process children
            for key, value in list(node.items()):
                if key.startswith('_'):
                    continue  # Skip internal markers
                
                if isinstance(value, (dict, list)):
                    self._resolve_copy_statements(value, copybook_asts, copybooks_expanded)
                
                # Handle replacement
                if isinstance(value, dict) and '_replace_with' in value:
                    replacement = value['_replace_with']
                    copybook_name = value.get('_copybook_name', 'unknown')
                    
                    # Replace the node
                    if isinstance(replacement, list):
                        # If parent is a list, we need to splice
                        # For now, just replace with first item
                        node[key] = replacement[0] if replacement else {}
                        logger.debug(f"Replaced COPY {copybook_name} with data definitions")
                    else:
                        node[key] = replacement
        
        elif isinstance(node, list):
            # Process list items
            for i, item in enumerate(node):
                if isinstance(item, (dict, list)):
                    self._resolve_copy_statements(item, copybook_asts, copybooks_expanded)
                
                # Handle replacement in list
                if isinstance(item, dict) and '_replace_with' in item:
                    replacement = item['_replace_with']
                    copybook_name = item.get('_copybook_name', 'unknown')
                    
                    if isinstance(replacement, list):
                        # Splice list
                        node[i:i+1] = replacement
                        logger.debug(f"Spliced COPY {copybook_name} with {len(replacement)} definitions")
                    else:
                        node[i] = replacement
    
    def _is_copy_statement(self, node: Dict[str, Any]) -> bool:
        """Check if node is a COPY statement."""
        # Check for COPY statement indicators
        node_type = node.get('type', '').lower()
        name = node.get('name', '').lower()
        
        return (
            'copy' in node_type or
            'copy' in name or
            node.get('verb', '').upper() == 'COPY'
        )
    
    def _extract_copybook_name(self, node: Dict[str, Any]) -> str:
        """Extract copybook name from COPY statement."""
        # Try various fields
        for field in ['copybook', 'name', 'text', 'value', 'target']:
            if field in node:
                name = str(node[field])
                # Clean up name (remove quotes, extensions)
                name = name.strip("'\"")
                name = name.replace('.cpy', '').replace('.COPY', '')
                return name
        
        # Try to extract from children
        if 'children' in node and node['children']:
            for child in node['children']:
                if isinstance(child, dict):
                    name = self._extract_copybook_name(child)
                    if name:
                        return name
        
        return ''
    
    def _extract_data_definitions(self, copybook_ast: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Extract data definitions from copybook AST.
        
        Returns list of data definition nodes.
        """
        definitions = []
        
        # Navigate to data division
        data_division = self._find_data_division(copybook_ast)
        
        if data_division:
            # Extract all data description entries
            self._collect_data_entries(data_division, definitions)
        
        return definitions
    
    def _find_data_division(self, ast: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Find data division in AST."""
        if isinstance(ast, dict):
            node_type = ast.get('type', '').lower()
            name = ast.get('name', '').lower()
            
            if 'data' in node_type and 'division' in node_type:
                return ast
            if 'datadivision' in node_type.replace(' ', ''):
                return ast
            
            # Recursively search children
            for key, value in ast.items():
                if isinstance(value, (dict, list)):
                    result = self._find_data_division(value)
                    if result:
                        return result
        
        elif isinstance(ast, list):
            for item in ast:
                result = self._find_data_division(item)
                if result:
                    return result
        
        return None
    
    def _collect_data_entries(
        self,
        node: Any,
        definitions: List[Dict[str, Any]]
    ):
        """Recursively collect data description entries."""
        if isinstance(node, dict):
            node_type = node.get('type', '').lower()
            
            # Check if this is a data description entry
            if any(keyword in node_type for keyword in ['datadescription', 'dataentry', 'record']):
                definitions.append(node)
            
            # Recursively process children
            for value in node.values():
                if isinstance(value, (dict, list)):
                    self._collect_data_entries(value, definitions)
        
        elif isinstance(node, list):
            for item in node:
                if isinstance(item, (dict, list)):
                    self._collect_data_entries(item, definitions)
