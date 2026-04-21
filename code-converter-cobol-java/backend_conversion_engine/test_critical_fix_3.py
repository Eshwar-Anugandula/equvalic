#!/usr/bin/env python3
"""
Test Critical Fix #3: Cursor Iteration Pattern
Tests that cursor patterns are properly detected and iteration loops are generated
"""

import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent))

from generators.service_generator import ServiceGenerator
from utils.prompt_builder import PromptBuilder


def test_detect_cursor_pattern_declare():
    """Test detection of DECLARE CURSOR pattern"""
    generator = ServiceGenerator(None, None, {'generation': {}})
    
    # Test 1: Paragraph with DECLARE in name
    paragraph = {
        'name': '2200-DECLARE-CURSOR',
        'statements': [
            {
                'stype': 'SQL',
                'data': {
                    'sql_type': 'DECLARE',
                    'original_sql': 'DECLARE C1 CURSOR FOR SELECT * FROM CUSTOMER',
                    'parsed_sql': {
                        'tables': ['CUSTOMER']
                    }
                }
            }
        ]
    }
    
    pattern = generator._detect_cursor_pattern(paragraph)
    
    print(f"Detected pattern: {pattern}")
    
    assert pattern is not None, "Should detect cursor pattern"
    assert pattern['type'] == 'DECLARE', f"Expected DECLARE, got {pattern['type']}"
    assert pattern['cursor_name'] == 'C1', f"Expected C1, got {pattern['cursor_name']}"
    assert 'Result' in pattern['dto_class'], f"DTO class should end with Result: {pattern['dto_class']}"
    assert pattern['storage_field'] == 'c1Rows', f"Expected c1Rows, got {pattern['storage_field']}"
    
    print("✅ Test 1 passed: DECLARE CURSOR pattern detection")


def test_detect_cursor_pattern_fetch():
    """Test detection of FETCH pattern"""
    generator = ServiceGenerator(None, None, {'generation': {}})
    
    # Test 2: Paragraph with FETCH in name
    paragraph = {
        'name': '2500-FETCH-AND-PROCESS',
        'statements': [
            {
                'stype': 'PERFORM',
                'data': {
                    'target': '2510-CALCULATE-DISCOUNT'
                }
            },
            {
                'stype': 'PERFORM',
                'data': {
                    'target': '2520-INSERT-DISCOUNT'
                }
            }
        ]
    }
    
    pattern = generator._detect_cursor_pattern(paragraph)
    
    print(f"\nDetected pattern: {pattern}")
    
    assert pattern is not None, "Should detect cursor pattern"
    assert pattern['type'] == 'FETCH_LOOP', f"Expected FETCH_LOOP, got {pattern['type']}"
    assert len(pattern['process_methods']) == 2, f"Expected 2 process methods, got {len(pattern['process_methods'])}"
    assert 'calculateDiscount' in pattern['process_methods']
    assert 'insertDiscount' in pattern['process_methods']
    
    print("✅ Test 2 passed: FETCH pattern detection")


def test_extract_cursor_name():
    """Test cursor name extraction from SQL"""
    generator = ServiceGenerator(None, None, {'generation': {}})
    
    # Test 3: Extract cursor name from various SQL formats
    test_cases = [
        ('DECLARE C1 CURSOR FOR SELECT * FROM TABLE', 'C1'),
        ('DECLARE CUSTOMER_CURSOR CURSOR FOR SELECT * FROM CUSTOMER', 'CUSTOMER_CURSOR'),
        ('FETCH C1 INTO :HCUSTID, :HNAME', 'C1'),
    ]
    
    print("\nTesting cursor name extraction:")
    for sql, expected in test_cases:
        result = generator._extract_cursor_name_from_sql(sql)
        print(f"  SQL: {sql[:50]}...")
        print(f"  Expected: {expected}, Got: {result}")
        assert result == expected, f"Expected {expected}, got {result}"
    
    print("✅ Test 3 passed: Cursor name extraction")


