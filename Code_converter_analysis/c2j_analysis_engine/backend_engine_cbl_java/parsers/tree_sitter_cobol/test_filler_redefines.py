#!/usr/bin/env python3
"""
Test script to verify FILLER and REDEFINES handling in the parser
"""
import json
import sys
from pathlib import Path

# Add parent directory to path to import the parser
sys.path.insert(0, str(Path(__file__).parent))

from Cobol_parser_tree_sitter import parse_cobol_file


def find_nodes_by_type(node, node_type, results=None):
    """Recursively find all nodes of a given type"""
    if results is None:
        results = []
    
    if isinstance(node, dict):
        if node.get('type', '').lower() == node_type.lower():
            results.append(node)
        
        # Recurse into children
        for child in node.get('children', []):
            find_nodes_by_type(child, node_type, results)
    
    return results


def extract_field_name(node):
    """Extract field name from a data description entry"""
    if not isinstance(node, dict):
        return None
    
    # Look for dataName child
    for child in node.get('children', []):
        if isinstance(child, dict) and child.get('type') == 'dataName':
            return child.get('text', '').strip()
    
    return None


def extract_redefines_target(node):
    """Extract REDEFINES target from a data description entry"""
    if not isinstance(node, dict):
        return None
    
    # Check metadata first
    if 'metadata' in node and isinstance(node['metadata'], dict):
        if 'redefines' in node['metadata']:
            return node['metadata']['redefines']
    
    # Look for redefinesClause child
    for child in node.get('children', []):
        if isinstance(child, dict) and child.get('type') == 'redefinesClause':
            text = child.get('text', '').strip()
            # Parse "REDEFINES field-name"
            import re
            match = re.search(r'REDEFINES\s+([A-Z0-9\-]+)', text, re.IGNORECASE)
            if match:
                return match.group(1)
    
    return None


def has_value_clause(node):
    """Check if a data description entry has a VALUE clause"""
    if not isinstance(node, dict):
        return False
    
    for child in node.get('children', []):
        if isinstance(child, dict) and child.get('type') == 'dataValueClause':
            return True
    
    return False


def test_filler_and_redefines():
    """Test FILLER and REDEFINES handling"""
    print("Testing FILLER and REDEFINES handling...")
    print("=" * 70)
    
    # Parse the test file
    test_file = Path(__file__).parent / "test_500.cbl"
    if not test_file.exists():
        print(f"ERROR: Test file not found: {test_file}")
        return False
    
    print(f"\nParsing: {test_file}")
    result = parse_cobol_file(str(test_file))
    
    if not result.get('success'):
        print(f"ERROR: Parsing failed: {result.get('error')}")
        return False
    
    print("✓ Parsing successful")
    
    ast = result.get('ast')
    if not ast:
        print("ERROR: No AST returned")
        return False
    
    # Find all data description entries
    data_entries = find_nodes_by_type(ast, 'dataDescriptionEntry')
    print(f"\n✓ Found {len(data_entries)} data description entries")
    
    # Test 1: Check for FILLER entries with VALUE clauses
    print("\n" + "=" * 70)
    print("TEST 1: FILLER entries with VALUE clauses")
    print("=" * 70)
    
    filler_with_value = []
    for entry in data_entries:
        name = extract_field_name(entry)
        if name and name.upper() == 'FILLER':
            if has_value_clause(entry):
                filler_with_value.append(entry)
    
    print(f"Found {len(filler_with_value)} FILLER entries with VALUE clauses")
    
    if len(filler_with_value) == 0:
        print("⚠ WARNING: Expected to find FILLER entries with VALUE clauses")
        print("  (test_500.cbl has 5 FILLER entries with VALUES)")
    else:
        print(f"✓ Found FILLER entries with VALUE clauses:")
        for i, entry in enumerate(filler_with_value[:5], 1):  # Show first 5
            # Extract value
            value_text = None
            for child in entry.get('children', []):
                if isinstance(child, dict) and child.get('type') == 'dataValueClause':
                    value_text = child.get('text', '').strip()
                    # Remove "VALUE" prefix if present
                    if value_text.upper().startswith('VALUE'):
                        value_text = value_text[5:].strip()
                    # Truncate if too long
                    if len(value_text) > 50:
                        value_text = value_text[:50] + '...'
                    break
            
            print(f"  {i}. FILLER with VALUE: {value_text}")
    
    # Test 2: Check for REDEFINES clauses
    print("\n" + "=" * 70)
    print("TEST 2: REDEFINES clauses")
    print("=" * 70)
    
    entries_with_redefines = []
    for entry in data_entries:
        redefines_target = extract_redefines_target(entry)
        if redefines_target:
            field_name = extract_field_name(entry)
            entries_with_redefines.append({
                'field': field_name,
                'redefines': redefines_target
            })
    
    print(f"Found {len(entries_with_redefines)} entries with REDEFINES")
    
    if len(entries_with_redefines) == 0:
        print("⚠ WARNING: Expected to find entries with REDEFINES clause")
        print("  (test_500.cbl has: WS-PRODUCT-TABLE REDEFINES WS-PRODUCT-DATA)")
    else:
        print(f"✓ Found entries with REDEFINES:")
        for item in entries_with_redefines:
            print(f"  - {item['field']} REDEFINES {item['redefines']}")
    
    # Test 3: Verify specific expected cases
    print("\n" + "=" * 70)
    print("TEST 3: Verify expected cases from test_500.cbl")
    print("=" * 70)
    
    success = True
    
    # Check for WS-PRODUCT-TABLE REDEFINES WS-PRODUCT-DATA
    found_product_table = False
    for item in entries_with_redefines:
        if item['field'] and 'PRODUCT-TABLE' in item['field'].upper():
            if item['redefines'] and 'PRODUCT-DATA' in item['redefines'].upper():
                found_product_table = True
                print(f"✓ Found: {item['field']} REDEFINES {item['redefines']}")
                break
    
    if not found_product_table:
        print("✗ Expected: WS-PRODUCT-TABLE REDEFINES WS-PRODUCT-DATA")
        success = False
    
    # Check for at least some FILLER entries
    if len(filler_with_value) >= 1:
        print(f"✓ Found {len(filler_with_value)} FILLER entries with VALUE (expected 5+)")
    else:
        print("✗ Expected to find FILLER entries with VALUE clauses")
        success = False
    
    # Summary
    print("\n" + "=" * 70)
    if success:
        print("✓ ALL TESTS PASSED")
        print("  - FILLER entries are being captured")
        print("  - REDEFINES clauses are being captured")
    else:
        print("✗ SOME TESTS FAILED")
        print("  - Check parser implementation for FILLER and REDEFINES handling")
    print("=" * 70)
    
    return success


if __name__ == '__main__':
    try:
        success = test_filler_and_redefines()
        sys.exit(0 if success else 1)
    except Exception as e:
        import traceback
        print(f"\n✗ TEST CRASHED: {e}")
        print(traceback.format_exc())
        sys.exit(1)

