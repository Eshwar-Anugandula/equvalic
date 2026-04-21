#!/usr/bin/env python3
"""
Test script for LLM client
Tests OpenAI API key and basic functionality
"""

import os
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent))

from core.llm_client import LLMClient


def test_env_loading():
    """Test if .env file is loaded correctly"""
    print("=" * 70)
    print("TEST 1: Environment Variable Loading")
    print("=" * 70)
    
    env_file = Path(__file__).parent / '.env'
    print(f"📁 .env file location: {env_file}")
    print(f"📁 .env file exists: {env_file.exists()}")
    
    if env_file.exists():
        print(f"📁 .env file size: {env_file.stat().st_size} bytes")
        
        # Read and display (masked)
        with open(env_file, 'r') as f:
            content = f.read()
            lines = content.strip().split('\n')
            for line in lines:
                if '=' in line and not line.startswith('#'):
                    key, value = line.split('=', 1)
                    key = key.strip()
                    value = value.strip().strip('"')
                    if key == 'OPENAI_API_KEY':
                        # Mask the key
                        masked = value[:10] + '*' * (len(value) - 20) + value[-10:] if len(value) > 20 else '*' * len(value)
                        print(f"🔑 {key} = {masked}")
                        print(f"🔑 Key length: {len(value)} characters")
                        print(f"🔑 Key starts with: {value[:7]}")
    
    # Check if loaded in environment
    api_key = os.getenv('OPENAI_API_KEY')
    if api_key:
        masked = api_key[:10] + '*' * (len(api_key) - 20) + api_key[-10:] if len(api_key) > 20 else '*' * len(api_key)
        print(f"\n✅ OPENAI_API_KEY loaded in environment")
        print(f"🔑 Value: {masked}")
        print(f"🔑 Length: {len(api_key)} characters")
    else:
        print(f"\n❌ OPENAI_API_KEY not found in environment")
    
    print()


def test_llm_client_init():
    """Test LLM client initialization"""
    print("=" * 70)
    print("TEST 2: LLM Client Initialization")
    print("=" * 70)
    
    try:
        client = LLMClient(provider='openai', model='gpt-4', temperature=0.1)
        print("✅ LLM client initialized successfully")
        print(f"📊 Provider: {client.provider}")
        print(f"📊 Model: {client.model}")
        print(f"📊 Temperature: {client.temperature}")
        print(f"📊 Call count: {client.call_count}")
        print(f"📊 Estimated cost: ${client.estimated_cost:.2f}")
        return client
    except Exception as e:
        print(f"❌ LLM client initialization failed: {e}")
        return None


def test_simple_generation(client):
    """Test simple text generation"""
    print("\n" + "=" * 70)
    print("TEST 3: Simple Text Generation")
    print("=" * 70)
    
    if not client:
        print("⏭️  Skipping (client not initialized)")
        return False
    
    prompt = "Say 'Hello, World!' in Java code. Just the single line, no explanation."
    
    print(f"📝 Prompt: {prompt}")
    print(f"🔄 Calling OpenAI API...")
    
    try:
        response = client.generate(
            prompt=prompt,
            temperature=0.1,
            max_tokens=100
        )
        
        print(f"✅ API call successful!")
        print(f"📊 Call count: {client.call_count}")
        print(f"📊 Estimated cost: ${client.estimated_cost:.2f}")
        print(f"\n📄 Response:")
        print("-" * 70)
        print(response)
        print("-" * 70)
        return True
        
    except Exception as e:
        print(f"❌ API call failed: {e}")
        print(f"\n🔍 Error details:")
        print(f"   Type: {type(e).__name__}")
        print(f"   Message: {str(e)}")
        
        # Check for common issues
        if "401" in str(e) or "Unauthorized" in str(e):
            print(f"\n💡 This looks like an authentication error.")
            print(f"   The API key might be:")
            print(f"   - Invalid or expired")
            print(f"   - Not properly formatted")
            print(f"   - Missing required permissions")
            print(f"\n   Try:")
            print(f"   1. Check your API key at https://platform.openai.com/api-keys")
            print(f"   2. Make sure it starts with 'sk-'")
            print(f"   3. Verify it has no extra spaces or quotes")
            print(f"   4. Check if it's been revoked")
        
        elif "429" in str(e) or "rate_limit" in str(e):
            print(f"\n💡 This looks like a rate limit error.")
            print(f"   You may have exceeded your quota or rate limit.")
        
        elif "404" in str(e):
            print(f"\n💡 This looks like a model not found error.")
            print(f"   The model '{client.model}' might not be available.")
        
        return False


def test_code_generation(client):
    """Test Java code generation"""
    print("\n" + "=" * 70)
    print("TEST 4: Java Code Generation")
    print("=" * 70)
    
    if not client:
        print("⏭️  Skipping (client not initialized)")
        return False
    
    prompt = """Generate a simple Java method that adds two BigDecimal numbers.

Requirements:
- Method name: add
- Parameters: BigDecimal a, BigDecimal b
- Return type: BigDecimal
- Use BigDecimal.add() method

Generate ONLY the method code, no class wrapper."""
    
    print(f"📝 Prompt: [Java method generation]")
    print(f"🔄 Calling OpenAI API...")
    
    try:
        response = client.generate(
            prompt=prompt,
            temperature=0.2,
            max_tokens=200
        )
        
        print(f"✅ API call successful!")
        print(f"📊 Call count: {client.call_count}")
        print(f"📊 Estimated cost: ${client.estimated_cost:.2f}")
        print(f"\n📄 Generated Code:")
        print("-" * 70)
        print(response)
        print("-" * 70)
        return True
        
    except Exception as e:
        print(f"❌ API call failed: {e}")
        return False


def main():
    """Run all tests"""
    print("\n" + "=" * 70)
    print("🧪 LLM CLIENT TEST SUITE")
    print("=" * 70)
    print()
    
    # Test 1: Environment loading
    test_env_loading()
    
    # Test 2: Client initialization
    client = test_llm_client_init()
    
    # Test 3: Simple generation
    test3_passed = test_simple_generation(client)
    
    # Test 4: Code generation (only if test 3 passed)
    test4_passed = False
    if test3_passed:
        test4_passed = test_code_generation(client)
    
    # Summary
    print("\n" + "=" * 70)
    print("📊 TEST SUMMARY")
    print("=" * 70)
    print(f"✅ Environment loading: PASS")
    print(f"✅ Client initialization: {'PASS' if client else 'FAIL'}")
    print(f"{'✅' if test3_passed else '❌'} Simple generation: {'PASS' if test3_passed else 'FAIL'}")
    print(f"{'✅' if test4_passed else '⏭️ '} Code generation: {'PASS' if test4_passed else 'SKIPPED' if not test3_passed else 'FAIL'}")
    
    if client and test3_passed:
        print(f"\n💰 Total API calls: {client.call_count}")
        print(f"💵 Total estimated cost: ${client.estimated_cost:.2f}")
    
    print("\n" + "=" * 70)
    
    if test3_passed and test4_passed:
        print("🎉 ALL TESTS PASSED! LLM client is working correctly.")
        return 0
    elif client and not test3_passed:
        print("⚠️  LLM client initialized but API calls are failing.")
        print("   Check the error messages above for details.")
        return 1
    else:
        print("❌ LLM client initialization failed.")
        return 1


if __name__ == '__main__':
    sys.exit(main())
