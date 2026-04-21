"""
Extract global COBOL context from AST
Similar to extract_global_context.py for SAS
"""
from typing import Dict, Any, List


def extract_global_context_cobol(ast_json: Dict[str, Any], script_analysis: Dict[str, Any] = None) -> Dict[str, Any]:
    """
    Extract global COBOL context (COPY statements, file definitions, etc.)
    
    Args:
        ast_json: COBOL AST JSON
        script_analysis: Optional script-level analysis
        
    Returns:
        Dictionary with global context information
    """
    global_context = {
        'copy_statements': [],
        'file_definitions': [],
        'working_storage_variables': [],
        'linkage_section': [],
        'program_ids': []
    }
    
    # Extract from AST
    _extract_from_ast(ast_json, global_context)
    
    # Extract from script analysis if provided
    if script_analysis:
        _extract_from_script_analysis(script_analysis, global_context)
    
    return global_context


def _extract_from_ast(ast_json: Dict[str, Any], global_context: Dict[str, Any]):
    """Extract global context from AST"""
    def traverse(node):
        if not isinstance(node, dict):
            return
        
        node_type = node.get("type", "")
        
        # Extract PROGRAM-ID
        if node_type == "programIdParagraph":
            program_name = _extract_program_name_from_node(node)
            if program_name:
                global_context['program_ids'].append({
                    'name': program_name,
                    'type': 'PROGRAM-ID',
                    'summary': f"PROGRAM-ID {program_name}"
                })
        
        # Extract COPY statements
        if node_type == "copyStatement" or "COPY" in str(node):
            copy_info = _extract_copy_statement(node)
            if copy_info:
                global_context['copy_statements'].append(copy_info)
        
        # Extract file definitions from FILE SECTION
        if node_type == "fileSection":
            file_defs = _extract_file_definitions(node)
            global_context['file_definitions'].extend(file_defs)
        
        # Extract WORKING-STORAGE variables
        if node_type == "workingStorageSection":
            ws_vars = _extract_working_storage_variables(node)
            global_context['working_storage_variables'].extend(ws_vars)
        
        # Extract LINKAGE SECTION
        if node_type == "linkageSection":
            linkage_vars = _extract_linkage_variables(node)
            global_context['linkage_section'].extend(linkage_vars)
        
        # Recursively traverse children
        children = node.get("children", [])
        if isinstance(children, list):
            for child in children:
                traverse(child)
    
    traverse(ast_json)


def _extract_program_name_from_node(node: Dict[str, Any]) -> str:
    """Extract program name from programIdParagraph node"""
    children = node.get("children", [])
    for child in children:
        if isinstance(child, dict):
            if child.get("type") == "terminal":
                text = child.get("text", "").strip()
                if text and text != "PROGRAM-ID" and text != "." and not text.startswith("PROGRAM"):
                    return text
    return None


def _extract_copy_statement(node: Dict[str, Any]) -> Dict[str, Any]:
    """Extract COPY statement information"""
    # Look for COPY statement in children
    children = node.get("children", [])
    copy_name = None
    
    for child in children:
        if isinstance(child, dict):
            if child.get("type") == "terminal":
                text = child.get("text", "").strip()
                if text and text != "COPY" and text != ".":
                    copy_name = text
                    break
    
    if copy_name:
        return {
            'name': copy_name,
            'type': 'COPY',
            'summary': f"COPY {copy_name}"
        }
    return None


def _extract_file_definitions(node: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Extract file definitions from FILE SECTION"""
    file_defs = []
    
    def find_file_descriptions(node):
        if isinstance(node, dict):
            node_type = node.get("type", "")
            if node_type == "fileDescriptionEntry":
                file_name = _extract_file_name(node)
                if file_name:
                    file_defs.append({
                        'name': file_name,
                        'type': 'FILE',
                        'summary': f"FD {file_name}"
                    })
            
            children = node.get("children", [])
            if isinstance(children, list):
                for child in children:
                    find_file_descriptions(child)
    
    find_file_descriptions(node)
    return file_defs


def _extract_file_name(node: Dict[str, Any]) -> str:
    """Extract file name from file description entry"""
    children = node.get("children", [])
    for child in children:
        if isinstance(child, dict):
            if child.get("type") == "terminal":
                text = child.get("text", "").strip()
                if text and text != "FD" and text != ".":
                    return text
    return None


def _extract_working_storage_variables(node: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Extract WORKING-STORAGE variables"""
    variables = []
    
    def find_data_items(node):
        if isinstance(node, dict):
            node_type = node.get("type", "")
            if node_type in ["dataDescriptionEntry", "dataItem"]:
                var_name = _extract_variable_name(node)
                var_type = _extract_variable_type(node)
                if var_name:
                    variables.append({
                        'name': var_name,
                        'type': var_type,
                        'summary': f"01 {var_name} PIC {var_type}" if var_type else f"01 {var_name}"
                    })
            
            children = node.get("children", [])
            if isinstance(children, list):
                for child in children:
                    find_data_items(child)
    
    find_data_items(node)
    return variables


def _extract_linkage_variables(node: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Extract LINKAGE SECTION variables"""
    return _extract_working_storage_variables(node)  # Same structure


def _extract_variable_name(node: Dict[str, Any]) -> str:
    """Extract variable name from data description entry"""
    children = node.get("children", [])
    for child in children:
        if isinstance(child, dict):
            if child.get("type") == "terminal":
                text = child.get("text", "").strip()
                # Skip level numbers and keywords
                if text and not text.isdigit() and text not in ["01", "05", "PIC", ".", "VALUE"]:
                    # Check if it's a valid identifier
                    if text.replace("-", "").replace("_", "").isalnum():
                        return text
    return None


def _extract_variable_type(node: Dict[str, Any]) -> str:
    """Extract PIC clause from data description entry"""
    children = node.get("children", [])
    for i, child in enumerate(children):
        if isinstance(child, dict):
            if child.get("type") == "terminal":
                text = child.get("text", "").strip()
                if text == "PIC" and i + 1 < len(children):
                    # Next child should be the PIC clause
                    next_child = children[i + 1]
                    if isinstance(next_child, dict):
                        pic_text = next_child.get("text", "").strip()
                        return pic_text
    return None


def _extract_from_script_analysis(script_analysis: Dict[str, Any], global_context: Dict[str, Any]):
    """Extract global context from script-level analysis"""
    # Add any additional context from script analysis
    if 'global_symbols' in script_analysis:
        symbols = script_analysis['global_symbols']
        # Process symbols if needed
        pass


def format_global_context_for_llm(global_context: Dict[str, Any]) -> Dict[str, Any]:
    """
    Format global context into concise format for LLM
    
    Args:
        global_context: Global context dictionary
        
    Returns:
        Formatted context for LLM prompts
    """
    formatted = {
        'global_definitions': []
    }
    
    # Add PROGRAM-IDs
    for prog in global_context['program_ids']:
        formatted['global_definitions'].append(prog['summary'])
    
    # Add COPY statements
    for copy_stmt in global_context['copy_statements']:
        formatted['global_definitions'].append(copy_stmt['summary'])
    
    # Add file definitions
    for file_def in global_context['file_definitions']:
        formatted['global_definitions'].append(file_def['summary'])
    
    # Add WORKING-STORAGE variables (limit to top-level)
    for var in global_context['working_storage_variables'][:20]:  # Limit to first 20
        formatted['global_definitions'].append(var['summary'])
    
    return formatted

