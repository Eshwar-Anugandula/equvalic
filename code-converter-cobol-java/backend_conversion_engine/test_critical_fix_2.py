#!/usr/bin/env python3
"""
Test Critical Fix #2: Method Call Wiring (PERFORM Analysis)
Tests that COBOL PERFORM statements are properly extracted and converted to method calls
"""

import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent))

from generators.service_generator import ServiceGenerator
from utils.prompt_builder import PromptBuilder
from utils.naming_utils import NamingUtils


def test_extract_perform_calls():
    """Test extraction of PERFORM statements from paragraph"""
    # Create mock service generator (without LLM)
    generator = ServiceGenerator(None, None, {'generation': {}})
    
    # Test 1: Simple PERFORM statements
    paragraph = {
        'name': 'MAIN-RTN',
        'statements': [
            {
                'stype': 'PERFORM',
                'data': {
                    'perform_type': 'procedure',
                    'target': '1000-CONNECT-DB',
                    'condition': None,
                    'loop_type': None
                }
            },
            {
                'stype': 'PERFORM',
                'data': {
                    'perform_type': 'procedure',
                    'target': '2000-PROCESS-CUSTOMERS',
                    'condition': None,
                    'loop_type': None
                }
            },
            {
                'stype': 'PERFORM',
                'data': {
                    'perform_type': 'procedure',
                    'target': '3000-DISCONNECT-DB',
                    'condition': None,
                    'loop_type': None
                }
            }
        ]
    }
    
    performs = generator._extract_perform_calls(paragraph)
    
    print(f"Extracted {len(performs)} PERFORM calls:")
    for p in performs:
        print(f"  - {p['target']} -> {p['method_name']}()")
    
    assert len(performs) == 3, f"Expected 3 PERFORM calls, got {len(performs)}"
    assert performs[0]['target'] == '1000-CONNECT-DB'
    assert performs[0]['method_name'] == 'connectDb'
    assert performs[1]['target'] == '2000-PROCESS-CUSTOMERS'
    assert performs[1]['method_name'] == 'processCustomers'
    assert performs[2]['target'] == '3000-DISCONNECT-DB'
    assert performs[2]['method_name'] == 'disconnectDb'
    
    print("✅ Test 1 passed: Simple PERFORM statements")


def test_extract_perform_until():
    """Test extraction of PERFORM UNTIL statements"""
    generator = ServiceGenerator(None, None, {'generation': {}})
    
    # Test 2: PERFORM UNTIL loop
    paragraph = {
        'name': '2000-PROCESS-RECORDS',
        'statements': [
            {
                'stype': 'PERFORM',
                'data': {
                    'perform_type': 'until',
                    'target': '2100-READ-RECORD',
                    'condition': 'WS-EOF',
                    'loop_type': 'until'
                }
            }
        ]
    }
    
    performs = generator._extract_perform_calls(paragraph)
    
    print(f"\nExtracted PERFORM UNTIL:")
    for p in performs:
        print(f"  - {p['target']} UNTIL {p['condition']} -> {p['method_name']}()")
    
    assert len(performs) == 1
    assert performs[0]['target'] == '2100-READ-RECORD'
    assert performs[0]['method_name'] == 'readRecord'
    assert performs[0]['perform_type'] == 'until'
    assert performs[0]['condition'] == 'WS-EOF'
    
    print("✅ Test 2 passed: PERFORM UNTIL statement")


def test_build_perform_calls_section():
    """Test prompt builder generates correct PERFORM instructions"""
    builder = PromptBuilder()
    
    # Test 3: Build prompt section with PERFORM calls
    perform_calls = [
        {
            'target': '1000-INITIALIZE',
            'method_name': 'initialize',
            'perform_type': 'procedure',
            'condition': None,
            'loop_type': None
        },
        {
            'target': '2000-PROCESS-RECORDS',
            'method_name': 'processRecords',
            'perform_type': 'until',
            'condition': 'WS-EOF',
            'loop_type': 'until'
        },
        {
            'target': '9000-TERMINATE',
            'method_name': 'terminate',
            'perform_type': 'procedure',
            'condition': None,
            'loop_type': None
        }
    ]
    
    section = builder._build_perform_calls_section(perform_calls)
    
    print("\nGenerated prompt section:")
    print(section)
    
    # Verify section contains critical elements
    assert 'CRITICAL: METHOD CALLS REQUIRED' in section
    assert 'initialize(ctx)' in section
    assert 'processRecords(ctx)' in section
    assert 'terminate(ctx)' in section
    assert 'PERFORM 1000-INITIALIZE' in section
    assert 'PERFORM 2000-PROCESS-RECORDS UNTIL WS-EOF' in section
    assert 'while' in section  # Should have while loop for UNTIL
    
    print("✅ Test 3 passed: Prompt section generation")


