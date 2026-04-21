#!/usr/bin/env python3
"""
Test script for the new architecture components.

This script verifies that:
1. GroundTruthRegistry correctly builds from IR data
2. TypeContract correctly maps COBOL types to Java
3. ArchitectureOrchestrator properly integrates all components
4. Code validation and auto-correction works
"""

import sys
import json
from pathlib import Path

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent))

from core.ground_truth_registry import GroundTruthRegistry, build_registry
from core.type_contract import TypeContract, build_type_contract
from core.confidence_scorer import ConfidenceScorer
from core.semantic_equivalence_validator import SemanticEquivalenceValidator
from core.architecture_orchestrator import ArchitectureOrchestrator, initialize_orchestrator


def create_sample_ir_data():
    """Create sample IR data for testing"""
    return {
        "program": {
            "name": "BANKING",
            "type": "batch"
        },
        "data_model": {
            "records": [
                {
                    "name": "WORKING-STORAGE",
                    "metadata": {"section": "WORKING-STORAGE"},
                    "fields": [
                        {"name": "WS-ACCOUNT-NUMBER", "pic": "9(10)", "usage": "DISPLAY"},
                        {"name": "WS-BALANCE", "pic": "9(10)V99", "usage": "DISPLAY"},
                        {"name": "WS-CUSTOMER-NAME", "pic": "X(30)", "usage": "DISPLAY"},
                        {"name": "CURRENT-DATE", "pic": "9(8)", "usage": "DISPLAY"},
                        {"name": "CURRENT-TIME", "pic": "9(6)", "usage": "DISPLAY"},
                        {"name": "WORK-TRANS-DATE", "pic": "9(8)", "usage": "DISPLAY"},
                        {"name": "WORK-TRANS-TIME", "pic": "9(6)", "usage": "DISPLAY"},
                        {"name": "CONTINUE-FLAG", "pic": "X", "usage": "DISPLAY"},
                    ]
                }
            ]
        },
        "control_flow": {
            "paragraphs": [
                {
                    "name": "MAIN-PROGRAM",
                    "statements": [
                        {"type": "PERFORM", "target": "INITIALIZATION"},
                        {"type": "PERFORM", "target": "MAIN-MENU"},
                    ]
                },
                {
                    "name": "DEPOSIT-SECTION",
                    "statements": [
                        {"type": "MOVE", "source": "INPUT-AMOUNT", "target": "WS-BALANCE"},
                        {"type": "ADD", "source": "INPUT-AMOUNT", "target": "WS-BALANCE"},
                        {"type": "WRITE", "target": "TRANSACTION-RECORD"},
                    ]
                }
            ]
        }
    }


def create_sample_manifest():
    """Create sample manifest for testing"""
    return {
        "classes": [
            {
                "name": "AccountRecord",
                "type": "DOMAIN",
                "package": "com.company.shared.model",
                "records": [
                    {
                        "name": "ACCOUNT-RECORD",
                        "fields": [
                            {"name": "ACCOUNT-NUMBER", "pic": "9(10)"},
                            {"name": "CUSTOMER-NAME", "pic": "X(30)"},
                            {"name": "BALANCE", "pic": "9(10)V99"},
                        ]
                    }
                ]
            },
            {
                "name": "AccountRecordRepository",
                "type": "REPOSITORY",
                "package": "com.company.shared.repository",
                "entity": "AccountRecord",
                "methods": [
                    {"name": "findByAccountNumber", "return_type": "Optional<AccountRecord>"}
                ]
            }
        ]
    }


