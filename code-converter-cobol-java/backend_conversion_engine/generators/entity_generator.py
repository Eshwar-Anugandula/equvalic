"""
Entity generator for JPA entities
Generates JPA entities from DOMAIN classes in enriched_manifest
Uses centralized ConfigLoader for dynamic package and pattern configuration.
"""

import logging

from utils.naming_utils import NamingUtils
from utils.config_loader import get_config

logger = logging.getLogger(__name__)


class EntityGenerator:
    """Generates JPA entity classes"""
    
    def __init__(self, template_renderer, config: dict):
        """
        Initialize entity generator
        
        Args:
            template_renderer: Template renderer instance
            config: Generation configuration
        """
        self.template = template_renderer
        self.config = config
        self.naming = NamingUtils()
        # Load centralized configuration
        self.config_loader = get_config()
    
    def generate_entity(self, entity_def: dict, relationships: list = None, 
                       fields_to_remove: list = None) -> str:
        """
        Generate JPA entity from DOMAIN class definition
        
        Args:
            entity_def: Entity definition from enriched_manifest
            relationships: List of relationships for this entity
            fields_to_remove: List of field names to remove (duplicates)
        
        Returns:
            Java entity class content
        """
        # Extract entity metadata
        class_name = entity_def['name']
        # Use ConfigLoader for dynamic default package
        package = entity_def.get('package', self.config_loader.entity_package)
        mapped_from = entity_def.get('mapped_from', class_name)
        
        # Process fields
        fields = self._process_fields(entity_def.get('fields', []))
        
        # Remove duplicate fields if specified
        if fields_to_remove:
            fields = [f for f in fields if f['name'] not in fields_to_remove]
        
        # Guard against empty entities
        if not fields and not relationships:
            raise ValueError(f"Entity {class_name} has no persistent fields or relationships")
        
        # Determine primary key(s) — supports composite PKs (R1a.1)
        primary_keys = self._determine_primary_keys(fields)
        primary_key = primary_keys[0] if primary_keys else None

        # Build PK summary lists for downstream consumers (R1a.1)
        primary_key_fields = [pk['name'] for pk in primary_keys]
        primary_key_columns = [pk['column_name'] for pk in primary_keys]
        
        # Process relationships
        processed_relationships = self._process_relationships(relationships or [])
        
        # Build context for template
        context = {
            'package': package,
            'class_name': class_name,
            'table_name': self._to_table_name(mapped_from),
            'mapped_from': mapped_from,
            'fields': fields,
            'primary_key': primary_key,
            'primary_key_fields': primary_key_fields,
            'primary_key_columns': primary_key_columns,
            'relationships': processed_relationships,
            'has_relationships': len(processed_relationships) > 0,
            'use_lombok': self.config['generation']['use_lombok'],
            'has_decimal_fields': any(f['type'] == 'BigDecimal' for f in fields)
        }
        
        return self.template.render('entity/entity.java.j2', context)
    
    def _process_relationships(self, relationships: list) -> list:
        """
        Process relationship definitions for template
        
        Args:
            relationships: List of relationship dicts
        
        Returns:
            List of processed relationships with JPA annotations
        """
        processed = []
        
        for rel in relationships:
            rel_type = rel.get('type', 'MANY_TO_ONE')
            target_entity = rel.get('target_entity')
            field_name = rel.get('field_name')
            join_column = rel.get('join_column')
            referenced_column = rel.get('referenced_column')
            
            # Determine JPA annotation
            if rel_type == 'ONE_TO_MANY':
                annotation = '@OneToMany'
                field_type = f'List<{target_entity}>'
                mapped_by = self.naming.to_camel_case(rel.get('inverse_field_name', ''))
            elif rel_type == 'MANY_TO_ONE':
                annotation = '@ManyToOne'
                field_type = target_entity
                mapped_by = None
            elif rel_type == 'ONE_TO_ONE':
                annotation = '@OneToOne'
                field_type = target_entity
                mapped_by = None
            else:
                annotation = '@ManyToMany'
                field_type = f'List<{target_entity}>'
                mapped_by = None
            
            processed.append({
                'annotation': annotation,
                'type': rel_type,
                'field_name': field_name,
                'field_type': field_type,
                'target_entity': target_entity,
                'join_column': join_column,
                'referenced_column': referenced_column,
                'mapped_by': mapped_by,
                'fetch_type': 'LAZY'  # Default to LAZY loading
            })
        
        return processed
    
    def _process_fields(self, fields: list) -> list:
        """
        Process and enrich field definitions
        Sorts fields by COBOL level for deterministic output.
        Includes ``nullable`` flag per field (R4.3): derived from DDL
        metadata when available, defaults to ``True`` (conservative).
        """
        processed = []
        
        for field in fields:
            # Skip fields with no name
            if not field.get('name'):
                continue
            
            # Derive nullable: use DDL metadata if present, else default True
            nullable = field.get('nullable', True)
            
            processed_field = {
                'name': field['name'],
                'type': field['type'],
                'mapped_from': field.get('mapped_from_field', field['name']),
                'required': field.get('required', False),
                'nullable': nullable,
                'is_primary_key': field.get('is_primary_key', False),
                'pic': field.get('pic', ''),
                'level': field.get('level', 5),
                'column_name': self._to_column_name(field.get('mapped_from_field', field['name'])),
                'column_length': self._get_column_length(field)
            }
            processed.append(processed_field)
        
        # Sort by COBOL level for deterministic output (avoids diff churn)
        processed.sort(key=lambda f: f['level'])
        
        return processed
    
    def _determine_primary_keys(self, fields: list) -> list:
        """Return ordered list of all fields comprising the entity's primary key.

        Detection order:
          1. Fields with explicit is_primary_key: True in domain class metadata
          2. Fields matching the config_loader.is_primary_key_field pattern
          3. Degenerate fallback: first field in declaration order (warning logged)

        For composite keys, returns fields in COBOL-level / declaration order.
        Returns empty list only when fields is empty.
        """
        explicit = [f for f in fields if f.get('is_primary_key') is True]
        if explicit:
            return explicit

        pattern_matched = [
            f for f in fields
            if f and f.get('name') and self.config_loader.is_primary_key_field(f['name'])
        ]
        if pattern_matched:
            return pattern_matched

        if fields:
            logger.warning(
                f"No primary key detected for entity; falling back to first field "
                f"'{fields[0]['name']}'. Consider explicit is_primary_key metadata."
            )
            return [fields[0]]

        return []

    def _determine_primary_key(self, fields: list):
        """Determine which field should be the primary key.

        Thin wrapper around _determine_primary_keys returning the first PK
        field or None. Existing callers that need a single PK continue to
        work unchanged.
        """
        pks = self._determine_primary_keys(fields)
        return pks[0] if pks else None
    
    def _to_table_name(self, cobol_name: str) -> str:
        """
        Convert COBOL name to database table name
        Uses ConfigLoader for dynamic SQL reserved word handling
        """
        # Use ConfigLoader for SQL reserved word escaping (dynamic, configurable)
        return self.config_loader.escape_sql_reserved(cobol_name)
    
    def _to_column_name(self, cobol_name: str) -> str:
        """
        Convert COBOL field name to database column name
        Uses ConfigLoader for dynamic SQL reserved word handling
        """
        # Use ConfigLoader for SQL reserved word escaping (dynamic, configurable)
        return self.config_loader.escape_sql_reserved(cobol_name)
    
    def _get_column_length(self, field: dict) -> int:
        """Get column length for String fields"""
        if not field or field.get('type') != 'String':
            return None
        
        pic = field.get('pic')
        if not pic:
            return 255
        
        if 'X(' in pic:
            import re
            match = re.search(r'X\((\d+)\)', pic)
            if match:
                return int(match.group(1))
        
        return pic.count('X') if 'X' in pic else 255
