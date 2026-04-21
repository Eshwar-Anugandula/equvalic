"""
Testing Module Public Interface

This module provides the public API for the Testing Module.
All external code should interact with the Testing Module through this interface.
"""
from pathlib import Path
from typing import Dict, Any, List, Optional


class TestingModule:
    """
    Public interface for Testing Module.
    
    Handles all testing-related functionality.
    """
    
    def __init__(self, output_base_dir: Optional[Path] = None):
        """
        Initialize Testing Module.
        
        Args:
            output_base_dir: Base directory for testing outputs. 
                           Defaults to {output_base_dir}/testing/
        """
        self.output_base_dir = output_base_dir
        # Will be initialized lazily
        self._orchestrator = None
    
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
                'coverage': {...}
            }
        """
        from .services.testing_orchestrator import TestingOrchestrator
        
        if self._orchestrator is None:
            base_dir = self.output_base_dir if self.output_base_dir is not None else output_dir / "testing"
            self._orchestrator = TestingOrchestrator(output_base_dir=base_dir)
        
        return self._orchestrator.generate_and_run_tests(
            java_code_dir=java_code_dir,
            ir_path=ir_path,
            conversion_id=conversion_id,
            output_dir=output_dir,
            project_name=project_name,
            cobol_code=cobol_code,
            cobol_code_path=cobol_code_path,
            synthetic_data_path=synthetic_data_path
        )

