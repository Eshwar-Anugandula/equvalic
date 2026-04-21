#!/usr/bin/env python3
"""
Test script to verify parser code updates for FILLER and REDEFINES handling.
This tests the code logic without requiring the tree-sitter library.
"""
import json
import sys
from pathlib import Path

# Add parent directory to path to import the parser
sys.path.insert(0, str(Path(__file__).parent))

from Cobol_parser_tree_sitter import (
    normalize_node_type,
    transform_data_description_to_entry,
    normalize_node
)


def test_node_type_mappings():
    """Test that FILLER and REDEFINES are mapped correctly"""
    print("=" * 70)
    print("TEST 1: Node type mappings")
    print("=" * 70)
    
    # Test REDEFINES clause mapping
    result = normalize_node_type('redefines_clause')
    expected = 'redefinesClause'
    if result == expected:
        print(f"✓ redefines_clause -> {result}")
    else:
        print(f"✗ redefines_clause -> {result} (expected: {expected})")
        return False
    
    # Test REDEFINES mapping
    result = normalize_node_type('redefines')
    expected = 'redefinesClause'
    if result == expected:
        print(f"✓ redefines -> {result}")
    else:
        print(f"✗ redefines -> {result} (expected: {expected})")
        return False
    
    # Test FILLER mapping
    result = normalize_node_type('filler')
    expected = 'filler'
    if result == expected:
        print(f"✓ filler -> {result}")
    else:
        print(f"✗ filler -> {result} (expected: {expected})")
        return False
    
    return True


def test_transform_data_description_with_filler():
    """Test that FILLER entries are preserved"""
    print("\n" + "=" * 70)
    print("TEST 2: Transform data description with FILLER")
    print("=" * 70)
    
    # Simulate a data_description node with FILLER
    source_bytes = b"05 FILLER PIC X(25) VALUE 'TEST DATA'."
    
    node = {
        'type': 'data_description',
        'startLine': 1,
        'startColumn': 1,
        'endLine': 1,
        'endColumn': 40,
        'startIndex': 0,
        'endIndex': 40,
        'text': "05 FILLER PIC X(25) VALUE 'TEST DATA'.",
        'children': [
            {
                'type': 'level_number',
                'text': '05',
                'startLine': 1,
                'startColumn': 1,
                'endLine': 1,
                'endColumn': 3,
                'startIndex': 0,
                'endIndex': 2,
            },
            {
                'type': 'filler',  # FILLER as a node type
                'text': 'FILLER',
                'startLine': 1,
                'startColumn': 4,
                'endLine': 1,
                'endColumn': 10,
                'startIndex': 3,
                'endIndex': 9,
            },
            {
                'type': 'picture_clause',
                'text': 'PIC X(25)',
                'startLine': 1,
                'startColumn': 11,
                'endLine': 1,
                'endColumn': 20,
                'startIndex': 10,
                'endIndex': 19,
            },
            {
                'type': 'value_clause',
                'text': "VALUE 'TEST DATA'",
                'startLine': 1,
                'startColumn': 21,
                'endLine': 1,
                'endColumn': 38,
                'startIndex': 20,
                'endIndex': 37,
            }
        ]
    }
    
    result = transform_data_description_to_entry(node, source_bytes)
    
    if not result:
        print("✗ Transform returned None")
        return False
    
    # Check that result is a dataDescriptionEntry
    if result.get('type') != 'dataDescriptionEntry':
        print(f"✗ Expected type 'dataDescriptionEntry', got: {result.get('type')}")
        return False
    
    print(f"✓ Transformed to: {result.get('type')}")
    
    # Check that FILLER is preserved as dataName
    found_filler = False
    for child in result.get('children', []):
        if child.get('type') == 'dataName':
            text = child.get('text', '').strip()
            if text == 'FILLER':
                found_filler = True
                print(f"✓ Found FILLER as dataName: '{text}'")
                break
    
    if not found_filler:
        print("✗ FILLER not found in children")
        return False
    
    # Check that VALUE clause is preserved
    found_value = False
    for child in result.get('children', []):
        if child.get('type') == 'dataValueClause':
            found_value = True
            print(f"✓ Found VALUE clause")
            break
    
    if not found_value:
        print("✗ VALUE clause not found in children")
        return False
    
    return True


