"""
ANTLR AST Normalizer
Converts ANTLR AST format to match tree-sitter AST format for IR builder compatibility
"""
from typing import Dict, Any, List, Optional
from utils.system_logging import SystemLogger

logger = SystemLogger("parsers.antlr_ast_normalizer")


class AntlrAstNormalizer:
    """
    Normalizes ANTLR AST to match tree-sitter AST format
    
    Key transformations:
    1. Convert snake_case node types to camelCase
    2. Remove terminal nodes (empty nodes)
    3. Flatten unnecessary wrapper nodes
    4. Normalize structure to match tree-sitter
    """
    
    def __init__(self):
        """Initialize normalizer with node type mappings"""
        # Map ANTLR snake_case to tree-sitter camelCase
        self.node_type_map = {
            # Root and program structure
            'start_rule': 'sourceUnit',
            'compilation_unit': 'compilationUnit',
            'program_unit': 'programUnit',
            
            # Divisions
            'identification_division': 'identificationDivision',
            'environment_division': 'environmentDivision',
            'data_division': 'dataDivision',
            'procedure_division': 'procedureDivision',
            
            # Identification Division
            'program_id_paragraph': 'programIdParagraph',
            'program_name': 'programName',
            
            # Environment Division
            'environment_division_body': 'environmentDivisionBody',
            'configuration_section': 'configurationSection',
            'input_output_section': 'inputOutputSection',
            'file_control_paragraph': 'fileControlParagraph',
            'file_control_entry': 'fileControlEntry',
            'select_clause': 'selectClause',
            'assign_clause': 'assignClause',
            'organization_clause': 'organizationClause',
            'access_mode_clause': 'accessModeClause',
            'file_status_clause': 'fileStatusClause',
            
            # Data Division
            'file_section': 'fileSection',
            'working_storage_section': 'workingStorageSection',
            'linkage_section': 'linkageSection',
            'local_storage_section': 'localStorageSection',
            
            # Data Description
            'data_description_entry': 'dataDescriptionEntry',
            'data_description_entry_format1': 'dataDescriptionEntryFormat1',
            'data_description_entry_format2': 'dataDescriptionEntryFormat2',
            'data_description_entry_format3': 'dataDescriptionEntryFormat3',
            'level_number': 'levelNumber',
            'data_name': 'dataName',
            'entry_name': 'dataName',  # ANTLR uses entry_name
            
            # Data Clauses
            'data_picture_clause': 'dataPictureClause',
            'picture_clause': 'dataPictureClause',
            'data_value_clause': 'dataValueClause',
            'value_clause': 'dataValueClause',
            'occurs_clause': 'occursClause',
            'redefines_clause': 'redefinesClause',
            'usage_clause': 'usageClause',
            'sign_clause': 'signClause',
            'justified_clause': 'justifiedClause',
            'blank_when_zero_clause': 'blankWhenZeroClause',
            
            # Procedure Division
            'procedure_division_body': 'procedureDivisionBody',
            'procedure_section': 'procedureSection',
            'paragraph': 'paragraph',
            'paragraph_name': 'paragraphName',
            'section': 'section',
            'section_name': 'sectionName',
            'sentence': 'sentence',
            
            # Statements
            'statement': 'statement',
            'move_statement': 'moveStatement',
            'move_to_statement': 'moveToStatement',
            'add_statement': 'addStatement',
            'subtract_statement': 'subtractStatement',
            'multiply_statement': 'multiplyStatement',
            'divide_statement': 'divideStatement',
            'compute_statement': 'computeStatement',
            'if_statement': 'ifStatement',
            'if_then': 'ifThen',
            'if_else': 'ifElse',
            'evaluate_statement': 'evaluateStatement',
            'perform_statement': 'performStatement',
            'perform_procedure_statement': 'performProcedureStatement',
            'perform_inline_statement': 'performInlineStatement',
            'call_statement': 'callStatement',
            'display_statement': 'displayStatement',
            'accept_statement': 'acceptStatement',
            'open_statement': 'openStatement',
            'close_statement': 'closeStatement',
            'read_statement': 'readStatement',
            'write_statement': 'writeStatement',
            'rewrite_statement': 'rewriteStatement',
            'delete_statement': 'deleteStatement',
            'start_statement': 'startStatement',
            'stop_statement': 'stopStatement',
            'exit_statement': 'exitStatement',
            'goback_statement': 'gobackStatement',
            'go_to_statement': 'goToStatement',
            'continue_statement': 'continueStatement',
            'search_statement': 'searchStatement',
            'set_statement': 'setStatement',
            'initialize_statement': 'initializeStatement',
            'inspect_statement': 'inspectStatement',
            'string_statement': 'stringStatement',
            'unstring_statement': 'unstringStatement',
            
            # Expressions and Conditions
            'condition': 'condition',
            'relation_condition': 'relationCondition',
            'class_condition': 'classCondition',
            'condition_name_condition': 'conditionNameCondition',
            'arithmetic_expression': 'arithmeticExpression',
            'identifier': 'identifier',
            'qualified_data_name': 'qualifiedDataName',
            'qualified_word': 'qualifiedWord',
            'literal': 'literal',
            'numeric_literal': 'numericLiteral',
            'alphanumeric_literal': 'alphanumericLiteral',
            'figurative_constant': 'figurativeConstant',
            
            # Operators
            'arithmetic_operator': 'arithmeticOperator',
            'relational_operator': 'relationalOperator',
            
            # Common elements
            'cobol_word': 'cobolWord',
            'integer': 'integer',
            'number': 'number',
            'word': 'word',
            
            # File operations
            'file_name': 'fileName',
            'record_name': 'recordName',
            
            # Special
            'filler': 'filler',
            'terminal_node_impl': 'terminalNode',  # Will be filtered out
        }
    
    def normalize(self, ast: Dict[str, Any]) -> Dict[str, Any]:
        """
        Normalize ANTLR AST to tree-sitter format
        
        Args:
            ast: ANTLR AST dictionary
            
        Returns:
            Normalized AST dictionary compatible with tree-sitter format
        """
        logger.info("🔄 Normalizing ANTLR AST to tree-sitter format...")
        
        # Step 1: Remove terminal nodes and normalize types
        normalized = self._normalize_node(ast)
        
        # Step 2: Flatten structure (remove extra wrappers)
        normalized = self._flatten_structure(normalized)
        
        # Step 3: Clean up empty nodes
        normalized = self._cleanup_empty_nodes(normalized)
        
        logger.info("✅ AST normalization complete")
        
        return normalized
    
    def _normalize_node(self, node: Dict[str, Any]) -> Dict[str, Any]:
        """
        Recursively normalize a single node
        
        Args:
            node: AST node dictionary
            
        Returns:
            Normalized node dictionary
        """
        if not isinstance(node, dict):
            return node
        
        # Get node type
        node_type = node.get('type', '')
        
        # Skip terminal nodes (empty nodes)
        if node_type == 'terminal_node_impl':
            return None
        
        # Normalize node type
        normalized_type = self._normalize_type(node_type)
        
        # Create normalized node
        normalized = {
            'type': normalized_type,
            'startLine': node.get('startLine', 0),
            'startColumn': node.get('startColumn', 0),
            'endLine': node.get('endLine', 0),
            'endColumn': node.get('endColumn', 0),
            'text': node.get('text', '')
        }
        
        # Add optional fields if present
        if 'startIndex' in node:
            normalized['startIndex'] = node['startIndex']
        if 'endIndex' in node:
            normalized['endIndex'] = node['endIndex']
        
        # Recursively normalize children
        if 'children' in node:
            normalized_children = []
            for child in node['children']:
                normalized_child = self._normalize_node(child)
                if normalized_child is not None:  # Skip None (terminal nodes)
                    normalized_children.append(normalized_child)
            
            if normalized_children:  # Only add if not empty
                normalized['children'] = normalized_children
        
        return normalized
    
    def _normalize_type(self, node_type: str) -> str:
        """
        Normalize node type from ANTLR format to tree-sitter format
        
        Args:
            node_type: ANTLR node type (snake_case)
            
        Returns:
            Normalized node type (camelCase)
        """
        # Check if we have a direct mapping
        if node_type in self.node_type_map:
            return self.node_type_map[node_type]
        
        # If no mapping, convert snake_case to camelCase
        return self._snake_to_camel(node_type)
    
    def _snake_to_camel(self, snake_str: str) -> str:
        """
        Convert snake_case to camelCase
        
        Args:
            snake_str: String in snake_case
            
        Returns:
            String in camelCase
        """
        components = snake_str.split('_')
        # Keep first component lowercase, capitalize rest
        return components[0] + ''.join(x.title() for x in components[1:])
    
    def _flatten_structure(self, node: Dict[str, Any]) -> Dict[str, Any]:
        """
        Flatten unnecessary wrapper nodes
        
        ANTLR structure: start_rule → compilation_unit → program_unit
        Tree-sitter structure: source_unit (which is program_unit)
        
        Args:
            node: Normalized AST node
            
        Returns:
            Flattened AST node
        """
        if not isinstance(node, dict):
            return node
        
        node_type = node.get('type', '')
        
        # If this is start_rule or compilationUnit with single child, unwrap it
        if node_type in ['startRule', 'sourceUnit', 'compilationUnit']:
            children = node.get('children', [])
            
            # Filter out EOF and other non-program nodes
            program_children = [
                c for c in children 
                if c.get('type') not in ['EOF', 'terminalNode', '']
            ]
            
            # If only one child and it's a program_unit, return it directly
            if len(program_children) == 1 and program_children[0].get('type') == 'programUnit':
                return self._flatten_structure(program_children[0])
            
            # If we have a compilationUnit child, unwrap it
            for child in program_children:
                if child.get('type') == 'compilationUnit':
                    return self._flatten_structure(child)
        
        # Recursively flatten children
        if 'children' in node:
            node['children'] = [
                self._flatten_structure(child) 
                for child in node['children']
            ]
        
        return node
    
    def _cleanup_empty_nodes(self, node: Dict[str, Any]) -> Dict[str, Any]:
        """
        Remove nodes with no meaningful content
        
        Args:
            node: AST node
            
        Returns:
            Cleaned AST node
        """
        if not isinstance(node, dict):
            return node
        
        # Recursively clean children first
        if 'children' in node:
            cleaned_children = []
            for child in node['children']:
                cleaned_child = self._cleanup_empty_nodes(child)
                
                # Keep node if it has:
                # 1. Non-empty text, OR
                # 2. Children, OR
                # 3. Is a structural node (division, section, etc.)
                if cleaned_child:
                    text = cleaned_child.get('text', '').strip()
                    has_children = 'children' in cleaned_child and cleaned_child['children']
                    is_structural = self._is_structural_node(cleaned_child.get('type', ''))
                    
                    if text or has_children or is_structural:
                        cleaned_children.append(cleaned_child)
            
            if cleaned_children:
                node['children'] = cleaned_children
            else:
                # Remove empty children array
                node.pop('children', None)
        
        return node
    
    def _is_structural_node(self, node_type: str) -> bool:
        """
        Check if node is a structural node that should be kept even if empty
        
        Args:
            node_type: Node type
            
        Returns:
            True if structural node
        """
        structural_types = {
            'programUnit',
            'identificationDivision',
            'environmentDivision',
            'dataDivision',
            'procedureDivision',
            'fileSection',
            'workingStorageSection',
            'linkageSection',
            'localStorageSection',
            'procedureDivisionBody',
            'paragraph',
            'section',
        }
        return node_type in structural_types


def normalize_antlr_ast(ast: Dict[str, Any]) -> Dict[str, Any]:
    """
    Convenience function to normalize ANTLR AST
    
    Args:
        ast: ANTLR AST dictionary
        
    Returns:
        Normalized AST dictionary
    """
    normalizer = AntlrAstNormalizer()
    return normalizer.normalize(ast)