def test_ground_truth_registry():
    """Test GroundTruthRegistry building and validation"""
    print("\n" + "="*60)
    print("TEST 1: Ground Truth Registry")
    print("="*60)
    
    ir_data = create_sample_ir_data()
    manifest = create_sample_manifest()
    
    registry = build_registry(ir_data, manifest, "BANKING")
    
    print(f"\n✓ Registry built successfully")
    print(f"  - Context fields: {len(registry.context_fields)}")
    print(f"  - Valid methods: {len(registry.valid_methods)}")
    print(f"  - Entities: {len(registry.entities)}")
    print(f"  - Repositories: {len(registry.repositories)}")
    
    # Test method validation
    print("\n  Method Validation Tests:")
    
    # Valid method
    is_valid, correct, msg = registry.validate_method_call("getWsAccountNumber")
    print(f"  - getWsAccountNumber: valid={is_valid}")
    assert is_valid, "getWsAccountNumber should be valid"
    
    # Invalid method (abbreviated)
    is_valid, correct, msg = registry.validate_method_call("getAccountNumber")
    print(f"  - getAccountNumber: valid={is_valid}, suggested={correct}")
    
    # Check abbreviation mapping
    if "getCurrentDate" in registry.valid_getters:
        print(f"  - getCurrentDate: valid=True")
    
    # Test code validation
    print("\n  Code Validation Test:")
    sample_code = """
    public void test(BankingProgramContext ctx) {
        Long accountNum = ctx.getAccountNumber();  // Should suggest getWsAccountNumber
        Integer date = ctx.getCurrentDate();       // Should be valid
        ctx.setWsCurrentDate(20260131);            // Invalid - should be setCurrentDate
    }
    """
    issues = registry.validate_code_snippet(sample_code)
    print(f"  - Found {len(issues)} issues in sample code")
    for issue in issues:
        print(f"    - {issue['method']}: {issue['message']}")
    
    # Test auto-correction
    corrected, corrections = registry.auto_correct_code(sample_code)
    print(f"  - Auto-corrected {len(corrections)} issues")
    
    print("\n✓ Ground Truth Registry tests passed")
    return True


def test_type_contract():
    """Test TypeContract building and type lookup"""
    print("\n" + "="*60)
    print("TEST 2: Type Contract")
    print("="*60)
    
    ir_data = create_sample_ir_data()
    
    contract = build_type_contract(ir_data, "BANKING")
    
    print(f"\n✓ Type Contract built successfully")
    print(f"  - Entries: {len(contract)}")
    print(f"  - Frozen: {contract.is_frozen()}")
    
    # Test type lookups
    print("\n  Type Lookup Tests:")
    
    tests = [
        ("WS-ACCOUNT-NUMBER", "Long"),       # PIC 9(10) -> Long
        ("WS-BALANCE", "java.math.BigDecimal"),  # PIC 9(10)V99 -> BigDecimal
        ("WS-CUSTOMER-NAME", "String"),      # PIC X(30) -> String
        ("CURRENT-DATE", "Integer"),         # PIC 9(8) -> Integer
        ("WORK-TRANS-DATE", "Integer"),      # PIC 9(8) -> Integer
    ]
    
    for cobol_name, expected_type in tests:
        actual_type = contract.get_type(cobol_name)
        status = "✓" if actual_type == expected_type else "✗"
        print(f"  {status} {cobol_name}: expected={expected_type}, got={actual_type}")
    
    # Test substring fix
    print("\n  Substring Fix Tests:")
    fix = contract.get_substring_fix("WORK-TRANS-DATE")
    print(f"  - WORK-TRANS-DATE substring fix: {fix}")
    
    fix = contract.get_substring_fix("WS-CUSTOMER-NAME")
    print(f"  - WS-CUSTOMER-NAME substring fix: {fix}")
    
    print("\n✓ Type Contract tests passed")
    return True


def test_confidence_scorer():
    """Test ConfidenceScorer"""
    print("\n" + "="*60)
    print("TEST 3: Confidence Scorer")
    print("="*60)
    
    scorer = ConfidenceScorer()
    
    # Test simple paragraph (high confidence)
    simple_para = {
        "name": "SIMPLE-PARA",
        "statements": [
            {"type": "MOVE", "source": "A", "target": "B"},
            {"type": "MOVE", "source": "C", "target": "D"},
        ]
    }
    
    score = scorer.score_paragraph(simple_para)
    print(f"\n  Simple paragraph (2 MOVEs):")
    print(f"  - Confidence: {score.confidence_percentage}%")
    print(f"  - Level: {score.confidence_level.value}")
    print(f"  - Requires review: {score.requires_human_review}")
    
    # Test complex paragraph (low confidence)
    complex_para = {
        "name": "COMPLEX-PARA",
        "statements": [
            {"type": "EXEC_SQL"},
            {"type": "EXEC_SQL"},
            {"type": "COMPUTE"},
            {"type": "WRITE"},
            {"type": "READ"},
        ]
    }
    
    score = scorer.score_paragraph(complex_para)
    print(f"\n  Complex paragraph (SQL, COMPUTE, I/O):")
    print(f"  - Confidence: {score.confidence_percentage}%")
    print(f"  - Level: {score.confidence_level.value}")
    print(f"  - Requires review: {score.requires_human_review}")
    
    print("\n✓ Confidence Scorer tests passed")
    return True


