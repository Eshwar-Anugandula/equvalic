"""
Test Suite for High Priority Fix #6: Error Handling Variables

Tests:
1. Error handling paragraph detection
2. Error handling instructions generation
3. Correct variable usage in prompts
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from utils.prompt_builder import PromptBuilder


def test_error_paragraph_detection():
    """Test 1: Detect error handling paragraphs by name"""
    print("\nTest Suite 1: Error Paragraph Detection")
    print("-" * 70)
    
    builder = PromptBuilder()
    
    # Test error handling paragraph names
    error_names = [
        'errorRtn',
        'sqlErrorHandler',
        'handleException',
        'abortTransaction',
        'errorCleanup'
    ]
    
    for name in error_names:
        instructions = builder._build_error_handling_section(name, {})
        print(f"Test - Method '{name}': {'✅ Detected' if instructions else '❌ Not detected'}")
        assert instructions, f"Error handling not detected for {name}"
    
    print("✅ Test 1 passed: Error paragraph name detection")
    
    # Test non-error paragraphs
    normal_names = [
        'processCustomers',
        'calculateDiscount',
        'mainRtn',
        'initialize'
    ]
    
    for name in normal_names:
        instructions = builder._build_error_handling_section(name, {})
        print(f"Test - Method '{name}': {'❌ False positive' if instructions else '✅ Correctly ignored'}")
        assert not instructions, f"False positive for {name}"
    
    print("✅ Test 2 passed: Non-error paragraphs ignored")


def test_error_paragraph_detection_by_summary():
    """Test 2: Detect error handling by paragraph summary"""
    print("\nTest Suite 2: Error Detection by Summary")
    print("-" * 70)
    
    builder = PromptBuilder()
    
    # Test with error-related summary
    summary_with_error = {
        'summary': 'Handle SQL error and rollback transaction'
    }
    
    instructions = builder._build_error_handling_section('handleDbOperation', summary_with_error)
    
    print(f"Test 1 - Summary contains 'SQL error': {'✅ Detected' if instructions else '❌ Not detected'}")
    assert instructions, "Error handling not detected from summary"
    print("✅ Test 1 passed: Error detection from summary")
    
    # Test with normal summary
    summary_normal = {
        'summary': 'Process customer records and calculate totals'
    }
    
    instructions = builder._build_error_handling_section('processRecords', summary_normal)
    
    print(f"Test 2 - Normal summary: {'❌ False positive' if instructions else '✅ Correctly ignored'}")
    assert not instructions, "False positive for normal summary"
    print("✅ Test 2 passed: Normal summaries ignored")


def test_error_handling_instructions_content():
    """Test 3: Verify error handling instructions contain correct guidance"""
    print("\nTest Suite 3: Error Handling Instructions Content")
    print("-" * 70)
    
    builder = PromptBuilder()
    
    instructions = builder._build_error_handling_section('errorRtn', {})
    
    print("Test 1 - Instructions generated:")
    print(instructions[:200] + "...")
    
    # Verify critical content is present
    assert 'getSqlCode()' in instructions, "getSqlCode() not mentioned"
    assert 'getSqlerrmc()' in instructions, "getSqlerrmc() not mentioned"
    assert 'SQLCODE' in instructions, "SQLCODE not mentioned"
    assert 'SQLERRMC' in instructions, "SQLERRMC not mentioned"
    
    print("✅ Test 1 passed: Correct variable names present")
    
    # Verify warnings about wrong variables
    assert 'getUsername()' in instructions, "Warning about getUsername() not present"
    assert 'WRONG' in instructions or 'wrong' in instructions.lower(), "Warning markers not present"
    
    print("✅ Test 2 passed: Warnings about wrong variables present")
    
    # Verify example code is present
    assert 'public void' in instructions, "Example code not present"
    assert 'TransactionAspectSupport' in instructions, "Rollback example not present"
    
    print("✅ Test 3 passed: Example code present")


def test_prompt_integration():
    """Test 4: Verify error handling instructions are integrated into prompts"""
    print("\nTest Suite 4: Prompt Integration")
    print("-" * 70)
    
    builder = PromptBuilder()
    
    # Build a prompt for an error handling method
    method_def = {
        'name': 'errorRtn',
        'parameters': [
            {'name': 'ctx', 'type': 'ProgramContext'}
        ],
        'mapped_from_paragraph': 'ERROR-RTN'
    }
    
    context = {
        'ir_statements': [
            {
                'stype': 'DISPLAY',
                'data': {
                    'items': ['SQLCODE', 'SQLERRMC']
                }
            }
        ],
        'variable_mapping': {
            'SQLCODE': {'java_name': 'sqlCode', 'type': 'Integer'},
            'SQLERRMC': {'java_name': 'sqlerrmc', 'type': 'String'}
        },
        'paragraph_summary': {
            'summary': 'Handle SQL errors and rollback'
        }
    }
    
    prompt = builder.build_prompt(method_def, context, 'STANDARD')
    
    print("Test 1 - Full prompt generated:")
    print(prompt[:300] + "...")
    
    # Verify error handling section is in the prompt
    assert 'ERROR HANDLING PARAGRAPH DETECTED' in prompt, "Error handling section not in prompt"
    assert 'getSqlCode()' in prompt, "getSqlCode() not in prompt"
    assert 'getSqlerrmc()' in prompt, "getSqlerrmc() not in prompt"
    
    print("✅ Test 1 passed: Error handling instructions in prompt")
    
    # Verify it appears early in the prompt (before requirements)
    error_section_pos = prompt.find('ERROR HANDLING PARAGRAPH DETECTED')
    requirements_pos = prompt.find('REQUIREMENTS')
    
    assert error_section_pos < requirements_pos, "Error handling section should appear before requirements"
    
    print("✅ Test 2 passed: Error handling section positioned correctly")


def test_non_error_prompt():
    """Test 5: Verify non-error methods don't get error handling instructions"""
    print("\nTest Suite 5: Non-Error Method Prompts")
    print("-" * 70)
    
    builder = PromptBuilder()
    
    # Build a prompt for a normal method
    method_def = {
        'name': 'processCustomers',
        'parameters': [
            {'name': 'ctx', 'type': 'ProgramContext'}
        ],
        'mapped_from_paragraph': 'PROCESS-CUSTOMERS'
    }
    
    context = {
        'ir_statements': [
            {
                'stype': 'PERFORM',
                'data': {
                    'target': 'CALCULATE-DISCOUNT'
                }
            }
        ],
        'variable_mapping': {
            'CUSTOMER-ID': {'java_name': 'customerId', 'type': 'String'}
        },
        'paragraph_summary': {
            'summary': 'Process customer records'
        }
    }
    
    prompt = builder.build_prompt(method_def, context, 'STANDARD')
    
    print("Test 1 - Normal method prompt generated")
    
    # Verify error handling section is NOT in the prompt
    assert 'ERROR HANDLING PARAGRAPH DETECTED' not in prompt, "Error handling section should not be in normal prompt"
    
    print("✅ Test 1 passed: No error handling instructions for normal methods")


if __name__ == '__main__':
    print("=" * 70)
    print("Testing High Priority Fix #6: Error Handling Variables")
    print("=" * 70)
    
    try:
        test_error_paragraph_detection()
        test_error_paragraph_detection_by_summary()
        test_error_handling_instructions_content()
        test_prompt_integration()
        test_non_error_prompt()
        
        print("\n" + "=" * 70)
        print("✅ ALL TESTS PASSED!")
        print("=" * 70)
        print("\nHigh Priority Fix #6 is working correctly.")
        print("The conversion engine now:")
        print("  ✓ Detects error handling paragraphs by name pattern")
        print("  ✓ Detects error handling from paragraph summaries")
        print("  ✓ Provides explicit instructions for SQL error variables")
        print("  ✓ Warns against using wrong variables (e.g., getUsername())")
        print("  ✓ Includes example code for proper error handling")
        print("  ✓ Integrates error handling instructions into prompts")
        print()
        
    except AssertionError as e:
        print(f"\n❌ Test failed: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Unexpected error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
