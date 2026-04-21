#!/usr/bin/env python3
"""
Transform flat COBOL CST to nested AST using Tree-sitter queries
Handles IF statements by grouping body statements as children
"""
import json
import sys
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
from tree_sitter import Language, Parser, Node, Query

# Try to load the COBOL language
def load_cobol_language():
    """Load Tree-sitter COBOL language"""
    import os
    # Common paths for the compiled language library
    possible_paths = []
    
    # Check environment variable first
    env_lib = os.getenv("COBOL_TS_LIB")
    if env_lib:
        possible_paths.append(Path(env_lib))
    
    # Add default paths
    here = Path(__file__).parent
    possible_paths.extend([
        Path("build/cobol.so"),
        here / "build" / "cobol.so",
        here / "tree-sitter-cobol.so",
        here.parent.parent / "build" / "cobol.so",
    ])
    
    for lib_path in possible_paths:
        if lib_path.exists():
            try:
                # Try different language names
                lang_names = ['COBOL', 'cobol', 'tree_sitter_cobol', 'tree-sitter-cobol']
                env_lang = os.getenv("COBOL_TS_LANG")
                if env_lang:
                    lang_names.insert(0, env_lang)
                
                for lang_name in lang_names:
                    try:
                        return Language(str(lib_path), lang_name)
                    except:
                        continue
            except Exception as e:
                continue
    
    # Return None if not found (caller should handle)
    return None


def node_to_dict(node: Node, source_bytes: bytes) -> Dict[str, Any]:
    """Convert tree-sitter node to dictionary with text"""
    return {
        "type": node.type,
        "startLine": node.start_point[0] + 1,
        "startColumn": node.start_point[1] + 1,
        "endLine": node.end_point[0] + 1,
        "endColumn": node.end_point[1] + 1,
        "startIndex": node.start_byte,
        "endIndex": node.end_byte,
        "text": source_bytes[node.start_byte:node.end_byte].decode("utf-8", errors="replace"),
        "children": []
    }


def find_nodes_between(
    root: Node,
    start_node: Node,
    end_node: Optional[Node],
    source_bytes: bytes
) -> List[Dict[str, Any]]:
    """
    Find all statement nodes between start_node and end_node (exclusive).
    These are siblings in the flat CST structure.
    """
    body_nodes = []
    current = start_node
    
    # Walk through siblings until we hit end_node
    while current:
        # Move to next sibling
        if current.next_sibling:
            current = current.next_sibling
        else:
            # No more siblings, try to find parent's next sibling
            parent = current.parent
            if parent and parent.next_sibling:
                current = parent.next_sibling
            else:
                break
        
        # Check if we've reached the end marker
        if end_node and current.id == end_node.id:
            break
        
        # Check if this is an else_header (also stops body collection)
        if current.type == "else_header":
            break
        
        # Check if this is an end_if (stops body collection)
        if current.type == "end_if":
            break
        
        # Collect statement nodes (exclude structural markers)
        if current.type not in ["if_header", "else_header", "end_if", "end_perform", "end_evaluate"]:
            # Only include actual statement types
            statement_types = [
                "performstatementcallproc",
                "moveStatement",
                "computeStatement",
                "addStatement",
                "subtractStatement",
                "multiplyStatement",
                "divideStatement",
                "displayStatement",
                "acceptStatement",
                "evaluateStatement",
                "if_statement",  # Nested IF
            ]
            
            if current.type in statement_types or any(
                stmt_type in current.type.lower() for stmt_type in ["statement", "call", "perform"]
            ):
                body_nodes.append(node_to_dict(current, source_bytes))
    
    return body_nodes


def transform_if_blocks_with_query(
    tree: Node,
    source_bytes: bytes,
    query: Query
) -> Dict[str, Any]:
    """
    Use Tree-sitter query to find IF blocks and transform them to nested structure
    """
    # Execute query
    captures = query.captures(tree.root_node)
    
    # Group captures by IF block
    if_blocks = {}
    current_if_id = None
    
    for node, capture_name in captures:
        if capture_name == "if_header":
            # Start of new IF block
            current_if_id = node.id
            if_blocks[current_if_id] = {
                "if_header": node,
                "condition": None,
                "body": [],
                "else_header": None,
                "else_body": [],
                "end_if": None
            }
        elif capture_name == "condition" and current_if_id:
            if_blocks[current_if_id]["condition"] = node
        elif capture_name == "body" and current_if_id:
            if_blocks[current_if_id]["body"].append(node)
        elif capture_name == "else_header" and current_if_id:
            if_blocks[current_if_id]["else_header"] = node
        elif capture_name == "else_body" and current_if_id:
            if_blocks[current_if_id]["else_body"].append(node)
        elif capture_name == "end_if" and current_if_id:
            if_blocks[current_if_id]["end_if"] = node
    
    return if_blocks


