"""
Repository Generator - Phase 4
Generates Spring Data JPA repositories for entity classes
Uses centralized ConfigLoader for dynamic package and pattern configuration.
"""

import logging
from pathlib import Path
from typing import Dict, Any, List
from jinja2 import Template

from core.file_writer import FileWriter
from utils.naming_utils import NamingUtils
from utils.config_loader import get_config

logger = logging.getLogger(__name__)


def _validate_repository_content(content: str, class_name: str) -> None:
    """ISSUE-05: ensure Spring Data repository files are non-empty interfaces."""
    s = (content or "").strip()
    if len(s) < 60:
        raise ValueError(f"{class_name}: repository content too small or empty")
    if "public interface" not in s:
        raise ValueError(f"{class_name}: expected public interface")
    if "JpaRepository" not in s and "CrudRepository" not in s:
        raise ValueError(f"{class_name}: missing JpaRepository/CrudRepository extends")


class RepositoryGenerator:
    """Generates JPA Repository interfaces for entities"""
    
    def __init__(self, file_writer: FileWriter, template_dir: Path):
        self.file_writer = file_writer
        self.template_dir = template_dir
        self.template_path = template_dir / "repository" / "repository.java.j2"
        # Load centralized configuration
        self.config = get_config()
        
    def generate(
        self,
        manifest: Dict[str, Any],
        output_dir: Path,
        sql_derived_methods: List[Dict[str, Any]] | None = None,
    ) -> List[Path]:
        """
        Generate repository interfaces for all domain entities
        
        Args:
            manifest: Enriched manifest with domain classes
            output_dir: Root output directory for Java project
            sql_derived_methods: Optional list of method dicts produced by
                SQLAnalyzer.  Each dict has ``entity_name``, ``method_name``,
                ``return_type``, ``parameters``, ``is_locked``, etc.
            
        Returns:
            List of generated repository file paths
        """
        logger.info("Starting Phase 4: Repository Generation")
        
        generated_files = []
        
        # Get domain classes from enriched manifest
        domain_classes = manifest.get("enriched_manifest", {}).get("domain_classes", [])
        
        if not domain_classes:
            logger.warning("No domain classes found in manifest")
            return generated_files
            
        logger.info(f"Found {len(domain_classes)} domain classes for repository generation")
        
        # Load template
        with open(self.template_path, 'r') as f:
            template = Template(f.read())
            
        # Generate repository for each entity
        for domain_class in domain_classes:
            try:
                file_path = self._generate_repository(
                    domain_class, template, output_dir, manifest,
                    sql_derived_methods=sql_derived_methods,
                )
                if file_path:
                    generated_files.append(file_path)
            except Exception as e:
                logger.error(f"Failed to generate repository for {domain_class.get('name')}: {e}")
                
        logger.info(f"Generated {len(generated_files)} repository interfaces")
        return generated_files
        
    def _generate_repository(
        self, 
        domain_class: Dict[str, Any], 
        template: Template,
        output_dir: Path,
        manifest: Dict[str, Any],
        sql_derived_methods: List[Dict[str, Any]] | None = None,
    ) -> Path:
        """Generate a single repository interface.

        Args:
            domain_class: Entity definition dict.
            template: Loaded Jinja2 template.
            output_dir: Root output directory.
            manifest: Full manifest dict.
            sql_derived_methods: Optional list of SQL-derived method dicts from
                SQLAnalyzer.  Methods are filtered to those matching this entity
                by ``entity_name``.  Each dict is expected to contain at least:
                ``method_name``, ``return_type``, ``parameters`` (list of
                ``{name, type}``), ``entity_name``, ``is_locked``.
        """
        
        entity_name = domain_class.get("name")
        logger.info(f"Generating repository for entity: {entity_name}")
        
        # Determine primary key type
        pk_type = self._determine_pk_type(domain_class)
        
        # Get package info from manifest, fallback to ConfigLoader defaults
        base_package = manifest.get("project_metadata", {}).get("base_package", self.config.base_package)
        
        # Entity package - use ConfigLoader for dynamic default
        entity_package = domain_class.get("package", self.config.entity_package)
        
        # Repository package - use ConfigLoader for dynamic configuration
        repo_package = self.config.repository_package

        # Filter SQL-derived methods to those matching this entity
        entity_methods = []
        if sql_derived_methods:
            entity_methods = [
                m for m in sql_derived_methods
                if m.get("entity_name") == entity_name
            ]

        # Determine if any method requires @Lock annotation
        has_lock_methods = any(m.get("is_locked") for m in entity_methods)
        
        # Prepare template context
        context = {
            "package": repo_package,
            "entity_package": entity_package,
            "entity_name": entity_name,
            "repository_name": f"{entity_name}Repository",
            "pk_type": pk_type,
            "has_custom_queries": self._needs_custom_queries(domain_class),
            "custom_queries": self._generate_custom_queries(domain_class),
            "cobol_record": domain_class.get("cobol_record_name", entity_name.upper()),
            "sql_derived_methods": entity_methods,
            "has_lock_methods": has_lock_methods,
            "needs_lock_import": has_lock_methods,
            "needs_lock_mode_import": has_lock_methods,
        }
        
        # Render template
        content = template.render(**context)
        class_name = f"{entity_name}Repository"
        _validate_repository_content(content, class_name)
        
        # Use FileWriter's write_java_class method which handles paths correctly
        
        # Write using FileWriter - use ConfigLoader for module name
        self.file_writer.write_java_class(
            repo_package,
            class_name,
            content,
            module=self.config.shared_module
        )
        
        # Return the relative path for tracking
        package_path = repo_package.replace(".", "/")
        file_path = Path(self.config.shared_module) / "src" / "main" / "java" / package_path / f"{class_name}.java"
        logger.info(f"Generated repository: {file_path}")
        
        return file_path
        
    def _determine_pk_type(self, domain_class: Dict[str, Any]) -> str:
        """Determine the primary key type for the entity.

        Logs a WARNING for composite-PK entities (v1.3 limitation: scalar PK
        type only; @IdClass/@EmbeddedId generation tracked for v1.4).
        """
        pk_fields = domain_class.get('primary_key_fields') or []

        if len(pk_fields) >= 2:
            logger.warning(
                f"Entity '{domain_class.get('name')}' has composite primary key "
                f"({', '.join(pk_fields)}). v1.3 generates JpaRepository with scalar "
                f"PK type only; findById on this repository will not work. "
                f"Tracked for v1.4 @IdClass generation."
            )

        # Existing logic: find first field marked is_primary_key, return its type
        fields = domain_class.get("fields", [])
        for field in fields:
            if field.get("is_primary_key", False):
                java_type = field.get("java_type", "Long")
                # Handle primitive types - use wrapper classes for JPA
                type_mapping = {
                    "int": "Integer",
                    "long": "Long",
                    "short": "Short",
                    "byte": "Byte"
                }
                return type_mapping.get(java_type, java_type)

        logger.warning(f"No primary key found for {domain_class.get('name')}, defaulting to Long")
        return "Long"
        
    def _needs_custom_queries(self, domain_class: Dict[str, Any]) -> bool:
        """Determine if entity needs custom query methods"""
        
        # Check if entity has searchable fields (non-PK fields that are commonly queried)
        fields = domain_class.get("fields", [])
        
        # Use ConfigLoader for searchable patterns (dynamic, configurable)
        for field in fields:
            field_name = field.get("name", "")
            if not field.get("is_primary_key", False):
                if self.config.is_searchable_field(field_name):
                    return True
                        
        return False
        
    def _generate_custom_queries(self, domain_class: Dict[str, Any]) -> List[Dict[str, str]]:
        """Generate custom query methods based on entity fields"""
        
        queries = []
        fields = domain_class.get("fields", [])
        
        # Use ConfigLoader for searchable patterns (dynamic, configurable)
        searchable_patterns = self.config.searchable_patterns
        
        for field in fields:
            # Get the Java field name (already in camelCase from entity)
            java_name = field.get("name")  # This is already the camelCase Java name
            
            # Skip fields with no name
            if not java_name:
                continue
                
            java_type = field.get("type", "String")
            
            # Check if this field is searchable using ConfigLoader
            if not field.get("is_primary_key", False):
                if self.config.is_searchable_field(java_name):
                    # Generate findBy method - capitalize first letter for method name
                    # Spring Data JPA expects: findByFieldName where FieldName matches entity field
                    method_name = f"findBy{java_name[0].upper()}{java_name[1:]}"
                    
                    queries.append({
                        "method_name": method_name,
                        "param_type": java_type,
                        "param_name": java_name,
                        "return_type": "List",
                        "description": f"Find entities by {java_name}"
                    })
                    
                    # For status/type fields, also generate existsBy
                    field_lower = java_name.lower()
                    if "status" in field_lower or "type" in field_lower:
                        exists_method = f"existsBy{java_name[0].upper()}{java_name[1:]}"
                        queries.append({
                            "method_name": exists_method,
                            "param_type": java_type,
                            "param_name": java_name,
                            "return_type": "boolean",
                            "description": f"Check if entity exists with {java_name}"
                        })
                        
        return queries
