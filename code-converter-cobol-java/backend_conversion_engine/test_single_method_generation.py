#!/usr/bin/env python3
"""
Test single method generation from COBOL paragraph
"""

import sys
import json
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent))

from core.llm_client import LLMClient
from utils.prompt_builder import PromptBuilder
from generators.service_generator import ServiceGenerator


def main():
    print("=" * 70)
    print("🧪 SINGLE METHOD GENERATION TEST")
    print("=" * 70)
    print()
    
    # Load IR.json
    ir_path = Path("backend_engine_cbl_java/output/bhuvan1030/analysis/analysis/batch_BANKING/ir/IR.json")
    print(f"📁 Loading IR.json from: {ir_path}")
    
    with open(ir_path, 'r') as f:
        ir_data = json.load(f)
    
    # Get first paragraph
    control_flow = ir_data.get('control_flow', {})
    paragraphs = control_flow.get('paragraphs', [])
    
    if not paragraphs:
        print("❌ No paragraphs found in IR.json")
        return 1
    
    # Find a simple paragraph (VALIDATE-ACCOUNT-NUMBER)
    test_paragraph = None
    for p in paragraphs:
        if p.get('name') == 'VALIDATE-ACCOUNT-NUMBER':
            test_paragraph = p
            break
    
    if not test_paragraph:
        test_paragraph = paragraphs[3]  # Use 4th paragraph
    
    print(f"✅ Found {len(paragraphs)} paragraphs")
    print(f"📝 Testing with: {test_paragraph.get('name', 'UNKNOWN')}")
    print()
    
    # Initialize LLM client
    print("🔄 Initializing LLM client...")
    try:
        llm = LLMClient(provider='openai', model='gpt-4', temperature=0.2)
        print("✅ LLM client initialized")
    except Exception as e:
        print(f"❌ LLM client initialization failed: {e}")
        return 1
    
    # Initialize prompt builder
    prompt_builder = PromptBuilder()
    
    # Build method definition
    method_def = {
        'name': 'validateAccountNumber',
        'mapped_from_paragraph': test_paragraph.get('name', 'UNKNOWN'),
        'return_type': 'void',
        'parameters': [
            {'type': 'BankingProgramContext', 'name': 'ctx'}
        ]
    }
    
    # Build context
    statements = test_paragraph.get('statements', [])
    print(f"📊 Paragraph has {len(statements)} statements")
    
    context = {
        'ir_statements': statements,
        'variable_mapping': {
            'VALIDATION-FLAG': {'java_name': 'validationFlag', 'type': 'String'},
            'INPUT-ACCOUNT-NUMBER': {'java_name': 'inputAccountNumber', 'type': 'Integer'},
            'ERROR-MESSAGE': {'java_name': 'errorMessage', 'type': 'String'}
        },
        'paragraph_summary': {
            'summary': 'Validates account number input',
            'business_rules': ['Account number must not be empty', 'Account number must be numeric']
        },
        'entities': [
            {'name': 'AccountRecord'},
            {'name': 'TransactionRecord'}
        ],
        'repositories': [
            {'name': 'AccountRecordRepository'},
            {'name': 'TransactionRecordRepository'}
        ],
        'complexity': 3
    }
    
    # Build prompt
    print("🔄 Building LLM prompt...")
    prompt = prompt_builder.build_prompt(method_def, context, 'MINIMAL')
    
    print(f"📊 Prompt length: {len(prompt)} characters")
    print()
    print("📄 Prompt Preview (first 500 chars):")
    print("-" * 70)
    print(prompt[:500])
    print("...")
    print("-" * 70)
    print()
    
    # Call LLM
    print("🔄 Calling OpenAI API...")
    print("⏱️  This may take 10-30 seconds...")
    print()
    
    try:
        response = llm.generate(
            prompt=prompt,
            temperature=0.2,
            max_tokens=1000
        )
        
        print("✅ API call successful!")
        print(f"📊 Call count: {llm.call_count}")
        print(f"💵 Estimated cost: ${llm.estimated_cost:.2f}")
        print()
        print("📄 Generated Method:")
        print("=" * 70)
        print(response)
        print("=" * 70)
        print()
        
        # Save to file
        output_file = Path("test_generated_method.java")
        with open(output_file, 'w') as f:
            f.write(response)
        print(f"💾 Saved to: {output_file}")
        
        return 0
        
    except Exception as e:
        print(f"❌ API call failed: {e}")
        return 1


if __name__ == '__main__':
    sys.exit(main())
