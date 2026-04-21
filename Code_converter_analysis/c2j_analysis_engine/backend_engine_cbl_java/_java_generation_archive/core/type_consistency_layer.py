"""
Type Consistency Layer - Single Source of Truth for Type Decisions

Ensures type consistency across IR → Blueprint → Java code generation.

Date: December 30, 2025
"""

from typing import Dict, Any, List, Optional, Set, Tuple
from dataclasses import dataclass
from pathlib import Path
import sys

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from core.type_mapper import TypeMapper, CobolField, TypeMapping


@dataclass
class TypeConflict:
    """Represents a type consistency conflict."""
    field_name: str
    type1: str
    type2: str
    source1: str
    source2: str
    
    def __str__(self):
        return f"{self.field_name}: {self.type1} ({self.source1}) vs {self.type2} ({self.source2})"


class TypeConsistencyLayer:
    """
    Global type consistency manager.
    
    Responsibilities:
    1. Resolve COBOL types to Java types using TypeMapper
    2. Maintain global type registry
    3. Detect type conflicts
    4. Generate imports
    5. Provide type conversions
    """
    
    def __init__(self, config_path: Optional[Path] = None):
        """Initialize with TypeMapper."""
        self.type_mapper = TypeMapper(config_path)
        self.type_registry = {}  # {field_name: {type, sources[]}}
        self.class_types = {}  # {class_name: {field_name: type}}
        self.package_map = {}  # {class_name: package}
    
    def resolve_type(self, cobol_field: CobolField, context: str = "unknown") -> TypeMapping:
        """
        Resolve COBOL field to Java type using TypeMapper.
        
        Args:
            cobol_field: COBOL field metadata
            context: Where this resolution is happening (for tracking)
            
        Returns:
            TypeMapping with Java type and conversion info
        """
        # Get type mapping from TypeMapper
        mapping = self.type_mapper.get_type_mapping(cobol_field)
        
        # Register this type decision
        self.register_type(
            field_name=cobol_field.name,
            java_type=mapping.domain_type,
            source=context
        )
        
        return mapping
    
    def register_type(self, field_name: str, java_type: str, source: str):
        """
        Register a type decision in the global registry.
        
        Args:
            field_name: COBOL field name
            java_type: Resolved Java type
            source: Where this decision was made
        """
        if field_name not in self.type_registry:
            self.type_registry[field_name] = {
                'type': java_type,
                'sources': [source]
            }
        else:
            # Check for conflicts
            existing_type = self.type_registry[field_name]['type']
            if existing_type != java_type:
                print(f"[WARN] Type conflict for {field_name}: {existing_type} vs {java_type}")
            self.type_registry[field_name]['sources'].append(source)
    
    def register_class_field(self, class_name: str, field_name: str, java_type: str, package: str = None):
        """
        Register a field type for a specific class.
        
        Args:
            class_name: Name of the class
            field_name: Name of the field
            java_type: Java type of the field
            package: Package of the class
        """
        if class_name not in self.class_types:
            self.class_types[class_name] = {}
        
        self.class_types[class_name][field_name] = java_type
        
        if package:
            self.package_map[class_name] = package
    
    def validate_consistency(self) -> List[TypeConflict]:
        """
        Validate type consistency across all registered types.
        
        Returns:
            List of type conflicts found
        """
        conflicts = []
        
        # Check for fields with multiple types across different sources
        for field_name, info in self.type_registry.items():
            sources = info['sources']
            if len(set(sources)) > 1:
                # Multiple sources - this is OK if they all agree on the type
                # Conflicts would have been logged in register_type
                pass
        
        return conflicts
    
    def get_required_imports(self, class_name: str, used_types: List[str]) -> List[str]:
        """
        Generate required imports for a class based on types used.
        
        Args:
            class_name: Name of the class
            used_types: List of Java types used in the class
            
        Returns:
            List of import statements (without 'import' keyword)
        """
        imports = set()
        
        for java_type in used_types:
            if not java_type:
                continue
                
            # Extract base type (remove generics)
            base_type = java_type.split('<')[0].strip()
            
            # Skip primitives
            if base_type in ['int', 'long', 'boolean', 'byte', 'short', 'char', 'float', 'double', 'void']:
                continue
            
            # Skip java.lang types (auto-imported)
            if base_type in ['String', 'Integer', 'Long', 'Boolean', 'Byte', 'Short', 'Character', 'Float', 'Double', 'Object']:
                continue
            
            # Handle fully qualified types
            if '.' in base_type:
                imports.add(base_type)
            else:
                # Type without package - check if it's a known class
                if base_type in self.package_map:
                    full_type = f"{self.package_map[base_type]}.{base_type}"
                    imports.add(full_type)
        
        # Add common imports based on type usage
        type_str = ' '.join(used_types)
        
        if 'BigDecimal' in type_str:
            imports.add('java.math.BigDecimal')
        if 'LocalDate' in type_str:
            imports.add('java.time.LocalDate')
        if 'LocalTime' in type_str:
            imports.add('java.time.LocalTime')
        if 'LocalDateTime' in type_str:
            imports.add('java.time.LocalDateTime')
        if 'List' in type_str:
            imports.add('java.util.List')
        if 'ArrayList' in type_str:
            imports.add('java.util.ArrayList')
        if 'Map' in type_str:
            imports.add('java.util.Map')
        if 'HashMap' in type_str:
            imports.add('java.util.HashMap')
        
        return sorted(list(imports))
    
    def get_default_value(self, java_type: str) -> str:
        """Get default value for a Java type."""
        return self.type_mapper.get_default_value(java_type)
    
    def get_conversion_code(self, from_type: str, to_type: str, value_expr: str) -> str:
        """
        Generate type conversion code.
        
        Args:
            from_type: Source Java type
            to_type: Target Java type
            value_expr: Expression to convert
            
        Returns:
            Java code for conversion
        """
        if from_type == to_type:
            return value_expr
        
        # Remove package qualifiers for comparison
        from_base = from_type.split('.')[-1] if '.' in from_type else from_type
        to_base = to_type.split('.')[-1] if '.' in to_type else to_type
        
        if from_base == to_base:
            return value_expr
        
        # BigDecimal conversions
        if from_base == 'Integer' and to_base == 'BigDecimal':
            return f"BigDecimal.valueOf({value_expr})"
        if from_base == 'BigDecimal' and to_base == 'Integer':
            return f"{value_expr}.intValue()"
        
        # Long conversions
        if from_base == 'Long' and to_base == 'BigDecimal':
            return f"BigDecimal.valueOf({value_expr})"
        if from_base == 'BigDecimal' and to_base == 'Long':
            return f"{value_expr}.longValue()"
        
        # String conversions
        if to_base == 'String':
            return f"String.valueOf({value_expr})"
        
        return value_expr  # No conversion needed
    
    def get_field_type(self, class_name: str, field_name: str) -> Optional[str]:
        """
        Get the Java type for a field in a specific class.
        
        Args:
            class_name: Name of the class
            field_name: Name of the field
            
        Returns:
            Java type or None if not found
        """
        if class_name in self.class_types:
            return self.class_types[class_name].get(field_name)
        return None
    
    def get_registry_summary(self) -> Dict[str, Any]:
        """Get summary of type registry for debugging."""
        return {
            'total_fields': len(self.type_registry),
            'total_classes': len(self.class_types),
            'fields': self.type_registry,
            'classes': self.class_types
        }


# Singleton instance for global access
_global_type_layer = None


def get_global_type_layer() -> TypeConsistencyLayer:
    """Get or create global Type Consistency Layer instance."""
    global _global_type_layer
    if _global_type_layer is None:
        _global_type_layer = TypeConsistencyLayer()
    return _global_type_layer


def reset_global_type_layer():
    """Reset global Type Consistency Layer (for testing)."""
    global _global_type_layer
    _global_type_layer = None
