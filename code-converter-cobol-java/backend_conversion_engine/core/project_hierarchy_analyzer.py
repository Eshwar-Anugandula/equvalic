"""
Project Hierarchy Analyzer

Analyzes COBOL projects to classify files into hierarchical layers based on
COBOL architectural patterns and dependencies.

This is the foundation component for the Hierarchical Sequential conversion approach.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple, Any
import logging
import json
import re
from collections import defaultdict

from utils.path_utils import safe_mkdir, safe_open

logger = logging.getLogger(__name__)


class CobolFileType(str, Enum):
    """Types of COBOL files in a project"""
    COPYBOOK = "COPYBOOK"           # .cpy, .copy files or files with only data definitions
    UTILITY = "UTILITY"             # Called by many, calls few
    SUBROUTINE = "SUBROUTINE"       # Business logic components
    MAIN_PROGRAM = "MAIN_PROGRAM"   # Entry points, orchestration
    BATCH_JOB = "BATCH_JOB"         # Batch processing programs
    UNKNOWN = "UNKNOWN"             # Cannot classify


class LayerType(str, Enum):
    """Hierarchical layers for conversion"""
    LAYER_0_COPYBOOKS = "LAYER_0_COPYBOOKS"         # Shared data structures
    LAYER_1_UTILITIES = "LAYER_1_UTILITIES"         # Common utilities
    LAYER_2_SUBROUTINES = "LAYER_2_SUBROUTINES"     # Business logic
    LAYER_3_MAIN_PROGRAMS = "LAYER_3_MAIN_PROGRAMS" # Entry points
    LAYER_4_INTEGRATION = "LAYER_4_INTEGRATION"     # Batch jobs, APIs


@dataclass
class CobolFileInfo:
    """Information about a COBOL file"""
    file_path: Path
    file_type: CobolFileType
    layer: LayerType
    
    # Analysis results
    program_name: Optional[str] = None
    has_procedure_division: bool = False
    has_data_division: bool = False
    has_working_storage: bool = False
    has_file_section: bool = False
    has_linkage_section: bool = False
    
    # Dependency information
    calls_made: Set[str] = field(default_factory=set)
    called_by: Set[str] = field(default_factory=set)
    copy_statements: Set[str] = field(default_factory=set)
    
    # Complexity metrics
    line_count: int = 0
    paragraph_count: int = 0
    complexity_score: float = 0.0
    
    # Additional metadata
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ProjectLayer:
    """A layer in the project hierarchy"""
    layer_type: LayerType
    layer_number: int
    files: List[CobolFileInfo] = field(default_factory=list)
    dependencies: Set[LayerType] = field(default_factory=set)
    
    def add_file(self, file_info: CobolFileInfo):
        """Add a file to this layer"""
        file_info.layer = self.layer_type
        self.files.append(file_info)
    
    def get_file_count(self) -> int:
        """Get number of files in this layer"""
        return len(self.files)
    
    def get_total_lines(self) -> int:
        """Get total lines of code in this layer"""
        return sum(f.line_count for f in self.files)


@dataclass
class ProjectHierarchy:
    """Complete project hierarchy analysis"""
    project_path: Path
    layers: Dict[LayerType, ProjectLayer] = field(default_factory=dict)
    dependency_graph: Dict[str, Set[str]] = field(default_factory=dict)
    call_graph: Dict[str, Set[str]] = field(default_factory=dict)
    copy_dependencies: Dict[str, Set[str]] = field(default_factory=dict)
    
    # Project statistics
    total_files: int = 0
    total_lines: int = 0
    analysis_timestamp: Optional[str] = None
    
    def get_layer(self, layer_type: LayerType) -> Optional[ProjectLayer]:
        """Get a specific layer"""
        return self.layers.get(layer_type)
    
    def get_conversion_order(self) -> List[LayerType]:
        """Get layers in conversion order"""
        return [
            LayerType.LAYER_0_COPYBOOKS,
            LayerType.LAYER_1_UTILITIES,
            LayerType.LAYER_2_SUBROUTINES,
            LayerType.LAYER_3_MAIN_PROGRAMS,
            LayerType.LAYER_4_INTEGRATION
        ]
    
    def get_all_files(self) -> List[CobolFileInfo]:
        """Get all files across all layers"""
        all_files = []
        for layer in self.layers.values():
            all_files.extend(layer.files)
        return all_files


class ProjectHierarchyAnalyzer:
    """
    Analyzes COBOL projects to build hierarchical structure for conversion.
    
    This analyzer:
    1. Discovers all COBOL files in a project
    2. Parses files to extract basic structure information
    3. Builds dependency graphs (calls, copy statements)
    4. Classifies files into hierarchical layers
    5. Creates conversion plan respecting dependencies
    """
    
    def __init__(self):
        self.logger = logging.getLogger(__name__)
        
        # File patterns for different COBOL file types
        self.copybook_patterns = [
            r'\.cpy$', r'\.copy$', r'\.inc$',
            r'COPY', r'CPY', r'INC'
        ]
        
        # Patterns for identifying program types
        self.utility_indicators = [
            'UTIL', 'COMMON', 'SHARED', 'LIB',
            'VALIDATE', 'FORMAT', 'CONVERT', 'CALC'
        ]
        
        self.batch_indicators = [
            'BATCH', 'JOB', 'PROC', 'MAIN',
            'DRIVER', 'CONTROL', 'MASTER'
        ]
    
    def analyze_project(self, project_path: Path) -> ProjectHierarchy:
        """
        Analyze a COBOL project and build hierarchical structure.
        
        Args:
            project_path: Path to the COBOL project directory
            
        Returns:
            ProjectHierarchy with classified files and dependency information
        """
        self.logger.info(f"Starting project hierarchy analysis: {project_path}")
        
        # Step 1: Discover COBOL files
        cobol_files = self._discover_cobol_files(project_path)
        self.logger.info(f"Discovered {len(cobol_files)} COBOL files")
        
        # Step 2: Analyze each file
        file_infos = []
        for file_path in cobol_files:
            try:
                file_info = self._analyze_cobol_file(file_path)
                file_infos.append(file_info)
            except Exception as e:
                self.logger.warning(f"Failed to analyze {file_path}: {e}")
                # Create minimal file info for failed analysis
                file_info = CobolFileInfo(
                    file_path=file_path,
                    file_type=CobolFileType.UNKNOWN,
                    layer=LayerType.LAYER_3_MAIN_PROGRAMS  # Default to main programs
                )
                file_infos.append(file_info)
        
        # Step 3: Build dependency graphs
        dependency_graph = self._build_dependency_graph(file_infos)
        call_graph = self._build_call_graph(file_infos)
        copy_dependencies = self._build_copy_dependencies(file_infos)
        
        # Step 4: Classify files into layers
        self._classify_files_into_layers(file_infos, call_graph, copy_dependencies)
        
        # Step 5: Build project hierarchy
        hierarchy = self._build_project_hierarchy(
            project_path, file_infos, dependency_graph, call_graph, copy_dependencies
        )
        
        self.logger.info(f"Project analysis complete: {hierarchy.total_files} files, {hierarchy.total_lines} lines")
        self._log_hierarchy_summary(hierarchy)
        
        return hierarchy
    
    def _discover_cobol_files(self, project_path: Path) -> List[Path]:
        """Discover all COBOL files in the project directory"""
        cobol_extensions = ['.cob', '.cbl', '.cobol', '.cpy', '.copy', '.inc']
        cobol_files = []
        
        # Search recursively for COBOL files
        for ext in cobol_extensions:
            pattern = f"**/*{ext}"
            files = list(project_path.glob(pattern))
            cobol_files.extend(files)
        
        # Also search for files without extensions that might be COBOL
        for file_path in project_path.rglob("*"):
            if file_path.is_file() and not file_path.suffix:
                # Check if file contains COBOL keywords
                if self._looks_like_cobol_file(file_path):
                    cobol_files.append(file_path)
        
        # Remove duplicates and sort
        cobol_files = list(set(cobol_files))
        cobol_files.sort()
        
        return cobol_files
    
    def _looks_like_cobol_file(self, file_path: Path) -> bool:
        """Check if a file without extension looks like COBOL"""
        try:
            content = file_path.read_text(encoding='utf-8', errors='ignore')
            
            # Look for COBOL keywords
            cobol_keywords = [
                'IDENTIFICATION DIVISION', 'PROGRAM-ID', 'DATA DIVISION',
                'WORKING-STORAGE SECTION', 'PROCEDURE DIVISION',
                'PIC ', 'MOVE ', 'PERFORM ', 'IF ', 'ELSE'
            ]
            
            content_upper = content.upper()
            keyword_count = sum(1 for keyword in cobol_keywords if keyword in content_upper)
            
            # If we find multiple COBOL keywords, it's likely a COBOL file
            return keyword_count >= 3
            
        except Exception:
            return False
    
    def _analyze_cobol_file(self, file_path: Path) -> CobolFileInfo:
        """Analyze a single COBOL file to extract structure information"""
        self.logger.debug(f"Analyzing file: {file_path}")
        
        try:
            content = file_path.read_text(encoding='utf-8', errors='ignore')
        except Exception as e:
            self.logger.warning(f"Could not read {file_path}: {e}")
            content = ""
        
        # Initialize file info
        file_info = CobolFileInfo(
            file_path=file_path,
            file_type=CobolFileType.UNKNOWN,
            layer=LayerType.LAYER_3_MAIN_PROGRAMS,  # Default
            line_count=len(content.splitlines())
        )
        
        # Analyze content
        content_upper = content.upper()
        
        # Extract program name
        file_info.program_name = self._extract_program_name(content_upper)
        
        # Check for divisions
        file_info.has_procedure_division = 'PROCEDURE DIVISION' in content_upper
        file_info.has_data_division = 'DATA DIVISION' in content_upper
        file_info.has_working_storage = 'WORKING-STORAGE SECTION' in content_upper
        file_info.has_file_section = 'FILE SECTION' in content_upper
        file_info.has_linkage_section = 'LINKAGE SECTION' in content_upper
        
        # Extract dependencies
        file_info.calls_made = self._extract_call_statements(content_upper)
        file_info.copy_statements = self._extract_copy_statements(content_upper)
        
        # Count paragraphs
        file_info.paragraph_count = self._count_paragraphs(content_upper)
        
        # Calculate complexity score
        file_info.complexity_score = self._calculate_complexity_score(file_info)
        
        # Initial file type classification
        file_info.file_type = self._classify_file_type(file_info)
        
        return file_info
    
    def _extract_program_name(self, content: str) -> Optional[str]:
        """Extract program name from PROGRAM-ID"""
        # Look for PROGRAM-ID statement
        patterns = [
            r'PROGRAM-ID\s+\.?\s*([A-Z0-9\-_]+)',
            r'PROGRAM-ID\s*\.\s*([A-Z0-9\-_]+)',
        ]
        
        for pattern in patterns:
            match = re.search(pattern, content)
            if match:
                return match.group(1).strip()
        
        return None
    
    def _extract_call_statements(self, content: str) -> Set[str]:
        """Extract CALL statements to find program dependencies"""
        calls = set()
        
        # Look for CALL statements
        patterns = [
            r'CALL\s+[\'"]([A-Z0-9\-_]+)[\'"]',
            r'CALL\s+([A-Z0-9\-_]+)',
        ]
        
        for pattern in patterns:
            matches = re.findall(pattern, content)
            calls.update(matches)
        
        return calls
    
    def _extract_copy_statements(self, content: str) -> Set[str]:
        """Extract COPY statements to find copybook dependencies"""
        copies = set()
        
        # Look for COPY statements
        patterns = [
            r'COPY\s+([A-Z0-9\-_]+)',
            r'COPY\s+[\'"]([A-Z0-9\-_]+)[\'"]',
        ]
        
        for pattern in patterns:
            matches = re.findall(pattern, content)
            copies.update(matches)
        
        return copies
    
    def _count_paragraphs(self, content: str) -> int:
        """Count paragraphs in PROCEDURE DIVISION"""
        # Simple paragraph counting - look for lines that end with period
        # and are likely paragraph names
        lines = content.splitlines()
        paragraph_count = 0
        
        in_procedure_division = False
        for line in lines:
            line = line.strip()
            
            if 'PROCEDURE DIVISION' in line:
                in_procedure_division = True
                continue
            
            if in_procedure_division and line:
                # Look for paragraph names (typically end with period)
                if (line.endswith('.') and 
                    not line.startswith('*') and  # Not a comment
                    not any(keyword in line for keyword in ['MOVE', 'IF', 'PERFORM', 'CALL'])):
                    paragraph_count += 1
        
        return paragraph_count
    
    def _calculate_complexity_score(self, file_info: CobolFileInfo) -> float:
        """Calculate a complexity score for the file"""
        score = 0.0
        
        # Base score from line count
        score += file_info.line_count * 0.1
        
        # Add score for divisions
        if file_info.has_procedure_division:
            score += 10
        if file_info.has_data_division:
            score += 5
        if file_info.has_working_storage:
            score += 5
        if file_info.has_file_section:
            score += 8
        if file_info.has_linkage_section:
            score += 6
        
        # Add score for dependencies
        score += len(file_info.calls_made) * 3
        score += len(file_info.copy_statements) * 2
        
        # Add score for paragraphs
        score += file_info.paragraph_count * 2
        
        return score
    
    def _classify_file_type(self, file_info: CobolFileInfo) -> CobolFileType:
        """Classify file type based on analysis"""
        file_name = file_info.file_path.name.upper()
        
        # Check if it's a copybook
        if any(pattern in file_name for pattern in ['CPY', 'COPY', 'INC']):
            return CobolFileType.COPYBOOK
        
        # Check if it has no procedure division (likely a copybook)
        if not file_info.has_procedure_division:
            return CobolFileType.COPYBOOK
        
        # Check for utility indicators
        if any(indicator in file_name for indicator in self.utility_indicators):
            return CobolFileType.UTILITY
        
        # Check for batch job indicators
        if any(indicator in file_name for indicator in self.batch_indicators):
            return CobolFileType.BATCH_JOB
        
        # Default classification based on complexity
        if file_info.complexity_score < 50:
            return CobolFileType.UTILITY
        elif file_info.complexity_score > 200:
            return CobolFileType.MAIN_PROGRAM
        else:
            return CobolFileType.SUBROUTINE
    
    def _build_dependency_graph(self, file_infos: List[CobolFileInfo]) -> Dict[str, Set[str]]:
        """Build overall dependency graph"""
        dependency_graph = defaultdict(set)
        
        # Create program name to file mapping
        program_to_file = {}
        for file_info in file_infos:
            if file_info.program_name:
                program_to_file[file_info.program_name] = file_info.file_path.name
        
        # Build dependencies
        for file_info in file_infos:
            file_name = file_info.file_path.name
            
            # Add call dependencies
            for called_program in file_info.calls_made:
                if called_program in program_to_file:
                    dependency_graph[file_name].add(program_to_file[called_program])
            
            # Add copy dependencies
            for copy_name in file_info.copy_statements:
                # Try to find matching copybook
                for other_file in file_infos:
                    if (copy_name in other_file.file_path.name.upper() or
                        copy_name == other_file.program_name):
                        dependency_graph[file_name].add(other_file.file_path.name)
        
        return dict(dependency_graph)
    
    def _build_call_graph(self, file_infos: List[CobolFileInfo]) -> Dict[str, Set[str]]:
        """Build call graph (who calls whom)"""
        call_graph = defaultdict(set)
        
        # Create program name to file mapping
        program_to_file = {}
        for file_info in file_infos:
            if file_info.program_name:
                program_to_file[file_info.program_name] = file_info.file_path.name
        
        # Build call relationships
        for file_info in file_infos:
            file_name = file_info.file_path.name
            
            for called_program in file_info.calls_made:
                if called_program in program_to_file:
                    called_file = program_to_file[called_program]
                    call_graph[file_name].add(called_file)
                    
                    # Update called_by information
                    for other_file in file_infos:
                        if other_file.file_path.name == called_file:
                            other_file.called_by.add(file_name)
        
        return dict(call_graph)
    
    def _build_copy_dependencies(self, file_infos: List[CobolFileInfo]) -> Dict[str, Set[str]]:
        """Build copy dependencies graph"""
        copy_dependencies = defaultdict(set)
        
        for file_info in file_infos:
            file_name = file_info.file_path.name
            
            for copy_name in file_info.copy_statements:
                # Try to find matching copybook
                for other_file in file_infos:
                    if (copy_name in other_file.file_path.name.upper() or
                        copy_name == other_file.program_name):
                        copy_dependencies[file_name].add(other_file.file_path.name)
        
        return dict(copy_dependencies)
    
    def _classify_files_into_layers(self, 
                                   file_infos: List[CobolFileInfo], 
                                   call_graph: Dict[str, Set[str]],
                                   copy_dependencies: Dict[str, Set[str]]):
        """Classify files into hierarchical layers"""
        
        # Layer 0: Copybooks (no procedure division, or explicitly copybooks)
        for file_info in file_infos:
            if (file_info.file_type == CobolFileType.COPYBOOK or
                not file_info.has_procedure_division):
                file_info.layer = LayerType.LAYER_0_COPYBOOKS
        
        # Layer 1: Utilities (called by many, call few or none)
        for file_info in file_infos:
            if file_info.layer != LayerType.LAYER_0_COPYBOOKS:
                file_name = file_info.file_path.name
                called_by_count = len(file_info.called_by)
                calls_made_count = len(call_graph.get(file_name, set()))
                
                # Utility heuristics
                if (called_by_count >= 2 and calls_made_count <= 2) or file_info.file_type == CobolFileType.UTILITY:
                    file_info.layer = LayerType.LAYER_1_UTILITIES
        
        # Layer 3: Main programs and batch jobs (call many, called by few or none)
        for file_info in file_infos:
            if file_info.layer not in [LayerType.LAYER_0_COPYBOOKS, LayerType.LAYER_1_UTILITIES]:
                file_name = file_info.file_path.name
                called_by_count = len(file_info.called_by)
                calls_made_count = len(call_graph.get(file_name, set()))
                
                # Main program heuristics
                if (called_by_count <= 1 and calls_made_count >= 2) or file_info.file_type in [CobolFileType.MAIN_PROGRAM, CobolFileType.BATCH_JOB]:
                    if file_info.file_type == CobolFileType.BATCH_JOB:
                        file_info.layer = LayerType.LAYER_4_INTEGRATION
                    else:
                        file_info.layer = LayerType.LAYER_3_MAIN_PROGRAMS
        
        # Layer 2: Everything else (subroutines, business logic)
        for file_info in file_infos:
            if file_info.layer not in [LayerType.LAYER_0_COPYBOOKS, LayerType.LAYER_1_UTILITIES, 
                                      LayerType.LAYER_3_MAIN_PROGRAMS, LayerType.LAYER_4_INTEGRATION]:
                file_info.layer = LayerType.LAYER_2_SUBROUTINES
    
    def _build_project_hierarchy(self, 
                                project_path: Path,
                                file_infos: List[CobolFileInfo],
                                dependency_graph: Dict[str, Set[str]],
                                call_graph: Dict[str, Set[str]],
                                copy_dependencies: Dict[str, Set[str]]) -> ProjectHierarchy:
        """Build the final project hierarchy"""
        
        hierarchy = ProjectHierarchy(
            project_path=project_path,
            dependency_graph=dependency_graph,
            call_graph=call_graph,
            copy_dependencies=copy_dependencies,
            total_files=len(file_infos),
            total_lines=sum(f.line_count for f in file_infos),
            analysis_timestamp=self._get_timestamp()
        )
        
        # Create layers
        layer_types = [
            LayerType.LAYER_0_COPYBOOKS,
            LayerType.LAYER_1_UTILITIES,
            LayerType.LAYER_2_SUBROUTINES,
            LayerType.LAYER_3_MAIN_PROGRAMS,
            LayerType.LAYER_4_INTEGRATION
        ]
        
        for i, layer_type in enumerate(layer_types):
            layer = ProjectLayer(layer_type=layer_type, layer_number=i)
            hierarchy.layers[layer_type] = layer
        
        # Add files to layers
        for file_info in file_infos:
            layer = hierarchy.layers[file_info.layer]
            layer.add_file(file_info)
        
        return hierarchy
    
    def _get_timestamp(self) -> str:
        """Get current timestamp"""
        from datetime import datetime
        return datetime.now().isoformat()
    
    def _log_hierarchy_summary(self, hierarchy: ProjectHierarchy):
        """Log summary of the hierarchy analysis"""
        self.logger.info("Project Hierarchy Summary:")
        
        for layer_type in hierarchy.get_conversion_order():
            layer = hierarchy.get_layer(layer_type)
            if layer and layer.get_file_count() > 0:
                self.logger.info(f"  {layer_type.value}: {layer.get_file_count()} files, {layer.get_total_lines()} lines")
                
                # Log first few files in each layer
                for i, file_info in enumerate(layer.files[:3]):
                    self.logger.info(f"    - {file_info.file_path.name} ({file_info.line_count} lines)")
                
                if layer.get_file_count() > 3:
                    self.logger.info(f"    ... and {layer.get_file_count() - 3} more files")
    
    def save_hierarchy_analysis(self, hierarchy: ProjectHierarchy, output_path: Path):
        """Save hierarchy analysis to JSON file"""
        analysis_data = {
            'project_path': str(hierarchy.project_path),
            'analysis_timestamp': hierarchy.analysis_timestamp,
            'total_files': hierarchy.total_files,
            'total_lines': hierarchy.total_lines,
            'layers': {},
            'dependency_graph': {k: list(v) for k, v in hierarchy.dependency_graph.items()},
            'call_graph': {k: list(v) for k, v in hierarchy.call_graph.items()},
            'copy_dependencies': {k: list(v) for k, v in hierarchy.copy_dependencies.items()}
        }
        
        # Add layer information
        for layer_type, layer in hierarchy.layers.items():
            analysis_data['layers'][layer_type.value] = {
                'layer_number': layer.layer_number,
                'file_count': layer.get_file_count(),
                'total_lines': layer.get_total_lines(),
                'files': [
                    {
                        'file_path': str(f.file_path),
                        'program_name': f.program_name,
                        'file_type': f.file_type.value,
                        'line_count': f.line_count,
                        'paragraph_count': f.paragraph_count,
                        'complexity_score': f.complexity_score,
                        'calls_made': list(f.calls_made),
                        'called_by': list(f.called_by),
                        'copy_statements': list(f.copy_statements)
                    }
                    for f in layer.files
                ]
            }
        
        # Save to file
        safe_mkdir(output_path.parent)
        with safe_open(output_path, 'w') as f:
            json.dump(analysis_data, f, indent=2, ensure_ascii=False)
        
        self.logger.info(f"Hierarchy analysis saved to: {output_path}")