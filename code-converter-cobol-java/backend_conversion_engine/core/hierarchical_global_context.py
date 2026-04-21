"""
Hierarchical Global Context Manager

Manages global context across layers in the hierarchical conversion process.
This ensures that each layer has access to all information from previous layers
while maintaining clean separation of concerns.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional, Set, Any, Union
import logging
import json
from datetime import datetime

from utils.path_utils import safe_mkdir, safe_open

try:
    from .project_hierarchy_analyzer import LayerType, CobolFileInfo
    from .variable_registry import VariableRegistry, JavaClassInfo, VariableOwnership
except ImportError:
    # Fallback for direct execution
    try:
        from core.project_hierarchy_analyzer import LayerType, CobolFileInfo
        from core.variable_registry import VariableRegistry, JavaClassInfo, VariableOwnership
    except ImportError:
        LayerType = None
        CobolFileInfo = None
        VariableRegistry = None
        JavaClassInfo = None
        VariableOwnership = None

logger = logging.getLogger(__name__)


class ContextScope(str, Enum):
    """Scope of context information"""
    PROJECT = "PROJECT"         # Project-wide context
    LAYER = "LAYER"            # Layer-specific context
    FILE = "FILE"              # File-specific context
    CROSS_REFERENCE = "CROSS_REFERENCE"  # Cross-file references


@dataclass
class LayerContext:
    """Context information for a specific layer"""
    layer_type: LayerType
    layer_number: int
    
    # Converted artifacts from this layer
    converted_files: Dict[str, Any] = field(default_factory=dict)
    generated_classes: Dict[str, JavaClassInfo] = field(default_factory=dict)
    shared_components: Dict[str, Any] = field(default_factory=dict)
    
    # Layer-specific registries
    variable_registry: Optional[VariableRegistry] = None
    service_registry: Dict[str, Any] = field(default_factory=dict)
    
    # Dependencies and references
    dependencies: Set[str] = field(default_factory=set)
    provides: Set[str] = field(default_factory=set)
    
    # Metadata
    conversion_timestamp: Optional[str] = None
    conversion_status: str = "PENDING"  # PENDING, IN_PROGRESS, COMPLETED, FAILED
    
    def mark_completed(self):
        """Mark this layer as completed"""
        self.conversion_status = "COMPLETED"
        self.conversion_timestamp = datetime.now().isoformat()


@dataclass
class CrossReference:
    """Cross-reference between files/components"""
    source_file: str
    target_file: str
    reference_type: str  # CALL, COPY, DATA_REFERENCE, etc.
    source_location: Optional[str] = None
    target_location: Optional[str] = None
    resolved: bool = False
    resolution_info: Optional[Dict[str, Any]] = None


@dataclass
class ProjectContext:
    """Project-wide context information"""
    project_path: Path
    project_name: str
    
    # Global registries
    global_variable_registry: VariableRegistry = field(default_factory=VariableRegistry)
    global_program_registry: Dict[str, str] = field(default_factory=dict)  # program_name -> file_path
    global_copybook_registry: Dict[str, str] = field(default_factory=dict)  # copybook_name -> file_path
    
    # Cross-references
    cross_references: List[CrossReference] = field(default_factory=list)
    unresolved_references: List[CrossReference] = field(default_factory=list)
    
    # Project-wide settings
    target_package: str = "com.company.cobol"
    spring_boot_version: str = "3.2.0"
    java_version: str = "17"
    
    # Metadata
    analysis_timestamp: Optional[str] = None
    conversion_start_time: Optional[str] = None
    conversion_end_time: Optional[str] = None


class HierarchicalGlobalContext:
    """
    Manages global context across all layers in hierarchical conversion.
    
    This class provides:
    1. Layer-by-layer context accumulation
    2. Cross-layer dependency resolution
    3. Global variable and component registries
    4. Context queries for conversion processes
    """
    
    def __init__(self, project_path: Path, project_name: str):
        self.logger = logging.getLogger(__name__)
        
        # Initialize project context
        self.project_context = ProjectContext(
            project_path=project_path,
            project_name=project_name,
            analysis_timestamp=datetime.now().isoformat()
        )
        
        # Layer contexts
        self.layer_contexts: Dict[LayerType, LayerContext] = {}
        
        # Initialize all layers
        self._initialize_layers()
        
        # Current processing state
        self.current_layer: Optional[LayerType] = None
        self.current_file: Optional[str] = None
        
        self.logger.info(f"Initialized hierarchical global context for project: {project_name}")
    
    def _initialize_layers(self):
        """Initialize all layer contexts"""
        layer_types = [
            LayerType.LAYER_0_COPYBOOKS,
            LayerType.LAYER_1_UTILITIES,
            LayerType.LAYER_2_SUBROUTINES,
            LayerType.LAYER_3_MAIN_PROGRAMS,
            LayerType.LAYER_4_INTEGRATION
        ]
        
        for i, layer_type in enumerate(layer_types):
            self.layer_contexts[layer_type] = LayerContext(
                layer_type=layer_type,
                layer_number=i,
                variable_registry=VariableRegistry()
            )
    
    def start_layer_conversion(self, layer_type: LayerType):
        """Start conversion of a specific layer"""
        self.current_layer = layer_type
        layer_context = self.layer_contexts[layer_type]
        layer_context.conversion_status = "IN_PROGRESS"
        
        self.logger.info(f"Started conversion of {layer_type.value}")
    
    def complete_layer_conversion(self, layer_type: LayerType):
        """Complete conversion of a specific layer"""
        layer_context = self.layer_contexts[layer_type]
        layer_context.mark_completed()
        
        # Merge layer context into global context
        self._merge_layer_into_global_context(layer_type)
        
        self.logger.info(f"Completed conversion of {layer_type.value}")
    
    def get_context_for_layer(self, layer_type: LayerType) -> Dict[str, Any]:
        """
        Get cumulative context for a specific layer.
        This includes all context from previous layers plus current layer.
        """
        context = {
            'project': self._get_project_context_dict(),
            'layers': {},
            'global_registries': self._get_global_registries_dict(),
            'cross_references': self._get_cross_references_dict(),
            'current_layer': layer_type.value
        }
        
        # Add context from all previous layers (and current if it exists)
        layer_order = [
            LayerType.LAYER_0_COPYBOOKS,
            LayerType.LAYER_1_UTILITIES,
            LayerType.LAYER_2_SUBROUTINES,
            LayerType.LAYER_3_MAIN_PROGRAMS,
            LayerType.LAYER_4_INTEGRATION
        ]
        
        current_layer_index = layer_order.index(layer_type)
        
        for i in range(current_layer_index + 1):
            layer = layer_order[i]
            layer_context = self.layer_contexts[layer]
            
            context['layers'][layer.value] = {
                'layer_number': layer_context.layer_number,
                'status': layer_context.conversion_status,
                'converted_files': layer_context.converted_files,
                'generated_classes': {
                    name: self._java_class_info_to_dict(info) 
                    for name, info in layer_context.generated_classes.items()
                },
                'shared_components': layer_context.shared_components,
                'dependencies': list(layer_context.dependencies),
                'provides': list(layer_context.provides)
            }
        
        return context
    
    def get_context_for_file(self, file_path: str, layer_type: LayerType) -> Dict[str, Any]:
        """Get context specific to a file conversion"""
        base_context = self.get_context_for_layer(layer_type)
        
        # Add file-specific context
        base_context['current_file'] = {
            'file_path': file_path,
            'layer': layer_type.value,
            'dependencies': self._get_file_dependencies(file_path),
            'references': self._get_file_references(file_path)
        }
        
        return base_context
    
    def register_file_conversion_result(self, 
                                      file_path: str, 
                                      layer_type: LayerType, 
                                      conversion_result: Dict[str, Any]):
        """Register the result of a file conversion"""
        layer_context = self.layer_contexts[layer_type]
        
        # Store conversion result
        layer_context.converted_files[file_path] = conversion_result
        
        # Extract and register generated classes
        if 'generated_classes' in conversion_result:
            for class_name, class_info in conversion_result['generated_classes'].items():
                if isinstance(class_info, dict):
                    # Convert dict to JavaClassInfo if needed
                    java_class_info = self._dict_to_java_class_info(class_info)
                    layer_context.generated_classes[class_name] = java_class_info
                else:
                    layer_context.generated_classes[class_name] = class_info
        
        # Update variable registry
        if 'variable_registry' in conversion_result:
            layer_context.variable_registry.merge_registry(conversion_result['variable_registry'])
        
        # Register services/components
        if 'services' in conversion_result:
            for service_name, service_info in conversion_result['services'].items():
                layer_context.service_registry[service_name] = service_info
        
        # Update provides/dependencies
        if 'provides' in conversion_result:
            layer_context.provides.update(conversion_result['provides'])
        
        if 'dependencies' in conversion_result:
            layer_context.dependencies.update(conversion_result['dependencies'])
        
        self.logger.debug(f"Registered conversion result for {file_path} in {layer_type.value}")
    
    def register_cross_reference(self, cross_ref: CrossReference):
        """Register a cross-reference between files"""
        self.project_context.cross_references.append(cross_ref)
        
        if not cross_ref.resolved:
            self.project_context.unresolved_references.append(cross_ref)
    
    def resolve_cross_reference(self, source_file: str, target_file: str, resolution_info: Dict[str, Any]):
        """Resolve a cross-reference"""
        for cross_ref in self.project_context.cross_references:
            if cross_ref.source_file == source_file and cross_ref.target_file == target_file:
                cross_ref.resolved = True
                cross_ref.resolution_info = resolution_info
                
                # Remove from unresolved list
                self.project_context.unresolved_references = [
                    ref for ref in self.project_context.unresolved_references
                    if not (ref.source_file == source_file and ref.target_file == target_file)
                ]
                break
    
    def get_unresolved_references(self) -> List[CrossReference]:
        """Get list of unresolved cross-references"""
        return self.project_context.unresolved_references.copy()
    
    def get_layer_summary(self, layer_type: LayerType) -> Dict[str, Any]:
        """Get summary information for a layer"""
        layer_context = self.layer_contexts[layer_type]
        
        return {
            'layer_type': layer_type.value,
            'layer_number': layer_context.layer_number,
            'status': layer_context.conversion_status,
            'files_converted': len(layer_context.converted_files),
            'classes_generated': len(layer_context.generated_classes),
            'services_registered': len(layer_context.service_registry),
            'dependencies_count': len(layer_context.dependencies),
            'provides_count': len(layer_context.provides),
            'conversion_timestamp': layer_context.conversion_timestamp
        }
    
    def get_project_summary(self) -> Dict[str, Any]:
        """Get overall project conversion summary"""
        total_files = sum(len(layer.converted_files) for layer in self.layer_contexts.values())
        total_classes = sum(len(layer.generated_classes) for layer in self.layer_contexts.values())
        
        layer_summaries = {}
        for layer_type, layer_context in self.layer_contexts.items():
            layer_summaries[layer_type.value] = self.get_layer_summary(layer_type)
        
        return {
            'project_name': self.project_context.project_name,
            'project_path': str(self.project_context.project_path),
            'total_files_converted': total_files,
            'total_classes_generated': total_classes,
            'unresolved_references': len(self.project_context.unresolved_references),
            'layers': layer_summaries,
            'analysis_timestamp': self.project_context.analysis_timestamp,
            'conversion_start_time': self.project_context.conversion_start_time,
            'conversion_end_time': self.project_context.conversion_end_time
        }
    
    def _merge_layer_into_global_context(self, layer_type: LayerType):
        """Merge layer context into global project context"""
        layer_context = self.layer_contexts[layer_type]
        
        # Merge variable registries
        self.project_context.global_variable_registry.merge_registry(layer_context.variable_registry)
        
        # Update global program registry
        for file_path, conversion_result in layer_context.converted_files.items():
            if 'program_name' in conversion_result:
                program_name = conversion_result['program_name']
                self.project_context.global_program_registry[program_name] = file_path
        
        # Update copybook registry for Layer 0
        if layer_type == LayerType.LAYER_0_COPYBOOKS:
            for file_path, conversion_result in layer_context.converted_files.items():
                if 'copybook_name' in conversion_result:
                    copybook_name = conversion_result['copybook_name']
                    self.project_context.global_copybook_registry[copybook_name] = file_path
    
    def _get_project_context_dict(self) -> Dict[str, Any]:
        """Get project context as dictionary"""
        return {
            'project_name': self.project_context.project_name,
            'project_path': str(self.project_context.project_path),
            'target_package': self.project_context.target_package,
            'spring_boot_version': self.project_context.spring_boot_version,
            'java_version': self.project_context.java_version,
            'analysis_timestamp': self.project_context.analysis_timestamp
        }
    
    def _get_global_registries_dict(self) -> Dict[str, Any]:
        """Get global registries as dictionary"""
        return {
            'programs': self.project_context.global_program_registry,
            'copybooks': self.project_context.global_copybook_registry,
            'variables': self.project_context.global_variable_registry.get_registry_summary()
        }
    
    def _get_cross_references_dict(self) -> Dict[str, Any]:
        """Get cross-references as dictionary"""
        return {
            'total_references': len(self.project_context.cross_references),
            'resolved_references': len([ref for ref in self.project_context.cross_references if ref.resolved]),
            'unresolved_references': len(self.project_context.unresolved_references),
            'references': [
                {
                    'source_file': ref.source_file,
                    'target_file': ref.target_file,
                    'reference_type': ref.reference_type,
                    'resolved': ref.resolved
                }
                for ref in self.project_context.cross_references
            ]
        }
    
    def _get_file_dependencies(self, file_path: str) -> List[str]:
        """Get dependencies for a specific file"""
        dependencies = []
        
        for cross_ref in self.project_context.cross_references:
            if cross_ref.source_file == file_path:
                dependencies.append(cross_ref.target_file)
        
        return dependencies
    
    def _get_file_references(self, file_path: str) -> List[str]:
        """Get files that reference this file"""
        references = []
        
        for cross_ref in self.project_context.cross_references:
            if cross_ref.target_file == file_path:
                references.append(cross_ref.source_file)
        
        return references
    
    def _java_class_info_to_dict(self, class_info: JavaClassInfo) -> Dict[str, Any]:
        """Convert JavaClassInfo to dictionary"""
        return {
            'class_name': class_info.class_name,
            'class_type': class_info.class_type.value,
            'cobol_group': class_info.cobol_group,
            'package_name': class_info.package_name,
            'owned_variables': list(class_info.owned_variables),
            'fields': class_info.fields,
            'methods': class_info.methods,
            'depends_on': list(class_info.depends_on),
            'metadata': class_info.metadata
        }
    
    def _dict_to_java_class_info(self, class_dict: Dict[str, Any]) -> JavaClassInfo:
        """Convert dictionary to JavaClassInfo"""
        from .variable_registry import JavaClassType
        
        return JavaClassInfo(
            class_name=class_dict['class_name'],
            class_type=JavaClassType(class_dict['class_type']),
            cobol_group=class_dict['cobol_group'],
            package_name=class_dict.get('package_name', 'com.company.cobol'),
            owned_variables=set(class_dict.get('owned_variables', [])),
            fields=class_dict.get('fields', []),
            methods=class_dict.get('methods', []),
            depends_on=set(class_dict.get('depends_on', [])),
            metadata=class_dict.get('metadata', {})
        )
    
    def save_context_snapshot(self, output_path: Path):
        """Save current context state to file"""
        snapshot = {
            'project_summary': self.get_project_summary(),
            'layer_contexts': {
                layer_type.value: {
                    'summary': self.get_layer_summary(layer_type),
                    'converted_files': list(layer_context.converted_files.keys()),
                    'generated_classes': list(layer_context.generated_classes.keys()),
                    'services': list(layer_context.service_registry.keys())
                }
                for layer_type, layer_context in self.layer_contexts.items()
            },
            'cross_references': self._get_cross_references_dict(),
            'snapshot_timestamp': datetime.now().isoformat()
        }
        
        safe_mkdir(output_path.parent)
        with safe_open(output_path, 'w') as f:
            json.dump(snapshot, f, indent=2, ensure_ascii=False)
        
        self.logger.info(f"Context snapshot saved to: {output_path}")
    
    def start_project_conversion(self):
        """Mark the start of project conversion"""
        self.project_context.conversion_start_time = datetime.now().isoformat()
        self.logger.info("Started project conversion")
    
    def complete_project_conversion(self):
        """Mark the completion of project conversion"""
        self.project_context.conversion_end_time = datetime.now().isoformat()
        self.logger.info("Completed project conversion")