def test_full_integration():
    """Test full integration with service generator context"""
    generator = ServiceGenerator(None, None, {'generation': {}})
    
    # Test 4: Full context building
    paragraph = {
        'name': 'MAIN-RTN',
        'statements': [
            {
                'stype': 'PERFORM',
                'data': {
                    'perform_type': 'procedure',
                    'target': '1000-CONNECT-DB'
                }
            },
            {
                'stype': 'PERFORM',
                'data': {
                    'perform_type': 'procedure',
                    'target': '2000-PROCESS-CUSTOMERS'
                }
            }
        ]
    }
    
    # Extract PERFORM calls
    performs = generator._extract_perform_calls(paragraph)
    
    # Build context (simulating what happens in _generate_method_from_paragraph)
    context = {
        'ir_statements': paragraph['statements'],
        'variable_mapping': {},
        'paragraph_summary': {'summary': 'Main routine'},
        'entities': [],
        'repositories': [],
        'complexity': 5,
        'service_dependencies': [],
        'all_paragraphs': ['1000-CONNECT-DB', '2000-PROCESS-CUSTOMERS', '3000-DISCONNECT-DB'],
        'perform_calls': performs  # CRITICAL FIX #2: This is now included!
    }
    
    # Build prompt
    builder = PromptBuilder()
    method_def = {
        'name': 'mainRtn',
        'return_type': 'void',
        'parameters': [{'type': 'ProgramContext', 'name': 'ctx'}]
    }
    
    prompt = builder.build_prompt(method_def, context, 'STANDARD')
    
    print("\nGenerated prompt contains:")
    print(f"  - PERFORM calls section: {'✓' if 'METHOD CALLS REQUIRED' in prompt else '✗'}")
    print(f"  - connectDb(ctx) call: {'✓' if 'connectDb(ctx)' in prompt else '✗'}")
    print(f"  - processCustomers(ctx) call: {'✓' if 'processCustomers(ctx)' in prompt else '✗'}")
    
    # Verify prompt contains PERFORM instructions
    assert 'METHOD CALLS REQUIRED' in prompt
    assert 'connectDb(ctx)' in prompt
    assert 'processCustomers(ctx)' in prompt
    assert 'PERFORM 1000-CONNECT-DB' in prompt
    assert 'PERFORM 2000-PROCESS-CUSTOMERS' in prompt
    
    print("✅ Test 4 passed: Full integration with prompt builder")


def main():
    print("="*70)
    print("Testing Critical Fix #2: Method Call Wiring (PERFORM Analysis)")
    print("="*70)
    print()
    
    try:
        print("Test Suite 1: PERFORM Statement Extraction")
        print("-" * 70)
        test_extract_perform_calls()
        print()
        
        print("Test Suite 2: PERFORM UNTIL Extraction")
        print("-" * 70)
        test_extract_perform_until()
        print()
        
        print("Test Suite 3: Prompt Section Generation")
        print("-" * 70)
        test_build_perform_calls_section()
        print()
        
        print("Test Suite 4: Full Integration")
        print("-" * 70)
        test_full_integration()
        print()
        
        print("="*70)
        print("✅ ALL TESTS PASSED!")
        print("="*70)
        print()
        print("Critical Fix #2 is working correctly.")
        print("The service generator now:")
        print("  ✓ Extracts PERFORM statements from paragraphs")
        print("  ✓ Converts COBOL paragraph names to Java method names")
        print("  ✓ Handles PERFORM UNTIL loops")
        print("  ✓ Generates explicit method call instructions in prompts")
        print("  ✓ Ensures LLM knows to call methods instead of leaving TODOs")
        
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
