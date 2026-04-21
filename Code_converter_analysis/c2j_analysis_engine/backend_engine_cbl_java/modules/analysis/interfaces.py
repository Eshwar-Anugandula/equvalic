"""
Analysis Module Public Interface

This module provides the public API for the Analysis Module.
All external code should interact with the Analysis Module through this interface.
"""
from pathlib import Path
from typing import Dict, Any, List, Optional


class AnalysisModule:
    """
    Public interface for Analysis Module.
    
    Handles all processes from COBOL parsing to AST, IR, dependency graph, 
    and program summary generation.
    """
    
    def __init__(self, output_base_dir: Optional[Path] = None):
        """
        Initialize Analysis Module.
        
        Args:
            output_base_dir: Base directory for analysis outputs. 
                           Defaults to {output_base_dir}/analysis/
        """
        self.output_base_dir = output_base_dir
        # Will be initialized lazily to avoid circular imports
        self._orchestrator = None
    
    def analyze_cobol(
        self,
        cobol_code: str,
        file_name: str,
        conversion_id: str,
        output_dir: Path,
        project_name: str,
        source_file_path: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Complete analysis pipeline: Parse → IR → Summary
        
        Args:
            cobol_code: COBOL source code
            file_name: Name of the COBOL file
            conversion_id: Unique conversion identifier
            output_dir: Base output directory
            project_name: Name of the project
            source_file_path: Optional path to original source file (for copybook resolution)
            
        Returns:
            {
                'success': bool,
                'conversion_id': str,
                'output_files': {
                    'ast_path': str,
                    'ir_path': str,
                    'dependency_graph_path': str,
                    'program_summary_path': str
                },
                'errors': List[str],
                'warnings': List[str]
            }
        """
        from .services.analysis_orchestrator import AnalysisOrchestrator
        
        if self._orchestrator is None:
            self._orchestrator = AnalysisOrchestrator(output_base_dir=output_dir / "analysis" / "analysis" if self.output_base_dir is None else self.output_base_dir)
        
        return self._orchestrator.analyze_cobol(
            cobol_code=cobol_code,
            file_name=file_name,
            conversion_id=conversion_id,
            output_dir=output_dir,
            project_name=project_name,
            source_file_path=source_file_path
        )
    
    def parse_cobol_to_ast(
        self,
        cobol_code: str,
        file_name: str,
        conversion_id: str,
        output_dir: Path
    ) -> Dict[str, Any]:
        """
        Parse COBOL to AST only.
        
        Args:
            cobol_code: COBOL source code
            file_name: Name of the COBOL file
            conversion_id: Unique conversion identifier
            output_dir: Base output directory
            
        Returns:
            {
                'success': bool,
                'ast': Dict[str, Any],
                'ast_path': str,
                'error': Optional[str]
            }
        """
        from .services.parser_service import ParserService
        
        parser_service = ParserService()
        analysis_output_dir = output_dir / "analysis" / "analysis" / conversion_id / "ast"
        analysis_output_dir.mkdir(parents=True, exist_ok=True)
        
        ast_path = analysis_output_dir / f"{Path(file_name).stem}_ast.json"
        
        return parser_service.parse_cobol_code(
            cobol_code=cobol_code,
            file_name=file_name,
            output_path=ast_path,
            conversion_id=conversion_id
        )
    
    def build_ir_from_ast(
        self,
        ast_path: Path,
        conversion_id: str,
        output_dir: Path,
        project_name: str
    ) -> Dict[str, Any]:
        """
        Build IR from existing AST.
        
        Args:
            ast_path: Path to AST JSON file
            conversion_id: Unique conversion identifier
            output_dir: Base output directory
            project_name: Name of the project
            
        Returns:
            {
                'success': bool,
                'output_files': {
                    'ir_path': str,
                    'dependency_graph_path': str
                },
                'error': Optional[str]
            }
        """
        from .core.ir_builder import IRBuilder
        
        ir_builder = IRBuilder()
        analysis_output_dir = output_dir / "analysis" / "analysis" / conversion_id / "ir"
        analysis_output_dir.mkdir(parents=True, exist_ok=True)
        
        return ir_builder.build_from_ast(
            ast_path=ast_path,
            conversion_id=conversion_id,
            output_dir=analysis_output_dir,
            project_name=project_name
        )
    
    def summarize_program(
        self,
        ir_path: Path,
        dependency_graph_path: Path,
        cobol_code: str,
        conversion_id: str,
        output_dir: Path,
        project_name: str
    ) -> Dict[str, Any]:
        """
        Generate program summary.
        
        Args:
            ir_path: Path to IR.json
            dependency_graph_path: Path to dependency_graph.json
            cobol_code: Original COBOL source code
            conversion_id: Unique conversion identifier
            output_dir: Base output directory
            project_name: Name of the project
            
        Returns:
            {
                'success': bool,
                'output_files': {
                    'program_summary_path': str,
                    'enhanced_dependency_graph_path': Optional[str]
                },
                'error': Optional[str]
            }
        """
        from .core.summarizer import ProgramSummarizer
        
        summarizer = ProgramSummarizer()
        analysis_output_dir = output_dir / "analysis" / "analysis" / conversion_id / "summary"
        analysis_output_dir.mkdir(parents=True, exist_ok=True)
        
        return summarizer.summarize(
            ir_path=ir_path,
            dependency_graph_path=dependency_graph_path,
            cobol_code=cobol_code,
            conversion_id=conversion_id,
            output_dir=analysis_output_dir,
            project_name=project_name
        )

