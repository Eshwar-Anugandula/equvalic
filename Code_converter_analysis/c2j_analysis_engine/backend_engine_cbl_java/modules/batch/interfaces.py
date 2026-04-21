"""
Batch Module Public Interface

This module provides the public API for batch processing of multi-file COBOL repositories.
"""
from pathlib import Path
from typing import Dict, Any, List, Optional
from utils.system_logging import SystemLogger

logger = SystemLogger("modules.batch.interfaces")


class BatchModule:
    """
    Public interface for Batch Module.
    
    Handles multi-file COBOL repository conversion with cross-file dependency resolution.
    """
    
    def __init__(self, output_base_dir: Optional[Path] = None):
        """
        Initialize Batch Module.
        
        Args:
            output_base_dir: Base directory for batch outputs
        """
        self.output_base_dir = output_base_dir
        self._orchestrator = None
    
    def convert_repository(
        self,
        source_dir: Path,
        project_name: str,
        output_dir: Path,
        options: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Convert entire COBOL repository to Java.
        
        DEPRECATED: Use analyze_repository() instead.
        This method is kept for backward compatibility.
        
        Args:
            source_dir: Directory containing COBOL files
            project_name: Name of the project
            output_dir: Base output directory
            options: Conversion options (parallel_processing, max_workers, etc.)
            
        Returns:
            Analysis results dictionary
        """
        return self.analyze_repository(source_dir, project_name, output_dir, options)
    
    def analyze_repository(
        self,
        source_dir: Path,
        project_name: str,
        output_dir: Path,
        options: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Analyze entire COBOL repository and produce JSON artifacts.
        
        Args:
            source_dir: Directory containing COBOL files
            project_name: Name of the project
            output_dir: Base output directory
            options: Analysis options (parallel_processing, max_workers, etc.)
            
        Returns:
            {
                'success': bool,
                'project_name': str,
                'analysis_complete': bool,
                'files_analyzed': int,
                'copybooks_analyzed': int,
                'output_artifacts': {
                    'unified_architecture': str,
                    'generation_manifest': str,
                    'enriched_manifest': str,
                    'project_dependency_graph': str
                },
                'statistics': {
                    'total_programs': int,
                    'total_copybooks': int,
                    'total_entities': int,
                    'total_services': int,
                    'analysis_time_seconds': float
                },
                'conversion_order': List[str],
                'next_steps': {
                    'description': str,
                    'artifacts_location': str,
                    'recommended_action': str
                }
            }
        """
        from .services.batch_orchestrator import BatchOrchestrator
        
        if self._orchestrator is None:
            base_dir = self.output_base_dir if self.output_base_dir is not None else output_dir / "batch"
            self._orchestrator = BatchOrchestrator(output_base_dir=base_dir)
        
        return self._orchestrator.analyze_repository(
            source_dir=source_dir,
            project_name=project_name,
            output_dir=output_dir,
            options=options or {}
        )
    
    def discover_files(
        self,
        source_dir: Path
    ) -> Dict[str, Any]:
        """
        Discover and classify COBOL files in repository.
        
        Args:
            source_dir: Directory containing COBOL files
            
        Returns:
            {
                'success': bool,
                'files': {
                    'programs': List[Path],
                    'copybooks': List[Path],
                    'jcl': List[Path]
                },
                'total_files': int
            }
        """
        from .services.file_discovery_service import FileDiscoveryService
        
        discovery_service = FileDiscoveryService()
        return discovery_service.discover_files(source_dir)
    
    def resolve_dependencies(
        self,
        ir_paths: List[Path],
        output_dir: Path,
        project_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Build cross-file dependency graph.
        
        Args:
            ir_paths: List of IR file paths
            output_dir: Directory to save dependency graph
            project_id: Project identifier to include in the graph
            
        Returns:
            {
                'success': bool,
                'dependency_graph_path': str,
                'conversion_order': List[str],
                'circular_dependencies': List[str]
            }
        """
        from .services.cross_file_dependency_resolver import CrossFileDependencyResolver
        
        resolver = CrossFileDependencyResolver()
        return resolver.resolve_dependencies(ir_paths, output_dir, project_id=project_id)
    
    def resolve_copybooks(
        self,
        program_ast: Dict[str, Any],
        copybook_asts: Dict[str, Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Inline-expand copybooks into program AST.
        
        Args:
            program_ast: Program AST dictionary
            copybook_asts: Dictionary of copybook ASTs {name: ast}
            
        Returns:
            {
                'success': bool,
                'updated_ast': Dict[str, Any],
                'copybooks_expanded': List[str]
            }
        """
        from .services.copybook_resolver import CopybookResolver
        
        resolver = CopybookResolver()
        return resolver.resolve_copybooks(program_ast, copybook_asts)
    
    def merge_blueprints(
        self,
        blueprint_paths: List[Path],
        dependency_graph_path: Path,
        output_dir: Path
    ) -> Dict[str, Any]:
        """
        Merge separate blueprints into unified design.
        
        Args:
            blueprint_paths: List of blueprint file paths
            dependency_graph_path: Path to dependency graph
            output_dir: Directory to save unified blueprint
            
        Returns:
            {
                'success': bool,
                'unified_blueprint_path': str,
                'modules': List[str]
            }
        """
        from .services.blueprint_merger import BlueprintMerger
        
        merger = BlueprintMerger()
        return merger.merge_blueprints(blueprint_paths, dependency_graph_path, output_dir)
    
    def generate_multi_module_project(
        self,
        unified_blueprint_path: Path,
        output_dir: Path,
        project_name: str
    ) -> Dict[str, Any]:
        """
        Generate multi-module Maven project.
        
        Args:
            unified_blueprint_path: Path to unified blueprint
            output_dir: Directory to generate project
            project_name: Name of the project
            
        Returns:
            {
                'success': bool,
                'project_dir': str,
                'modules': List[str],
                'parent_pom_path': str
            }
        """
        from .services.maven_project_generator import MavenProjectGenerator
        
        generator = MavenProjectGenerator()
        return generator.generate_multi_module_project(
            unified_blueprint_path, output_dir, project_name
        )