def transform_if_blocks_manual(
    root: Node,
    source_bytes: bytes
) -> List[Dict[str, Any]]:
    """
    Manually find IF blocks by walking the tree and grouping siblings
    """
    if_blocks = []
    
    def walk_tree(node: Node):
        if node.type == "if_header":
            # Found an IF statement start
            if_block = {
                "type": "ifStatement",
                "if_header": node_to_dict(node, source_bytes),
                "condition": None,
                "body": [],
                "else_body": [],
                "end_if": None
            }
            
            # Find condition (usually first child or in if_header)
            for child in node.children:
                if child.type not in ["if", "IF", "then", "THEN"]:
                    # This is likely the condition
                    if_block["condition"] = node_to_dict(child, source_bytes)
                    break
            
            # Find body statements (siblings after if_header)
            else_header = None
            end_if = None
            
            # Look for else_header and end_if in siblings
            current = node
            while current:
                if current.next_sibling:
                    next_sib = current.next_sibling
                    if next_sib.type == "else_header":
                        else_header = next_sib
                    elif next_sib.type == "end_if":
                        end_if = next_sib
                        break
                    current = next_sib
                else:
                    # Check parent's siblings
                    if current.parent and current.parent.next_sibling:
                        current = current.parent.next_sibling
                    else:
                        break
            
            # Collect body statements between if_header and else_header/end_if
            body_nodes, found_end = find_sibling_statements(
                node,
                ["else_header", "end_if"],
                source_bytes
            )
            if_block["body"] = body_nodes
            
            # Update else_header and end_if if found
            if found_end and found_end.type == "else_header":
                else_header = found_end
                if_block["else_header"] = node_to_dict(else_header, source_bytes)
                
                # Collect else body statements
                else_body_nodes, found_end_if = find_sibling_statements(
                    else_header,
                    ["end_if"],
                    source_bytes
                )
                if_block["else_body"] = else_body_nodes
                
                if found_end_if:
                    end_if = found_end_if
                    if_block["end_if"] = node_to_dict(end_if, source_bytes)
            elif found_end and found_end.type == "end_if":
                end_if = found_end
                if_block["end_if"] = node_to_dict(end_if, source_bytes)
            
            if_blocks.append(if_block)
        
        # Recurse into children
        for child in node.children:
            walk_tree(child)
    
    walk_tree(root)
    return if_blocks


def build_nested_ast(
    root: Node,
    source_bytes: bytes,
    if_blocks: List[Dict[str, Any]]
) -> Dict[str, Any]:
    """
    Build nested AST by replacing flat IF structures with nested ones
    """
    # Create a mapping of if_header nodes to their transformed blocks
    if_block_map = {}
    for block in if_blocks:
        if_header_node = block["if_header"]
        if isinstance(if_header_node, dict):
            # Already converted, need to find original node
            continue
        if_block_map[if_header_node.id] = block
    
    def transform_node(node: Node) -> Optional[Dict[str, Any]]:
        """Recursively transform nodes, replacing IF blocks"""
        # Check if this is an if_header that we've transformed
        node_id = node.id if hasattr(node, 'id') else None
        if node_id and node_id in if_block_map:
            # Return the transformed IF block
            transformed_block = if_block_map[node_id]
            # Ensure it's a proper dict structure
            if isinstance(transformed_block, dict):
                # Build the nested IF statement structure
                if_stmt = {
                    "type": "ifStatement",
                    "startLine": transformed_block.get("if_header", {}).get("startLine", node.start_point[0] + 1),
                    "startColumn": transformed_block.get("if_header", {}).get("startColumn", node.start_point[1] + 1),
                    "endLine": transformed_block.get("end_if", {}).get("endLine", node.end_point[0] + 1) if transformed_block.get("end_if") else node.end_point[0] + 1,
                    "endColumn": transformed_block.get("end_if", {}).get("endColumn", node.end_point[1] + 1) if transformed_block.get("end_if") else node.end_point[1] + 1,
                    "startIndex": node.start_byte,
                    "endIndex": node.end_byte,
                    "text": source_bytes[node.start_byte:node.end_byte].decode("utf-8", errors="replace"),
                    "children": []
                }
                
                # Add condition
                if transformed_block.get("condition"):
                    if_stmt["condition"] = transformed_block["condition"]
                    if_stmt["children"].append(transformed_block["condition"])
                
                # Add body statements as children
                for body_stmt in transformed_block.get("body", []):
                    if_stmt["children"].append(body_stmt)
                
                # Add else header and else body if present
                if transformed_block.get("else_header"):
                    if_stmt["else_header"] = transformed_block["else_header"]
                    for else_stmt in transformed_block.get("else_body", []):
                        if_stmt["children"].append(else_stmt)
                
                # Add end_if marker
                if transformed_block.get("end_if"):
                    if_stmt["end_if"] = transformed_block["end_if"]
                
                return if_stmt
        
        # Skip else_header and end_if nodes (they're now part of IF blocks)
        if node.type in ["else_header", "end_if"]:
            return None
        
        # Convert this node
        result = node_to_dict(node, source_bytes)
        
        # Transform children
        for child in node.children:
            # Skip if this child is part of an IF block we've already handled
            child_id = child.id if hasattr(child, 'id') else None
            if child_id and child_id in if_block_map:
                # This child is an if_header that was transformed
                transformed_child = transform_node(child)
                if transformed_child:
                    result["children"].append(transformed_child)
                continue
            
            # Skip else_header and end_if
            if child.type in ["else_header", "end_if"]:
                continue
            
            transformed_child = transform_node(child)
            if transformed_child:
                result["children"].append(transformed_child)
        
        return result
    
    return transform_node(root)


