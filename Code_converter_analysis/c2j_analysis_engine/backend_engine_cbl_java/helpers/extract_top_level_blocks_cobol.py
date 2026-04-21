"""
Extract top-level COBOL blocks from AST
Similar to extract_top_level_blocks.py for SAS
"""
from typing import List, Dict, Any


def extract_top_level_blocks_cobol(ast_json: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Extract top-level COBOL constructs from AST
    
    Args:
        ast_json: COBOL AST JSON from Java parser
        
    Returns:
        List of top-level blocks with structure and full AST in body
    """
    if not isinstance(ast_json, dict):
        return []

    blocks = []
    
    # COBOL AST structure from ProLeap parser
    # Root is "startRule" with "children" containing "compilationUnit"
    # Inside "compilationUnit" there's "programUnit"
    root_type = ast_json.get("type", "")
    
    if root_type != "startRule":
        return []
    
    children = ast_json.get("children", [])
    
    # Find compilation units (COBOL programs)
    block_id = 1
    for child in children:
        if not isinstance(child, dict):
            continue
            
        child_type = child.get("type", "")
        
        # Look for compilationUnit (first level)
        if child_type == "compilationUnit":
            # Inside compilationUnit, look for programUnit
            compilation_children = child.get("children", [])
            for program_child in compilation_children:
                if not isinstance(program_child, dict):
                    continue
                
                program_type = program_child.get("type", "")
                
                # Found a programUnit - this is what we want
                if program_type == "programUnit":
                    # Extract location info from AST
                    line_info = _extract_line_info(program_child)
                    start_line = line_info.get("start_line", "unknown")
                    end_line = line_info.get("end_line", "unknown")
                    
                    # Extract program name
                    name = _extract_program_name(program_child)
                    
                    # Find what this block contains
                    contains = _extract_contains(program_child)
                    
                    # Create block structure with full original AST in body
                    block = {
                        "block_id": block_id,
                        "type": program_type,
                        "name": name,
                        "start_line": start_line,
                        "end_line": end_line,
                        "contains": contains,
                        "body": program_child  # Full original AST node
                    }
                    
                    blocks.append(block)
                    block_id += 1
        
        # Also check if child is directly a programUnit (fallback)
        elif child_type == "programUnit":
            # Extract location info from AST
            line_info = _extract_line_info(child)
            start_line = line_info.get("start_line", "unknown")
            end_line = line_info.get("end_line", "unknown")
            
            # Extract program name
            name = _extract_program_name(child)
            
            # Find what this block contains
            contains = _extract_contains(child)
            
            # Create block structure with full original AST in body
            block = {
                "block_id": block_id,
                "type": child_type,
                "name": name,
                "start_line": start_line,
                "end_line": end_line,
                "contains": contains,
                "body": child  # Full original AST node
            }
            
            blocks.append(block)
            block_id += 1
    
    return blocks


def _extract_line_info(node: Dict[str, Any]) -> Dict[str, Any]:
    """Extract line information from COBOL AST node"""
    # COBOL AST has line/column info in terminal nodes
    # We need to traverse to find min/max lines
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


def _extract_program_name(node: Dict[str, Any]) -> str:
    """Extract COBOL program name from AST node"""
    # Look for PROGRAM-ID in identificationDivision
    def find_program_id(node):
        if isinstance(node, dict):
            node_type = node.get("type", "")
            
            # Check for programIdParagraph
            if node_type == "programIdParagraph":
                children = node.get("children", [])
                # Look for programName node
                for child in children:
                    if isinstance(child, dict) and child.get("type") == "programName":
                        # Inside programName, look for cobolWord -> terminal with IDENTIFIER
                        program_name_children = child.get("children", [])
                        for name_child in program_name_children:
                            if isinstance(name_child, dict) and name_child.get("type") == "cobolWord":
                                cobol_word_children = name_child.get("children", [])
                                for terminal in cobol_word_children:
                                    if isinstance(terminal, dict) and terminal.get("type") == "terminal":
                                        symbol_name = terminal.get("symbolName", "")
                                        if symbol_name == "IDENTIFIER":
                                            text = terminal.get("text", "").strip()
                                            if text:
                                                return text
            
            # Recursively search children
            children = node.get("children", [])
            if isinstance(children, list):
                for child in children:
                    result = find_program_id(child)
                    if result:
                        return result
        
        return None
    
    program_name = find_program_id(node)
    return program_name if program_name else "UNNAMED"


def _extract_contains(node: Dict[str, Any]) -> List[str]:
    """Extract list of construct types contained in this node"""
    contains = []
    
    def collect_types(node, depth=0):
        if depth > 3:  # Limit depth to avoid too much recursion
            return
        
        if isinstance(node, dict):
            node_type = node.get("type")
            if node_type and node_type not in ["terminal", "startRule"]:
                if node_type not in contains:
                    contains.append(node_type)
            
            children = node.get("children", [])
            if isinstance(children, list):
                for child in children:
                    collect_types(child, depth + 1)
    
    collect_types(node)
    return contains

