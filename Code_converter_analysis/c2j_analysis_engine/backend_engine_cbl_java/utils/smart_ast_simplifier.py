"""
Smart AST Simplifier - Context-Aware Depth Limiting
Preserves semantic information while controlling token count
"""
import json
from typing import Any, Dict, List, Set, Optional


class SmartASTSimplifier:
    """
    Intelligent AST simplification that:
    1. Preserves control flow structures (IF, EVALUATE, PERFORM) at any depth
    2. Limits depth only for data declarations and repetitive structures
    3. Removes noise nodes (punctuation, low-level tokens)
    4. Deduplicates only safe node types (not control flow)
    """
    
    # Node types that should NEVER be truncated (control flow)
    PRESERVE_TYPES = {
        "ifStatement", "evaluateStatement", "whenClause", "when",
        "performStatement", "callStatement", "goToStatement",
        "paragraphDefinition", "sectionDefinition",
        "moveStatement", "computeStatement", "displayStatement",
        "acceptStatement", "addStatement", "subtractStatement",
        "multiplyStatement", "divideStatement", "setStatement"
    }
    
    # Node types that can be depth-limited (data structures)
    LIMIT_DEPTH_TYPES = {
        "dataDescriptionEntry", "dataDescription",
        "fileDescription", "recordDescription",
        "workingStorageSection", "fileSection"
    }
    
    # Node types to skip entirely (noise)
    SKIP_TYPES = {
        ".", ",", ";", "(", ")", "[", "]", "{", "}", 
        "=", "+", "-", "*", "/", "<", ">", "<=", ">=",
        "levelNumber", "word", "integer", "string",
        "picture_9", "picture_edit", "picture_x", "cobolWord",
        "true", "false", "rounded"
    }
    
    # Node types safe to deduplicate
    SAFE_DEDUPE_TYPES = {
        "terminal", "comment", "whitespace",
        ".", ",", ";", "levelNumber"
    }
    
    def __init__(self, 
                 max_depth_data: int = 8,
                 max_depth_control: int = 20,
                 terminal_text_limit: int = 50):
        """
        Args:
            max_depth_data: Max depth for data structures (default: 8)
            max_depth_control: Max depth for control flow (default: 20, effectively unlimited)
            terminal_text_limit: Max chars for terminal text (default: 50)
        """
        self.max_depth_data = max_depth_data
        self.max_depth_control = max_depth_control
        self.terminal_text_limit = terminal_text_limit
    
    def simplify(self, ast_node: Any, current_depth: int = 0, 
                 parent_type: Optional[str] = None) -> Any:
        """
        Simplify AST with context-aware depth limiting.
        
        Args:
            ast_node: AST node to simplify
            current_depth: Current depth in tree
            parent_type: Type of parent node (for context)
        
        Returns:
            Simplified AST node
        """
        if isinstance(ast_node, dict):
            node_type = ast_node.get("type", "")
            
            # Skip noise node types completely
            if node_type in self.SKIP_TYPES:
                return None
            
            # Determine depth limit based on node type
            if node_type in self.PRESERVE_TYPES:
                max_depth = self.max_depth_control  # High limit for control flow
            elif node_type in self.LIMIT_DEPTH_TYPES:
                max_depth = self.max_depth_data  # Lower limit for data
            else:
                # Default: use control flow limit (preserve by default)
                max_depth = self.max_depth_control
            
            # Check depth limit
            if current_depth >= max_depth:
                return {
                    "type": node_type,
                    "...": f"truncated at depth {current_depth}"
                }
            
            # Handle terminal nodes
            if node_type == "terminal":
                text = ast_node.get("text", "")
                if len(text) > self.terminal_text_limit:
                    text = text[:self.terminal_text_limit] + "..."
                return {"type": "terminal", "text": text}
            
            # Build simplified node
            simplified = {"type": node_type}
            
            # Process children
            children = ast_node.get("children", [])
            if children:
                simplified_children = []
                seen_hashes: Set[str] = set()
                
                for child in children:
                    simplified_child = self.simplify(
                        child, 
                        current_depth + 1,
                        parent_type=node_type
                    )
                    
                    if simplified_child is None:
                        continue
                    
                    # Deduplicate only safe node types
                    child_type = simplified_child.get("type", "") if isinstance(simplified_child, dict) else ""
                    if child_type in self.SAFE_DEDUPE_TYPES:
                        child_hash = json.dumps(simplified_child, sort_keys=True)
                        if child_hash in seen_hashes:
                            continue  # Skip duplicate
                        seen_hashes.add(child_hash)
                    
                    simplified_children.append(simplified_child)
                
                if simplified_children:
                    simplified["children"] = simplified_children
            
            # Keep essential fields
            essential_fields = ["name", "value", "programName", "dataName", "text"]
            for field in essential_fields:
                if field in ast_node and field not in simplified:
                    simplified[field] = ast_node[field]
            
            return simplified
        
        elif isinstance(ast_node, list):
            simplified_list = []
            for item in ast_node:
                simplified_item = self.simplify(item, current_depth, parent_type)
                if simplified_item is not None:
                    simplified_list.append(simplified_item)
            return simplified_list if simplified_list else None
        
        else:
            return ast_node
    
    def get_stats(self, original: Any, simplified: Any) -> Dict[str, Any]:
        """Get statistics comparing original vs simplified AST"""
        def count_nodes(node):
            if isinstance(node, dict):
                return 1 + sum(count_nodes(v) for v in node.values())
            elif isinstance(node, list):
                return sum(count_nodes(item) for item in node)
            return 0
        
        def get_depth(node, current=0):
            if isinstance(node, dict):
                children = node.get("children", [])
                if children:
                    return max(get_depth(child, current + 1) for child in children)
                return current
            elif isinstance(node, list):
                return max((get_depth(item, current) for item in node), default=current)
            return current
        
        original_json = json.dumps(original, indent=2)
        simplified_json = json.dumps(simplified, indent=2)
        
        return {
            "original_nodes": count_nodes(original),
            "simplified_nodes": count_nodes(simplified),
            "nodes_removed": count_nodes(original) - count_nodes(simplified),
            "reduction_percent": (1 - count_nodes(simplified) / count_nodes(original)) * 100,
            "original_depth": get_depth(original),
            "simplified_depth": get_depth(simplified),
            "original_size_bytes": len(original_json.encode('utf-8')),
            "simplified_size_bytes": len(simplified_json.encode('utf-8')),
            "size_reduction_percent": (1 - len(simplified_json) / len(original_json)) * 100
        }


