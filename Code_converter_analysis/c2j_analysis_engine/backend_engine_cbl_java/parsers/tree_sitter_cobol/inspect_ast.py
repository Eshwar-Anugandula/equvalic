#!/usr/bin/env python3
"""Inspect tree-sitter AST structure"""
from tree_sitter import Language, Parser
from pathlib import Path
import json

lib_path = Path('build/cobol.so')
COBOL = Language(str(lib_path), 'COBOL')
parser = Parser()
parser.set_language(COBOL)

code = Path('test_50.cbl').read_text(encoding='utf-8')
tree = parser.parse(code.encode('utf-8'))

def print_tree(node, depth=0, max_depth=5):
    if depth > max_depth:
        return
    indent = '  ' * depth
    print(f"{indent}{node.type} [{node.start_point[0]+1}:{node.end_point[0]+1}]")
    for child in node.children[:15]:  # Limit to first 15 children
        print_tree(child, depth+1, max_depth)

print("Tree-sitter AST Structure:")
print("=" * 70)
print_tree(tree.root_node)

