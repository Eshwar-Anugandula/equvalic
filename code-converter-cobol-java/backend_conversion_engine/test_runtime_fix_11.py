"""
Test for Runtime Fix #11: Connection Management Paradigm
Tests that prompt includes Spring Boot connection management instructions
"""

import pytest
import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.prompt_builder import PromptBuilder


def test_connection_instructions_method_exists():
    """Test that connection management instructions method exists"""
    builder = PromptBuilder()
    
    # Check that method exists
    assert hasattr(builder, '_build_connection_management_section'), \
        "PromptBuilder should have _build_connection_management_section method"
    
    print("✅ Fix #11: Connection management method exists")


def test_connection_instructions_content():
    """Test that connection instructions have correct content"""
    builder = PromptBuilder()
    
    # Create IR with CONNECT statement
    ir_statements = [
        {
            'stype': 'SQL',
            'data': {
                'statement': 'EXEC SQL CONNECT :username IDENTIFIED BY :passwd USING :dbname END-EXEC'
            }
        }
    ]
    
    instructions = builder._build_connection_management_section(ir_statements)
    
    # Assertions
    assert instructions != "", "Should return instructions for CONNECT statement"
    assert 'Spring Boot' in instructions, "Should mention Spring Boot"
    assert 'DataSource' in instructions, "Should mention DataSource"
    assert 'DO NOT' in instructions, "Should have DO NOT warnings"
    assert 'validate username/password' in instructions.lower(), \
        "Should warn against validating credentials"
    assert 'Connection pooling' in instructions or 'connection' in instructions.lower(), \
        "Should mention connection management"
    
    print("✅ Fix #11: Connection instructions have correct content")


def test_no_instructions_without_connect():
    """Test that no instructions are returned without CONNECT/DISCONNECT"""
    builder = PromptBuilder()
    
    # Create IR without CONNECT statement
    ir_statements = [
        {
            'stype': 'MOVE',
            'data': {'source': '0', 'targets': ['WS-COUNT']}
        },
        {
            'stype': 'DISPLAY',
            'data': {'message': 'Hello World'}
        }
    ]
    
    instructions = builder._build_connection_management_section(ir_statements)
    
    # Should return empty string
    assert instructions == "", \
        "Should return empty string when no CONNECT/DISCONNECT statements"
    
    print("✅ Fix #11: No instructions without CONNECT/DISCONNECT")


def test_disconnect_statement_detected():
    """Test that DISCONNECT statements are detected"""
    builder = PromptBuilder()
    
    # Create IR with DISCONNECT statement
    ir_statements = [
        {
            'stype': 'SQL',
            'data': {
                'statement': 'EXEC SQL DISCONNECT ALL END-EXEC'
            }
        }
    ]
    
    instructions = builder._build_connection_management_section(ir_statements)
    
    # Should return instructions
    assert instructions != "", "Should return instructions for DISCONNECT statement"
    assert 'DISCONNECT' in instructions or 'disconnect' in instructions.lower(), \
        "Should mention DISCONNECT"
    
    print("✅ Fix #11: DISCONNECT statements detected")


def test_instructions_in_prompt():
    """Test that connection instructions are included in full prompt"""
    builder = PromptBuilder()
    
    method_def = {
        'name': 'connectDb',
        'parameters': [{'name': 'ctx', 'type': 'ProgramContext'}],
        'mapped_from_paragraph': '1000-CONNECT-DB'
    }
    
    context = {
        'ir_statements': [
            {
                'stype': 'SQL',
                'data': {
                    'statement': 'EXEC SQL CONNECT :username IDENTIFIED BY :passwd USING :dbname END-EXEC'
                }
            }
        ],
        'variable_mapping': {},
        'paragraph_summary': {}
    }
    
    prompt = builder.build_prompt(method_def, context, 'STANDARD')
    
    # Check that connection instructions are in the prompt
    assert 'Spring Boot' in prompt or 'DataSource' in prompt, \
        "Prompt should include Spring Boot connection management instructions"
    
    print("✅ Fix #11: Connection instructions included in prompt")


def test_instructions_warn_against_validation():
    """Test that instructions explicitly warn against credential validation"""
    builder = PromptBuilder()
    
    ir_statements = [
        {
            'stype': 'SQL',
            'data': {
                'statement': 'EXEC SQL CONNECT :username IDENTIFIED BY :passwd USING :dbname END-EXEC'
            }
        }
    ]
    
    instructions = builder._build_connection_management_section(ir_statements)
    
    # Should warn against validation
    assert 'DO NOT' in instructions, "Should have DO NOT warnings"
    assert 'validate' in instructions.lower() or 'validation' in instructions.lower(), \
        "Should warn against validation"
    assert 'username' in instructions.lower() or 'credentials' in instructions.lower(), \
        "Should mention credentials"
    
    print("✅ Fix #11: Instructions warn against credential validation")


def test_instructions_explain_spring_paradigm():
    """Test that instructions explain Spring Boot paradigm"""
    builder = PromptBuilder()
    
    ir_statements = [
        {
            'stype': 'SQL',
            'data': {
                'statement': 'EXEC SQL CONNECT :username IDENTIFIED BY :passwd USING :dbname END-EXEC'
            }
        }
    ]
    
    instructions = builder._build_connection_management_section(ir_statements)
    
    # Should explain Spring paradigm
    assert 'automatic' in instructions.lower() or 'automatically' in instructions.lower(), \
        "Should mention automatic management"
    assert 'Spring' in instructions, "Should mention Spring"
    assert 'DataSource' in instructions or 'connection' in instructions.lower(), \
        "Should mention DataSource or connection management"
    
    print("✅ Fix #11: Instructions explain Spring Boot paradigm")


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
