"""
Math Validation Service for Generation Module

Wraps MathVarianceTester to generate semantic validation tests for arithmetic operations.
This is the "Offensive Strategy" - proving Java math matches COBOL semantics.
"""
import json
import logging
import sys
from pathlib import Path
from typing import Dict, Any

# Add parent directories to path for imports
from utils.path_utils import safe_mkdir

try:
    from core.MathVarianceTester import MathVarianceTester
except ImportError:
    MathVarianceTester = None

logger = logging.getLogger(__name__)


class MathValidationService:
    """Service for generating semantic math validation tests"""

    def __init__(self):
        self.logger = logger

    def generate_math_tests(
        self,
        ir_path: Path,
        java_code_dir: Path,
    ) -> Dict[str, Any]:
        """
        Generate JUnit tests that validate Java arithmetic matches COBOL semantics.
        Uses Python as an oracle to calculate expected values.

        Args:
            ir_path: Path to IR.json containing COMPUTE statements
            java_code_dir: Directory where test files should be generated

        Returns:
            {
                'success': bool,
                'test_file': str,
                'math_operations_count': int,
                'error': Optional[str]
            }
        """
        if not ir_path.exists():
            return {
                'success': False,
                'test_file': None,
                'math_operations_count': 0,
                'error': f'IR file not found: {ir_path}'
            }

        if MathVarianceTester is None:
            return {
                'success': False,
                'test_file': None,
                'math_operations_count': 0,
                'error': 'MathVarianceTester not available (module not ported)'
            }

        try:
            # Create test output directory
            test_output_dir = java_code_dir / "src" / "test" / "java"
            safe_mkdir(test_output_dir)

            # Initialize tester
            tester = MathVarianceTester(ir_path, test_output_dir)
            
            # Load IR to check for math operations
            with open(ir_path, 'r', encoding='utf-8') as f:
                ir_data = json.load(f)
            
            # Extract math operations to get count
            math_ops = tester._extract_math_operations(ir_data)
            
            if not math_ops:
                self.logger.info("No math operations found in IR, skipping math validation test generation")
                return {
                    'success': True,
                    'test_file': None,
                    'math_operations_count': 0
                }

            # Generate tests
            tester.generate_tests()
            
            # Determine generated test file path
            test_class_name = f"{ir_data.get('program_name', 'Program')}MathTest"
            test_file_path = test_output_dir / f"{test_class_name}.java"

            self.logger.info(
                f"Generated {len(math_ops)} math validation tests in {test_file_path}"
            )

            return {
                'success': True,
                'test_file': str(test_file_path),
                'math_operations_count': len(math_ops)
            }

        except Exception as e:
            self.logger.error(f"Math validation test generation failed: {e}", exc_info=True)
            return {
                'success': False,
                'test_file': None,
                'math_operations_count': 0,
                'error': str(e)
            }

