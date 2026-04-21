"""
Blueprint Enhancer - Adds Explicit Module, Package, and File Path Assignments

This module enhances the abstract blueprint with explicit structural assignments
to eliminate guessing in code generation and Maven project generation.

Date: December 30, 2025
"""

from typing import Dict, Any, List, Optional, Set
from pathlib import Path
import re

from core.blueprint_models import normalize_blueprint_entities


class BlueprintEnhancer:
    """
    Enhances blueprint with explicit module, package, and file path assignments.
    
    This eliminates all guessing in downstream code generation by making
    all structural decisions explicit and deterministic.
    """
    
    def __init__(self, base_package: str = "com.company"):
        """
        Initialize blueprint enhancer.
        
        Args:
            base_package: Base package name (e.g., "com.company")
        """
        self.base_package = base_package
        self.class_registry = {}  # {class_name: class_info}
    
    def enhance(self, blueprint: Dict[str, Any]) -> Dict[str, Any]:
        """
        Enhance blueprint with explicit assignments.
        
        Args:
            blueprint: Abstract blueprint from JavaDesignAgent
            
        Returns:
            Enhanced blueprint with explicit module, package, file_path, and dependencies
        """
        print("[BlueprintEnhancer] Starting blueprint enhancement...")
        
        # Normalize entity fields/boolean_methods before processing
        normalize_blueprint_entities(blueprint)
        
        # Step 1: Determine project structure (modules and packages)
        project_structure = self._determine_project_structure(blueprint)
        blueprint['project_structure'] = project_structure
        
        # Step 2: Convert abstract entities/services to explicit classes
        classes = self._convert_to_explicit_classes(blueprint, project_structure)
        blueprint['classes'] = classes
        
        # Step 3: Build class registry for dependency resolution
        self._build_class_registry(classes)
        
        # Step 4: Resolve dependencies for each class
        self._resolve_dependencies(classes)
        
        # Step 5: Add metadata
        blueprint['metadata'] = {
            'enhanced': True,
            'total_classes': len(classes),
            'total_modules': len(project_structure['modules']),
            'base_package': self.base_package
        }
        
        print(f"[BlueprintEnhancer] Enhanced {len(classes)} classes across {len(project_structure['modules'])} modules")
        
        return blueprint
    
    def _determine_project_structure(self, blueprint: Dict[str, Any]) -> Dict[str, Any]:
        """
        Determine project structure with modules and packages.
        
        Returns:
            {
                'modules': [
                    {
                        'name': 'shared-module',
                        'type': 'SHARED',
                        'packages': ['com.company.shared.model', ...]
                    },
                    ...
                ]
            }
        """
        # Determine which modules are needed based on content
        has_entities = len(blueprint.get('entities', [])) > 0
        has_services = len(blueprint.get('services', [])) > 0
        has_repositories = len(blueprint.get('repositories', [])) > 0
        has_batch = len(blueprint.get('batch_jobs', [])) > 0
        has_rest = len(blueprint.get('rest_endpoints', [])) > 0
        
        modules = []
        
        # Shared module (always created if we have entities, enums, or DTOs)
        if has_entities or blueprint.get('enums') or blueprint.get('copybook_dtos'):
            modules.append({
                'name': 'shared-module',
                'type': 'SHARED',
                'packages': [
                    f"{self.base_package}.shared.model",
                    f"{self.base_package}.shared.enums",
                    f"{self.base_package}.shared.utils"
                ]
            })
        
        # Util module (for services and repositories)
        if has_services or has_repositories:
            modules.append({
                'name': 'util-module',
                'type': 'UTILITY',
                'packages': [
                    f"{self.base_package}.util.service",
                    f"{self.base_package}.util.repository"
                ]
            })
        
        # Maindriver module (for batch jobs or REST endpoints)
        if has_batch or has_rest:
            modules.append({
                'name': 'maindriver-module',
                'type': 'APPLICATION',
                'packages': [
                    f"{self.base_package}.maindriver.batch",
                    f"{self.base_package}.maindriver.controller",
                    f"{self.base_package}.maindriver.client"
                ]
            })
        
        return {'modules': modules}
    
    def _convert_to_explicit_classes(
        self, 
        blueprint: Dict[str, Any],
        project_structure: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        """
        Convert abstract entities/services to explicit class definitions.
        
        ✅ STEP 2: Remove DOMAIN classes from per-program blueprints (Architect's cleanup step 2)
        DOMAIN classes should only appear in:
        - unified_architecture.json → contracts
        - generation_manifest.json → generated_classes
        
        Per-program blueprints should contain:
        - Programs
        - Services
        - Method mappings
        - Call flows
        ❌ NOT DTO definitions
        
        Returns list of classes with explicit module, package, file_path assignments.
        """
        classes = []
        
        # ❌ SKIP entities (Domain classes) - they belong in contracts/manifest only
        # for entity in blueprint.get('entities', []):
        #     class_info = self._create_class_info(...)
        #     classes.append(class_info)
        
        # ❌ SKIP enums - they belong in contracts/manifest only
        # for enum in blueprint.get('enums', []):
        #     class_info = self._create_class_info(...)
        #     classes.append(class_info)
        
        # ❌ SKIP copybook DTOs - they belong in contracts/manifest only
        # for dto in blueprint.get('copybook_dtos', []):
        #     class_info = self._create_class_info(...)
        #     classes.append(class_info)
        
        # ✅ KEEP services (SERVICE classes)
        for service in blueprint.get('services', []):
            class_info = self._create_class_info(
                name=service.get('name'),
                class_type='SERVICE',
                source_info=service,
                project_structure=project_structure
            )
            classes.append(class_info)
        
        # ✅ KEEP repositories (REPOSITORY classes)
        for repo in blueprint.get('repositories', []):
            class_info = self._create_class_info(
                name=repo.get('name'),
                class_type='REPOSITORY',
                source_info=repo,
                project_structure=project_structure
            )
            classes.append(class_info)
        
        # ✅ KEEP config classes (CONFIG classes)
        for config in blueprint.get('config_classes', []):
            class_info = self._create_class_info(
                name=config.get('name'),
                class_type='CONFIG',
                source_info=config,
                project_structure=project_structure
            )
            classes.append(class_info)
        
        return classes
    
    def _create_class_info(
        self,
        name: str,
        class_type: str,
        source_info: Dict[str, Any],
        project_structure: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Create explicit class info with module, package, and file_path.
        
        Args:
            name: Class name
            class_type: Type (DOMAIN, SERVICE, REPOSITORY, etc.)
            source_info: Original entity/service info from blueprint
            project_structure: Project structure with modules
            
        Returns:
            Class info with explicit assignments
        """
        # Assign module based on class type
        module = self._assign_module(class_type)
        
        # Assign package based on class type and module
        package = self._assign_package(class_type, module)
        
        # Generate file path
        file_path = self._generate_file_path(name, module, package)
        
        # Create class info
        class_info = {
            'name': name,
            'type': class_type,
            'module': module,
            'package': package,
            'file_path': file_path,
            'source_info': source_info,  # Keep original info
            'dependencies': []  # Will be filled in later
        }
        
        # Copy relevant fields from source_info
        if 'fields' in source_info:
            class_info['fields'] = source_info['fields']
        if 'methods' in source_info:
            class_info['methods'] = source_info['methods']
        if 'mapped_from_record' in source_info:
            class_info['mapped_from_record'] = source_info['mapped_from_record']
        if 'mapped_from_paragraph' in source_info:
            class_info['mapped_from_paragraph'] = source_info['mapped_from_paragraph']
        if 'boolean_methods' in source_info:
            class_info['boolean_methods'] = source_info['boolean_methods']
        if 'virtual_views' in source_info:
            class_info['virtual_views'] = source_info['virtual_views']
        
        return class_info
    
    def _assign_module(self, class_type: str) -> str:
        """
        Assign module based on class type.
        
        Rules:
        - DOMAIN, DTO, ENUM, CONFIG → shared-module
        - SERVICE, REPOSITORY → util-module
        - CONTROLLER, CLIENT, BATCH → maindriver-module
        """
        if class_type in ['DOMAIN', 'DTO', 'ENUM', 'CONFIG', 'UTILITY']:
            return 'shared-module'
        elif class_type in ['SERVICE', 'REPOSITORY']:
            return 'util-module'
        elif class_type in ['CONTROLLER', 'CLIENT', 'BATCH']:
            return 'maindriver-module'
        else:
            return 'shared-module'  # Default
    
    def _assign_package(self, class_type: str, module: str) -> str:
        """
        Assign package based on class type and module.
        
        Rules:
        - DOMAIN, DTO → {module}.model
        - ENUM → {module}.enums
        - SERVICE → {module}.service
        - REPOSITORY → {module}.repository
        - CONTROLLER → {module}.controller
        - CLIENT → {module}.client
        - BATCH → {module}.batch
        - CONFIG, UTILITY → {module}.utils
        """
        # Get base package for module
        if module == 'shared-module':
            base = f"{self.base_package}.shared"
        elif module == 'util-module':
            base = f"{self.base_package}.util"
        elif module == 'maindriver-module':
            base = f"{self.base_package}.maindriver"
        else:
            base = f"{self.base_package}.shared"
        
        # Determine package suffix
        suffix_map = {
            'DOMAIN': 'model',
            'DTO': 'model',
            'ENUM': 'enums',
            'SERVICE': 'service',
            'REPOSITORY': 'repository',
            'CONTROLLER': 'controller',
            'CLIENT': 'client',
            'BATCH': 'batch',
            'CONFIG': 'utils',
            'UTILITY': 'utils'
        }
        
        suffix = suffix_map.get(class_type, 'model')
        return f"{base}.{suffix}"
    
    def _generate_file_path(self, class_name: str, module: str, package: str) -> str:
        """
        Generate explicit file path for class.
        
        Format: {module}/src/main/java/{package_path}/{class_name}.java
        
        Args:
            class_name: Name of the class
            module: Module name (e.g., "shared-module")
            package: Package name (e.g., "com.company.shared.model")
            
        Returns:
            File path string
        """
        package_path = package.replace('.', '/')
        return f"{module}/src/main/java/{package_path}/{class_name}.java"
    
    def _build_class_registry(self, classes: List[Dict[str, Any]]):
        """
        Build class registry for quick lookup during dependency resolution.
        
        Args:
            classes: List of class info dicts
        """
        self.class_registry = {}
        for class_info in classes:
            self.class_registry[class_info['name']] = class_info
    
    def _resolve_dependencies(self, classes: List[Dict[str, Any]]):
        """
        Resolve dependencies for each class by analyzing method signatures and fields.
        
        Args:
            classes: List of class info dicts (modified in place)
        """
        for class_info in classes:
            dependencies = []
            seen_classes = set()  # Avoid duplicates
            
            # Analyze method signatures
            for method in class_info.get('methods', []):
                # Check parameters
                for param in method.get('params', []):
                    param_type = param.get('type') if isinstance(param, dict) else str(param)
                    if self._is_custom_type(param_type) and param_type not in seen_classes:
                        dep = self._create_dependency_info(param_type)
                        if dep:
                            dependencies.append(dep)
                            seen_classes.add(param_type)
                
                # Check return type
                return_type = method.get('return_type', 'void')
                if self._is_custom_type(return_type) and return_type not in seen_classes:
                    dep = self._create_dependency_info(return_type)
                    if dep:
                        dependencies.append(dep)
                        seen_classes.add(return_type)
            
            # Analyze fields
            for field in class_info.get('fields', []):
                field_type = field.get('type') if isinstance(field, dict) else None
                if field_type and self._is_custom_type(field_type) and field_type not in seen_classes:
                    dep = self._create_dependency_info(field_type)
                    if dep:
                        dependencies.append(dep)
                        seen_classes.add(field_type)
            
            # Analyze service dependencies (from enhanced dependencies)
            for service_dep in class_info.get('source_info', {}).get('dependencies', []):
                # Handle both string and dict formats
                if isinstance(service_dep, str):
                    service_name = service_dep
                elif isinstance(service_dep, dict):
                    service_name = service_dep.get('service_name')
                else:
                    continue
                    
                if service_name and service_name not in seen_classes:
                    dep = self._create_dependency_info(service_name)
                    if dep:
                        dependencies.append(dep)
                        seen_classes.add(service_name)
            
            class_info['dependencies'] = dependencies
    
    def _is_custom_type(self, type_name: str) -> bool:
        """
        Check if type is a custom class (not a Java built-in).
        
        Args:
            type_name: Type name to check
            
        Returns:
            True if custom type, False if built-in
        """
        if not type_name or type_name == 'void':
            return False
        
        # Java built-in types
        java_builtins = {
            'String', 'Integer', 'Long', 'Double', 'Float', 'Boolean',
            'BigDecimal', 'BigInteger', 'Date', 'LocalDate', 'LocalDateTime',
            'List', 'Set', 'Map', 'Collection', 'Optional',
            'int', 'long', 'double', 'float', 'boolean', 'char', 'byte', 'short'
        }
        
        # Remove generic type parameters
        base_type = type_name.split('<')[0].strip()
        
        return base_type not in java_builtins
    
    def _create_dependency_info(self, class_name: str) -> Optional[Dict[str, Any]]:
        """
        Create dependency info for a class.
        
        ✅ GOLDEN RESOLUTION RULE (Architect's final feedback):
        - DOMAIN classes (copybook entities) → resolve from contracts.canonical_package
        - SERVICE classes → resolve from module_assignments (owning module)
        - UTILITY classes → resolve from owning module
        
        Args:
            class_name: Name of the class to create dependency for
            
        Returns:
            Dependency info dict or None if class not found
        """
        if class_name in self.class_registry:
            # Class is in registry (SERVICE, REPOSITORY, CONFIG)
            dep_class = self.class_registry[class_name]
            
            return {
                'class': class_name,
                'package': dep_class['package'],
                'import': f"import {dep_class['package']}.{class_name};"
            }
        else:
            # ✅ Class not in registry - determine type and resolve accordingly
            
            # Check if it's a SERVICE class (ends with "Service")
            if class_name.endswith('Service'):
                # ❌ FORBID resolving services from contract package
                # Services must be resolved from their owning module
                # For now, we can't resolve it without module_assignments
                # This will be handled by the generator using generation_manifest
                return {
                    'class': class_name,
                    'package': None,  # Will be resolved by generator from module_assignments
                    'import': None,  # Will be generated by generator
                    'external': True,
                    'type': 'SERVICE',
                    'note': 'SERVICE class - resolve from module_assignments'
                }
            else:
                # Assume it's a DOMAIN class (copybook entity) from shared module
                # DOMAIN classes live in: com.company.cobol.sharedmodule.model
                assumed_package = f"{self.base_package}.cobol.sharedmodule.model"
                
                return {
                    'class': class_name,
                    'package': assumed_package,
                    'import': f"import {assumed_package}.{class_name};",
                    'external': True,
                    'type': 'DOMAIN',
                    'note': 'DOMAIN class from unified architecture contracts'
                }


def enhance_blueprint(blueprint: Dict[str, Any], base_package: str = "com.company") -> Dict[str, Any]:
    """
    Convenience function to enhance a blueprint.
    
    Args:
        blueprint: Abstract blueprint from JavaDesignAgent
        base_package: Base package name
        
    Returns:
        Enhanced blueprint with explicit assignments
    """
    enhancer = BlueprintEnhancer(base_package=base_package)
    return enhancer.enhance(blueprint)
