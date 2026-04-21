#!/usr/bin/env python3
"""
Test script to verify nested AST transformation
"""
import json
from transform_ast import transform_if_blocks_from_ast_dict

# Sample flat AST (as would come from Tree-sitter parser)
flat_ast = {
    "type": "procedureDivisionBody",
    "startLine": 1,
    "endLine": 10,
    "children": [
        {
            "type": "if_header",
            "startLine": 1,
            "startColumn": 1,
            "endLine": 1,
            "endColumn": 20,
            "text": "IF WS-AMOUNT > 100",
            "children": [
                {
                    "type": "condition",
                    "text": "WS-AMOUNT > 100"
                }
            ]
        },
        {
            "type": "moveStatement",
            "startLine": 2,
            "startColumn": 5,
            "endLine": 2,
            "endColumn": 25,
            "text": "MOVE 1 TO WS-FLAG",
            "children": []
        },
        {
            "type": "computeStatement",
            "startLine": 3,
            "startColumn": 5,
            "endLine": 3,
            "endColumn": 35,
            "text": "COMPUTE WS-TOTAL = WS-TOTAL + 1",
            "children": []
        },
        {
            "type": "else_header",
            "startLine": 4,
            "startColumn": 1,
            "endLine": 4,
            "endColumn": 5,
            "text": "ELSE",
            "children": []
        },
        {
            "type": "moveStatement",
            "startLine": 5,
            "startColumn": 5,
            "endLine": 5,
            "endColumn": 25,
            "text": "MOVE 0 TO WS-FLAG",
            "children": []
        },
        {
            "type": "end_if",
            "startLine": 6,
            "startColumn": 1,
            "endLine": 6,
            "endColumn": 7,
            "text": "END-IF",
            "children": []
        }
    ]
}

print("=" * 70)
print("FLAT AST (Before Transformation)")
print("=" * 70)
print(json.dumps(flat_ast, indent=2))
print()

# Transform to nested
nested_ast = transform_if_blocks_from_ast_dict(flat_ast)

print("=" * 70)
print("NESTED AST (After Transformation)")
print("=" * 70)
print(json.dumps(nested_ast, indent=2))
print()

# Verify nested structure
if nested_ast.get("children"):
    first_child = nested_ast["children"][0]
    if first_child.get("type") == "ifStatement":
        print("✅ SUCCESS: IF block transformed to nested structure!")
        print(f"   Type: {first_child.get('type')}")
        all_children = first_child.get('children', [])
        body_stmts = [c for c in all_children if 'Statement' in c.get('type', '') or 'statement' in c.get('type', '').lower()]
        condition_count = len([c for c in all_children if c.get('type') == 'condition'])
        print(f"   Total children: {len(all_children)}")
        print(f"   Condition children: {condition_count}")
        print(f"   Body statements as children: {len(body_stmts)}")
        print(f"   Has condition property: {first_child.get('condition') is not None}")
        print(f"   Has else_header: {first_child.get('else_header') is not None}")
        print(f"   Has end_if: {first_child.get('end_if') is not None}")
        
        # Show body statements are children
        for stmt in body_stmts:
            print(f"      - {stmt.get('type')}: {stmt.get('text', '')[:40]}")
        
        # Check parent doesn't have duplicate statements
        parent_children = nested_ast.get('children', [])
        if_stmt_children = first_child.get('children', [])
        duplicate_count = 0
        for parent_child in parent_children:
            if parent_child.get('type') == 'ifStatement':
                continue
            # Check if this statement is also in ifStatement children
            for if_child in if_stmt_children:
                if (parent_child.get('startLine') == if_child.get('startLine') and
                    parent_child.get('startColumn') == if_child.get('startColumn') and
                    parent_child.get('type') == if_child.get('type')):
                    duplicate_count += 1
                    print(f"   ⚠️  WARNING: Duplicate statement found: {parent_child.get('type')} at line {parent_child.get('startLine')}")
        
        if duplicate_count == 0:
            print(f"   ✅ No duplicate statements in parent - transformation is correct!")
    else:
        print("❌ FAILED: First child is not an ifStatement")
        print(f"   Got: {first_child.get('type')}")
else:
    print("❌ FAILED: No children found in nested AST")

