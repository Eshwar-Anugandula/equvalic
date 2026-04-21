"""
Blueprint Enrichment Module for 88-Level Conditions

This module provides logic to extract 88-level conditions from the IR model
and enrich blueprint entity structures with condition metadata for Java code generation.

Implements Task 2 from the COBOL 88-level condition handling specification.
"""

from __future__ import annotations

import re
from typing import Dict, Any, List, Optional, Set
from dataclasses import dataclass

# TASK 5: Import parent field validator
from core.parent_field_validator import ParentFieldValidator
from core.blueprint_models import normalize_blueprint_entities, normalize_entity, normalize_field_list
from utils.system_logging import SystemLogger

logger = SystemLogger("core.blueprint_enrichment")


@dataclass
class EnrichedCondition:
    """
    Represents an enriched 88-level condition ready for blueprint integration.
    """
    name: str  # Java field name (camelCase)
    original_cobol_name: str  # Original COBOL condition name
    parent_field: str  # Parent field name (Java format)
    parent_field_cobol: str  # Parent field name (COBOL format)
    condition_values: List[Any]  # Values that trigger this condition
    getter_name: str  # JavaBean getter method name (isXxx)
    parent_record: Optional[str] = None  # Record containing the parent field
    
    def to_blueprint_field(self) -> Dict[str, Any]:
        """
        Convert this enriched condition to a blueprint field structure.
        
        Returns:
            Dictionary representing a blueprint field for an 88-level condition
        """
        return {
            "name": self.name,
            "type": "boolean",
            "is_88_level": True,
            "parent_field": self.parent_field,
            "condition_values": self.condition_values,
            "condition_name": self.original_cobol_name,
            "original_cobol_name": self.original_cobol_name,
            "getter_name": self.getter_name,
            "parent_record": self.parent_record
        }