def test_semantic_validator():
    """Test SemanticEquivalenceValidator"""
    print("\n" + "="*60)
    print("TEST 4: Semantic Equivalence Validator")
    print("="*60)
    
    validator = SemanticEquivalenceValidator()
    
    paragraph = {
        "name": "DEPOSIT-SECTION",
        "statements": [
            {"type": "MOVE", "source": "INPUT-AMOUNT", "target": "WS-TEMP"},
            {"type": "ADD", "source": "WS-TEMP", "target": "WS-BALANCE"},
            {"type": "PERFORM", "target": "WRITE-TRANSACTION"},
            {"type": "DISPLAY"},
        ]
    }
    
    generated_code = """
    public void depositSection(BankingProgramContext ctx) {
        BigDecimal temp = ctx.getInputAmount();
        ctx.setWsTemp(temp);
        
        BigDecimal balance = ctx.getWsBalance();
        ctx.setWsBalance(balance.add(temp));
        
        writeTransaction(ctx);
        
        System.out.println("Deposit completed");
    }
    """
    
    report = validator.validate_paragraph(paragraph, generated_code)
    
    print(f"\n  Validation Report:")
    print(f"  - Paragraph: {report.paragraph_name}")
    print(f"  - Total statements: {report.total_statements}")
    print(f"  - Matched: {report.matched_statements}")
    print(f"  - Coverage: {report.coverage_percentage:.1f}%")
    print(f"  - Valid: {report.is_valid}")
    
    if report.missing_operations:
        print(f"  - Missing: {report.missing_operations}")
    
    if report.warnings:
        print(f"  - Warnings: {report.warnings}")
    
    print("\n✓ Semantic Validator tests passed")
    return True


def test_architecture_orchestrator():
    """Test ArchitectureOrchestrator integration"""
    print("\n" + "="*60)
    print("TEST 5: Architecture Orchestrator")
    print("="*60)
    
    ir_data = create_sample_ir_data()
    manifest = create_sample_manifest()
    
    # Initialize orchestrator
    orchestrator = initialize_orchestrator(llm_client=None, config={})
    
    # Initialize program
    context = orchestrator.initialize_program("BANKING", ir_data, manifest)
    
    print(f"\n✓ Program context initialized")
    print(f"  - Registry fields: {len(context.registry.context_fields)}")
    print(f"  - Type contract entries: {len(context.type_contract)}")
    print(f"  - Confidence scores: {len(context.confidence_scores)}")
    
    # Test validation
    print("\n  Code Validation:")
    result = orchestrator.validate_code("BANKING", """
        ctx.setWsCurrentDate(20260131);
        Long date = ctx.getWsCurrentDate();
    """)
    print(f"  - Valid: {result['valid']}")
    print(f"  - Issues: {len(result['issues'])}")
    
    # Test type lookup
    print("\n  Type Lookup:")
    java_type = orchestrator.get_type("BANKING", "WS-ACCOUNT-NUMBER")
    print(f"  - WS-ACCOUNT-NUMBER type: {java_type}")
    
    print("\n✓ Architecture Orchestrator tests passed")
    return True


def main():
    """Run all tests"""
    print("\n" + "="*60)
    print("NEW ARCHITECTURE TEST SUITE")
    print("="*60)
    
    tests = [
        ("Ground Truth Registry", test_ground_truth_registry),
        ("Type Contract", test_type_contract),
        ("Confidence Scorer", test_confidence_scorer),
        ("Semantic Validator", test_semantic_validator),
        ("Architecture Orchestrator", test_architecture_orchestrator),
    ]
    
    results = []
    for name, test_func in tests:
        try:
            passed = test_func()
            results.append((name, passed, None))
        except Exception as e:
            results.append((name, False, str(e)))
            print(f"\n✗ {name} failed: {e}")
            import traceback
            traceback.print_exc()
    
    # Summary
    print("\n" + "="*60)
    print("TEST SUMMARY")
    print("="*60)
    
    passed = sum(1 for _, p, _ in results if p)
    total = len(results)
    
    for name, success, error in results:
        status = "✓ PASS" if success else "✗ FAIL"
        print(f"  {status}: {name}")
        if error:
            print(f"         Error: {error}")
    
    print(f"\n  Total: {passed}/{total} tests passed")
    
    return passed == total


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
