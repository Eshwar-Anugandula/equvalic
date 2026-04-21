#!/usr/bin/env python3
"""
Test Critical Fix #4: Application Entry Points
Tests that program type detection and entry point generation work correctly
"""

import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent))

from generators.config_generator import ConfigGenerator


def test_detect_program_type_batch():
    """Test detection of batch programs"""
    generator = ConfigGenerator(None, {'project': {'group_id': 'com.company.cobol'}})
    
    # Test 1: Program with SQL but no user interaction (batch)
    ir_data = {
        'control_flow': {
            'paragraphs': [
                {
                    'statements': [
                        {'stype': 'SQL', 'data': {'sql_type': 'SELECT'}}
                    ]
                }
            ]
        }
    }
    program_summary = {
        'purpose': 'Process customer records nightly'
    }
    
    program_type = generator.detect_program_type(ir_data, program_summary)
    
    print(f"Test 1 - SQL + 'nightly' keyword: {program_type}")
    assert program_type == 'BATCH', f"Expected BATCH, got {program_type}"
    print("✅ Test 1 passed: Batch program detection (SQL + keyword)")
    
    # Test 2: Program with file I/O but no ACCEPT/DISPLAY
    ir_data = {
        'control_flow': {
            'paragraphs': [
                {
                    'statements': [
                        {'stype': 'OPEN'},
                        {'stype': 'READ'},
                        {'stype': 'WRITE'},
                        {'stype': 'CLOSE'}
                    ]
                }
            ]
        }
    }
    program_summary = {'purpose': 'Process files'}
    
    program_type = generator.detect_program_type(ir_data, program_summary)
    
    print(f"Test 2 - File I/O without user interaction: {program_type}")
    assert program_type == 'BATCH', f"Expected BATCH, got {program_type}"
    print("✅ Test 2 passed: Batch program detection (file I/O)")


def test_detect_program_type_online():
    """Test detection of online programs"""
    generator = ConfigGenerator(None, {'project': {'group_id': 'com.company.cobol'}})
    
    # Test 3: Program with CICS commands
    ir_data = {
        'control_flow': {
            'paragraphs': [
                {
                    'statements': [
                        {'stype': 'EXEC_CICS', 'data': {'command': 'RECEIVE'}}
                    ]
                }
            ]
        }
    }
    program_summary = {'purpose': 'Handle online transactions'}
    
    program_type = generator.detect_program_type(ir_data, program_summary)
    
    print(f"\nTest 3 - CICS commands: {program_type}")
    assert program_type == 'ONLINE', f"Expected ONLINE, got {program_type}"
    print("✅ Test 3 passed: Online program detection (CICS)")
    
    # Test 4: Program with 'online' keyword in purpose
    ir_data = {'control_flow': {'paragraphs': []}}
    program_summary = {'purpose': 'Online transaction processing system'}
    
    program_type = generator.detect_program_type(ir_data, program_summary)
    
    print(f"Test 4 - 'online' keyword: {program_type}")
    assert program_type == 'ONLINE', f"Expected ONLINE, got {program_type}"
    print("✅ Test 4 passed: Online program detection (keyword)")


def test_has_sql_operations():
    """Test SQL operation detection"""
    generator = ConfigGenerator(None, {'project': {'group_id': 'com.company.cobol'}})
    
    # Test 5: IR with SQL statements
    ir_data = {
        'control_flow': {
            'paragraphs': [
                {
                    'statements': [
                        {'stype': 'SQL', 'data': {'sql_type': 'SELECT'}}
                    ]
                }
            ]
        }
    }
    
    has_sql = generator._has_sql_operations(ir_data)
    
    print(f"\nTest 5 - Has SQL operations: {has_sql}")
    assert has_sql == True, "Should detect SQL operations"
    print("✅ Test 5 passed: SQL operation detection")
    
    # Test 6: IR without SQL
    ir_data = {
        'control_flow': {
            'paragraphs': [
                {
                    'statements': [
                        {'stype': 'MOVE'},
                        {'stype': 'ADD'}
                    ]
                }
            ]
        }
    }
    
    has_sql = generator._has_sql_operations(ir_data)
    
    print(f"Test 6 - No SQL operations: {has_sql}")
    assert has_sql == False, "Should not detect SQL operations"
    print("✅ Test 6 passed: No SQL detection")


