#!/usr/bin/env python3
"""
Test Classification Integration

Tests the complete classification pipeline integration.
"""
import sys
import json
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from utils.system_logging import SystemLogger

logger = SystemLogger("test.classification_integration")


def test_classification_in_ir():
    """Test that classification is added to IR files"""
    logger.info("="*60)
    logger.info("TEST 1: Classification in IR Files")
    logger.info("="*60)
    
    # Find a sample IR file
    output_dir = Path(__file__).parent / "output"
    
    if not output_dir.exists():
        logger.warning("No output directory found. Run analysis first.")
        return False
    
    # Find first IR file
    ir_files = list(output_dir.glob("*/analysis/analysis/batch_*/ir/IR.json"))
    
    if not ir_files:
        logger.warning("No IR files found. Run analysis first.")
        return False
    
    logger.info(f"Found {len(ir_files)} IR files")
    
    success_count = 0
    fail_count = 0
    
    for ir_file in ir_files[:5]:  # Test first 5
        logger.info(f"\nChecking: {ir_file.name}")
        
        try:
            with open(ir_file, 'r') as f:
                ir_data = json.load(f)
            
            # Check if classification exists
            if 'classification' not in ir_data:
                logger.error(f"  ✗ No classification field in IR")
                fail_count += 1
                continue
            
            classification = ir_data['classification']
            
            # Validate classification structure
            required_fields = ['execution_environment', 'data_access', 'functional_role', 'programming_model', 'hybrid']
            missing_fields = [f for f in required_fields if f not in classification]
            
            if missing_fields:
                logger.error(f"  ✗ Missing fields: {missing_fields}")
                fail_count += 1
                continue
            
            # Display classification
            logger.info(f"  ✓ Classification found:")
            logger.info(f"    Execution Environment: {classification['execution_environment']}")
            logger.info(f"    Data Access: {classification['data_access']}")
            logger.info(f"    Functional Role: {classification['functional_role']}")
            logger.info(f"    Programming Model: {classification['programming_model']}")
            logger.info(f"    Hybrid: {classification['hybrid']}")
            
            success_count += 1
            
        except Exception as e:
            logger.error(f"  ✗ Error: {e}")
            fail_count += 1
    
    logger.info(f"\nResults: {success_count} passed, {fail_count} failed")
    return fail_count == 0


def test_classification_report():
    """Test that classification report is generated"""
    logger.info("\n" + "="*60)
    logger.info("TEST 2: Classification Report Generation")
    logger.info("="*60)
    
    # Find classification reports
    output_dir = Path(__file__).parent / "output"
    
    if not output_dir.exists():
        logger.warning("No output directory found. Run analysis first.")
        return False
    
    report_files = list(output_dir.glob("*/analysis/classification_report.json"))
    
    if not report_files:
        logger.warning("No classification reports found. Run analysis first.")
        return False
    
    logger.info(f"Found {len(report_files)} classification reports")
    
    for report_file in report_files:
        logger.info(f"\nChecking: {report_file}")
        
        try:
            with open(report_file, 'r') as f:
                report = json.load(f)
            
            # Validate report structure
            required_fields = ['total_programs', 'classified_programs', 'classification_summary']
            missing_fields = [f for f in required_fields if f not in report]
            
            if missing_fields:
                logger.error(f"  ✗ Missing fields: {missing_fields}")
                return False
            
            # Display report summary
            logger.info(f"  ✓ Report found:")
            logger.info(f"    Total Programs: {report['total_programs']}")
            logger.info(f"    Classified: {report['classified_programs']}")
            logger.info(f"    Unclassified: {report.get('unclassified_programs', 0)}")
            
            # Display classification breakdown
            summary = report['classification_summary']
            
            if summary.get('execution_environment'):
                logger.info(f"\n    Execution Environment:")
                for env, count in summary['execution_environment'].items():
                    logger.info(f"      {env}: {count}")
            
            if summary.get('data_access'):
                logger.info(f"\n    Data Access:")
                for access, count in summary['data_access'].items():
                    logger.info(f"      {access}: {count}")
            
            if summary.get('functional_role'):
                logger.info(f"\n    Functional Role:")
                for role, count in summary['functional_role'].items():
                    logger.info(f"      {role}: {count}")
            
            if summary.get('hybrid'):
                logger.info(f"\n    Hybrid Patterns:")
                for hybrid, count in summary['hybrid'].items():
                    logger.info(f"      {hybrid}: {count}")
            
            return True
            
        except Exception as e:
            logger.error(f"  ✗ Error: {e}")
            return False
    
    return False