def main():
    """Main function"""
    if len(sys.argv) < 2:
        print("Usage: python transform_if_blocks.py <cobol_file> [output_file]")
        sys.exit(1)
    
    cobol_file = Path(sys.argv[1])
    if not cobol_file.exists():
        print(f"Error: File not found: {cobol_file}")
        sys.exit(1)
    
    # Load COBOL language
    try:
        COBOL = load_cobol_language()
    except FileNotFoundError as e:
        print(f"Error: {e}")
        sys.exit(1)
    
    # Parse COBOL code
    parser = Parser()
    parser.set_language(COBOL)
    
    source_code = cobol_file.read_text(encoding='utf-8')
    source_bytes = source_code.encode('utf-8')
    tree = parser.parse(source_bytes)
    
    print(f"Parsed COBOL file: {cobol_file}")
    print(f"Root node type: {tree.root_node.type}")
    
    # Try to load query file
    query_file = Path(__file__).parent / "blocks.scm"
    if_blocks = []
    
    if query_file.exists():
        try:
            query_source = query_file.read_text(encoding='utf-8')
            query = COBOL.query(query_source)
            print("Loaded query from blocks.scm")
            
            # Use query-based transformation
            if_block_dict = transform_if_blocks_with_query(tree, source_bytes, query)
            if_blocks = list(if_block_dict.values())
        except Exception as e:
            print(f"Warning: Could not use query file: {e}")
            print("Falling back to manual transformation...")
            if_blocks = transform_if_blocks_manual(tree.root_node, source_bytes)
    else:
        print("Query file not found, using manual transformation...")
        if_blocks = transform_if_blocks_manual(tree.root_node, source_bytes)
    
    print(f"Found {len(if_blocks)} IF block(s)")
    
    # Build nested AST
    nested_ast = build_nested_ast(tree.root_node, source_bytes, if_blocks)
    
    # Output result
    output_file = sys.argv[2] if len(sys.argv) > 2 else None
    if output_file:
        output_path = Path(output_file)
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(nested_ast, f, indent=2, ensure_ascii=False)
        print(f"Output written to: {output_path}")
    else:
        # Print to stdout
        print("\n" + "=" * 70)
        print("NESTED AST (IF Blocks Transformed)")
        print("=" * 70)
        print(json.dumps(nested_ast, indent=2, ensure_ascii=False))
    
    # Print summary
    print("\n" + "=" * 70)
    print("TRANSFORMATION SUMMARY")
    print("=" * 70)
    for i, block in enumerate(if_blocks, 1):
        print(f"\nIF Block {i}:")
        print(f"  Condition: {block.get('condition', {}).get('type', 'N/A')}")
        print(f"  Body statements: {len(block.get('body', []))}")
        print(f"  Else body statements: {len(block.get('else_body', []))}")


if __name__ == "__main__":
    main()

