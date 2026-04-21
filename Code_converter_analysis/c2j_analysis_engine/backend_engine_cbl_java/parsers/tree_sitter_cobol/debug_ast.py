#!/usr/bin/env python3
"""Debug tree-sitter AST structure"""
from tree_sitter import Language, Parser
from pathlib import Path
import json

lib_path = Path('build/cobol.so')
COBOL = Language(str(lib_path), 'COBOL')
parser = Parser()
parser.set_language(COBOL)

code_path = Path('/workspace/test_50.cbl')
if not code_path.exists():
    code_path = Path('test_50.cbl')
code = code_path.read_text(encoding='utf-8')
tree = parser.parse(code.encode('utf-8'))

def print_tree(node, depth=0, max_depth=4, max_children=10):
    if depth > max_depth:
        return
    indent = '  ' * depth
    node_type = node.type
    start_line = node.start_point[0] + 1
    end_line = node.end_point[0] + 1
    
    # Show text for terminal nodes
    text_snippet = ""
    if node.child_count == 0:
        text_snippet = f" '{node.text.decode('utf-8')[:30]}'"
    
    print(f"{indent}{node_type} [{start_line}:{end_line}]{text_snippet}")
    
    # Check if this looks like a division
    if 'division' in node_type.lower() or 'identification' in node_type.lower() or 'data' in node_type.lower() or 'procedure' in node_type.lower():
        print(f"{indent}  *** POTENTIAL DIVISION: {node_type} ***")
    
    for i, child in enumerate(node.children[:max_children]):
        print_tree(child, depth+1, max_depth, max_children)
    if node.child_count > max_children:
        print(f"{indent}  ... ({node.child_count - max_children} more children)")

print("Tree-sitter AST Structure:")
print("=" * 70)
print_tree(tree.root_node, max_depth=6, max_children=15)

