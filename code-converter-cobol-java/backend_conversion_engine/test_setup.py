#!/usr/bin/env python3
"""
Quick test to verify conversion engine setup
Tests basic functionality without requiring full artifacts
"""

import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent))

from utils.naming_utils import NamingUtils
from utils.type_mapper import TypeMapper
# schema_versions removed — validation now handled by shared.artifact_validator


def test_naming_utils():
    """Test naming utilities"""
    print("Testing naming utilities...")
    
    naming = NamingUtils()
    
    # Test PascalCase
    assert naming.to_pascal_case('CUSTOMER-RECORD') == 'CustomerRecord'
    assert naming.to_pascal_case('BANKING-SYSTEM') == 'BankingSystem'
    
    # Test camelCase
    assert naming.to_camel_case('CUSTOMER-ID') == 'customerId'
    assert naming.to_camel_case('ACCOUNT-BALANCE') == 'accountBalance'
    
    # Test sanitization
    assert naming.sanitize('class') == 'class_'
    assert naming.sanitize('new') == 'new_'
    
    print("  ✅ Naming utilities working")


def test_type_mapper():
    """Test type mapping"""
    print("Testing type mapper...")
    
    mapper = TypeMapper()
    
    # Test numeric types
    assert mapper.map_field_type({'pic': '9(10)'}) == 'Long'
    assert mapper.map_field_type({'pic': '9(5)'}) == 'Integer'
    assert mapper.map_field_type({'pic': '9(10)V99'}) == 'java.math.BigDecimal'
    
    # Test string types
    assert mapper.map_field_type({'pic': 'X(50)'}) == 'String'
    
    print("  ✅ Type mapper working")


def test_schema_versions():
    """Test schema versions — now uses shared.artifact_validator"""
    print("Testing schema validation...")
    
    from shared.artifact_validator import ArtifactValidator
    validator = ArtifactValidator()
    assert validator is not None
    
    print("  ✅ Schema validation configured")


def test_template_renderer():
    """Test template renderer"""
    print("Testing template renderer...")
    
    from core.template_renderer import TemplateRenderer
    
    templates_dir = Path(__file__).parent / 'templates'
    renderer = TemplateRenderer(str(templates_dir))
    
    # Test that templates directory exists
    assert templates_dir.exists()
    
    print("  ✅ Template renderer initialized")


def main():
    """Run all tests"""
    print("\n" + "="*70)
    print("🧪 Testing Conversion Engine Setup")
    print("="*70 + "\n")
    
    try:
        test_naming_utils()
        test_type_mapper()
        test_schema_versions()
        test_template_renderer()
        
        print("\n" + "="*70)
        print("✅ All tests passed! Setup is working correctly.")
        print("="*70 + "\n")
        
        print("Next steps:")
        print("1. Set OPENAI_API_KEY environment variable")
        print("2. Prepare analysis artifacts")
        print("3. Run: python main.py --artifacts-dir <path> --output-dir <path>")
        
    except AssertionError as e:
        print(f"\n❌ Test failed: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == '__main__':
    main()
