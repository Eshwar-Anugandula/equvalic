#!/usr/bin/env python3
"""
Transform Data Division flat structure to nested hierarchy using level numbers
Uses a stack-based approach to handle COBOL level number nesting (01, 05, 10, etc.)
"""
from typing import Dict, List, Any, Optional
from utils.system_logging import SystemLogger


def transform_data_division_to_nested(ast_dict: Dict[str, Any]) -> Dict[str, Any]:
    """
    Transform Data Division from flat structure to nested hierarchy based on level numbers
    
    COBOL level numbers:
    - 01, 77: Top-level (root of stack)
    - 02-49: Group items (can have children)
    - 66, 88: Special items (attached to previous item)
    
    Args:
        ast_dict: Flat AST dictionary
        
    Returns:
        Nested AST dictionary with Data Division properly structured
    """
    
    def find_data_division(node: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Find Data Division node in AST"""
        if not isinstance(node, dict):
            return None
        
        node_type = node.get("type", "").lower()
        if "datadivision" in node_type or node_type == "data_division":
            return node
        
        for child in node.get("children", []):
            result = find_data_division(child)
            if result:
                return result
        
        return None
    
    def get_level_number(node: Dict[str, Any]) -> Optional[int]:
        """Extract level number from data description entry"""
        # Check for levelNumber field
        level = node.get("levelNumber")
        if level is not None:
            try:
                return int(level)
            except (ValueError, TypeError):
                pass
        
        # Check in children for level_number node
        for child in node.get("children", []):
            if child.get("type", "").lower() in ["levelnumber", "level_number"]:
                level_text = child.get("text", "").strip()
                try:
                    return int(level_text)
                except (ValueError, TypeError):
                    pass
        
        # Try to extract from text (first 2 characters)
        text = node.get("text", "").strip()
        if text and len(text) >= 2:
            try:
                level = int(text[:2].strip())
                if 1 <= level <= 88:
                    return level
            except (ValueError, TypeError):
                pass
        
        return None
    
    def is_group_item(level: int) -> bool:
        """Check if level number represents a group item (can have children)"""
        return 1 <= level <= 49
    
    def is_special_item(level: int) -> bool:
        """Check if level number is special (66, 88)"""
        return level in [66, 77, 88]
    
    def nest_data_entries(entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Nest data description entries using stack-based approach
        
        Args:
            entries: Flat list of data description entries
            
        Returns:
            Nested list with proper parent-child relationships
        """
        if not entries:
            return []
        
        # Stack to track current hierarchy
        stack: List[Dict[str, Any]] = []
        result: List[Dict[str, Any]] = []
        
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            
            level = get_level_number(entry)
            if level is None:
                # No level number - add as-is
                if stack:
                    stack[-1].setdefault("children", []).append(entry)
                else:
                    result.append(entry)
                continue
            
            # Ensure entry has children list
            if "children" not in entry:
                entry["children"] = []
            
            # Handle special items (66, 88) - attach to previous item
            if is_special_item(level):
                if stack:
                    stack[-1].setdefault("children", []).append(entry)
                else:
                    result.append(entry)
                continue
            
            # Pop stack until we find appropriate parent
            # Parent must have level < current level
            while stack:
                parent_level = get_level_number(stack[-1])
                if parent_level is not None and parent_level < level:
                    # Found parent
                    break
                # Current level is same or higher - pop stack
                stack.pop()
            
            # Add to parent or root
            if stack:
                # Add as child of current parent
                stack[-1].setdefault("children", []).append(entry)
            else:
                # Top-level item (01 or 77)
                result.append(entry)
            
            # Push to stack if it's a group item (can have children)
            if is_group_item(level):
                stack.append(entry)
        
        return result
    
    def transform_data_division_node(node: Dict[str, Any]) -> Dict[str, Any]:
        """Transform Data Division node and its children"""
        if not isinstance(node, dict):
            return node
        
        result = dict(node)
        children = result.get("children", [])
        transformed_children = []
        
        # Find data description entries
        data_entries = []
        other_children = []
        
        for child in children:
            child_type = child.get("type", "").lower()
            # Check if it's a data description entry
            if any(keyword in child_type for keyword in [
                "datadescription", "data_description", "data_description_entry",
                "levelnumber", "level_number"
            ]):
                data_entries.append(child)
            else:
                other_children.append(child)
        
        # Nest data entries if found
        if data_entries:
            nested_entries = nest_data_entries(data_entries)
            transformed_children.extend(nested_entries)
        else:
            # No data entries found, transform children normally
            for child in children:
                transformed_child = transform_data_division_node(child)
                if transformed_child:
                    transformed_children.append(transformed_child)
        
        # Add other children (sections, etc.)
        for child in other_children:
            transformed_child = transform_data_division_node(child)
            if transformed_child:
                transformed_children.append(transformed_child)
        
        result["children"] = transformed_children
        return result
    
    # Find Data Division
    data_div = find_data_division(ast_dict)
    if not data_div:
        # No Data Division found, return as-is
        return ast_dict
    
    # Transform the entire AST, focusing on Data Division
    def transform_node(node: Dict[str, Any]) -> Dict[str, Any]:
        """Recursively transform AST nodes"""
        if not isinstance(node, dict):
            return node
        
        node_type = node.get("type", "").lower()
        
        # Transform Data Division
        if "datadivision" in node_type or node_type == "data_division":
            return transform_data_division_node(node)
        
        # Transform children recursively
        result = dict(node)
        children = result.get("children", [])
        transformed_children = []
        
        for child in children:
            transformed_child = transform_node(child)
            if transformed_child:
                transformed_children.append(transformed_child)
        
        result["children"] = transformed_children
        return result
    
    return transform_node(ast_dict)


def transform_data_division_from_ast_dict(ast_dict: Dict[str, Any]) -> Dict[str, Any]:
    """
    Main entry point: Transform Data Division to nested structure
    """
    try:
        return transform_data_division_to_nested(ast_dict)
    except Exception as e:
        import logging
        logger = SystemLogger("parsers.tree_sitter_cobol.transform_data_division")
        logger.warning(f"Data Division transformation failed: {e}. Returning original AST.")
        return ast_dict