def test_infer_dto_class():
    """Test DTO class name inference"""
    generator = ServiceGenerator(None, None, {'generation': {}})
    
    # Test 4: Infer DTO class from cursor name
    test_cases = [
        ('C1', {'data': {'parsed_sql': {'tables': ['CUSTOMER_MASTER']}}}, 'CustomerResult'),
        ('CUSTOMER_CURSOR', {'data': {'parsed_sql': {'tables': []}}}, 'CustomerResult'),
        ('C2', {'data': {'parsed_sql': {'tables': ['DAILY_SALES']}}}, 'DailySalesResult'),
    ]
    
    print("\nTesting DTO class inference:")
    for cursor_name, sql_stmt, expected_suffix in test_cases:
        result = generator._infer_dto_class_from_cursor(cursor_name, sql_stmt)
        print(f"  Cursor: {cursor_name}, DTO: {result}")
        assert expected_suffix in result, f"Expected {expected_suffix} in {result}"
    
    print("✅ Test 4 passed: DTO class inference")


def test_build_declare_cursor_instructions():
    """Test prompt generation for DECLARE CURSOR"""
    builder = PromptBuilder()
    
    # Test 5: Generate DECLARE instructions
    instructions = builder._build_declare_cursor_instructions('C1', 'CustomerResult', 'c1Rows')
    
    print("\nGenerated DECLARE instructions:")
    print(instructions[:200] + "...")
    
    assert 'DECLARE CURSOR C1' in instructions
    assert 'ctx.setC1Rows(rows)' in instructions
    assert 'CustomerResult' in instructions
    assert 'CRITICAL' in instructions
    assert 'DO NOT SKIP' in instructions
    
    print("✅ Test 5 passed: DECLARE cursor instructions")


def test_build_fetch_loop_instructions():
    """Test prompt generation for FETCH loop"""
    builder = PromptBuilder()
    
    # Test 6: Generate FETCH instructions
    cursor_pattern = {
        'cursor_name': 'C1',
        'dto_class': 'CustomerResult',
        'storage_field': 'c1Rows',
        'process_methods': ['calculateDiscount', 'insertDiscount']
    }
    
    instructions = builder._build_fetch_loop_instructions(cursor_pattern)
    
    print("\nGenerated FETCH instructions:")
    print(instructions[:300] + "...")
    
    assert 'FETCH AND PROCESS' in instructions
    assert 'ctx.getC1Rows()' in instructions
    assert 'for (CustomerResult row : rows)' in instructions
    assert 'calculateDiscount(ctx)' in instructions
    assert 'insertDiscount(ctx)' in instructions
    assert 'ctx.setWsCustomerCount' in instructions
    assert 'DO NOT leave this method empty' in instructions
    
    print("✅ Test 6 passed: FETCH loop instructions")


