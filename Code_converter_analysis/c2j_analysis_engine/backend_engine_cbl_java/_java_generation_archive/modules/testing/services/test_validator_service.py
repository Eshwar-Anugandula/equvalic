"""
Test Validator Service for Testing Module

Validates test results and generates coverage reports.
"""
import json
from pathlib import Path
from typing import Dict, Any, Optional, List
from utils.system_logging import SystemLogger

logger = SystemLogger("modules.testing.services.test_validator_service")


class TestValidatorService:
    """Test validator service for Testing Module"""
    
    def __init__(self):
        """Initialize test validator service"""
        self.logger = logger
    
    def validate_test_results(
        self,
        test_report_path: Path,
        conversion_id: str,
        output_dir: Path
    ) -> Dict[str, Any]:
        """
        Validate test results and generate coverage report.
        
        Args:
            test_report_path: Path to test report JSON
            conversion_id: Conversion ID
            output_dir: Output directory for validation reports
            
        Returns:
            {
                'success': bool,
                'validation_report_path': str,
                'coverage_report_path': str,
                'overall_status': str,
                'coverage': Dict[str, Any],
                'error': Optional[str]
            }
        """
        try:
            # Load test report
            with open(test_report_path, 'r', encoding='utf-8') as f:
                test_results = json.load(f)
            
            # Create validation output directory
            validation_output_dir = output_dir / "testing" / conversion_id / "test_results"
            validation_output_dir.mkdir(parents=True, exist_ok=True)
            
            # Determine overall status
            passed_count = test_results.get('passed_count', 0)
            failed_count = test_results.get('failed_count', 0)
            error_count = test_results.get('error_count', 0)
            total_count = passed_count + failed_count + error_count
            
            overall_status = "passed" if failed_count == 0 and error_count == 0 else "failed"
            
            # Calculate coverage (simplified)
            coverage = {
                'total_tests': total_count,
                'passed': passed_count,
                'failed': failed_count,
                'errors': error_count,
                'coverage_percentage': (passed_count / total_count * 100) if total_count > 0 else 0
            }
            
            # Create validation report
            validation_report = {
                'conversion_id': conversion_id,
                'overall_status': overall_status,
                'summary': {
                    'total_tests': total_count,
                    'passed': passed_count,
                    'failed': failed_count,
                    'errors': error_count
                },
                'test_cases': test_results.get('test_cases', []),
                'coverage': coverage
            }
            
            validation_report_path = validation_output_dir / "validation_report.json"
            with open(validation_report_path, 'w', encoding='utf-8') as f:
                json.dump(validation_report, f, indent=2)
            
            # Create coverage report
            coverage_report_path = validation_output_dir / "coverage_report.json"
            with open(coverage_report_path, 'w', encoding='utf-8') as f:
                json.dump(coverage, f, indent=2)
            
            return {
                'success': True,
                'validation_report_path': str(validation_report_path),
                'coverage_report_path': str(coverage_report_path),
                'overall_status': overall_status,
                'coverage': coverage
            }
            
        except Exception as e:
            self.logger.error(f"Test validator service error: {e}", exc_info=True)
            return {
                'success': False,
                'error': str(e),
                'validation_report_path': None,
                'coverage_report_path': None,
                'overall_status': 'error',
                'coverage': {}
            }

