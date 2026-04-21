"""
Test Generator Service for Testing Module

Wraps the existing test generation functionality.
"""
import sys
from pathlib import Path
from typing import Dict, Any, Optional
import logging

# Add parent directories to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent))
from services.cobol_unit_test_generation_service import CobolUnitTestGenerationService

logger = logging.getLogger(__name__)


class TestGeneratorService:
    """Test generator service for Testing Module"""
    
    def __init__(self, llm=None):
        """
        Initialize test generator service.
        
        Args:
            llm: Optional LLM client (defaults to GPT-5)
        """
        self.logger = logger
        if llm is None:
            from utils.llm import get_gpt5_client
            llm = get_gpt5_client()
        self.test_generator = CobolUnitTestGenerationService()
    
    def generate_tests(
        self,
        java_code: str,
        class_name: str,
        conversion_id: str,
        output_dir: Path,
        project_name: str,
        java_code_dir: Optional[Path] = None,  # NEW: Maven project directory
        cobol_code: Optional[str] = None,
        synthetic_data: Optional[Dict[str, Any]] = None,
        ast_data: Optional[Dict[str, Any]] = None,
        blocks_data: Optional[Dict[str, Any]] = None,
        class_info: Optional[Dict[str, Any]] = None  # NEW: Class analysis info
    ) -> Dict[str, Any]:
        """
        Generate JUnit tests for Java class.
        
        Args:
            java_code: Java source code
            class_name: Name of the Java class
            conversion_id: Conversion ID
            output_dir: Output directory for test files
            project_name: Project name
            java_code_dir: Optional Maven project directory (if provided, saves tests directly there)
            cobol_code: Optional original COBOL code
            synthetic_data: Optional synthetic test data
            ast_data: Optional AST data
            blocks_data: Optional blocks data
            
        Returns:
            {
                'success': bool,
                'test_files': List[str],
                'java_test_path': str,
                'cobol_test_path': Optional[str],
                'error': Optional[str]
            }
        """
        try:
            # Determine where to save tests
            if java_code_dir:
                # Save directly to Maven project structure
                test_output_dir = java_code_dir / "src" / "test" / "java"
                test_output_dir.mkdir(parents=True, exist_ok=True)
                self.logger.info(f"✅ Saving tests directly to Maven project: {test_output_dir}")
            else:
                # Fallback: Save to testing directory (old behavior)
                test_output_dir = output_dir / "testing" / conversion_id / "tests"
                test_output_dir.mkdir(parents=True, exist_ok=True)
                self.logger.info(f"⚠️  Saving tests to testing directory: {test_output_dir}")
            
            # Extract package name from java code or class_info
            package_name = ""
            if class_info and 'package' in class_info:
                package_name = class_info['package']
            else:
                # Try to extract from java_code
                import re
                package_match = re.search(r'package\s+([\w.]+);', java_code)
                if package_match:
                    package_name = package_match.group(1)
            
            # Extract context POJO from class_info or use default
            context_pojo = ""
            if class_info and 'context_pojo' in class_info:
                context_pojo = class_info['context_pojo']
            
            # Use existing test generator - returns test code as string
            test_code = self.test_generator.generate_test_suite(
                java_code=java_code,
                class_name=class_name,
                package_name=package_name,
                context_pojo=context_pojo
            )
            
            # Save test file to appropriate location
            test_class_name = f"{class_name}Test"
            
            # Create package directory structure
            if package_name:
                package_path = test_output_dir / package_name.replace('.', '/')
            else:
                package_path = test_output_dir
            
            # Ensure package directory exists
            package_path.mkdir(parents=True, exist_ok=True)
            
            # Verify directory was created
            if not package_path.exists():
                raise FileNotFoundError(f"Failed to create directory: {package_path}")
            
            # Write test file
            test_file_path = package_path / f"{test_class_name}.java"
            
            # Ensure parent directory exists before writing
            test_file_path.parent.mkdir(parents=True, exist_ok=True)
            
            test_file_path.write_text(test_code, encoding='utf-8')
            
            self.logger.info(f"✅ Generated test file: {test_file_path}")
            
            return {
                'success': True,
                'test_files': [str(test_file_path)],
                'java_test_path': str(test_file_path),
                'cobol_test_path': None,
                'test_dir': str(test_output_dir)
            }
                
        except Exception as e:
            self.logger.error(f"Test generator service error: {e}", exc_info=True)
            return {
                'success': False,
                'error': str(e),
                'test_files': [],
                'java_test_path': None,
                'cobol_test_path': None
            }

