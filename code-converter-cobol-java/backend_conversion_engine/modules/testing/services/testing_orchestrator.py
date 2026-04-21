"""
Testing Orchestrator

Orchestrates the complete testing pipeline: Generate -> Execute -> Validate
"""
import logging
from utils.dependency_validator import get_validator
import shutil
import re
import subprocess
import time
from pathlib import Path
from typing import Dict, Any, List, Optional

from .test_generator_service import TestGeneratorService
from .test_executor_service import TestExecutorService
from .test_validator_service import TestValidatorService

logger = logging.getLogger(__name__)

# Module load verification
print("=" * 80)
print("🔄 TESTING ORCHESTRATOR MODULE LOADED - WITH MAVEN TEST INTEGRATION")
print("=" * 80)


class TestingOrchestrator:
    """Orchestrates the complete testing pipeline"""
    
    def __init__(self, output_base_dir: Optional[Path] = None):
        # Check Maven availability
        self.maven_available = get_validator().is_maven_available()
        if not self.maven_available:
            logger.warning("Maven not available - Maven tests will be skipped")
        """
        Initialize orchestrator.
        
        Args:
            output_base_dir: Base directory for outputs (defaults to testing/)
        """
        self.output_base_dir = output_base_dir
        self.logger = logger
        self.test_generator = TestGeneratorService()
        self.test_executor = TestExecutorService()
        self.test_validator = TestValidatorService()
    
    def copy_tests_to_maven_project(
        self,
        java_code_dir: Path,
        testing_output_dir: Path,
        conversion_id: str
    ) -> Dict[str, Any]:
        """
        Copy generated tests from testing directory to Maven project structure.
        
        Args:
            java_code_dir: Root of Maven project (contains pom.xml)
            testing_output_dir: Directory where tests were generated
            conversion_id: Unique conversion identifier
            
        Returns:
            {
                'success': bool,
                'copied_files': List[str],
                'errors': List[str]
            }
        """
        copied_files = []
        errors = []
        
        try:
            # Find generated test files
            test_dir = testing_output_dir / "tests" / "tests"
            if not test_dir.exists():
                self.logger.warning(f"Test directory not found: {test_dir}")
                return {'success': True, 'copied_files': [], 'errors': []}
            
            java_test_files = list(test_dir.glob("*.java"))
            
            if not java_test_files:
                self.logger.warning("No Java test files found to copy")
                return {'success': True, 'copied_files': [], 'errors': []}
            
            # Maven test directory
            maven_test_base = java_code_dir / "src" / "test" / "java"
            maven_test_base.mkdir(parents=True, exist_ok=True)
            
            for test_file in java_test_files:
                try:
                    # Read test file to extract package
                    content = test_file.read_text(encoding='utf-8')
                    
                    # Extract package declaration
                    package_match = re.search(r'package\s+([\w\.]+)\s*;', content)
                    if package_match:
                        package = package_match.group(1)
                        # Convert package to directory path
                        package_path = package.replace('.', '/')
                        target_dir = maven_test_base / package_path
                    else:
                        # No package, use default
                        target_dir = maven_test_base
                    
                    # Create target directory
                    target_dir.mkdir(parents=True, exist_ok=True)
                    
                    # Copy test file
                    target_file = target_dir / test_file.name
                    shutil.copy2(test_file, target_file)
                    
                    copied_files.append(str(target_file.relative_to(java_code_dir)))
                    self.logger.info(f"✅ Copied test: {test_file.name} -> {target_file.relative_to(java_code_dir)}")
                    
                except Exception as e:
                    error_msg = f"Failed to copy {test_file.name}: {e}"
                    errors.append(error_msg)
                    self.logger.error(error_msg)
            
            return {
                'success': len(errors) == 0,
                'copied_files': copied_files,
                'errors': errors
            }
            
        except Exception as e:
            error_msg = f"Test copy operation failed: {e}"
            errors.append(error_msg)
            self.logger.error(error_msg, exc_info=True)
            return {'success': False, 'copied_files': [], 'errors': errors}
    
    def execute_maven_tests(
        self,
        java_code_dir: Path,
        conversion_id: str
    ) -> Dict[str, Any]:
        """
        Execute Maven tests and capture results.
        
        Args:
            java_code_dir: Root of Maven project (contains pom.xml)
            conversion_id: Unique conversion identifier
            
        Returns:
            {
                'success': bool,
                'tests_run': int,
                'failures': int,
                'errors': int,
                'skipped': int,
                'output': str,
                'execution_time': float
            }
        """
        try:
            self.logger.info(f"Executing Maven tests in: {java_code_dir}")
            
            start_time = time.time()
            
            # Get current environment and ensure Maven is in PATH
            import os
            env = os.environ.copy()
            
            # Check if Maven is available
            maven_cmd = "mvn.cmd" if os.name == 'nt' else "mvn"
            maven_found = shutil.which(maven_cmd, path=env.get('PATH'))
            
            if not maven_found:
                # Try to find Maven in common locations (version-agnostic)
                import glob
                common_maven_globs = [
                    r"C:\Program Files\Apache\Maven\apache-maven-*\bin",
                    r"C:\Program Files\Maven\apache-maven-*\bin",
                    r"C:\apache-maven-*\bin",
                    r"C:\Maven\apache-maven-*\bin",
                ]
                common_maven_paths = []
                for pattern in common_maven_globs:
                    common_maven_paths.extend(sorted(glob.glob(pattern), reverse=True))
                # Also check standard Unix locations
                common_maven_paths.extend([
                    "/usr/local/maven/bin",
                    "/opt/maven/bin",
                ])
                
                for maven_path in common_maven_paths:
                    if Path(maven_path).exists():
                        # Add to PATH
                        env['PATH'] = f"{maven_path}{os.pathsep}{env.get('PATH', '')}"
                        maven_found = shutil.which(maven_cmd, path=env.get('PATH'))
                        if maven_found:
                            self.logger.info(f"Found Maven at: {maven_found}")
                            break
            
            if not maven_found:
                self.logger.error("Maven (mvn) not found in PATH")
                return {
                    'success': False,
                    'tests_run': 0,
                    'failures': 0,
                    'errors': 1,
                    'skipped': 0,
                    'output': "Maven not found. Please install Maven and add it to PATH.",
                    'execution_time': 0.0,
                    'return_code': -1
                }
            
            # Run mvn test with updated environment
            result = subprocess.run(
                [maven_cmd, "test", "-B"],  # -B for batch mode (less verbose)
                cwd=java_code_dir,
                capture_output=True,
                text=True,
                timeout=300,  # 5 minute timeout
                env=env  # Pass updated environment
            )
            
            execution_time = time.time() - start_time
            
            # Parse Maven output for test results
            output = result.stdout + result.stderr
            
            # Extract test statistics
            tests_run = 0
            failures = 0
            errors = 0
            skipped = 0
            
            # Look for pattern: "Tests run: X, Failures: Y, Errors: Z, Skipped: W"
            test_summary = re.search(
                r'Tests run:\s*(\d+),\s*Failures:\s*(\d+),\s*Errors:\s*(\d+),\s*Skipped:\s*(\d+)',
                output
            )
            
            if test_summary:
                tests_run = int(test_summary.group(1))
                failures = int(test_summary.group(2))
                errors = int(test_summary.group(3))
                skipped = int(test_summary.group(4))
            
            success = result.returncode == 0 and failures == 0 and errors == 0
            
            if success:
                self.logger.info(f"✅ Maven tests PASSED: {tests_run} tests, {execution_time:.2f}s")
            else:
                self.logger.warning(f"❌ Maven tests FAILED: {failures} failures, {errors} errors")
            
            return {
                'success': success,
                'tests_run': tests_run,
                'failures': failures,
                'errors': errors,
                'skipped': skipped,
                'output': output,
                'execution_time': execution_time,
                'return_code': result.returncode
            }
            
        except subprocess.TimeoutExpired:
            self.logger.error("Maven test execution timed out after 5 minutes")
            return {
                'success': False,
                'tests_run': 0,
                'failures': 0,
                'errors': 1,
                'skipped': 0,
                'output': "Test execution timed out",
                'execution_time': 300.0,
                'return_code': -1
            }
        except FileNotFoundError:
            self.logger.error("Maven (mvn) not found in PATH")
            return {
                'success': False,
                'tests_run': 0,
                'failures': 0,
                'errors': 1,
                'skipped': 0,
                'output': "Maven not found. Please install Maven.",
                'execution_time': 0.0,
                'return_code': -1
            }
        except Exception as e:
            self.logger.error(f"Maven test execution failed: {e}", exc_info=True)
            return {
                'success': False,
                'tests_run': 0,
                'failures': 0,
                'errors': 1,
                'skipped': 0,
                'output': str(e),
                'execution_time': 0.0,
                'return_code': -1
            }
    
    def generate_and_run_tests(
        self,
        java_code_dir: Path,
        ir_path: Path,
        conversion_id: str,
        output_dir: Path,
        project_name: str,
        cobol_code: Optional[str] = None,
        cobol_code_path: Optional[Path] = None,
        synthetic_data_path: Optional[Path] = None
    ) -> Dict[str, Any]:
        """
        Generate and execute tests.
        
        Args:
            java_code_dir: Directory containing Java source files
            ir_path: Path to IR.json (for test generation context)
            conversion_id: Unique conversion identifier
            output_dir: Base output directory
            project_name: Name of the project
            cobol_code: Optional original COBOL source code
            cobol_code_path: Optional path to COBOL source file
            synthetic_data_path: Optional path to synthetic test data
            
        Returns:
            {
                'success': bool,
                'conversion_id': str,
                'test_files': List[str],
                'test_results': {...},
                'coverage': {...},
                'errors': List[str],
                'warnings': List[str]
            }
        """
        errors: List[str] = []
        warnings: List[str] = []
        test_files: List[str] = []
        copy_result: Dict[str, Any] = {'success': False, 'copied_files': [], 'errors': []}
        maven_test_result: Dict[str, Any] = {'success': False, 'tests_run': 0, 'failures': 0, 'errors': 0, 'skipped': 0, 'output': '', 'execution_time': 0.0, 'return_code': -1}
        
        # Determine testing output directory
        testing_output_dir = output_dir / "testing" / conversion_id
        
        # CRITICAL DEBUG LOGGING
        print("=" * 80)
        print(f"🚀 ORCHESTRATOR.generate_and_run_tests() CALLED")
        print(f"   conversion_id: {conversion_id}")
        print(f"   java_code_dir: {java_code_dir}")
        print("=" * 80)
        
        try:
            # Stage 1: Generate Tests
            self.logger.info(f"[Testing] Stage 1: Generating tests [conversion_id={conversion_id}]")
            self.logger.info(f"[Testing] DEBUG: Orchestrator is running for conversion_id={conversion_id}")
            print(f"🔍 [Testing] Stage 1: Generating tests [conversion_id={conversion_id}]")
            
            # Find testable Java files (skip Application.java, utilities)
            import sys
            sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent))
            from utils.java_class_analyzer import select_testable_classes, extract_class_info
            
            java_files = select_testable_classes(java_code_dir)
            
            print(f"🔍 DEBUG: Found {len(java_files)} testable Java files")
            if java_files:
                print(f"🔍 DEBUG: First testable file: {java_files[0]}")
                print(f"🔍 DEBUG: Testable files: {[f.name for f in java_files]}")
            
            if not java_files:
                errors.append("No testable Java files found (skipped Application.java and utilities)")
                print(f"❌ ERROR: No testable Java files found in {java_code_dir}")
                return {
                    'success': False,
                    'conversion_id': conversion_id,
                    'test_files': [],
                    'test_results': {},
                    'coverage': {},
                    'errors': errors,
                    'warnings': warnings
                }
            
            # Use first testable file (prioritizes service classes)
            java_file = java_files[0]
            java_code = java_file.read_text(encoding='utf-8')
            
            # Extract class information for better test generation
            class_info = extract_class_info(java_code)
            class_name = class_info['class_name']
            
            print(f"✅ Selected class for testing: {class_name}")
            print(f"   Package: {class_info['package']}")
            print(f"   Methods: {class_info['method_count']}")
            print(f"   Is Service: {class_info['is_service']}")
            print(f"   Dependencies: {len(class_info['dependencies'])}")
            
            # Load synthetic data if path provided
            synthetic_data = None
            if synthetic_data_path and synthetic_data_path.exists():
                import json
                with open(synthetic_data_path, 'r', encoding='utf-8') as f:
                    synthetic_data = json.load(f)
            
            # Generate tests
            test_result = self.test_generator.generate_tests(
                java_code=java_code,
                class_name=class_name,
                conversion_id=conversion_id,
                output_dir=output_dir,
                project_name=project_name,
                java_code_dir=java_code_dir,  # Pass Maven project directory
                cobol_code=cobol_code,
                synthetic_data=synthetic_data,
                class_info=class_info  # Pass extracted class information
            )
            
            if not test_result.get('success'):
                errors.append(f"Test generation failed: {test_result.get('error')}")
                return {
                    'success': False,
                    'conversion_id': conversion_id,
                    'test_files': [],
                    'test_results': {},
                    'coverage': {},
                    'errors': errors,
                    'warnings': warnings
                }
            
            test_files = test_result.get('test_files', [])
            
            # Stage 1a: Copy tests to Maven project (internal substage)
            print("=" * 80)
            print(f"🔍 [Testing] Stage 1a: Copying tests to Maven project")
            print(f"   conversion_id: {conversion_id}")
            print(f"   java_code_dir: {java_code_dir}")
            print(f"   testing_output_dir: {testing_output_dir}")
            print("=" * 80)
            self.logger.info(f"[Testing] Stage 1a: Copying tests to Maven project [conversion_id={conversion_id}]")
            
            try:
                copy_result = self.copy_tests_to_maven_project(
                    java_code_dir=java_code_dir,
                    testing_output_dir=testing_output_dir,
                    conversion_id=conversion_id
                )
                
                if not copy_result['success']:
                    warnings.extend(copy_result['errors'])
                else:
                    self.logger.info(f"✅ Copied {len(copy_result['copied_files'])} test file(s) to Maven project")
            except Exception as e:
                print(f"❌ EXCEPTION in Stage 1.5: {e}")
                self.logger.error(f"Exception in Stage 1.5: {e}", exc_info=True)
                warnings.append(f"Test copy failed: {e}")
            
            # Stage 1b: Execute Maven tests (internal substage)
            # Note: In the overall pipeline, testing is Stage 7 (after Gate C)
            # These are internal substages within the testing orchestrator
            print("=" * 80)
            print(f"🔍 [Testing] Stage 1b: Executing Maven tests")
            print(f"   conversion_id: {conversion_id}")
            print(f"   java_code_dir: {java_code_dir}")
            print("=" * 80)
            self.logger.info(f"[Testing] Stage 1b: Executing Maven tests [conversion_id={conversion_id}]")
            
            try:
                maven_test_result = self.execute_maven_tests(
                    java_code_dir=java_code_dir,
                    conversion_id=conversion_id
                )
                
                if maven_test_result['success']:
                    self.logger.info(
                        f"✅ Maven tests PASSED: {maven_test_result['tests_run']} tests in "
                        f"{maven_test_result['execution_time']:.2f}s"
                    )
                else:
                    self.logger.warning(
                        f"❌ Maven tests FAILED: {maven_test_result['failures']} failures, "
                        f"{maven_test_result['errors']} errors"
                    )
                    if maven_test_result['failures'] > 0 or maven_test_result['errors'] > 0:
                        warnings.append(
                            f"Maven tests failed: {maven_test_result['failures']} failures, "
                            f"{maven_test_result['errors']} errors"
                        )
            except Exception as e:
                print(f"❌ EXCEPTION in Stage 1.6: {e}")
                self.logger.error(f"Exception in Stage 1.6: {e}", exc_info=True)
                warnings.append(f"Maven test execution failed: {e}")
            
            # Stage 2: Execute Tests
            self.logger.info(f"[Testing] Stage 2: Executing tests [conversion_id={conversion_id}]")
            
            execution_result = self.test_executor.execute_tests(
                java_code_dir=java_code_dir,
                cobol_code_path=cobol_code_path,
                synthetic_data_path=synthetic_data_path,
                conversion_id=conversion_id,
                output_dir=output_dir,
                project_name=project_name
            )
            
            if not execution_result.get('success'):
                errors.append(f"Test execution failed: {execution_result.get('error')}")
                return {
                    'success': False,
                    'conversion_id': conversion_id,
                    'test_files': test_files,
                    'test_results': execution_result.get('test_results', {}),
                    'coverage': {},
                    'errors': errors,
                    'warnings': warnings
                }
            
            # Stage 3: Validate Results
            self.logger.info(f"[Testing] Stage 3: Validating test results [conversion_id={conversion_id}]")
            
            validation_result = self.test_validator.validate_test_results(
                test_report_path=Path(execution_result['report_path']),
                conversion_id=conversion_id,
                output_dir=output_dir
            )
            
            if not validation_result.get('success'):
                warnings.append(f"Test validation failed: {validation_result.get('error')}")
            
            return {
                'success': True,
                'conversion_id': conversion_id,
                'test_files': test_files,
                'test_results': execution_result.get('test_results', {}),
                'coverage': validation_result.get('coverage', {}),
                'validation_report_path': validation_result.get('validation_report_path'),
                'coverage_report_path': validation_result.get('coverage_report_path'),
                'maven_test_results': maven_test_result,
                'copied_test_files': copy_result.get('copied_files', []),
                'errors': errors,
                'warnings': warnings
            }
            
        except Exception as e:
            self.logger.error(f"Testing orchestrator error: {e}", exc_info=True)
            errors.append(str(e))
            return {
                'success': False,
                'conversion_id': conversion_id,
                'test_files': test_files,
                'test_results': {},
                'coverage': {},
                'errors': errors,
                'warnings': warnings
            }

