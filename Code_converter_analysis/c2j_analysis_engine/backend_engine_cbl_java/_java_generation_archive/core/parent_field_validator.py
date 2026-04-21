"""
Parent Field Type Validation Module for 88-Level Conditions

This module implements Task 5 from the COBOL 88-level condition handling specification:
- Ensure parent fields remain String type (never boolean)
- Validate that parent fields exist in the domain class
- Handle cases where parent fields are missing

Requirements: 1.3, 3.4, 4.4
"""

from __future__ import annotations

from typing import Dict, Any, List, Optional, Set, Tuple
from dataclasses import dataclass
from utils.system_logging import SystemLogger
from core.blueprint_models import normalize_entity

logger = SystemLogger("core.parent_field_validator")


@dataclass
class ParentFieldValidationResult:
    """
    Result of parent field validation for an entity.
    """
    is_valid: bool
    errors: List[str]
    warnings: List[str]
    fixed_fields: List[str]  # Fields that were automatically fixed
    missing_parent_fields: List[str]  # Parent fields that don't exist


class ParentFieldValidator:
    """
    Validates parent field types and existence for 88-level conditions.
    
    This validator ensures that:
    1. Parent fields are always String type (Requirements 1.3, 3.4)
    2. Parent fields exist in the domain class (Requirements 3.4, 4.4)
    3. Missing parent fields are handled appropriately (Requirements 4.4)
    """
    
    def __init__(self):
        self.logger = SystemLogger("core.parent_field_validator")
    
    def validate_entity_parent_fields(
        self, 
        entity: Dict[str, Any], 
        ir_data: Optional[Dict[str, Any]] = None
    ) -> ParentFieldValidationResult:
        """
        Validate parent fields for all 88-level conditions in an entity.
        
        Args:
            entity: Entity dictionary from blueprint
            ir_data: Optional IR data for additional validation context
            
        Returns:
            ParentFieldValidationResult with validation status and details
        """
        errors = []
        warnings = []
        fixed_fields = []
        missing_parent_fields = []
        
        entity_name = entity.get("name", "unknown")
        self.logger.debug(f"Validating parent fields for entity '{entity_name}'")
        
        # Get all fields and 88-level conditions
        fields = entity.get("fields", [])
        boolean_methods = entity.get("boolean_methods", [])
        
        # Build field lookup maps
        field_lookup = self._build_field_lookup(fields)
        
        # Validate each 88-level condition's parent field
        for field in fields:
            if not isinstance(field, dict):
                continue
            if field.get("is_88_level", False):
                parent_field = field.get("parent_field")
                if parent_field:
                    validation_result = self._validate_single_parent_field(
                        parent_field, field_lookup, entity_name, field.get("name", "unknown")
                    )
                    
                    if not validation_result.is_valid:
                        errors.extend(validation_result.errors)
                        warnings.extend(validation_result.warnings)
                        missing_parent_fields.extend(validation_result.missing_parent_fields)
                    
                    fixed_fields.extend(validation_result.fixed_fields)
        
        # Also validate boolean_methods (for template generator compatibility)
        for bool_method in boolean_methods:
            parent_field = bool_method.get("parent_field")
            if parent_field:
                validation_result = self._validate_single_parent_field(
                    parent_field, field_lookup, entity_name, bool_method.get("name", "unknown")
                )
                
                if not validation_result.is_valid:
                    errors.extend(validation_result.errors)
                    warnings.extend(validation_result.warnings)
                    missing_parent_fields.extend(validation_result.missing_parent_fields)
                
                fixed_fields.extend(validation_result.fixed_fields)
        
        # Remove duplicates
        missing_parent_fields = list(set(missing_parent_fields))
        fixed_fields = list(set(fixed_fields))
        
        is_valid = len(errors) == 0
        
        if not is_valid:
            self.logger.debug(f"Parent field validation failed for entity '{entity_name}': {errors}")
        elif warnings:
            self.logger.debug(f"Parent field validation completed with warnings for entity '{entity_name}': {warnings}")
        else:
            self.logger.debug(f"Parent field validation passed for entity '{entity_name}'")
        
        return ParentFieldValidationResult(
            is_valid=is_valid,
            errors=errors,
            warnings=warnings,
            fixed_fields=fixed_fields,
            missing_parent_fields=missing_parent_fields
        )
    
    def _validate_single_parent_field(
        self, 
        parent_field: str, 
        field_lookup: Dict[str, Dict[str, Any]], 
        entity_name: str,
        condition_name: str
    ) -> ParentFieldValidationResult:
        """
        Validate a single parent field for an 88-level condition.
        
        Args:
            parent_field: Name of the parent field to validate
            field_lookup: Dictionary mapping field names to field definitions
            entity_name: Name of the entity being validated
            condition_name: Name of the 88-level condition
            
        Returns:
            ParentFieldValidationResult for this specific parent field
        """
        errors = []
        warnings = []
        fixed_fields = []
        missing_parent_fields = []
        
        # Check if parent field exists (case-insensitive and with transformations)
        parent_field_def = self._find_parent_field(parent_field, field_lookup)
        
        if not parent_field_def:
            # Parent field doesn't exist
            error_msg = (
                f"Parent field '{parent_field}' for 88-level condition '{condition_name}' "
                f"not found in entity '{entity_name}'"
            )
            errors.append(error_msg)
            missing_parent_fields.append(parent_field)
            
            # Use debug level to reduce log noise - parent enrichment will handle this
            self.logger.debug(error_msg)
            return ParentFieldValidationResult(
                is_valid=False,
                errors=errors,
                warnings=warnings,
                fixed_fields=fixed_fields,
                missing_parent_fields=missing_parent_fields
            )
        
        # Validate parent field type (must be String, never boolean)
        parent_field_type = parent_field_def.get("type", "String")
        parent_field_name = parent_field_def.get("name", parent_field)
        
        if parent_field_type.lower() == "boolean":
            # Parent field is boolean - this violates Requirements 1.3, 3.4
            error_msg = (
                f"Parent field '{parent_field_name}' for 88-level condition '{condition_name}' "
                f"has invalid type 'boolean'. Parent fields must be String type (Requirements 1.3, 3.4)"
            )
            errors.append(error_msg)
            self.logger.error(error_msg)
        elif parent_field_type != "String":
            # Parent field is not String - issue a warning but allow it
            warning_msg = (
                f"Parent field '{parent_field_name}' for 88-level condition '{condition_name}' "
                f"has type '{parent_field_type}'. Recommended type is String for COBOL compatibility"
            )
            warnings.append(warning_msg)
            self.logger.warning(warning_msg)
        
        is_valid = len(errors) == 0
        
        return ParentFieldValidationResult(
            is_valid=is_valid,
            errors=errors,
            warnings=warnings,
            fixed_fields=fixed_fields,
            missing_parent_fields=missing_parent_fields
        )
    
    def _build_field_lookup(self, fields: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
        """
        Build a lookup dictionary for fields with multiple name variations.
        
        This handles different naming conventions:
        - Original COBOL names (WS-MODE)
        - camelCase names (wsMode)
        - Case variations
        
        Args:
            fields: List of field dictionaries
            
        Returns:
            Dictionary mapping various field name formats to field definitions
        """
        lookup = {}
        
        for field in fields:
            if not isinstance(field, dict):
                continue
            field_name = field.get("name", "")
            if not field_name:
                continue
            
            # Add original name
            lookup[field_name] = field
            
            # Add lowercase version
            lookup[field_name.lower()] = field
            
            # Add camelCase version
            camel_case = self._to_camel_case(field_name)
            lookup[camel_case] = field
            lookup[camel_case.lower()] = field
            
            # Add with hyphens replaced by underscores
            underscore_version = field_name.replace("-", "_")
            lookup[underscore_version] = field
            lookup[underscore_version.lower()] = field
            
            # Add with hyphens and underscores removed
            no_separators = field_name.replace("-", "").replace("_", "")
            lookup[no_separators] = field
            lookup[no_separators.lower()] = field
        
        return lookup
    
    def _find_parent_field(
        self, 
        parent_field: str, 
        field_lookup: Dict[str, Dict[str, Any]]
    ) -> Optional[Dict[str, Any]]:
        """
        Find a parent field in the lookup dictionary using various name matching strategies.
        
        Args:
            parent_field: Name of the parent field to find
            field_lookup: Field lookup dictionary
            
        Returns:
            Field definition if found, None otherwise
        """
        if not parent_field:
            return None
        
        # Try exact match first
        if parent_field in field_lookup:
            return field_lookup[parent_field]
        
        # Try case-insensitive match
        if parent_field.lower() in field_lookup:
            return field_lookup[parent_field.lower()]
        
        # Try camelCase version
        camel_case = self._to_camel_case(parent_field)
        if camel_case in field_lookup:
            return field_lookup[camel_case]
        
        if camel_case.lower() in field_lookup:
            return field_lookup[camel_case.lower()]
        
        # Try with different separators
        underscore_version = parent_field.replace("-", "_")
        if underscore_version in field_lookup:
            return field_lookup[underscore_version]
        
        hyphen_version = parent_field.replace("_", "-")
        if hyphen_version in field_lookup:
            return field_lookup[hyphen_version]
        
        # Try without separators
        no_separators = parent_field.replace("-", "").replace("_", "")
        if no_separators.lower() in field_lookup:
            return field_lookup[no_separators.lower()]
        
        return None
    
    def _to_camel_case(self, name: str) -> str:
        """
        Convert a COBOL identifier to camelCase.
        
        Args:
            name: COBOL identifier (e.g., "WS-MODE", "EOF-FLAG")
            
        Returns:
            camelCase identifier (e.g., "wsMode", "eofFlag")
        """
        if not name:
            return ""
        
        # Split on hyphens and underscores
        parts = name.replace("-", "_").split("_")
        
        # Filter out empty parts
        parts = [p for p in parts if p]
        
        if not parts:
            return ""
        
        # First part lowercase, rest capitalized
        camel = parts[0].lower()
        for part in parts[1:]:
            camel += part.capitalize()
        
        return camel
    
    def fix_parent_field_types(self, entity: Dict[str, Any]) -> Dict[str, Any]:
        """
        Automatically fix parent field types that are incorrectly set to boolean.
        
        This method enforces Requirements 1.3 and 3.4 by ensuring parent fields
        are always String type, never boolean.
        
        Args:
            entity: Entity dictionary to fix
            
        Returns:
            Modified entity with fixed parent field types
        """
        entity_name = entity.get("name", "unknown")
        fields = entity.get("fields", [])
        fixed_count = 0
        
        # Get all parent field names from 88-level conditions
        parent_field_names = set()
        
        for field in fields:
            if not isinstance(field, dict):
                continue
            if field.get("is_88_level", False):
                parent_field = field.get("parent_field")
                if parent_field:
                    parent_field_names.add(parent_field)
        
        # Also check boolean_methods
        boolean_methods = entity.get("boolean_methods", [])
        for bool_method in boolean_methods:
            parent_field = bool_method.get("parent_field")
            if parent_field:
                parent_field_names.add(parent_field)
        
        # Fix any parent fields that have boolean type
        field_lookup = self._build_field_lookup(fields)
        
        for parent_field_name in parent_field_names:
            parent_field_def = self._find_parent_field(parent_field_name, field_lookup)
            
            if parent_field_def and parent_field_def.get("type", "").lower() == "boolean":
                # Fix the type to String
                parent_field_def["type"] = "String"
                fixed_count += 1
                
                self.logger.info(
                    f"Fixed parent field '{parent_field_def.get('name')}' type from boolean to String "
                    f"in entity '{entity_name}' (Requirements 1.3, 3.4)"
                )
        
        if fixed_count > 0:
            self.logger.info(f"Fixed {fixed_count} parent field types in entity '{entity_name}'")
        
        return entity
    
    def add_missing_parent_fields(
        self, 
        entity: Dict[str, Any], 
        ir_data: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Add missing parent fields to an entity based on 88-level conditions.
        
        This method handles Requirement 4.4 by creating parent fields when they
        are referenced by 88-level conditions but don't exist in the entity.
        
        Args:
            entity: Entity dictionary to modify
            ir_data: Optional IR data for field type inference
            
        Returns:
            Modified entity with missing parent fields added
        """
        entity_name = entity.get("name", "unknown")
        fields = entity.get("fields", [])
        
        # Get validation result to find missing parent fields
        validation_result = self.validate_entity_parent_fields(entity, ir_data)
        
        if not validation_result.missing_parent_fields:
            return entity
        
        self.logger.info(
            f"Adding {len(validation_result.missing_parent_fields)} missing parent fields "
            f"to entity '{entity_name}': {validation_result.missing_parent_fields}"
        )
        
        # Add each missing parent field
        for parent_field_name in validation_result.missing_parent_fields:
            # Infer field type from IR data if available
            field_type = self._infer_parent_field_type(parent_field_name, ir_data)
            
            # Create the missing parent field
            new_field = {
                "name": parent_field_name,
                "type": field_type,
                "auto_generated": True,
                "reason": "Missing parent field for 88-level condition"
            }
            
            fields.append(new_field)
            
            self.logger.info(
                f"Added missing parent field '{parent_field_name}' with type '{field_type}' "
                f"to entity '{entity_name}'"
            )
        
        entity["fields"] = fields
        return entity
    
    def _infer_parent_field_type(
        self, 
        parent_field_name: str, 
        ir_data: Optional[Dict[str, Any]]
    ) -> str:
        """
        Infer the appropriate type for a missing parent field.
        
        Args:
            parent_field_name: Name of the parent field
            ir_data: Optional IR data for type inference
            
        Returns:
            Inferred field type (defaults to "String")
        """
        # Default to String (Requirements 1.3, 3.4 - parent fields should be String)
        default_type = "String"
        
        if not ir_data:
            return default_type
        
        # Try to find the field in IR data
        records = ir_data.get("data_model", {}).get("records", [])
        
        for record in records:
            field_def = self._find_field_in_record(parent_field_name, record)
            if field_def:
                # Map COBOL type to Java type
                return self._map_cobol_type_to_java(field_def)
        
        return default_type
    
    def _find_field_in_record(
        self, 
        field_name: str, 
        record: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """
        Recursively find a field in a COBOL record structure.
        
        Args:
            field_name: Name of the field to find
            record: COBOL record structure
            
        Returns:
            Field definition if found, None otherwise
        """
        def search_recursive(fields, name):
            for field in fields:
                if field.get("name") == name:
                    return field
                
                # Also check with case-insensitive and separator variations
                field_name_normalized = field.get("name", "").replace("-", "").replace("_", "").lower()
                name_normalized = name.replace("-", "").replace("_", "").lower()
                
                if field_name_normalized == name_normalized:
                    return field
                
                # Search in nested fields
                if field.get("fields"):
                    result = search_recursive(field.get("fields", []), name)
                    if result:
                        return result
            return None
        
        return search_recursive(record.get("fields", []), field_name)
    
    def _map_cobol_type_to_java(self, field: Dict[str, Any]) -> str:
        """
        Map a COBOL field definition to an appropriate Java type.
        
        For parent fields of 88-level conditions, this should always return "String"
        to comply with Requirements 1.3 and 3.4.
        
        Args:
            field: COBOL field definition
            
        Returns:
            Java type (always "String" for parent fields)
        """
        # For parent fields of 88-level conditions, always use String type
        # This ensures compliance with Requirements 1.3 and 3.4
        return "String"


# Convenience functions for direct use
def validate_blueprint_parent_fields(
    blueprint: Dict[str, Any], 
    ir_data: Optional[Dict[str, Any]] = None
) -> Dict[str, ParentFieldValidationResult]:
    """
    Validate parent fields for all entities in a blueprint.
    
    Args:
        blueprint: Blueprint dictionary
        ir_data: Optional IR data for validation context
        
    Returns:
        Dictionary mapping entity names to validation results
    """
    validator = ParentFieldValidator()
    results = {}
    
    entities = blueprint.get("entities", [])
    for entity in entities:
        if isinstance(entity, dict):
            normalize_entity(entity)
        entity_name = entity.get("name", "unknown")
        results[entity_name] = validator.validate_entity_parent_fields(entity, ir_data)
    
    return results


def fix_blueprint_parent_field_types(blueprint: Dict[str, Any]) -> Dict[str, Any]:
    """
    Fix parent field types in all entities of a blueprint.
    
    Args:
        blueprint: Blueprint dictionary to fix
        
    Returns:
        Modified blueprint with fixed parent field types
    """
    validator = ParentFieldValidator()
    
    entities = blueprint.get("entities", [])
    for entity in entities:
        validator.fix_parent_field_types(entity)
    
    return blueprint


def add_missing_parent_fields_to_blueprint(
    blueprint: Dict[str, Any], 
    ir_data: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Add missing parent fields to all entities in a blueprint.
    
    Args:
        blueprint: Blueprint dictionary to modify
        ir_data: Optional IR data for field type inference
        
    Returns:
        Modified blueprint with missing parent fields added
    """
    validator = ParentFieldValidator()
    
    entities = blueprint.get("entities", [])
    for entity in entities:
        validator.add_missing_parent_fields(entity, ir_data)
    
    return blueprint