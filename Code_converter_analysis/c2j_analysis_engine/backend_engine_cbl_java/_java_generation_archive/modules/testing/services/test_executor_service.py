"""
Test Executor Service for Testing Module

Wraps the existing sandbox test execution functionality.
"""
import sys
import json
from pathlib import Path
from typing import Dict, Any, Optional, List

# Add parent directories to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent))
from services.sandbox_runner_service import SandboxRunnerService
from utils.system_logging import SystemLogger

logger = SystemLogger("modules.testing.services.test_executor_service")


class TestExecutorService:
    """Test executor service for Testing Module"""
    
    def __init__(self):
        """Initialize test executor service"""
        self.logger = logger
        self.sandbox_runner = SandboxRunnerService()
    
    def execute_tests(
        self,
        java_code_dir: Path,
        cobol_code_path: Optional[Path],
        synthetic_data_path: Optional[Path],
        conversion_id: str,
        output_dir: Path,
        project_name: str
    ) -> Dict[str, Any]:
        """
        Execute tests in sandbox environment.
        
        Args:
            java_code_dir: Directory containing Java source files
            cobol_code_path: Optional path to COBOL source file
            synthetic_data_path: Optional path to synthetic test data
            conversion_id: Conversion ID
            output_dir: Output directory for test results
            project_name: Project name
            
        Returns:
            {
                'success': bool,
                'test_results': Dict[str, Any],
                'report_path': str,
                'passed_count': int,
                'failed_count': int,
                'error_count': int,
                'error': Optional[str]
            }
        """
        try:
            # Create test results directory
            test_results_dir = output_dir / "testing" / conversion_id / "test_results"
            test_results_dir.mkdir(parents=True, exist_ok=True)
            
            # Create a temporary project directory structure for sandbox runner
            # The sandbox runner expects a specific structure
            temp_project_dir = test_results_dir / "project"
            temp_project_dir.mkdir(parents=True, exist_ok=True)
            
            # Copy/link Java files
            java_src_dir = temp_project_dir / "src" / "main" / "java"
            java_src_dir.mkdir(parents=True, exist_ok=True)
            
            # Find Java source files
            java_files = list(java_code_dir.rglob("*.java"))
            if java_files:
                # Copy first Java file as main source (simplified)
                import shutil
                for java_file in java_files[:1]:  # Take first file
                    shutil.copy2(java_file, java_src_dir / java_file.name)
            
            # Copy COBOL file if provided
            cobol_file = None
            if cobol_code_path and cobol_code_path.exists():
                cobol_file = temp_project_dir / cobol_code_path.name
                import shutil
                shutil.copy2(cobol_code_path, cobol_file)
            
            # Copy synthetic data if provided
            if synthetic_data_path and synthetic_data_path.exists():
                synthetic_data_dir = temp_project_dir / "synthetic_data"
                synthetic_data_dir.mkdir(parents=True, exist_ok=True)
                import shutil
                shutil.copy2(synthetic_data_path, synthetic_data_dir / synthetic_data_path.name)
            
            # Use existing sandbox runner
            result = self.sandbox_runner.run(
                project_id=conversion_id,
                project_name=project_name,
                project_dir=temp_project_dir,
                use_synthetic_data=synthetic_data_path is not None,
                compare_results=True
            )
            
            # Save test results
            report_path = test_results_dir / "test_report.json"
            with open(report_path, 'w', encoding='utf-8') as f:
                json.dump(result, f, indent=2)
            
            return {
                'success': result.get('success', False),
                'test_results': result,
                'report_path': str(report_path),
                'passed_count': result.get('passed_count', 0),
                'failed_count': result.get('failed_count', 0),
                'error_count': result.get('error_count', 0)
            }
            
        except Exception as e:
            self.logger.error(f"Test executor service error: {e}", exc_info=True)
            return {
                'success': False,
                'error': str(e),
                'test_results': {},
                'report_path': None,
                'passed_count': 0,
                'failed_count': 0,
                'error_count': 0
            }