class BlueprintEnricher:
    """
    Enriches blueprint structures with 88-level condition metadata.
    
    This class extracts 88-level conditions from the IR model and adds them
    to the appropriate blueprint entities as boolean fields with getter methods.
    """
    
    def __init__(self):
        self.logger = SystemLogger("core.blueprint_enrichment")
    
    def enrich_blueprint(self, blueprint: Dict[str, Any], ir_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Main entry point: Enrich a blueprint with 88-level condition metadata.
        
        Args:
            blueprint: The blueprint dictionary to enrich
            ir_data: The IR model data containing condition information
            
        Returns:
            Enriched blueprint with 88-level condition fields added to entities
        """
        self.logger.info("Starting blueprint enrichment for 88-level conditions")
        
        # Normalize all entity fields/boolean_methods to prevent 'str' object has no attribute 'get'
        normalize_blueprint_entities(blueprint)
        
        # Extract all 88-level conditions from IR
        conditions = self.extract_conditions_from_ir(ir_data)
        
        if not conditions:
            self.logger.info("No 88-level conditions found in IR")
            return blueprint
        
        self.logger.info(f"Found {len(conditions)} 88-level conditions to process")
        
        # Handle multiple conditions per field to ensure unique identifiers
        unique_conditions = self.handle_multiple_conditions_per_field(conditions)
        
        # Group conditions by parent record
        conditions_by_record = self._group_conditions_by_record(unique_conditions)
        
        # Add conditions to blueprint entities
        enriched_blueprint = self._add_conditions_to_entities(
            blueprint, conditions_by_record, ir_data
        )
        
        self.logger.info("Blueprint enrichment completed successfully")
        return enriched_blueprint
    
    def extract_conditions_from_ir(self, ir_data: Dict[str, Any]) -> List[EnrichedCondition]:
        """
        Extract 88-level conditions from IR model and transform them for blueprint use.
        
        Args:
            ir_data: The IR model data
            
        Returns:
            List of EnrichedCondition objects ready for blueprint integration
        """
        enriched_conditions = []
        
        # Navigate to data model records
        data_model = ir_data.get("data_model", {})
        records = data_model.get("records", [])
        
        for record in records:
            record_name = record.get("name")
            
            # Check for conditions in the record
            conditions = record.get("conditions", [])
            
            for condition in conditions:
                try:
                    enriched = self._enrich_single_condition(condition, record_name)
                    if enriched:
                        enriched_conditions.append(enriched)
                except Exception as e:
                    condition_name = "unknown"
                    if condition and hasattr(condition, 'get'):
                        condition_name = condition.get('name', 'unknown')
                    elif condition and isinstance(condition, dict):
                        condition_name = condition.get('name', 'unknown')
                    
                    self.logger.warning(
                        f"Failed to enrich condition {condition_name}: {e}"
                    )
        
        return enriched_conditions
    
    def _enrich_single_condition(
        self, 
        condition: Dict[str, Any], 
        record_name: str
    ) -> Optional[EnrichedCondition]:
        """
        Enrich a single 88-level condition with Java naming and metadata.
        
        Args:
            condition: Raw condition data from IR
            record_name: Name of the record containing this condition
            
        Returns:
            EnrichedCondition object or None if enrichment fails
        """
        if not condition or not isinstance(condition, dict):
            self.logger.warning(f"Invalid condition data: {condition}")
            return None
            
        condition_name = condition.get("name")
        parent_field = condition.get("parent_field")
        
        if not condition_name or not parent_field:
            self.logger.warning(
                f"Condition missing name or parent_field: {condition}"
            )
            return None
        
        # Transform COBOL names to Java identifiers
        java_field_name = self.transform_to_java_identifier(condition_name)
        java_parent_field = self.transform_to_java_identifier(parent_field)
        
        # Generate JavaBean getter name
        getter_name = self._generate_getter_name(java_field_name)
        
        # Extract condition values
        values = condition.get("values", [])
        if not values:
            # Check for value_ranges
            value_ranges = condition.get("value_ranges", [])
            if value_ranges:
                # For ranges, we'll store them as a special format
                values = [f"RANGE:{r[0]}-{r[1]}" for r in value_ranges]
        
        return EnrichedCondition(
            name=java_field_name,
            original_cobol_name=condition_name,
            parent_field=java_parent_field,
            parent_field_cobol=parent_field,
            condition_values=values,
            getter_name=getter_name,
            parent_record=record_name
        )
    
    def transform_to_java_identifier(self, cobol_name: str) -> str:
        """
        Transform a COBOL identifier to a valid Java identifier in camelCase.
        
        Handles:
        - Hyphens and underscores (convert to camelCase)
        - Special characters (remove or replace)
        - Reserved Java keywords (add suffix)
        - Numbers at start (add prefix)
        
        Args:
            cobol_name: COBOL identifier (e.g., "CONVERT-F-TO-C", "WS-MODE")
            
        Returns:
            Valid Java identifier in camelCase (e.g., "convertFToC", "wsMode")
        """
        if not cobol_name:
            return "condition"
        
        # Remove any non-alphanumeric characters except hyphens and underscores
        cleaned = re.sub(r'[^a-zA-Z0-9\-_]', '', cobol_name)
        
        # Split on hyphens and underscores
        parts = re.split(r'[-_]', cleaned)
        
        # Filter out empty parts
        parts = [p for p in parts if p]
        
        if not parts:
            return "condition"
        
        # Convert to camelCase: first part lowercase, rest capitalized
        java_name = parts[0].lower()
        for part in parts[1:]:
            java_name += part.capitalize()
        
        # Handle numbers at start (invalid in Java)
        if java_name and java_name[0].isdigit():
            java_name = "field" + java_name
        
        # Handle reserved Java keywords
        java_name = self._handle_reserved_keywords(java_name)
        
        return java_name
    
    def _generate_getter_name(self, field_name: str) -> str:
        """
        Generate a JavaBean getter method name for a boolean field.
        
        Args:
            field_name: Java field name in camelCase
            
        Returns:
            Getter method name with 'is' prefix (e.g., "isConvertFToC")
        """
        if not field_name:
            return "isCondition"
        
        # Capitalize first letter and add 'is' prefix
        return f"is{field_name[0].upper()}{field_name[1:]}"
    
    def _handle_reserved_keywords(self, identifier: str) -> str:
        """
        Handle Java reserved keywords by adding a suffix.
        
        Args:
            identifier: Potential Java identifier
            
        Returns:
            Safe Java identifier (with suffix if needed)
        """
        # Java reserved keywords
        reserved = {
            'abstract', 'assert', 'boolean', 'break', 'byte', 'case', 'catch',
            'char', 'class', 'const', 'continue', 'default', 'do', 'double',
            'else', 'enum', 'extends', 'final', 'finally', 'float', 'for',
            'goto', 'if', 'implements', 'import', 'instanceof', 'int',
            'interface', 'long', 'native', 'new', 'package', 'private',
            'protected', 'public', 'return', 'short', 'static', 'strictfp',
            'super', 'switch', 'synchronized', 'this', 'throw', 'throws',
            'transient', 'try', 'void', 'volatile', 'while'
        }
        
        if identifier.lower() in reserved:
            return identifier + "Field"
        
        return identifier
    
    def _group_conditions_by_record(
        self, 
        conditions: List[EnrichedCondition]
    ) -> Dict[str, List[EnrichedCondition]]:
        """
        Group conditions by their parent record name.
        
        Args:
            conditions: List of enriched conditions
            
        Returns:
            Dictionary mapping record names to lists of conditions
        """
        grouped = {}
        
        for condition in conditions:
            record_name = condition.parent_record
            if not record_name:
                # Use a default group for orphaned conditions
                record_name = "OrphanedConditions"
            
            if record_name not in grouped:
                grouped[record_name] = []
            
            grouped[record_name].append(condition)
        
        return grouped
    
    def _add_conditions_to_entities(
        self,
        blueprint: Dict[str, Any],
        conditions_by_record: Dict[str, List[EnrichedCondition]],
        ir_data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Add 88-level condition fields to blueprint entities with domain class isolation.
        
        TASK 4: Implement Domain Class Isolation Logic
        - Ensure 88-level conditions are placed in correct domain classes
        - Prevent attachment of conditions to unrelated classes  
        - Group related conditions within the same domain class
        - Validate parent field existence before adding conditions
        
        Args:
            blueprint: The blueprint to enrich
            conditions_by_record: Conditions grouped by record name
            
        Returns:
            Enriched blueprint with condition fields added to appropriate domain classes
        """
        entities = blueprint.get("entities", [])
        
        # Normalize all entities to ensure fields are proper dicts (defense-in-depth)
        for entity in entities:
            normalize_entity(entity)
        
        # Build a set of entity names for orphan detection
        entity_names = set()
        for entity in entities:
            entity_names.add(entity.get("name"))
            mapped_from = entity.get("mapped_from_record")
            if mapped_from:
                entity_names.add(mapped_from)
        
        # Track which record keys were matched
        matched_records = set()
        
        # TASK 4: Enhanced domain class isolation logic
        for entity in entities:
            entity_name = entity.get("name")
            mapped_from = entity.get("mapped_from_record")
            
            # TASK 4: Validate this is a domain class, not a DAO class
            if not self._is_domain_class(entity):
                self.logger.debug(f"Skipping non-domain class '{entity_name}' for 88-level conditions")
                continue
            
            # Try to match by entity name or mapped_from_record
            record_key = mapped_from if mapped_from else entity_name
            
            if record_key in conditions_by_record:
                conditions = conditions_by_record[record_key]
                
                # TASK 4: Validate parent field existence and domain class isolation
                valid_conditions = self._validate_conditions_for_entity(entity, conditions)
                
                if valid_conditions:
                    matched_records.add(record_key)
                    
                    # Ensure fields list exists
                    if "fields" not in entity:
                        entity["fields"] = []
                    
                    # Ensure boolean_methods list exists (for Java template generator)
                    if "boolean_methods" not in entity:
                        entity["boolean_methods"] = []
                    
                    # TASK 4: Group related conditions by parent field
                    conditions_by_parent = self._group_conditions_by_parent_field(valid_conditions)
                    
                    # Add each condition as both a boolean field and a boolean method
                    for condition in valid_conditions:
                        # Ensure unique field name within this entity (check against all fields, not just conditions)
                        unique_field_name = self._ensure_unique_field_name(entity["fields"], condition.name)
                        
                        # Update condition name if it was changed for uniqueness
                        if unique_field_name != condition.name:
                            self.logger.info(
                                f"Renamed condition field '{condition.name}' to '{unique_field_name}' "
                                f"to avoid conflict in entity '{entity_name}'"
                            )
                            condition.name = unique_field_name
                            condition.getter_name = self._generate_getter_name(unique_field_name)
                        
                        # Check for duplicates in fields (considering both name and parent field)
                        if not self._condition_field_exists(entity["fields"], condition.name, condition.parent_field):
                            blueprint_field = condition.to_blueprint_field()
                            entity["fields"].append(blueprint_field)
                            
                            self.logger.debug(
                                f"Added condition field '{condition.name}' to domain class '{entity_name}' "
                                f"(parent field: '{condition.parent_field}')"
                            )
                        else:
                            self.logger.warning(
                                f"Duplicate condition field '{condition.name}' with parent '{condition.parent_field}' in entity '{entity_name}'"
                            )
                        
                        # Add to boolean_methods for Java template generator compatibility
                        boolean_method = {
                            "name": condition.getter_name,
                            "condition_name": condition.original_cobol_name,
                            "parent_field": condition.parent_field,
                            "condition_values": condition.condition_values
                        }
                        
                        # Check for duplicates in boolean_methods
                        if not self._boolean_method_exists(entity["boolean_methods"], condition.getter_name):
                            entity["boolean_methods"].append(boolean_method)
                            
                            self.logger.debug(
                                f"Added boolean method '{condition.getter_name}' to domain class '{entity_name}'"
                            )
                    
                    # TASK 4: Log grouping information for related conditions
                    for parent_field, parent_conditions in conditions_by_parent.items():
                        if len(parent_conditions) > 1:
                            condition_names = [c.name for c in parent_conditions]
                            self.logger.info(
                                f"Grouped {len(parent_conditions)} related conditions for parent field '{parent_field}' "
                                f"in domain class '{entity_name}': {condition_names}"
                            )
        
        # Collect orphaned conditions (records not matched to any entity)
        orphaned_conditions = []
        for record_key, conditions in conditions_by_record.items():
            if record_key not in matched_records and record_key != "OrphanedConditions":
                orphaned_conditions.extend(conditions)
        
        # Handle orphaned conditions (both explicit and unmatched)
        if "OrphanedConditions" in conditions_by_record:
            orphaned_conditions.extend(conditions_by_record["OrphanedConditions"])
        
        # FIX #16: Try to place orphaned conditions in parent entities before creating new entities
        if orphaned_conditions:
            remaining_orphans = self._try_place_orphaned_conditions_in_parents(
                blueprint, orphaned_conditions, ir_data
            )
            if remaining_orphans:
                self._handle_orphaned_conditions(blueprint, remaining_orphans)
        
        # FIX #18: Merge simple flag entities BEFORE parent field validation
        # This prevents duplicate parent fields when flag entities are merged into parent entities
        self._merge_simple_flag_entities(blueprint, ir_data)
        
        # TASK 5: Validate and fix parent fields after merging
        self._validate_and_fix_parent_fields(blueprint, ir_data)
        
        return blueprint
    
    def _field_exists(self, fields: List[Dict[str, Any]], field_name: str) -> bool:
        """
        Check if a field with the given name already exists.
        
        Args:
            fields: List of field dictionaries
            field_name: Name to check
            
        Returns:
            True if field exists, False otherwise
        """
        return any(
            (f.get("name") if isinstance(f, dict) else f) == field_name
            for f in fields
        )
    
    def _boolean_method_exists(self, boolean_methods: List[Dict[str, Any]], method_name: str) -> bool:
        """
        Check if a boolean method with the given name already exists.
        
        Args:
            boolean_methods: List of boolean method dictionaries
            method_name: Method name to check
            
        Returns:
            True if method exists, False otherwise
        """
        return any(
            (m.get("name") if isinstance(m, dict) else m) == method_name
            for m in boolean_methods
        )
    
    def _condition_field_exists(self, fields: List[Dict[str, Any]], field_name: str, parent_field: str) -> bool:
        """
        Check if a condition field with the given name and parent field already exists.
        
        This is more specific than _field_exists because it considers both the field name
        and parent field to determine uniqueness for 88-level conditions.
        
        Args:
            fields: List of field dictionaries
            field_name: Field name to check
            parent_field: Parent field name to check
            
        Returns:
            True if condition field exists, False otherwise
        """
        for field in fields:
            if not isinstance(field, dict):
                continue
            if (field.get("name") == field_name and 
                field.get("is_88_level", False) and 
                field.get("parent_field") == parent_field):
                return True
        return False
    
    def _ensure_unique_field_name(self, fields: List[Dict[str, Any]], desired_name: str) -> str:
        """
        Ensure a field name is unique within an entity by adding numeric suffixes if needed.
        
        This method checks against ALL fields in the entity (both regular fields and 88-level conditions)
        to prevent any naming conflicts.
        
        Args:
            fields: List of existing field dictionaries in the entity
            desired_name: The desired field name
            
        Returns:
            A unique field name (may have numeric suffix if conflicts exist)
        """
        # Get all existing field names
        existing_names = {
            (field.get("name", "") if isinstance(field, dict) else field)
            for field in fields
        }
        
        # If no conflict, return the desired name
        if desired_name not in existing_names:
            return desired_name
        
        # Find a unique name by adding numeric suffix
        counter = 1
        unique_name = f"{desired_name}{counter}"
        
        while unique_name in existing_names:
            counter += 1
            unique_name = f"{desired_name}{counter}"
        
        return unique_name
    
    def _is_domain_class(self, entity: Dict[str, Any]) -> bool:
        """
        TASK 4: Determine if an entity represents a domain class (not a DAO class).
        
        Domain classes contain business logic and data representation.
        DAO classes handle data access and should not contain 88-level conditions.
        
        Args:
            entity: Entity dictionary from blueprint
            
        Returns:
            True if entity is a domain class, False if it's a DAO or other type
        """
        entity_name = entity.get("name", "").upper()
        entity_type = entity.get("type", "").upper()
        package = entity.get("package", "").lower()
        
        # Exclude DAO classes
        if "DAO" in entity_name or "REPOSITORY" in entity_name:
            return False
        
        # Exclude service classes (they should use domain objects, not contain conditions)
        if "SERVICE" in entity_name or "CONTROLLER" in entity_name:
            return False
        
        # Exclude utility classes
        if "UTIL" in entity_name or "HELPER" in entity_name:
            return False
        
        # Check package structure - domain classes should be in domain packages
        if package and ("dao" in package or "repository" in package or "service" in package):
            return False
        
        # Check entity type metadata
        if entity_type in ["DAO", "REPOSITORY", "SERVICE", "CONTROLLER", "UTILITY"]:
            return False
        
        # Default to True for entities that appear to be domain classes
        return True
    
    def _validate_conditions_for_entity(
        self, 
        entity: Dict[str, Any], 
        conditions: List[EnrichedCondition]
    ) -> List[EnrichedCondition]:
        """
        TASK 4: Validate that conditions can be placed in the given entity.
        
        Ensures domain class isolation by checking:
        1. Parent field exists in the entity (or will be added later)
        2. Entity is a proper domain class
        3. Conditions are not being attached to unrelated classes
        
        Args:
            entity: Entity dictionary from blueprint
            conditions: List of conditions to validate
            
        Returns:
            List of valid conditions that can be placed in this entity
        """
        entity_name = entity.get("name")
        entity_fields = entity.get("fields", [])
        
        # Build a set of field names in this entity (both original and Java names)
        entity_field_names = set()
        for field in entity_fields:
            if isinstance(field, str):
                entity_field_names.add(field)
                entity_field_names.add(self.transform_to_java_identifier(field))
                continue
            if not isinstance(field, dict):
                continue
            field_name = field.get("name", "")
            entity_field_names.add(field_name)
            # Also add camelCase version
            entity_field_names.add(self.transform_to_java_identifier(field_name))
        
        valid_conditions = []
        
        for condition in conditions:
            parent_field = condition.parent_field
            parent_field_cobol = condition.parent_field_cobol
            
            # TASK 4: Check if parent field exists in this entity
            parent_exists = (
                parent_field in entity_field_names or
                parent_field_cobol in entity_field_names or
                # Check for fuzzy matches (handle case differences)
                any(field.lower() == parent_field.lower() for field in entity_field_names) or
                any(field.lower() == parent_field_cobol.lower() for field in entity_field_names)
            )
            
            if parent_exists:
                valid_conditions.append(condition)
                self.logger.debug(
                    f"Validated condition '{condition.name}' for entity '{entity_name}' "
                    f"(parent field '{parent_field}' exists)"
                )
            else:
                # Check if this entity matches the condition's record and has very few or no fields
                # This handles the case where the LLM generated an empty entity that needs parent fields added
                record_matches = (condition.parent_record == entity_name or 
                                entity.get("mapped_from_record") == condition.parent_record)
                
                if record_matches and len(entity_field_names) <= 1:
                    # Entity is mostly empty, allow condition through - parent field will be added later
                    valid_conditions.append(condition)
                    self.logger.info(
                        f"Accepting condition '{condition.name}' for entity '{entity_name}' - "
                        f"parent field '{parent_field}' will be added automatically (entity has few fields)"
                    )
                else:
                    self.logger.warning(
                        f"Rejecting condition '{condition.name}' for entity '{entity_name}' - "
                        f"parent field '{parent_field}' not found in entity fields: {list(entity_field_names)}"
                    )
        
        return valid_conditions
    
    def _group_conditions_by_parent_field(
        self, 
        conditions: List[EnrichedCondition]
    ) -> Dict[str, List[EnrichedCondition]]:
        """
        TASK 4: Group conditions by their parent field to ensure related conditions 
        are kept together in the same domain class.
        
        Uses record-scoped parent field keys to distinguish between fields with 
        the same name in different records (e.g., WorkingStorage.ws00 vs FileControl.ws00).
        
        Args:
            conditions: List of conditions to group
            
        Returns:
            Dictionary mapping record-scoped parent field names to lists of conditions
        """
        grouped = {}
        
        for condition in conditions:
            # Use record-scoped parent field key: "RecordName.parentField"
            parent_field_key = f"{condition.parent_record}.{condition.parent_field}"
            
            if parent_field_key not in grouped:
                grouped[parent_field_key] = []
            
            grouped[parent_field_key].append(condition)
        
        return grouped
    
    def _handle_orphaned_conditions(
        self,
        blueprint: Dict[str, Any],
        orphaned_conditions: List[EnrichedCondition]
    ) -> None:
        """
        Handle conditions that don't belong to any existing entity.
        Creates a dedicated entity for orphaned conditions.
        
        Args:
            blueprint: The blueprint to modify
            orphaned_conditions: List of orphaned conditions
        """
        if not orphaned_conditions:
            return
        
        self.logger.warning(
            f"Found {len(orphaned_conditions)} orphaned 88-level conditions"
        )
        
        # Create a dedicated entity for orphaned conditions
        orphaned_entity = {
            "name": "OrphanedConditions",
            "mapped_from_record": "ORPHANED",
            "fields": []
        }
        
        for condition in orphaned_conditions:
            blueprint_field = condition.to_blueprint_field()
            orphaned_entity["fields"].append(blueprint_field)
        
        # Add to blueprint entities
        if "entities" not in blueprint:
            blueprint["entities"] = []
        
        blueprint["entities"].append(orphaned_entity)
        
        self.logger.info(
            f"Created OrphanedConditions entity with {len(orphaned_conditions)} fields"
        )
    
    def _try_place_orphaned_conditions_in_parents(
        self,
        blueprint: Dict[str, Any],
        orphaned_conditions: List[EnrichedCondition],
        ir_data: Dict[str, Any]
    ) -> List[EnrichedCondition]:
        """
        FIX #16: Try to place orphaned conditions in their parent entities.
        
        This fixes the issue where simple 88-level flag fields (like WS-CONVERT-FLAG)
        are incorrectly created as separate entities instead of being added to their
        parent entity (like WsTempsVars).
        
        Strategy:
        1. Group orphaned conditions by parent record
        2. Check if the parent record is a simple flag field (single field with conditions)
        3. Find the actual parent entity that should contain this field
        4. Add the parent field and conditions to the parent entity
        
        Args:
            blueprint: The blueprint to modify
            orphaned_conditions: List of orphaned conditions
            ir_data: IR data for structure analysis
            
        Returns:
            List of conditions that still couldn't be placed (true orphans)
        """
        if not orphaned_conditions:
            return []
        
        # Group orphaned conditions by their parent record
        by_parent_record = {}
        for condition in orphaned_conditions:
            record = condition.parent_record
            if record not in by_parent_record:
                by_parent_record[record] = []
            by_parent_record[record].append(condition)
        
        remaining_orphans = []
        entities = blueprint.get("entities", [])
        
        # Get IR records for structure analysis
        ir_records = ir_data.get("data_model", {}).get("records", [])
        ir_records_by_name = {r.get("name"): r for r in ir_records}
        
        for parent_record, conditions in by_parent_record.items():
            # Check if this is a simple flag field record
            ir_record = ir_records_by_name.get(parent_record)
            
            if not ir_record:
                self.logger.debug(f"No IR record found for '{parent_record}', treating as orphan")
                remaining_orphans.extend(conditions)
                continue
            
            # Check if this is a simple flag field (single field, has conditions)
            fields = ir_record.get("fields", [])
            record_conditions = ir_record.get("conditions", [])
            
            is_simple_flag = (
                len(fields) == 1 and  # Single field
                len(record_conditions) > 0 and  # Has conditions
                fields[0].get("type") in ["STRING", "ALPHANUMERIC", "GROUP"]  # Simple type
            )
            
            if not is_simple_flag:
                self.logger.debug(
                    f"Record '{parent_record}' is not a simple flag field "
                    f"({len(fields)} fields, {len(record_conditions)} conditions), treating as orphan"
                )
                remaining_orphans.extend(conditions)
                continue
            
            # This is a simple flag field - try to find its parent entity
            # Strategy: Look for entities that might logically contain this field
            # For example, WS-CONVERT-FLAG should go into WS-TEMPS-VARS
            
            parent_entity = self._find_parent_entity_for_flag(
                parent_record, entities, ir_records_by_name
            )
            
            if not parent_entity:
                self.logger.info(
                    f"Could not find parent entity for simple flag field '{parent_record}', "
                    f"treating as orphan"
                )
                remaining_orphans.extend(conditions)
                continue
            
            # Add the parent field to the parent entity
            parent_field_name = conditions[0].parent_field  # All conditions share same parent field
            parent_field_cobol = conditions[0].parent_field_cobol
            
            # Check if parent field already exists
            existing_field = None
            for field in parent_entity.get("fields", []):
                if not isinstance(field, dict):
                    continue
                if field.get("name") == parent_field_name or field.get("name") == parent_field_cobol:
                    existing_field = field
                    break
            
            if not existing_field:
                # Add the parent field
                parent_field = {
                    "name": parent_field_name,
                    "type": "String",  # Flag fields are always String
                    "cobol_name": parent_field_cobol,
                    "is_88_level_parent": True
                }
                parent_entity.setdefault("fields", []).append(parent_field)
                self.logger.info(
                    f"Added parent field '{parent_field_name}' to entity '{parent_entity.get('name')}'"
                )
            
            # Add the conditions to the parent entity
            for condition in conditions:
                # Ensure unique field name
                unique_field_name = self._ensure_unique_field_name(
                    parent_entity.get("fields", []), condition.name
                )
                
                if unique_field_name != condition.name:
                    self.logger.info(
                        f"Renamed condition '{condition.name}' to '{unique_field_name}' "
                        f"in entity '{parent_entity.get('name')}'"
                    )
                    condition.name = unique_field_name
                    condition.getter_name = self._generate_getter_name(unique_field_name)
                
                # Add condition field
                if not self._condition_field_exists(parent_entity.get("fields", []), condition.name, condition.parent_field):
                    blueprint_field = condition.to_blueprint_field()
                    parent_entity.setdefault("fields", []).append(blueprint_field)
                    self.logger.info(
                        f"Added condition field '{condition.name}' to entity '{parent_entity.get('name')}' "
                        f"(parent field: '{condition.parent_field}')"
                    )
                
                # Add boolean method
                parent_entity.setdefault("boolean_methods", [])
                boolean_method = {
                    "name": condition.getter_name,
                    "condition_name": condition.original_cobol_name,
                    "parent_field": condition.parent_field,
                    "condition_values": condition.condition_values
                }
                
                if not self._boolean_method_exists(parent_entity.get("boolean_methods", []), condition.getter_name):
                    parent_entity["boolean_methods"].append(boolean_method)
                    self.logger.info(
                        f"Added boolean method '{condition.getter_name}' to entity '{parent_entity.get('name')}'"
                    )
        
        return remaining_orphans
    
    def _find_parent_entity_for_flag(
        self,
        flag_record_name: str,
        entities: List[Dict[str, Any]],
        ir_records_by_name: Dict[str, Dict[str, Any]]
    ) -> Optional[Dict[str, Any]]:
        """
        Find the parent entity that should contain a simple flag field.
        
        Strategy:
        1. Look for entities with similar name prefix (e.g., WS-TEMPS-VARS for WS-CONVERT-FLAG)
        2. Look for entities in the same COBOL section
        3. Default to the first working-storage entity
        
        Args:
            flag_record_name: Name of the flag field record (e.g., "WS-CONVERT-FLAG")
            entities: List of blueprint entities
            ir_records_by_name: IR records indexed by name
            
        Returns:
            Parent entity or None if not found
        """
        # Extract prefix from flag name (e.g., "WS" from "WS-CONVERT-FLAG")
        flag_parts = flag_record_name.split("-")
        if len(flag_parts) > 1:
            prefix = flag_parts[0]  # e.g., "WS"
            
            # Look for entities with same prefix
            for entity in entities:
                entity_name = entity.get("name", "")
                mapped_from = entity.get("mapped_from_record", "")
                
                # Check if entity name or mapped_from starts with same prefix
                if entity_name.upper().startswith(prefix) or mapped_from.upper().startswith(prefix):
                    # Make sure it's a domain class
                    if self._is_domain_class(entity):
                        self.logger.info(
                            f"Found parent entity '{entity_name}' for flag field '{flag_record_name}' "
                            f"(prefix match: '{prefix}')"
                        )
                        return entity
        
        # Fallback: Look for working-storage entities
        flag_ir = ir_records_by_name.get(flag_record_name)
        if flag_ir:
            flag_section = flag_ir.get("fields", [{}])[0].get("metadata", {}).get("section")
            
            if flag_section:
                for entity in entities:
                    mapped_from = entity.get("mapped_from_record")
                    if mapped_from:
                        entity_ir = ir_records_by_name.get(mapped_from)
                        if entity_ir:
                            entity_section = entity_ir.get("fields", [{}])[0].get("metadata", {}).get("section")
                            if entity_section == flag_section and self._is_domain_class(entity):
                                self.logger.info(
                                    f"Found parent entity '{entity.get('name')}' for flag field '{flag_record_name}' "
                                    f"(section match: '{flag_section}')"
                                )
                                return entity
        
        # Last resort: Return first working-storage domain entity
        for entity in entities:
            if self._is_domain_class(entity):
                self.logger.info(
                    f"Using first domain entity '{entity.get('name')}' as parent for flag field '{flag_record_name}' "
                    f"(fallback strategy)"
                )
                return entity
        
        return None
    
    
    def _validate_and_fix_parent_fields(
        self, 
        blueprint: Dict[str, Any], 
        ir_data: Dict[str, Any]
    ) -> None:
        """
        TASK 5: Validate and fix parent fields for all entities in the blueprint.
        
        This method ensures:
        1. Parent fields remain String type (never boolean) - Requirements 1.3, 3.4
        2. Parent fields exist in the domain class - Requirements 3.4, 4.4
        3. Missing parent fields are handled appropriately - Requirements 4.4
        
        Args:
            blueprint: Blueprint to validate and fix
            ir_data: IR data for additional validation context
        """
        validator = ParentFieldValidator()
        entities = blueprint.get("entities", [])
        
        for entity in entities:
            entity_name = entity.get("name", "unknown")
            
            # Skip non-domain classes
            if not self._is_domain_class(entity):
                continue
            
            # Fix parent field types FIRST (boolean → String) before validation
            # This prevents spurious ERROR logs for types that are about to be auto-fixed
            validator.fix_parent_field_types(entity)
            
            # Validate parent fields (now boolean types are already fixed)
            validation_result = validator.validate_entity_parent_fields(entity, ir_data)
            
            if not validation_result.is_valid:
                # Handle missing parent fields
                if validation_result.missing_parent_fields:
                    self.logger.info(
                        f"Adding missing parent fields to entity '{entity_name}': {validation_result.missing_parent_fields}"
                    )
                    validator.add_missing_parent_fields(entity, ir_data)
                    
                    # Re-validate after adding fields to confirm they were added correctly
                    validation_result = validator.validate_entity_parent_fields(entity, ir_data)
                    
                    if validation_result.is_valid:
                        self.logger.info(f"✓ Parent field validation passed after adding missing fields for entity '{entity_name}'")
                    else:
                        self.logger.warning(
                            f"Parent field validation still failing for entity '{entity_name}' after adding fields: {validation_result.errors}"
                        )
                else:
                    self.logger.warning(
                        f"Parent field validation failed for entity '{entity_name}': {validation_result.errors}"
                    )
            
            # Log warnings only once
            if validation_result.warnings:
                for warning in validation_result.warnings:
                    self.logger.warning(f"Entity '{entity_name}': {warning}")
        
        self.logger.info("Parent field validation and fixing completed for all entities")
    
    def _merge_simple_flag_entities(
        self,
        blueprint: Dict[str, Any],
        ir_data: Dict[str, Any]
    ) -> None:
        """
        FIX #16: Merge simple flag entities into their parent entities.
        
        This fixes the issue where simple 88-level flag fields (like WsConvertFlag)
        are created as separate entities instead of being part of their parent entity
        (like WsTempsVars).
        
        Strategy:
        1. Identify simple flag entities (single field with 88-level conditions)
        2. Find their parent entity
        3. Merge fields and boolean_methods into parent entity
        4. Remove the simple flag entity
        
        Args:
            blueprint: The blueprint to modify
            ir_data: IR data for structure analysis
        """
        entities = blueprint.get("entities", [])
        if not entities:
            return
        
        # Get IR records for structure analysis
        ir_records = ir_data.get("data_model", {}).get("records", [])
        ir_records_by_name = {r.get("name"): r for r in ir_records}
        
        entities_to_remove = []
        
        for entity in entities:
            entity_name = entity.get("name")
            mapped_from = entity.get("mapped_from_record")
            
            # Check if this is a simple flag entity
            ir_record = ir_records_by_name.get(mapped_from or entity_name)
            if not ir_record:
                continue
            
            # Check if this is a simple flag field (single field, has conditions)
            fields = ir_record.get("fields", [])
            record_conditions = ir_record.get("conditions", [])
            entity_fields = entity.get("fields", [])
            entity_boolean_methods = entity.get("boolean_methods", [])
            
            is_simple_flag = (
                len(fields) == 1 and  # Single field in IR
                len(record_conditions) > 0 and  # Has conditions
                len(entity_boolean_methods) > 0 and  # Has boolean methods
                fields[0].get("type") in ["STRING", "ALPHANUMERIC", "GROUP"]  # Simple type
            )
            
            if not is_simple_flag:
                continue
            
            # This is a simple flag entity - find its parent
            parent_entity = self._find_parent_entity_for_flag(
                mapped_from or entity_name, entities, ir_records_by_name
            )
            
            if not parent_entity or parent_entity == entity:
                continue
            
            # Merge fields into parent entity
            parent_entity.setdefault("fields", [])
            for field in entity_fields:
                if not isinstance(field, dict):
                    continue
                field_name = field.get("name")
                # Check if field already exists in parent
                if not any((f.get("name") if isinstance(f, dict) else f) == field_name for f in parent_entity["fields"]):
                    parent_entity["fields"].append(field)
                    self.logger.info(
                        f"Merged field '{field_name}' from entity '{entity_name}' into '{parent_entity.get('name')}'"
                    )
            
            # Merge boolean_methods into parent entity
            parent_entity.setdefault("boolean_methods", [])
            for method in entity_boolean_methods:
                if not isinstance(method, dict):
                    continue
                method_name = method.get("name")
                # Check if method already exists in parent
                if not any((m.get("name") if isinstance(m, dict) else m) == method_name for m in parent_entity["boolean_methods"]):
                    parent_entity["boolean_methods"].append(method)
                    self.logger.info(
                        f"Merged boolean method '{method_name}' from entity '{entity_name}' into '{parent_entity.get('name')}'"
                    )
            
            # Mark entity for removal
            entities_to_remove.append(entity)
            self.logger.info(
                f"Marked simple flag entity '{entity_name}' for removal (merged into '{parent_entity.get('name')}')"
            )
        
        # Remove merged entities
        if entities_to_remove:
            blueprint["entities"] = [e for e in entities if e not in entities_to_remove]
            self.logger.info(
                f"Removed {len(entities_to_remove)} simple flag entities after merging"
            )
    
    def handle_multiple_conditions_per_field(
        self,
        conditions: List[EnrichedCondition]
    ) -> List[EnrichedCondition]:
        """
        Handle multiple 88-level conditions to ensure unique identifiers.
        
        This method ensures that all condition field names are unique within
        the entire entity, not just within the same parent field.
        
        Args:
            conditions: List of conditions to process
            
        Returns:
            List of conditions with unique identifiers
        """
        # First, ensure unique names across all conditions (not just per parent field)
        seen_names = set()
        result = []
        
        for condition in conditions:
            original_name = condition.name
            unique_name = original_name
            counter = 1
            
            # Find a unique name
            while unique_name in seen_names:
                unique_name = f"{original_name}{counter}"
                counter += 1
            
            # Update the condition if name changed
            if unique_name != original_name:
                self.logger.info(
                    f"Renamed duplicate condition '{original_name}' to '{unique_name}' "
                    f"(parent: {condition.parent_field})"
                )
                condition.name = unique_name
                condition.getter_name = self._generate_getter_name(unique_name)
            
            seen_names.add(unique_name)
            result.append(condition)
        
        return result


# Convenience function for direct use
def enrich_blueprint_with_conditions(
    blueprint: Dict[str, Any],
    ir_data: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Convenience function to enrich a blueprint with 88-level conditions.
    
    Args:
        blueprint: Blueprint dictionary to enrich
        ir_data: IR model data containing conditions
        
    Returns:
        Enriched blueprint
    """
    enricher = BlueprintEnricher()
    return enricher.enrich_blueprint(blueprint, ir_data)
