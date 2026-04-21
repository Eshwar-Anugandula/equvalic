#!/usr/bin/env python3
"""
Test Phase 2: Business Logic Detection and Validation

This script tests the business logic detector and validator
to ensure they correctly identify and validate EVALUATE statements.
"""

import sys
import json
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent))

from core.business_logic_detector import BusinessLogicDetector
from core.business_logic_validator import BusinessLogicValidator


def test_detector():
    """Test business logic detector"""
    print("=" * 70)
    print("TEST 1: Business Logic Detector")
    print("=" * 70)
    print()
    
    # Sample IR with EVALUATE statement
    sample_ir = {
        "statements": [
            {
                "stype": "EVALUATE",
                "data": {
                    "subject": "TRUE",
                    "when_clauses": [
                        {
                            "condition": "HSALES<=50000",
                            "is_other": False,
                            "statements": [
                                {
                                    "stype": "MOVE",
                                    "data": {
                                        "source": "5.00",
                                        "targets": ["WRATE"],
                                        "line": 179
                                    }
                                }
                            ]
                        },
                        {
                            "condition": "HSALES<=100000",
                            "is_other": False,
                            "statements": [
                                {
                                    "stype": "MOVE",
                                    "data": {
                                        "source": "7.00",
                                        "targets": ["WRATE"],
                                        "line": 181
                                    }
                                }
                            ]
                        },
                        {
                            "condition": "HSALES<=200000",
                            "is_other": False,
                            "statements": [
                                {
                                    "stype": "MOVE",
                                    "data": {
                                        "source": "10.00",
                                        "targets": ["WRATE"],
                                        "line": 183
                                    }
                                }
                            ]
                        }
                    ],
                    "line": 177
                }
            },
            {
                "stype": "COMPUTE",
                "data": {
                    "target": "WAMT",
                    "expression": "HSALES * WRATE / 100",
                    "line": 185
                }
            }
        ]
    }
    
    detector = BusinessLogicDetector()
    patterns = detector.detect_in_paragraph(sample_ir)
    
    print("Detection Results:")
    print(f"  EVALUATE statements: {len(patterns['evaluate_statements'])}")
    print(f"  COMPUTE statements: {len(patterns['compute_statements'])}")
    print(f"  Complexity score: {patterns['complexity_score']}")
    print(f"  Has critical logic: {patterns['has_critical_logic']}")
    print()
    
    # Print report
    print(detector.generate_report(patterns))
    print()
    
    # Verify results
    assert len(patterns['evaluate_statements']) == 1, "Should detect 1 EVALUATE"
    assert len(patterns['compute_statements']) == 1, "Should detect 1 COMPUTE"
    assert patterns['has_critical_logic'] == True, "Should have critical logic"
    
    print("✅ Detector test PASSED")
    print()
    
    return patterns


def test_validator_success():
    """Test validator with correct code"""
    print("=" * 70)
    print("TEST 2: Validator - Correct Code (Should PASS)")
    print("=" * 70)
    print()
    
    # Sample patterns (from detector)
    patterns = {
        'evaluate_statements': [
            {
                'location': 'line 177',
                'subject': 'TRUE',
                'branches': 3,
                'has_other': False,
                'conditions': ['HSALES<=50000', 'HSALES<=100000', 'HSALES<=200000']
            }
        ],
        'compute_statements': [
            {
                'location': 'line 185',
                'target': 'WAMT',
                'expression': 'HSALES * WRATE / 100'
            }
        ],
        'nested_ifs': [],
        'conditional_moves': [],
        'complexity_score': 17,
        'has_critical_logic': True
    }
    
    # Correct Java code (from Phase 1 success)
    correct_code = """
    public void calculateDiscount(DiscountFinalProgramContext ctx) {
        BigDecimal hsales = ctx.getHsales();
        
        BigDecimal wrate;
        if (hsales.compareTo(new BigDecimal("50000")) <= 0) {
            wrate = new BigDecimal("5.00");
        } else if (hsales.compareTo(new BigDecimal("100000")) <= 0) {
            wrate = new BigDecimal("7.00");
        } else if (hsales.compareTo(new BigDecimal("200000")) <= 0) {
            wrate = new BigDecimal("10.00");
        } else {
            wrate = BigDecimal.ZERO;
        }
        ctx.setWrate(wrate);
        
        BigDecimal wamt = hsales.multiply(wrate).divide(new BigDecimal("100"));
        ctx.setWamt(wamt);
    }
    """
    
    validator = BusinessLogicValidator()
    result = validator.validate(patterns, correct_code, "calculateDiscount")
    
    print("Validation Results:")
    print(f"  Valid: {result['valid']}")
    print(f"  Score: {result['score']:.1f}/100")
    print(f"  Missing patterns: {len(result['missing_patterns'])}")
    print(f"  Errors: {len(result['errors'])}")
    print(f"  Warnings: {len(result['warnings'])}")
    print()
    
    # Print report
    print(validator.generate_report(result))
    print()
    
    # Verify results
    assert result['valid'] == True, "Should be valid"
    assert result['score'] >= 70.0, "Score should be >= 70"
    assert len(result['errors']) == 0, "Should have no errors"
    
    print("✅ Validator test (correct code) PASSED")
    print()
    
    return result