# Example usage
if __name__ == "__main__":
    import sys
    
    if len(sys.argv) < 2:
        print("Usage: python smart_ast_simplifier.py <ast_file.json>")
        sys.exit(1)
    
    with open(sys.argv[1], 'r') as f:
        original_ast = json.load(f)
    
    simplifier = SmartASTSimplifier(
        max_depth_data=8,      # Limit data structures to 8 levels
        max_depth_control=20,  # Allow control flow up to 20 levels
        terminal_text_limit=50
    )
    
    simplified_ast = simplifier.simplify(original_ast)
    
    stats = simplifier.get_stats(original_ast, simplified_ast)
    
    print("\n" + "="*80)
    print("SMART AST SIMPLIFICATION RESULTS")
    print("="*80)
    print(f"Nodes: {stats['original_nodes']:,} → {stats['simplified_nodes']:,} "
          f"({stats['reduction_percent']:.1f}% reduction)")
    print(f"Depth: {stats['original_depth']} → {stats['simplified_depth']}")
    print(f"Size: {stats['original_size_bytes']:,} → {stats['simplified_size_bytes']:,} bytes "
          f"({stats['size_reduction_percent']:.1f}% reduction)")
    print("="*80 + "\n")
    
    # Save simplified version
    output_file = sys.argv[1].replace('.json', '_smart_simplified.json')
    with open(output_file, 'w') as f:
        json.dump(simplified_ast, f, indent=2)
    print(f"✅ Saved to: {output_file}")