def test_classification_accuracy():
    """Test classification accuracy for known program types"""
    logger.info("\n" + "="*60)
    logger.info("TEST 3: Classification Accuracy")
    logger.info("="*60)
    
    # Test cases: program name -> expected classification
    test_cases = {
        "DISCOUNT-FINAL": {
            "expected_data_access": ["DB2"],
            "expected_environment": ["Batch"],
            "expected_role": "Main Programs"
        }
    }
    
    output_dir = Path(__file__).parent / "output"
    
    if not output_dir.exists():
        logger.warning("No output directory found. Run analysis first.")
        return False
    
    success_count = 0
    fail_count = 0
    
    for program_name, expected in test_cases.items():
        logger.info(f"\nTesting: {program_name}")
        
        # Find IR file for this program
        ir_files = list(output_dir.glob(f"*/analysis/analysis/batch_{program_name.lower()}/ir/IR.json"))
        
        if not ir_files:
            logger.warning(f"  ⚠ IR file not found (program may not have been analyzed)")
            continue
        
        ir_file = ir_files[0]
        
        try:
            with open(ir_file, 'r') as f:
                ir_data = json.load(f)
            
            classification = ir_data.get('classification')
            
            if not classification:
                logger.error(f"  ✗ No classification found")
                fail_count += 1
                continue
            
            # Check data access
            if "expected_data_access" in expected:
                actual_data_access = classification.get('data_access', [])
                expected_data_access = expected['expected_data_access']
                
                if set(expected_data_access).issubset(set(actual_data_access)):
                    logger.info(f"  ✓ Data Access: {actual_data_access} (expected {expected_data_access})")
                else:
                    logger.error(f"  ✗ Data Access: {actual_data_access} (expected {expected_data_access})")
                    fail_count += 1
                    continue
            
            # Check execution environment
            if "expected_environment" in expected:
                actual_env = classification.get('execution_environment', [])
                expected_env = expected['expected_environment']
                
                if set(expected_env).issubset(set(actual_env)):
                    logger.info(f"  ✓ Execution Environment: {actual_env} (expected {expected_env})")
                else:
                    logger.error(f"  ✗ Execution Environment: {actual_env} (expected {expected_env})")
                    fail_count += 1
                    continue
            
            # Check functional role
            if "expected_role" in expected:
                actual_role = classification.get('functional_role')
                expected_role = expected['expected_role']
                
                if actual_role == expected_role:
                    logger.info(f"  ✓ Functional Role: {actual_role}")
                else:
                    logger.error(f"  ✗ Functional Role: {actual_role} (expected {expected_role})")
                    fail_count += 1
                    continue
            
            success_count += 1
            
        except Exception as e:
            logger.error(f"  ✗ Error: {e}")
            fail_count += 1
    
    logger.info(f"\nResults: {success_count} passed, {fail_count} failed")
    return fail_count == 0


def main():
    """Run all tests"""
    logger.info("\n" + "="*80)
    logger.info("CLASSIFICATION INTEGRATION TEST SUITE")
    logger.info("="*80)
    
    results = {
        "Test 1: Classification in IR": test_classification_in_ir(),
        "Test 2: Classification Report": test_classification_report(),
        "Test 3: Classification Accuracy": test_classification_accuracy()
    }
    
    # Summary
    logger.info("\n" + "="*80)
    logger.info("TEST SUMMARY")
    logger.info("="*80)
    
    passed = sum(1 for v in results.values() if v)
    failed = sum(1 for v in results.values() if not v)
    
    for test_name, result in results.items():
        status = "✓ PASSED" if result else "✗ FAILED"
        logger.info(f"{test_name}: {status}")
    
    logger.info(f"\nTotal: {passed} passed, {failed} failed")
    logger.info("="*80)
    
    return failed == 0


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