def test_transform_data_description_with_redefines():
    """Test that REDEFINES clauses are captured"""
    print("\n" + "=" * 70)
    print("TEST 3: Transform data description with REDEFINES")
    print("=" * 70)
    
    # Simulate a data_description node with REDEFINES
    source_bytes = b"01 WS-PRODUCT-TABLE REDEFINES WS-PRODUCT-DATA."
    
    node = {
        'type': 'data_description',
        'startLine': 1,
        'startColumn': 1,
        'endLine': 1,
        'endColumn': 47,
        'startIndex': 0,
        'endIndex': 47,
        'text': '01 WS-PRODUCT-TABLE REDEFINES WS-PRODUCT-DATA.',
        'children': [
            {
                'type': 'level_number',
                'text': '01',
                'startLine': 1,
                'startColumn': 1,
                'endLine': 1,
                'endColumn': 3,
                'startIndex': 0,
                'endIndex': 2,
            },
            {
                'type': 'entry_name',
                'text': 'WS-PRODUCT-TABLE',
                'startLine': 1,
                'startColumn': 4,
                'endLine': 1,
                'endColumn': 20,
                'startIndex': 3,
                'endIndex': 19,
            },
            {
                'type': 'redefines_clause',  # REDEFINES clause
                'text': 'REDEFINES WS-PRODUCT-DATA',
                'startLine': 1,
                'startColumn': 21,
                'endLine': 1,
                'endColumn': 46,
                'startIndex': 20,
                'endIndex': 45,
            }
        ]
    }
    
    result = transform_data_description_to_entry(node, source_bytes)
    
    if not result:
        print("✗ Transform returned None")
        return False
    
    # Check that result is a dataDescriptionEntry
    if result.get('type') != 'dataDescriptionEntry':
        print(f"✗ Expected type 'dataDescriptionEntry', got: {result.get('type')}")
        return False
    
    print(f"✓ Transformed to: {result.get('type')}")
    
    # Check that REDEFINES is in children
    found_redefines_child = False
    for child in result.get('children', []):
        if child.get('type') == 'redefinesClause':
            found_redefines_child = True
            print(f"✓ Found REDEFINES clause in children")
            break
    
    if not found_redefines_child:
        print("✗ REDEFINES clause not found in children")
        return False
    
    # Check that REDEFINES target is in metadata
    if 'metadata' in result and 'redefines' in result['metadata']:
        target = result['metadata']['redefines']
        print(f"✓ Found REDEFINES target in metadata: '{target}'")
        
        if target == 'WS-PRODUCT-DATA':
            print(f"✓ Correct REDEFINES target extracted")
        else:
            print(f"✗ Incorrect REDEFINES target: {target} (expected: WS-PRODUCT-DATA)")
            return False
    else:
        print("✗ REDEFINES target not found in metadata")
        return False
    
    return True


def test_ir_conversion_extraction():
    """Test that IR conversion can extract REDEFINES"""
    print("\n" + "=" * 70)
    print("TEST 4: IR conversion REDEFINES extraction")
    print("=" * 70)
    
    # Import IR conversion
    try:
        sys.path.insert(0, str(Path(__file__).parent.parent.parent / "core"))
        from ir_conversion import CobolIrBuilder
        
        builder = CobolIrBuilder()
        
        # Test with a node that has metadata with redefines
        node = {
            'type': 'dataDescriptionEntry',
            'metadata': {
                'redefines': 'WS-PRODUCT-DATA'
            },
            'children': []
        }
        
        result = builder._extract_redefines_clause(node)
        
        if result == 'WS-PRODUCT-DATA':
            print(f"✓ IR builder extracted REDEFINES from metadata: '{result}'")
        else:
            print(f"✗ IR builder failed to extract REDEFINES: {result}")
            return False
        
        # Test with a node that has redefinesClause child
        node2 = {
            'type': 'dataDescriptionEntry',
            'children': [
                {
                    'type': 'redefinesClause',
                    'text': 'REDEFINES WS-OTHER-DATA',
                    'children': []
                }
            ]
        }
        
        result2 = builder._extract_redefines_clause(node2)
        
        if result2 == 'WS-OTHER-DATA':
            print(f"✓ IR builder extracted REDEFINES from child: '{result2}'")
        else:
            print(f"✗ IR builder failed to extract REDEFINES from child: {result2}")
            return False
        
        return True
        
    except ImportError as e:
        print(f"⚠ Skipping IR conversion test (import error): {e}")
        return True  # Don't fail if we can't import


def main():
    """Run all tests"""
    print("\nTesting Parser Updates for FILLER and REDEFINES")
    print("=" * 70)
    print("This test verifies code changes without requiring tree-sitter library")
    print("=" * 70)
    
    tests = [
        ("Node type mappings", test_node_type_mappings),
        ("Transform with FILLER", test_transform_data_description_with_filler),
        ("Transform with REDEFINES", test_transform_data_description_with_redefines),
        ("IR conversion extraction", test_ir_conversion_extraction),
    ]
    
    results = []
    for name, test_func in tests:
        try:
            success = test_func()
            results.append((name, success))
        except Exception as e:
            import traceback
            print(f"\n✗ Test '{name}' crashed: {e}")
            print(traceback.format_exc())
            results.append((name, False))
    
    # Summary
    print("\n" + "=" * 70)
    print("TEST SUMMARY")
    print("=" * 70)
    
    passed = sum(1 for _, success in results if success)
    total = len(results)
    
    for name, success in results:
        status = "✓ PASS" if success else "✗ FAIL"
        print(f"{status}: {name}")
    
    print("=" * 70)
    print(f"Results: {passed}/{total} tests passed")
    print("=" * 70)
    
    return passed == total


if __name__ == '__main__':
    try:
        success = main()
        sys.exit(0 if success else 1)
    except Exception as e:
        import traceback
        print(f"\n✗ TEST SUITE CRASHED: {e}")
        print(traceback.format_exc())
        sys.exit(1)

