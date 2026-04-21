"""
Test Generator Service for Testing Module

Wraps the existing test generation functionality.
"""
import sys
from pathlib import Path
from typing import Dict, Any, Optional

# Add parent directories to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent))
from services.cobol_unit_test_generation_service import CobolUnitTestGenerationService
from utils.system_logging import SystemLogger

logger = SystemLogger("modules.testing.services.test_generator_service")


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
            from llm_config import get_llm
            llm = get_llm()
        self.test_generator = CobolUnitTestGenerationService(llm_client=llm)
    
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
            
            # Use existing test generator
            result = self.test_generator.generate_tests(
                java_code=java_code,
                class_name=class_name,
                project_dir=str(test_output_dir),
                cobol_code=cobol_code,
                project_name=project_name,
                synthetic_data=synthetic_data,
                ast_data=ast_data,
                blocks_data=blocks_data,
                class_info=class_info  # Pass class info
            )
            
            if result.get('success'):
                test_files = []
                
                # Collect generated test files
                if 'java_test_path' in result:
                    test_files.append(result['java_test_path'])
                if 'cobol_test_path' in result and result.get('cobol_test_path'):
                    test_files.append(result['cobol_test_path'])
                
                return {
                    'success': True,
                    'test_files': test_files,
                    'java_test_path': result.get('java_test_path', ''),
                    'cobol_test_path': result.get('cobol_test_path'),
                    'test_dir': str(test_output_dir)
                }
            else:
                return {
                    'success': False,
                    'error': result.get('error', 'Test generation failed'),
                    'test_files': [],
                    'java_test_path': None,
                    'cobol_test_path': None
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

