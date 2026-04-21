"""Variable registry data models."""

from dataclasses import dataclass
from typing import Dict, Optional
from dataclasses_json import dataclass_json


@dataclass_json
@dataclass
class TypeMapping:
    """Mapping between COBOL and Java data types."""
    
    cobol_type: str
    java_type: str
    conversion_method: Optional[str] = None


@dataclass_json
@dataclass
class FieldDefinition:
    """Definition of a field in the variable registry."""
    
    field_name: str
    cobol_name: str
    java_name: str
    data_type: str
    length: Optional[int] = None
    precision: Optional[int] = None


@dataclass_json
@dataclass
class VariableRegistry:
    """Registry containing field mappings and naming conventions."""
    
    field_mappings: Dict[str, FieldDefinition]
    cobol_to_java_name_mappings: Dict[str, str]
    type_mappings: Dict[str, TypeMapping]
    
    def get_java_field_name(self, cobol_field_name: str) -> Optional[str]:
        """Gets the Java field name for a COBOL field name."""
        return self.cobol_to_java_name_mappings.get(cobol_field_name)
    
    def get_field_definition(self, field_name: str) -> Optional[FieldDefinition]:
        """Gets the field definition for a field name."""
        return self.field_mappings.get(field_name)
    
    def has_field(self, field_name: str) -> bool:
        """Checks if a field exists in the registry."""
        return (field_name in self.field_mappings or 
                field_name in self.cobol_to_java_name_mappings)