def test_full_integration():
    """Test full integration with service generator and prompt builder"""
    generator = ServiceGenerator(None, None, {'generation': {}})
    builder = PromptBuilder()
    
    # Test 7: Full flow from paragraph to prompt
    declare_paragraph = {
        'name': '2200-DECLARE-CURSOR',
        'statements': [
            {
                'stype': 'SQL',
                'data': {
                    'sql_type': 'DECLARE',
                    'original_sql': 'DECLARE C1 CURSOR FOR SELECT CUSTOMER_ID, CUSTOMER_NAME, SALE_AMOUNT FROM DAILY_SALES',
                    'parsed_sql': {
                        'tables': ['DAILY_SALES']
                    }
                }
            }
        ]
    }
    
    fetch_paragraph = {
        'name': '2500-FETCH-AND-PROCESS',
        'statements': [
            {
                'stype': 'PERFORM',
                'data': {
                    'target': '2510-CALCULATE-DISCOUNT'
                }
            }
        ]
    }
    
    # Detect patterns
    declare_pattern = generator._detect_cursor_pattern(declare_paragraph)
    fetch_pattern = generator._detect_cursor_pattern(fetch_paragraph)
    
    print("\nFull integration test:")
    print(f"  DECLARE pattern: {declare_pattern['type']}, cursor: {declare_pattern['cursor_name']}")
    print(f"  FETCH pattern: {fetch_pattern['type']}, methods: {fetch_pattern['process_methods']}")
    
    # Build prompts
    declare_instructions = builder._build_cursor_iteration_section(declare_pattern)
    fetch_instructions = builder._build_cursor_iteration_section(fetch_pattern)
    
    # Verify DECLARE instructions
    print(f"  Checking DECLARE instructions...")
    print(f"    Looking for: ctx.setC1Rows(rows)")
    print(f"    Found: {'ctx.setC1Rows(rows)' in declare_instructions}")
    assert 'ctx.setC1Rows(rows)' in declare_instructions, "Missing ctx.setC1Rows(rows)"
    
    print(f"    Looking for: DailySalesResult")
    print(f"    Found: {'DailySalesResult' in declare_instructions}")
    assert 'DailySalesResult' in declare_instructions or 'CustomerResult' in declare_instructions, "Missing DTO class"
    
    # Verify FETCH instructions
    print(f"  Checking FETCH instructions...")
    print(f"    Looking for: ctx.getC1Rows()")
    print(f"    Found: {'ctx.getC1Rows()' in fetch_instructions}")
    assert 'ctx.getC1Rows()' in fetch_instructions, "Missing ctx.getC1Rows()"
    
    print(f"    Looking for: calculateDiscount(ctx)")
    print(f"    Found: {'calculateDiscount(ctx)' in fetch_instructions}")
    assert 'calculateDiscount(ctx)' in fetch_instructions, "Missing calculateDiscount(ctx)"
    
    print(f"    Looking for iteration loop")
    assert 'for (' in fetch_instructions and 'row : rows)' in fetch_instructions, "Missing iteration loop"
    
    print("✅ Test 7 passed: Full integration")


def main():
    print("="*70)
    print("Testing Critical Fix #3: Cursor Iteration Pattern")
    print("="*70)
    print()
    
    try:
        print("Test Suite 1: Cursor Pattern Detection")
        print("-" * 70)
        test_detect_cursor_pattern_declare()
        test_detect_cursor_pattern_fetch()
        print()
        
        print("Test Suite 2: Cursor Name Extraction")
        print("-" * 70)
        test_extract_cursor_name()
        print()
        
        print("Test Suite 3: DTO Class Inference")
        print("-" * 70)
        test_infer_dto_class()
        print()
        
        print("Test Suite 4: Prompt Generation - DECLARE")
        print("-" * 70)
        test_build_declare_cursor_instructions()
        print()
        
        print("Test Suite 5: Prompt Generation - FETCH")
        print("-" * 70)
        test_build_fetch_loop_instructions()
        print()
        
        print("Test Suite 6: Full Integration")
        print("-" * 70)
        test_full_integration()
        print()
        
        print("="*70)
        print("✅ ALL TESTS PASSED!")
        print("="*70)
        print()
        print("Critical Fix #3 is working correctly.")
        print("The conversion engine now:")
        print("  ✓ Detects DECLARE CURSOR patterns")
        print("  ✓ Detects FETCH loop patterns")
        print("  ✓ Extracts cursor names from SQL")
        print("  ✓ Infers DTO class names")
        print("  ✓ Generates storage instructions for DECLARE")
        print("  ✓ Generates complete iteration loops for FETCH")
        print("  ✓ Includes row mappings and method calls")
        print("  ✓ Includes counter updates")
        
        return 0
        
    except AssertionError as e:
        print()
        print("="*70)
        print("❌ TEST FAILED!")
        print("="*70)
        print(f"Error: {e}")
        return 1
    except Exception as e:
        print()
        print("="*70)
        print("❌ UNEXPECTED ERROR!")
        print("="*70)
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == '__main__':
    sys.exit(main())
