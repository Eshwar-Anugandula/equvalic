#!/usr/bin/env python3
"""
Transform flat AST dictionary to nested AST by grouping IF blocks
This works on already-parsed AST JSON (not Tree-sitter nodes)
"""
import json
from typing import Dict, List, Any, Optional
from pathlib import Path
from utils.system_logging import SystemLogger

# Set up logger for debugging
logger = SystemLogger("parsers.tree_sitter_cobol.transform_ast")


def find_if_blocks_in_ast(ast_dict: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Find all IF blocks in a flat AST dictionary structure
    """
    if_blocks = []
    
    def walk_ast(node: Dict[str, Any], parent: Optional[Dict[str, Any]] = None, parent_children: Optional[List] = None, index: int = -1):
        """Walk AST to find IF blocks"""
        if not isinstance(node, dict):
            return
        
        node_type = node.get("type", "").lower()
        children = node.get("children", [])
        
        # Check if this is an if_header
        if "if_header" in node_type or node_type == "if_header":
            if_block = {
                "if_header": node,
                "condition": None,
                "body": [],
                "else_header": None,
                "else_body": [],
                "end_if": None,
                "parent": parent,
                "parent_children": parent_children,
                "index": index
            }
            
            # Find condition in children
            for child in children:
                child_type = child.get("type", "").lower()
                if "condition" in child_type or child_type not in ["if", "then", "if_header"]:
                    if_block["condition"] = child
                    break
            
            # Find body statements (siblings after if_header in parent's children)
            if parent_children and index >= 0:
                # Look for else_header and end_if in siblings
                else_idx = -1
                end_if_idx = -1
                
                for i in range(index + 1, len(parent_children)):
                    sibling = parent_children[i]
                    sibling_type = sibling.get("type", "").lower()
                    
                    if "else_header" in sibling_type or sibling_type == "else_header":
                        else_idx = i
                        if_block["else_header"] = sibling
                    elif "end_if" in sibling_type or sibling_type == "end_if":
                        end_if_idx = i
                        if_block["end_if"] = sibling
                        break
                
                # Collect body statements between if_header and else_header/end_if
                end_idx = else_idx if else_idx >= 0 else end_if_idx
                if end_idx < 0:
                    end_idx = len(parent_children)
                
                # Iterate through all siblings between if_header and else_header/end_if
                for i in range(index + 1, end_idx):
                    sibling = parent_children[i]
                    if not isinstance(sibling, dict):
                        continue
                    
                    sibling_type = sibling.get("type", "").lower()
                    
                    # Skip structural markers (these are handled separately)
                    if sibling_type in ["if_header", "else_header", "end_if", "end_perform", "end_evaluate"]:
                        continue
                    
                    # Include all statement types and nested structures
                    # This captures: moveStatement, computeStatement, performStatement, etc.
                    # Also include nested IF statements and other control structures
                    is_statement = any(stmt in sibling_type for stmt in [
                        "statement", "call", "perform", "move", "compute", 
                        "add", "subtract", "multiply", "divide", 
                        "display", "accept", "evaluate", "read", "write",
                        "open", "close", "delete", "rewrite", "start"
                    ])
                    
                    # Check for nested IF statements
                    is_nested_if = "if_header" in sibling_type
                    
                    # CRITICAL: Add ALL statements to body array - be very permissive
                    # Include any node that looks like a statement or nested IF
                    if (is_statement or 
                        sibling_type.endswith("statement") or 
                        sibling_type.endswith("statementcallproc") or 
                        is_nested_if or
                        "statement" in sibling_type):
                        # Explicitly append to body array
                        if_block["body"].append(sibling)
                        logger.debug(f"Captured body statement: {sibling_type} at line {sibling.get('startLine')}")
                
                # CRITICAL: Collect else body - explicitly move ALL siblings between else_header and end_if
                if else_idx >= 0 and end_if_idx >= 0:
                    for i in range(else_idx + 1, end_if_idx):
                        sibling = parent_children[i]
                        if not isinstance(sibling, dict):
                            continue
                        
                        sibling_type = sibling.get("type", "").lower()
                        
                        # Skip structural markers
                        if sibling_type in ["if_header", "else_header", "end_if"]:
                            continue
                        
                        # Include ALL statement types - be very permissive
                        is_statement = (
                            any(stmt in sibling_type for stmt in [
                                "statement", "call", "perform", "move", "compute", 
                                "add", "subtract", "multiply", "divide", 
                                "display", "accept", "evaluate", "read", "write",
                                "open", "close", "delete", "rewrite", "start"
                            ]) or
                            sibling_type.endswith("statement") or
                            sibling_type.endswith("statementcallproc") or
                            "statement" in sibling_type
                        )
                        
                        is_nested_if = "if_header" in sibling_type
                        
                        if is_statement or is_nested_if:
                            # Explicitly add to else_body array
                            if_block["else_body"].append(sibling)
            
            if_blocks.append(if_block)
        
        # Recurse into children
        for i, child in enumerate(children):
            walk_ast(child, node, children, i)
    
    walk_ast(ast_dict)
    return if_blocks


def transform_ast_to_nested(ast_dict: Dict[str, Any]) -> Dict[str, Any]:
    """
    Transform flat AST dictionary to nested AST by grouping IF blocks
    """
    # Find all IF blocks
    if_blocks = find_if_blocks_in_ast(ast_dict)
    
    if not if_blocks:
        # No IF blocks to transform
        return ast_dict
    
    # Create a set of nodes to skip (body statements, else_header, end_if that are part of IF blocks)
    nodes_to_skip = set()
    for block in if_blocks:
        # Skip all body statements
        for body_stmt in block.get("body", []):
            key = f"{body_stmt.get('startLine', 0)}_{body_stmt.get('startColumn', 0)}_{body_stmt.get('type', '')}"
            nodes_to_skip.add(key)
        # Skip else body statements
        for else_stmt in block.get("else_body", []):
            key = f"{else_stmt.get('startLine', 0)}_{else_stmt.get('startColumn', 0)}_{else_stmt.get('type', '')}"
            nodes_to_skip.add(key)
        # Skip else_header and end_if
        if block.get("else_header"):
            else_node = block["else_header"]
            key = f"{else_node.get('startLine', 0)}_{else_node.get('startColumn', 0)}_{else_node.get('type', '')}"
            nodes_to_skip.add(key)
        if block.get("end_if"):
            end_node = block["end_if"]
            key = f"{end_node.get('startLine', 0)}_{end_node.get('startColumn', 0)}_{end_node.get('type', '')}"
            nodes_to_skip.add(key)
    
    def transform_node(node: Dict[str, Any], parent_children: Optional[List] = None, index: int = -1) -> Optional[Dict[str, Any]]:
        """Recursively transform nodes"""
        if not isinstance(node, dict):
            return node
        
        node_type = node.get("type", "").lower()
        
        # Check if this is an if_header that we need to transform
        if_block = None
        for block in if_blocks:
            if_block_node = block.get("if_header")
            if_block_start_line = if_block_node.get("startLine")
            if_block_start_col = if_block_node.get("startColumn")
            if_block_type = if_block_node.get("type")
            
            node_start_line = node.get("startLine")
            node_start_col = node.get("startColumn")
            node_type_full = node.get("type")
            
            # Match by position and type
            if (if_block_start_line == node_start_line and
                if_block_start_col == node_start_col and
                if_block_type == node_type_full):
                if_block = block
                break
        
        if if_block:
            # Build nested IF statement
            if_stmt = {
                "type": "ifStatement",
                "startLine": node.get("startLine", 1),
                "startColumn": node.get("startColumn", 1),
                "endLine": if_block.get("end_if", {}).get("endLine", node.get("endLine", 1)) if if_block.get("end_if") else node.get("endLine", 1),
                "endColumn": if_block.get("end_if", {}).get("endColumn", node.get("endColumn", 1)) if if_block.get("end_if") else node.get("endColumn", 1),
                "startIndex": node.get("startIndex", 0),
                "endIndex": if_block.get("end_if", {}).get("endIndex", node.get("endIndex", 0)) if if_block.get("end_if") else node.get("endIndex", 0),
                "text": node.get("text", ""),
                "children": []
            }
            
            # Add condition
            if if_block.get("condition"):
                if_stmt["condition"] = if_block["condition"]
                if_stmt["children"].append(if_block["condition"])
            
            # Add body statements as children
            # CRITICAL: Explicitly move ALL sibling nodes between if_header and else/end_if into children
            body_statements = if_block.get("body", [])
            logger.debug(f"IF block at line {node.get('startLine')} has {len(body_statements)} body statements to add")
            
            # Ensure we iterate over ALL body statements and add them explicitly to children array
            for idx, body_stmt in enumerate(body_statements):
                if not isinstance(body_stmt, dict):
                    logger.warning(f"Skipping non-dict body statement at index {idx}")
                    continue
                
                # Create a deep copy to avoid modifying the original
                body_copy = dict(body_stmt)
                
                # Recursively transform nested children (for nested IF statements)
                if body_copy.get("children"):
                    transformed_children = []
                    for child in body_copy["children"]:
                        transformed_child = transform_node(child)
                        if transformed_child:
                            transformed_children.append(transformed_child)
                    body_copy["children"] = transformed_children
                
                # CRITICAL: Explicitly append to ifStatement children array
                # This ensures body statements are moved from siblings to children
                if_stmt["children"].append(body_copy)
                logger.debug(f"Added {body_copy.get('type')} to ifStatement children at line {body_copy.get('startLine')}")
            
            # Verify body statements were added
            if len(body_statements) > 0 and len(if_stmt["children"]) == 0:
                logger.warning(f"WARNING: {len(body_statements)} body statements captured but none added to children!")
            elif len(body_statements) > 0:
                logger.debug(f"Successfully added {len([c for c in if_stmt['children'] if c.get('type') != 'condition'])} body statements to ifStatement")
            
            # Add else header and else body if present
            if if_block.get("else_header"):
                if_stmt["else_header"] = if_block["else_header"]
                # CRITICAL: Explicitly move ALL sibling nodes between else_header and end_if into children
                else_statements = if_block.get("else_body", [])
                logger.debug(f"IF block has {len(else_statements)} else body statements to add")
                
                # Ensure we iterate over ALL else body statements and add them explicitly
                for idx, else_stmt in enumerate(else_statements):
                    if not isinstance(else_stmt, dict):
                        logger.warning(f"Skipping non-dict else statement at index {idx}")
                        continue
                    
                    # Create a deep copy to avoid modifying the original
                    else_copy = dict(else_stmt)
                    
                    # Recursively transform nested children (for nested IF statements)
                    if else_copy.get("children"):
                        transformed_children = []
                        for child in else_copy["children"]:
                            transformed_child = transform_node(child)
                            if transformed_child:
                                transformed_children.append(transformed_child)
                        else_copy["children"] = transformed_children
                    
                    # CRITICAL: Explicitly append to ifStatement children array
                    # This ensures else body statements are moved from siblings to children
                    if_stmt["children"].append(else_copy)
                    logger.debug(f"Added {else_copy.get('type')} to ifStatement else_body at line {else_copy.get('startLine')}")
                
                # Verify else body statements were added
                if len(else_statements) > 0:
                    logger.debug(f"Successfully added {len(else_statements)} else body statements to ifStatement")
            
            # Add end_if marker
            if if_block.get("end_if"):
                if_stmt["end_if"] = if_block["end_if"]
            
            return if_stmt
        
        # Check if this node should be skipped (else_header or end_if that's part of an IF block)
        node_key = f"{node.get('startLine', 0)}_{node.get('startColumn', 0)}_{node.get('type', '')}"
        if node_key in nodes_to_skip:
            return None
        
        # Transform this node normally
        result = dict(node)
        children = result.get("children", [])
        transformed_children = []
        
        for i, child in enumerate(children):
            transformed_child = transform_node(child, children, i)
            if transformed_child:
                transformed_children.append(transformed_child)
        
        result["children"] = transformed_children
        return result
    
    return transform_node(ast_dict)


def transform_if_blocks_from_ast_dict(ast_dict: Dict[str, Any]) -> Dict[str, Any]:
    """
    Main entry point: Transform flat AST dictionary to nested AST
    """
    try:
        return transform_ast_to_nested(ast_dict)
    except Exception as e:
        import logging
        logger = SystemLogger("parsers.tree_sitter_cobol.transform_ast")
        logger.warning(f"IF block transformation failed: {e}. Returning original AST.")
        return ast_dict