def test_validator_failure():
    """Test validator with incorrect code (missing EVALUATE)"""
    print("=" * 70)
    print("TEST 3: Validator - Incorrect Code (Should FAIL)")
    print("=" * 70)
    print()
    
    # Sample patterns (from detector)
    patterns = {
        'evaluate_statements': [
            {
                'location': 'line 177',
                'subject': 'TRUE',
                'branches': 3,
                'has_other': False,
                'conditions': ['HSALES<=50000', 'HSALES<=100000', 'HSALES<=200000']
            }
        ],
        'compute_statements': [
            {
                'location': 'line 185',
                'target': 'WAMT',
                'expression': 'HSALES * WRATE / 100'
            }
        ],
        'nested_ifs': [],
        'conditional_moves': [],
        'complexity_score': 17,
        'has_critical_logic': True
    }
    
    # Incorrect Java code (missing EVALUATE conversion - the bug we fixed in Phase 1)
    incorrect_code = """
    public void calculateDiscount(DiscountFinalProgramContext ctx) {
        BigDecimal hsales = ctx.getHsales();
        BigDecimal wrate = ctx.getWrate();  // ❌ Wrong - no calculation!
        
        BigDecimal wamt = hsales.multiply(wrate).divide(new BigDecimal("100"));
        ctx.setWamt(wamt);
    }
    """
    
    validator = BusinessLogicValidator()
    result = validator.validate(patterns, incorrect_code, "calculateDiscount")
    
    print("Validation Results:")
    print(f"  Valid: {result['valid']}")
    print(f"  Score: {result['score']:.1f}/100")
    print(f"  Missing patterns: {len(result['missing_patterns'])}")
    print(f"  Errors: {len(result['errors'])}")
    print(f"  Warnings: {len(result['warnings'])}")
    print()
    
    # Print report
    print(validator.generate_report(result))
    print()
    
    # Verify results
    assert result['valid'] == False, "Should be invalid"
    assert result['score'] < 70.0, "Score should be < 70"
    assert len(result['errors']) > 0, "Should have errors"
    assert len(result['missing_patterns']) > 0, "Should have missing patterns"
    
    # Check if retry is recommended
    should_retry = validator.should_retry(result)
    print(f"Should retry generation: {should_retry}")
    assert should_retry == True, "Should recommend retry"
    
    print("✅ Validator test (incorrect code) PASSED")
    print()
    
    return result


def test_real_ir():
    """Test with real IR from DISCOUNT-FINAL"""
    print("=" * 70)
    print("TEST 4: Real IR from DISCOUNT-FINAL.cbl")
    print("=" * 70)
    print()
    
    # Load real IR
    ir_path = Path(__file__).parent.parent / "backend_engine_cbl_java" / "output" / "sql_test3" / "analysis" / "analysis" / "batch_DISCOUNT-FINAL" / "ir" / "IR.json"
    
    if not ir_path.exists():
        print(f"⚠️  IR file not found: {ir_path}")
        print("   Skipping real IR test")
        return
    
    with open(ir_path, 'r') as f:
        ir_data = json.load(f)
    
    # Find the calculateDiscount paragraph (2510-CALCULATE-DISCOUNT)
    control_flow = ir_data.get('control_flow', {})
    paragraphs = control_flow.get('paragraphs', [])
    
    calc_discount_para = None
    for para in paragraphs:
        if '2510' in para.get('name', ''):
            calc_discount_para = para
            break
    
    if not calc_discount_para:
        print("⚠️  Could not find 2510-CALCULATE-DISCOUNT paragraph")
        print("   Skipping real IR test")
        return
    
    print(f"Found paragraph: {calc_discount_para.get('name')}")
    print()
    
    # Detect business logic
    detector = BusinessLogicDetector()
    patterns = detector.detect_in_paragraph(calc_discount_para)
    
    print("Detection Results:")
    print(f"  EVALUATE statements: {len(patterns['evaluate_statements'])}")
    print(f"  COMPUTE statements: {len(patterns['compute_statements'])}")
    print(f"  Complexity score: {patterns['complexity_score']}")
    print(f"  Has critical logic: {patterns['has_critical_logic']}")
    print()
    
    # Print detailed report
    print(detector.generate_report(patterns))
    print()
    
    # Verify detection
    assert len(patterns['evaluate_statements']) == 1, "Should detect 1 EVALUATE in real IR"
    assert patterns['has_critical_logic'] == True, "Should have critical logic"
    
    print("✅ Real IR test PASSED")
    print()


def main():
    """Run all tests"""
    print()
    print("╔" + "=" * 68 + "╗")
    print("║" + " " * 15 + "PHASE 2 VALIDATION TESTS" + " " * 29 + "║")
    print("╚" + "=" * 68 + "╝")
    print()
    
    try:
        # Test 1: Detector
        patterns = test_detector()
        
        # Test 2: Validator with correct code
        test_validator_success()
        
        # Test 3: Validator with incorrect code
        test_validator_failure()
        
        # Test 4: Real IR
        test_real_ir()
        
        # Summary
        print("=" * 70)
        print("ALL TESTS PASSED! ✅")
        print("=" * 70)
        print()
        print("Phase 2 (Detection & Validation) is working correctly!")
        print()
        print("Next steps:")
        print("  1. Run a full conversion with validation enabled")
        print("  2. Check validation reports in logs")
        print("  3. Verify retry logic works for failed validations")
        print()
        
        return 0
        
    except AssertionError as e:
        print()
        print("=" * 70)
        print("TEST FAILED! ❌")
        print("=" * 70)
        print(f"Error: {e}")
        print()
        return 1
    
    except Exception as e:
        print()
        print("=" * 70)
        print("TEST ERROR! ❌")
        print("=" * 70)
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
        print()
        return 1


if __name__ == "__main__":
    sys.exit(main())