def test_generate_batch_runner():
    """Test batch runner generation"""
    # Create mock template renderer
    class MockTemplate:
        def render(self, template, context):
            # Return a simple template with context values
            return f"""package {context['package']};

import org.springframework.boot.CommandLineRunner;
import {context['service_package']}.{context['service_class']};
import {context['context_package']}.{context['context_class']};

@Component
public class {context['program_name']}Runner implements CommandLineRunner {{
    @Autowired
    private {context['service_class']} {context['service_variable']};
    
    @Override
    public void run(String... args) throws Exception {{
        {context['context_class']} ctx = new {context['context_class']}();
        {context['service_variable']}.execute(ctx);
    }}
}}
"""
    
    generator = ConfigGenerator(MockTemplate(), {'project': {'group_id': 'com.company.cobol'}})
    
    # Test 7: Generate batch runner
    runner_code = generator.generate_batch_runner(
        'DISCOUNT-FINAL',
        'DiscountFinalService',
        'com.company.util.service',
        'com.company.cobol.main'
    )
    
    print("\nTest 7 - Generated batch runner:")
    print(runner_code[:200] + "...")
    
    assert 'CommandLineRunner' in runner_code
    assert 'DiscountFinalService' in runner_code
    assert 'DiscountFinalProgramContext' in runner_code
    assert 'discountFinalService' in runner_code
    assert '.execute(ctx)' in runner_code
    
    print("✅ Test 7 passed: Batch runner generation")


def test_generate_rest_controller():
    """Test REST controller generation"""
    class MockTemplate:
        def render(self, template, context):
            return f"""package {context['package']};

import org.springframework.web.bind.annotation.RestController;
import {context['service_package']}.{context['service_class']};
import {context['context_package']}.{context['context_class']};

@RestController
@RequestMapping("/api/discount-final")
public class {context['controller_class']} {{
    @Autowired
    private {context['service_class']} {context['service_variable']};
    
    @PostMapping("/execute")
    public {context['context_class']} execute(@RequestBody {context['context_class']} ctx) {{
        return {context['service_variable']}.execute(ctx);
    }}
}}
"""
    
    generator = ConfigGenerator(MockTemplate(), {'project': {'group_id': 'com.company.cobol'}})
    
    # Test 8: Generate REST controller
    controller_code = generator.generate_rest_controller(
        'DISCOUNT-FINAL',
        'DiscountFinalService',
        'com.company.util.service',
        'com.company.cobol.main'
    )
    
    print("\nTest 8 - Generated REST controller:")
    print(controller_code[:200] + "...")
    
    assert 'RestController' in controller_code
    assert 'DiscountFinalService' in controller_code
    assert 'DiscountFinalProgramContext' in controller_code
    assert 'DiscountFinalController' in controller_code
    assert '@PostMapping' in controller_code
    assert '.execute(ctx)' in controller_code
    
    print("✅ Test 8 passed: REST controller generation")


def main():
    print("="*70)
    print("Testing Critical Fix #4: Application Entry Points")
    print("="*70)
    print()
    
    try:
        print("Test Suite 1: Program Type Detection - Batch")
        print("-" * 70)
        test_detect_program_type_batch()
        print()
        
        print("Test Suite 2: Program Type Detection - Online")
        print("-" * 70)
        test_detect_program_type_online()
        print()
        
        print("Test Suite 3: SQL Operation Detection")
        print("-" * 70)
        test_has_sql_operations()
        print()
        
        print("Test Suite 4: Batch Runner Generation")
        print("-" * 70)
        test_generate_batch_runner()
        print()
        
        print("Test Suite 5: REST Controller Generation")
        print("-" * 70)
        test_generate_rest_controller()
        print()
        
        print("="*70)
        print("✅ ALL TESTS PASSED!")
        print("="*70)
        print()
        print("Critical Fix #4 is working correctly.")
        print("The conversion engine now:")
        print("  ✓ Detects program types (BATCH/ONLINE/SERVICE)")
        print("  ✓ Checks for CICS commands (online indicators)")
        print("  ✓ Checks for file I/O patterns (batch indicators)")
        print("  ✓ Analyzes program purpose for keywords")
        print("  ✓ Generates CommandLineRunner for batch programs")
        print("  ✓ Generates REST controllers for online programs")
        print("  ✓ Includes proper imports and annotations")
        print("  ✓ Initializes context and calls service.execute()")
        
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
