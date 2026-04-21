"""
Convert COBOL AST nodes to context format for LLM
Similar to node_to_context.py for SAS
"""
from typing import Dict, Any, List, Optional


def build_context_from_cobol_ast(ast_json: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Build context AST from COBOL AST JSON
    
    Args:
        ast_json: COBOL AST JSON from parser
        
    Returns:
        List of context blocks
    """
    if not isinstance(ast_json, dict):
        return []
    
    # Start with root node
    context_blocks = [_node_to_context(ast_json)]
    return context_blocks


def _node_to_context(node: Dict[str, Any], parent_scope: Optional[Dict] = None) -> Dict[str, Any]:
    """
    Convert COBOL AST node to context format
    
    Args:
        node: COBOL AST node
        parent_scope: Optional parent scope information
        
    Returns:
        Context block dictionary
    """
    if not isinstance(node, dict):
        return {}
    
    node_type = node.get("type", "")
    compilation_unit = node.get("compilationUnit", "unknown")
    
    # Extract line information
    line_info = _extract_line_info(node)
    start_line = line_info.get("start_line", "unknown")
    end_line = line_info.get("end_line", "unknown")
    
    # Extract attributes
    attributes = _extract_attributes(node)
    
    # Extract name
    name = _extract_name(node)
    
    # Build child contexts
    body_blocks = []
    contains_types = []
    
    children = node.get("children", [])
    if isinstance(children, list):
        for child in children:
            if isinstance(child, dict):
                child_context = _node_to_context(child, parent_scope)
                if child_context:
                    body_blocks.append(child_context)
                    child_type = child.get("type", "")
                    if child_type:
                        contains_types.append(child_type)
    
    return {
        "block_id": node.get("id", ""),
        "type": node_type,
        "name": name,
        "compilation_unit": compilation_unit,
        "start_line": start_line,
        "end_line": end_line,
        "attributes": attributes,
        "contains": contains_types,
        "body": body_blocks
    }


def _extract_line_info(node: Dict[str, Any]) -> Dict[str, Any]:
    """Extract line information from COBOL AST node"""
    min_line = None
    max_line = None
    
    def traverse(node):
        nonlocal min_line, max_line
        
        if isinstance(node, dict):
            # Check if this is a terminal node with line info
            if node.get("type") == "terminal":
                line = node.get("line")
                if line is not None:
                    if min_line is None or line < min_line:
                        min_line = line
                    if max_line is None or line > max_line:
                        max_line = line
            
            # Traverse children
            children = node.get("children", [])
            if isinstance(children, list):
                for child in children:
                    traverse(child)
    
    traverse(node)
    
    return {
        "start_line": min_line if min_line is not None else "unknown",
        "end_line": max_line if max_line is not None else "unknown"
    }


def _extract_attributes(node: Dict[str, Any]) -> Dict[str, Any]:
    """Extract relevant attributes from COBOL AST node"""
    attributes = {}
    
    # Extract common attributes
    node_type = node.get("type", "")
    
    # Extract text from terminal nodes
    if node_type == "terminal":
        attributes['text'] = node.get("text", "")
        attributes['symbol'] = node.get("symbol", "")
        attributes['symbolName'] = node.get("symbolName", "")
        attributes['line'] = node.get("line", "")
        attributes['column'] = node.get("column", "")
    
    # Extract program-specific attributes
    if node_type == "programIdParagraph":
        # Extract program name
        children = node.get("children", [])
        for child in children:
            if isinstance(child, dict) and child.get("type") == "terminal":
                text = child.get("text", "").strip()
                if text and text != "PROGRAM-ID" and text != ".":
                    attributes['program_name'] = text
    
    # Extract data description attributes
    if node_type in ["dataDescriptionEntry", "dataItem"]:
        # Extract level number
        children = node.get("children", [])
        for child in children:
            if isinstance(child, dict) and child.get("type") == "terminal":
                text = child.get("text", "").strip()
                if text.isdigit():
                    attributes['level'] = text
    
    return attributes


def _extract_name(node: Dict[str, Any]) -> str:
    """Extract name/identifier from COBOL AST node"""
    node_type = node.get("type", "")
    
    # For terminal nodes, return the text
    if node_type == "terminal":
        return node.get("text", "").strip()
    
    # For program ID paragraph
    if node_type == "programIdParagraph":
        children = node.get("children", [])
        for child in children:
            if isinstance(child, dict) and child.get("type") == "terminal":
                text = child.get("text", "").strip()
                if text and text != "PROGRAM-ID" and text != ".":
                    return text
    
    # For data description entries
    if node_type in ["dataDescriptionEntry", "dataItem"]:
        children = node.get("children", [])
        for child in children:
            if isinstance(child, dict) and child.get("type") == "terminal":
                text = child.get("text", "").strip()
                # Skip level numbers and keywords
                if text and not text.isdigit() and text not in ["01", "05", "PIC", ".", "VALUE", "PROCEDURE", "DIVISION"]:
                    if text.replace("-", "").replace("_", "").isalnum():
                        return text
    
    # For procedure names
    if node_type in ["paragraphName", "sectionName"]:
        children = node.get("children", [])
        for child in children:
            if isinstance(child, dict) and child.get("type") == "terminal":
                text = child.get("text", "").strip()
                if text and text != ".":
                    return text
    
    # Default: use type as name
    return node_type if node_type else "UNNAMED"


def build_enhanced_context_from_cobol_ast(
    ast_json: Dict[str, Any],
    script_analysis: Optional[Dict[str, Any]] = None
) -> List[Dict[str, Any]]:
    """
    Build enhanced context with script analysis information
    
    Args:
        ast_json: COBOL AST JSON
        script_analysis: Optional script-level analysis
        
    Returns:
        List of enhanced context blocks
    """
    context_blocks = build_context_from_cobol_ast(ast_json)
    
    # Enhance with script analysis if provided
    if script_analysis:
        _enhance_with_script_analysis(context_blocks, script_analysis)
    
    return context_blocks


def _enhance_with_script_analysis(
    context_blocks: List[Dict[str, Any]],
    script_analysis: Dict[str, Any]
):
    """Enhance context blocks with script analysis information"""
    # Add script analysis metadata to context blocks
    for block in context_blocks:
        if 'metadata' not in block:
            block['metadata'] = {}
        
        # Add relevant script analysis info
        if 'program_structure' in script_analysis:
            block['metadata']['program_structure'] = script_analysis['program_structure']
        
        if 'dependencies' in script_analysis:
            block['metadata']['dependencies'] = script_analysis['dependencies']

