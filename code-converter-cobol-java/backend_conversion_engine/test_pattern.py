#!/usr/bin/env python3
import re
import sys

# Add current dir to path
sys.path.insert(0, '.')

# Test 1: Direct regex test
test_code = """if (ctx.getHcustid() != null && ctx.getHcustid().compareTo(java.math.BigDecimal.ZERO) == 0) {"""
pattern = r'ctx\.getHcustid\s*\(\s*\)\s*!=\s*null\s*&&\s*ctx\.getHcustid\s*\(\s*\)\.compareTo\s*\(\s*java\.math\.BigDecimal\.ZERO\s*\)\s*==\s*0'

match = re.search(pattern, test_code)
print(f"Direct regex test:")
print(f"  Pattern matches: {match is not None}")
if match:
    replacement = 'ctx.getSqlCode() != null && ctx.getSqlCode() == 0'
    result = re.sub(pattern, replacement, test_code)
    print(f"  Original: {test_code}")
    print(f"  Fixed:    {result}")

# Test 2: Test pattern library
print("\nPattern Library test:")
try:
    from core.pattern_library import get_pattern_library
    pl = get_pattern_library()
    
    # Count patterns
    total = sum(len(p) for p in pl._patterns.values())
    print(f"  Total patterns loaded: {total}")
    
    # Apply patterns to test code
    fixed, fixes = pl.apply_all_fixes(test_code)
    print(f"  Fixes applied: {len(fixes)}")
    for f in fixes:
        print(f"    - {f.get('name')}: {f.get('description')}")
    print(f"  Result: {fixed}")
except Exception as e:
    print(f"  Error: {e}")
    import traceback
    traceback.print_exc()
