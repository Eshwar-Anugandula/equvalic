"""
REDEFINES Code Generation

Generates Java union type classes and type-safe accessor methods for COBOL REDEFINES constructs.
This module handles complex data structure conversions with runtime validation and type safety.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple, Union
import re

from .advanced_ir_models import (
    RedefinesIR, RedefinesGroup, RedefinedField, UnionType, AccessPattern,
    UnionAccessType, MemoryLayout
)
from .ir_model_v2 import IRField, IRFieldType
from utils.system_logging import SystemLogger

logger = SystemLogger("core.redefines_code_generator")


class JavaAccessModifier(str, Enum):
    """Java access modifiers"""
    PUBLIC = "public"
    PRIVATE = "private"
    PROTECTED = "protected"
    PACKAGE = "package"


class ValidationStrategy(str, Enum):
    """Validation strategies for union access"""
    NONE = "NONE"                    # No validation
    RUNTIME_CHECK = "RUNTIME_CHECK"  # Runtime type checking
    DISCRIMINATOR = "DISCRIMINATOR"  # Use discriminator field
    BOUNDS_CHECK = "BOUNDS_CHECK"    # Memory bounds checking


@dataclass
class JavaField:
    """Java field definition"""
    name: str
    java_type: str
    access_modifier: JavaAccessModifier = JavaAccessModifier.PRIVATE
    is_final: bool = False
    is_static: bool = False
    initial_value: Optional[str] = None
    annotations: List[str] = field(default_factory=list)
    javadoc: Optional[str] = None
    
    # COBOL source mapping
    cobol_source: Optional[str] = None
    cobol_offset: Optional[int] = None
    cobol_length: Optional[int] = None
    
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class JavaMethod:
    """Java method definition"""
    name: str
    return_type: str
    parameters: List[Tuple[str, str]] = field(default_factory=list)  # (name, type)
    access_modifier: JavaAccessModifier = JavaAccessModifier.PUBLIC
    is_static: bool = False
    is_final: bool = False
    is_abstract: bool = False
    
    # Method body
    body: List[str] = field(default_factory=list)
    
    # Documentation and annotations
    annotations: List[str] = field(default_factory=list)
    javadoc: Optional[str] = None
    throws_exceptions: List[str] = field(default_factory=list)
    
    # COBOL source mapping
    cobol_source: Optional[str] = None
    
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class JavaClass:
    """Java class definition"""
    class_name: str
    package_name: str = "com.cobol.conversion.unions"
    
    # Class structure
    fields: List[JavaField] = field(default_factory=list)
    methods: List[JavaMethod] = field(default_factory=list)
    constructors: List[JavaMethod] = field(default_factory=list)
    
    # Class properties
    access_modifier: JavaAccessModifier = JavaAccessModifier.PUBLIC
    is_final: bool = False
    is_abstract: bool = False
    extends_class: Optional[str] = None
    implements_interfaces: List[str] = field(default_factory=list)
    
    # Annotations and documentation
    class_annotations: List[str] = field(default_factory=list)
    javadoc: Optional[str] = None
    
    # Inner classes
    inner_classes: List['JavaClass'] = field(default_factory=list)
    
    # COBOL source mapping
    cobol_redefines_group: Optional[str] = None
    cobol_base_field: Optional[str] = None
    
    metadata: Dict[str, Any] = field(default_factory=dict)


class CobolToJavaTypeConverter:
    """Converts COBOL types to appropriate Java types for REDEFINES"""
    
    def __init__(self):
        self.type_mappings = {
            IRFieldType.ALPHANUMERIC: "String",
            IRFieldType.NUMERIC: "BigDecimal",
            IRFieldType.PACKED_DECIMAL: "BigDecimal",
            IRFieldType.BINARY: "long",
            IRFieldType.FLOAT: "double",
            IRFieldType.DATE: "LocalDate",
            IRFieldType.TIME: "LocalTime",
            IRFieldType.BOOLEAN: "boolean"
        }
        
        self.wrapper_mappings = {
            "long": "Long",
            "int": "Integer",
            "double": "Double",
            "float": "Float",
            "boolean": "Boolean",
            "byte": "Byte",
            "short": "Short",
            "char": "Character"
        }
    
    def convert_cobol_field_to_java_type(self, cobol_field: RedefinedField) -> str:
        """
        Convert COBOL field to appropriate Java type.
        
        Args:
            cobol_field: COBOL redefined field
            
        Returns:
            Java type string
        """
        base_type = self.type_mappings.get(cobol_field.data_type, "Object")
        
        # Refine based on PIC clause
        if cobol_field.pic:
            refined_type = self._refine_type_from_pic(cobol_field.pic, base_type)
            return refined_type
        
        return base_type
    
    def _refine_type_from_pic(self, pic: str, base_type: str) -> str:
        """Refine Java type based on PIC clause"""
        pic_upper = pic.upper()
        
        # Numeric refinements
        if base_type in ["BigDecimal", "long", "int"]:
            if 'V' in pic_upper or '.' in pic_upper:
                return "BigDecimal"  # Has decimal places
            else:
                # Integer type based on size
                total_digits = self._count_digits(pic_upper)
                if total_digits <= 9:
                    return "int"
                elif total_digits <= 18:
                    return "long"
                else:
                    return "BigDecimal"
        
        # Character refinements
        if base_type == "String":
            # Check if it's a single character
            if self._is_single_character(pic_upper):
                return "char"
            return "String"
        
        return base_type
    
    def _count_digits(self, pic: str) -> int:
        """Count total digits in PIC clause"""
        count = 0
        
        # Count 9(n) patterns
        for match in re.finditer(r'9\((\d+)\)', pic):
            count += int(match.group(1))
        
        # Count individual 9s
        pic_without_parens = re.sub(r'9\(\d+\)', '', pic)
        count += pic_without_parens.count('9')
        
        return count
    
    def _is_single_character(self, pic: str) -> bool:
        """Check if PIC represents a single character"""
        # X(1) or single X
        return pic in ['X', 'X(1)', 'A', 'A(1)']
    
    def get_wrapper_type(self, primitive_type: str) -> str:
        """Get wrapper type for primitive"""
        return self.wrapper_mappings.get(primitive_type, primitive_type)


class UnionClassGenerator:
    """Generates Java union classes for REDEFINES groups"""
    
    def __init__(self):
        self.type_converter = CobolToJavaTypeConverter()
        self.generated_classes: List[JavaClass] = []
    
    def generate_union_class(self, redefines_group: RedefinesGroup, 
                           validation_strategy: ValidationStrategy = ValidationStrategy.RUNTIME_CHECK) -> JavaClass:
        """
        Generate Java union class for REDEFINES group.
        
        Args:
            redefines_group: REDEFINES group from IR
            validation_strategy: Validation strategy to use
            
        Returns:
            Generated Java union class
        """
        logger.info(f"Generating union class for REDEFINES group: {redefines_group.base_field}")
        
        class_name = self._generate_class_name(redefines_group.base_field)
        
        union_class = JavaClass(
            class_name=class_name,
            cobol_redefines_group=redefines_group.base_field,
            cobol_base_field=redefines_group.base_field
        )
        
        # Add class documentation
        union_class.javadoc = self._generate_class_javadoc(redefines_group)
        
        # Add class annotations
        union_class.class_annotations.extend([
            "@Generated(\"CobolRedefinesConverter\")",
            "@SuppressWarnings(\"unused\")"
        ])
        
        # Add raw data field
        self._add_raw_data_field(union_class, redefines_group)
        
        # Add discriminator field if using discriminator strategy
        if validation_strategy == ValidationStrategy.DISCRIMINATOR:
            self._add_discriminator_field(union_class)
        
        # Add interpretation fields and methods
        for redefined_field in redefines_group.redefined_fields:
            self._add_interpretation_methods(union_class, redefined_field, validation_strategy)
        
        # Add constructors
        self._add_constructors(union_class, redefines_group, validation_strategy)
        
        # Add utility methods
        self._add_utility_methods(union_class, redefines_group, validation_strategy)
        
        # Add validation methods
        if validation_strategy != ValidationStrategy.NONE:
            self._add_validation_methods(union_class, redefines_group, validation_strategy)
        
        self.generated_classes.append(union_class)
        return union_class
    
    def _generate_class_name(self, base_field_name: str) -> str:
        """Generate Java class name from COBOL field name"""
        # Convert WS-CUSTOMER-DATA to CustomerDataUnion
        parts = base_field_name.replace('-', '_').split('_')
        # Remove common prefixes
        if parts[0].upper() in ['WS', 'WORK', 'WORKING']:
            parts = parts[1:]
        
        class_name = ''.join(word.capitalize() for word in parts if word) + "Union"
        return class_name
    
    def _generate_class_javadoc(self, redefines_group: RedefinesGroup) -> str:
        """Generate class-level Javadoc"""
        lines = [
            f"Union class representing COBOL REDEFINES for {redefines_group.base_field}.",
            "",
            "This class provides type-safe access to different interpretations of the same memory area.",
            f"Total memory size: {redefines_group.memory_layout.total_length} bytes",
            "",
            "Available interpretations:"
        ]
        
        for field in redefines_group.redefined_fields:
            lines.append(f" - {field.name}: {field.data_type.value} ({field.length} bytes)")
        
        lines.extend([
            "",
            "@generated CobolRedefinesConverter",
            f"@cobol.source {redefines_group.base_field}"
        ])
        
        return "\n * ".join(lines)
    
    def _add_raw_data_field(self, union_class: JavaClass, redefines_group: RedefinesGroup):
        """Add raw data field to store the actual bytes"""
        raw_data_field = JavaField(
            name="rawData",
            java_type="byte[]",
            access_modifier=JavaAccessModifier.PRIVATE,
            is_final=True,
            javadoc="Raw byte data representing the COBOL memory area",
            cobol_source=redefines_group.base_field,
            cobol_length=redefines_group.memory_layout.total_length
        )
        
        union_class.fields.append(raw_data_field)
    
    def _add_discriminator_field(self, union_class: JavaClass):
        """Add discriminator field for type tracking"""
        discriminator_field = JavaField(
            name="activeType",
            java_type="String",
            access_modifier=JavaAccessModifier.PRIVATE,
            javadoc="Tracks which interpretation is currently active"
        )
        
        union_class.fields.append(discriminator_field)
    
    def _add_interpretation_methods(self, union_class: JavaClass, redefined_field: RedefinedField,
                                 validation_strategy: ValidationStrategy):
        """Add getter and setter methods for field interpretation"""
        java_type = self.type_converter.convert_cobol_field_to_java_type(redefined_field)
        method_name_base = self._to_camel_case(redefined_field.name)
        
        # Getter method
        getter = self._create_getter_method(redefined_field, java_type, method_name_base, validation_strategy)
        union_class.methods.append(getter)
        
        # Setter method
        setter = self._create_setter_method(redefined_field, java_type, method_name_base, validation_strategy)
        union_class.methods.append(setter)
        
        # Type check method
        type_checker = self._create_type_checker_method(redefined_field, method_name_base)
        union_class.methods.append(type_checker)
    
    def _create_getter_method(self, redefined_field: RedefinedField, java_type: str,
                            method_name_base: str, validation_strategy: ValidationStrategy) -> JavaMethod:
        """Create getter method for field interpretation"""
        getter = JavaMethod(
            name=f"get{method_name_base.capitalize()}",
            return_type=java_type,
            javadoc=f"Get {redefined_field.name} interpretation of the data",
            cobol_source=redefined_field.name
        )
        
        # Add validation annotation if needed
        if validation_strategy != ValidationStrategy.NONE:
            getter.annotations.append("@Nullable")
        
        # Method body
        body_lines = []
        
        # Add validation if required
        if validation_strategy == ValidationStrategy.RUNTIME_CHECK:
            body_lines.extend([
                "if (!isValidFor" + method_name_base.capitalize() + "()) {",
                "    throw new IllegalStateException(\"Data is not valid for " + redefined_field.name + " interpretation\");",
                "}"
            ])
        elif validation_strategy == ValidationStrategy.DISCRIMINATOR:
            body_lines.extend([
                "if (activeType != null && !activeType.equals(\"" + redefined_field.name + "\")) {",
                "    throw new IllegalStateException(\"Active type is \" + activeType + \", not " + redefined_field.name + "\");",
                "}"
            ])
        elif validation_strategy == ValidationStrategy.BOUNDS_CHECK:
            body_lines.extend([
                "if (rawData.length < " + str(redefined_field.offset + redefined_field.length) + ") {",
                "    throw new IllegalStateException(\"Insufficient data for " + redefined_field.name + " interpretation\");",
                "}"
            ])
        
        # Add conversion logic
        conversion_code = self._generate_conversion_code(redefined_field, java_type, "rawData", "get")
        body_lines.extend(conversion_code)
        
        getter.body = body_lines
        return getter
    
    def _create_setter_method(self, redefined_field: RedefinedField, java_type: str,
                            method_name_base: str, validation_strategy: ValidationStrategy) -> JavaMethod:
        """Create setter method for field interpretation"""
        setter = JavaMethod(
            name=f"set{method_name_base.capitalize()}",
            return_type="void",
            parameters=[("value", java_type)],
            javadoc=f"Set {redefined_field.name} interpretation of the data",
            cobol_source=redefined_field.name
        )
        
        # Method body
        body_lines = []
        
        # Add null check
        if not java_type in ["int", "long", "double", "float", "boolean", "byte", "short", "char"]:
            body_lines.extend([
                "if (value == null) {",
                "    throw new IllegalArgumentException(\"Value cannot be null\");",
                "}"
            ])
        
        # Add conversion logic
        conversion_code = self._generate_conversion_code(redefined_field, java_type, "value", "set")
        body_lines.extend(conversion_code)
        
        # Update discriminator if using discriminator strategy
        if validation_strategy == ValidationStrategy.DISCRIMINATOR:
            body_lines.append("this.activeType = \"" + redefined_field.name + "\";")
        
        setter.body = body_lines
        return setter
    
    def _create_type_checker_method(self, redefined_field: RedefinedField, method_name_base: str) -> JavaMethod:
        """Create type checker method"""
        checker = JavaMethod(
            name=f"isValidFor{method_name_base.capitalize()}",
            return_type="boolean",
            javadoc=f"Check if current data is valid for {redefined_field.name} interpretation"
        )
        
        # Simple validation logic - can be enhanced
        body_lines = [
            "// Basic validation - check if we have enough data",
            f"if (rawData.length < {redefined_field.offset + redefined_field.length}) {{",
            "    return false;",
            "}",
            "",
            "// Additional validation logic can be added here",
            "// For now, assume data is valid if we have enough bytes",
            "return true;"
        ]
        
        checker.body = body_lines
        return checker
    
    def _generate_conversion_code(self, redefined_field: RedefinedField, java_type: str,
                                source_var: str, operation: str) -> List[str]:
        """Generate conversion code between byte array and Java type"""
        lines = []
        offset = redefined_field.offset
        length = redefined_field.length
        
        if operation == "get":
            # Convert from byte array to Java type
            if java_type == "String":
                lines.extend([
                    f"byte[] fieldBytes = Arrays.copyOfRange({source_var}, {offset}, {offset + length});",
                    "return new String(fieldBytes, StandardCharsets.UTF_8).trim();"
                ])
            elif java_type in ["int", "Integer"]:
                lines.extend([
                    f"byte[] fieldBytes = Arrays.copyOfRange({source_var}, {offset}, {offset + length});",
                    "return ByteBuffer.wrap(fieldBytes).getInt();"
                ])
            elif java_type in ["long", "Long"]:
                lines.extend([
                    f"byte[] fieldBytes = Arrays.copyOfRange({source_var}, {offset}, {offset + length});",
                    "return ByteBuffer.wrap(fieldBytes).getLong();"
                ])
            elif java_type == "BigDecimal":
                lines.extend([
                    f"byte[] fieldBytes = Arrays.copyOfRange({source_var}, {offset}, {offset + length});",
                    "// Convert packed decimal or zoned decimal to BigDecimal",
                    "return CobolDataConverter.bytesToBigDecimal(fieldBytes, \"" + (redefined_field.pic or "") + "\");"
                ])
            elif java_type in ["double", "Double"]:
                lines.extend([
                    f"byte[] fieldBytes = Arrays.copyOfRange({source_var}, {offset}, {offset + length});",
                    "return ByteBuffer.wrap(fieldBytes).getDouble();"
                ])
            elif java_type == "char":
                lines.extend([
                    f"if ({source_var}.length > {offset}) {{",
                    f"    return (char) {source_var}[{offset}];",
                    "}",
                    "return '\\0';"
                ])
            else:
                lines.extend([
                    f"// Generic object conversion for type: {java_type}",
                    f"byte[] fieldBytes = Arrays.copyOfRange({source_var}, {offset}, {offset + length});",
                    f"return CobolDataConverter.bytesToObject(fieldBytes, {java_type}.class);"
                ])
        
        else:  # operation == "set"
            # Convert from Java type to byte array
            if java_type == "String":
                lines.extend([
                    f"byte[] valueBytes = {source_var}.getBytes(StandardCharsets.UTF_8);",
                    f"byte[] paddedBytes = Arrays.copyOf(valueBytes, {length});",
                    f"// Pad with spaces if necessary",
                    f"for (int i = valueBytes.length; i < {length}; i++) {{",
                    "    paddedBytes[i] = (byte) ' ';",
                    "}",
                    f"System.arraycopy(paddedBytes, 0, rawData, {offset}, {length});"
                ])
            elif java_type in ["int", "Integer"]:
                lines.extend([
                    f"byte[] valueBytes = ByteBuffer.allocate({length}).putInt({source_var}).array();",
                    f"System.arraycopy(valueBytes, 0, rawData, {offset}, {length});"
                ])
            elif java_type in ["long", "Long"]:
                lines.extend([
                    f"byte[] valueBytes = ByteBuffer.allocate({length}).putLong({source_var}).array();",
                    f"System.arraycopy(valueBytes, 0, rawData, {offset}, {length});"
                ])
            elif java_type == "BigDecimal":
                lines.extend([
                    f"byte[] valueBytes = CobolDataConverter.bigDecimalToBytes({source_var}, {length}, \"" + (redefined_field.pic or "") + "\");",
                    f"System.arraycopy(valueBytes, 0, rawData, {offset}, {length});"
                ])
            elif java_type in ["double", "Double"]:
                lines.extend([
                    f"byte[] valueBytes = ByteBuffer.allocate({length}).putDouble({source_var}).array();",
                    f"System.arraycopy(valueBytes, 0, rawData, {offset}, {length});"
                ])
            elif java_type == "char":
                lines.extend([
                    f"rawData[{offset}] = (byte) {source_var};"
                ])
            else:
                lines.extend([
                    f"// Generic object conversion for type: {java_type}",
                    f"byte[] valueBytes = CobolDataConverter.objectToBytes({source_var}, {length});",
                    f"System.arraycopy(valueBytes, 0, rawData, {offset}, {length});"
                ])
        
        return lines
    
    def _add_constructors(self, union_class: JavaClass, redefines_group: RedefinesGroup,
                        validation_strategy: ValidationStrategy):
        """Add constructors to the union class"""
        # Default constructor
        default_constructor = JavaMethod(
            name=union_class.class_name,
            return_type="",  # Constructor has no return type
            javadoc="Create new union with zero-initialized data"
        )
        
        default_constructor.body = [
            f"this.rawData = new byte[{redefines_group.memory_layout.total_length}];"
        ]
        
        if validation_strategy == ValidationStrategy.DISCRIMINATOR:
            default_constructor.body.append("this.activeType = null;")
        
        union_class.constructors.append(default_constructor)
        
        # Constructor with byte array
        byte_constructor = JavaMethod(
            name=union_class.class_name,
            return_type="",
            parameters=[("data", "byte[]")],
            javadoc="Create new union with provided byte data"
        )
        
        byte_constructor.body = [
            "if (data == null) {",
            "    throw new IllegalArgumentException(\"Data cannot be null\");",
            "}",
            f"if (data.length != {redefines_group.memory_layout.total_length}) {{",
            f"    throw new IllegalArgumentException(\"Data length must be {redefines_group.memory_layout.total_length} bytes\");",
            "}",
            "this.rawData = Arrays.copyOf(data, data.length);"
        ]
        
        if validation_strategy == ValidationStrategy.DISCRIMINATOR:
            byte_constructor.body.append("this.activeType = null;")
        
        union_class.constructors.append(byte_constructor)
    
    def _add_utility_methods(self, union_class: JavaClass, redefines_group: RedefinesGroup,
                           validation_strategy: ValidationStrategy):
        """Add utility methods to the union class"""
        # getRawData method
        get_raw_data = JavaMethod(
            name="getRawData",
            return_type="byte[]",
            javadoc="Get a copy of the raw byte data"
        )
        get_raw_data.body = ["return Arrays.copyOf(rawData, rawData.length);"]
        union_class.methods.append(get_raw_data)
        
        # setRawData method
        set_raw_data = JavaMethod(
            name="setRawData",
            return_type="void",
            parameters=[("data", "byte[]")],
            javadoc="Set the raw byte data"
        )
        set_raw_data.body = [
            "if (data == null) {",
            "    throw new IllegalArgumentException(\"Data cannot be null\");",
            "}",
            f"if (data.length != {redefines_group.memory_layout.total_length}) {{",
            f"    throw new IllegalArgumentException(\"Data length must be {redefines_group.memory_layout.total_length} bytes\");",
            "}",
            "this.rawData = Arrays.copyOf(data, data.length);"
        ]
        
        if validation_strategy == ValidationStrategy.DISCRIMINATOR:
            set_raw_data.body.append("this.activeType = null;")
        
        union_class.methods.append(set_raw_data)
        
        # toString method
        to_string = JavaMethod(
            name="toString",
            return_type="String",
            annotations=["@Override"],
            javadoc="String representation of the union"
        )
        to_string.body = [
            "StringBuilder sb = new StringBuilder();",
            f"sb.append(\"{union_class.class_name}{{\");",
            "sb.append(\"rawData=\").append(Arrays.toString(rawData));"
        ]
        
        if validation_strategy == ValidationStrategy.DISCRIMINATOR:
            to_string.body.append("sb.append(\", activeType=\").append(activeType);")
        
        to_string.body.extend([
            "sb.append('}');",
            "return sb.toString();"
        ])
        
        union_class.methods.append(to_string)
        
        # equals method
        equals_method = JavaMethod(
            name="equals",
            return_type="boolean",
            parameters=[("obj", "Object")],
            annotations=["@Override"],
            javadoc="Check equality with another object"
        )
        equals_method.body = [
            "if (this == obj) return true;",
            "if (obj == null || getClass() != obj.getClass()) return false;",
            f"{union_class.class_name} that = ({union_class.class_name}) obj;",
            "return Arrays.equals(rawData, that.rawData);"
        ]
        
        union_class.methods.append(equals_method)
        
        # hashCode method
        hash_code = JavaMethod(
            name="hashCode",
            return_type="int",
            annotations=["@Override"],
            javadoc="Generate hash code"
        )
        hash_code.body = ["return Arrays.hashCode(rawData);"]
        union_class.methods.append(hash_code)
    
    def _add_validation_methods(self, union_class: JavaClass, redefines_group: RedefinesGroup,
                              validation_strategy: ValidationStrategy):
        """Add validation methods based on strategy"""
        if validation_strategy == ValidationStrategy.DISCRIMINATOR:
            # getActiveType method
            get_active_type = JavaMethod(
                name="getActiveType",
                return_type="String",
                javadoc="Get the currently active type"
            )
            get_active_type.body = ["return activeType;"]
            union_class.methods.append(get_active_type)
            
            # clearActiveType method
            clear_active_type = JavaMethod(
                name="clearActiveType",
                return_type="void",
                javadoc="Clear the active type"
            )
            clear_active_type.body = ["this.activeType = null;"]
            union_class.methods.append(clear_active_type)
    
    def _to_camel_case(self, cobol_name: str) -> str:
        """Convert COBOL field name to camelCase"""
        parts = cobol_name.lower().split('-')
        return parts[0] + ''.join(word.capitalize() for word in parts[1:])


class JavaCodeRenderer:
    """Renders Java classes to source code"""
    
    def __init__(self, indent_size: int = 4):
        self.indent_size = indent_size
    
    def render_class(self, java_class: JavaClass) -> str:
        """
        Render Java class to source code.
        
        Args:
            java_class: Java class to render
            
        Returns:
            Java source code string
        """
        lines = []
        
        # Package declaration
        if java_class.package_name:
            lines.append(f"package {java_class.package_name};")
            lines.append("")
        
        # Imports
        imports = self._generate_imports(java_class)
        if imports:
            lines.extend(imports)
            lines.append("")
        
        # Class Javadoc
        if java_class.javadoc:
            lines.extend(self._render_javadoc(java_class.javadoc))
        
        # Class annotations
        for annotation in java_class.class_annotations:
            lines.append(annotation)
        
        # Class declaration
        class_decl = self._render_class_declaration(java_class)
        lines.append(class_decl)
        lines.append("{")
        
        # Fields
        if java_class.fields:
            lines.append("")
            for field in java_class.fields:
                field_lines = self._render_field(field)
                lines.extend([self._indent(line) for line in field_lines])
                lines.append("")
        
        # Constructors
        if java_class.constructors:
            for constructor in java_class.constructors:
                constructor_lines = self._render_method(constructor, is_constructor=True)
                lines.extend([self._indent(line) for line in constructor_lines])
                lines.append("")
        
        # Methods
        if java_class.methods:
            for method in java_class.methods:
                method_lines = self._render_method(method)
                lines.extend([self._indent(line) for line in method_lines])
                lines.append("")
        
        # Inner classes
        if java_class.inner_classes:
            for inner_class in java_class.inner_classes:
                inner_lines = self.render_class(inner_class).split('\n')
                # Remove package declaration from inner class
                if inner_lines[0].startswith("package"):
                    inner_lines = inner_lines[2:]  # Remove package and empty line
                lines.extend([self._indent(line) for line in inner_lines])
                lines.append("")
        
        lines.append("}")
        
        return '\n'.join(lines)
    
    def _generate_imports(self, java_class: JavaClass) -> List[str]:
        """Generate import statements"""
        imports = set()
        
        # Standard imports that are commonly needed
        imports.add("import java.util.Arrays;")
        imports.add("import java.nio.ByteBuffer;")
        imports.add("import java.nio.charset.StandardCharsets;")
        imports.add("import java.math.BigDecimal;")
        imports.add("import java.time.LocalDate;")
        imports.add("import java.time.LocalTime;")
        imports.add("import javax.annotation.Generated;")
        imports.add("import javax.annotation.Nullable;")
        
        return sorted(list(imports))
    
    def _render_class_declaration(self, java_class: JavaClass) -> str:
        """Render class declaration line"""
        parts = []
        
        # Access modifier
        parts.append(java_class.access_modifier.value)
        
        # Class modifiers
        if java_class.is_final:
            parts.append("final")
        if java_class.is_abstract:
            parts.append("abstract")
        
        # Class keyword and name
        parts.extend(["class", java_class.class_name])
        
        # Extends clause
        if java_class.extends_class:
            parts.extend(["extends", java_class.extends_class])
        
        # Implements clause
        if java_class.implements_interfaces:
            parts.append("implements")
            parts.append(", ".join(java_class.implements_interfaces))
        
        return " ".join(parts)
    
    def _render_field(self, field: JavaField) -> List[str]:
        """Render field declaration"""
        lines = []
        
        # Field Javadoc
        if field.javadoc:
            lines.extend(self._render_javadoc(field.javadoc, indent_level=0))
        
        # Field annotations
        for annotation in field.annotations:
            lines.append(annotation)
        
        # Field declaration
        parts = []
        
        # Access modifier
        if field.access_modifier != JavaAccessModifier.PACKAGE:
            parts.append(field.access_modifier.value)
        
        # Field modifiers
        if field.is_static:
            parts.append("static")
        if field.is_final:
            parts.append("final")
        
        # Type and name
        parts.extend([field.java_type, field.name])
        
        # Initial value
        if field.initial_value:
            parts.extend(["=", field.initial_value])
        
        lines.append(" ".join(parts) + ";")
        
        return lines
    
    def _render_method(self, method: JavaMethod, is_constructor: bool = False) -> List[str]:
        """Render method declaration and body"""
        lines = []
        
        # Method Javadoc
        if method.javadoc:
            lines.extend(self._render_javadoc(method.javadoc, indent_level=0))
        
        # Method annotations
        for annotation in method.annotations:
            lines.append(annotation)
        
        # Method signature
        signature_parts = []
        
        # Access modifier
        if method.access_modifier != JavaAccessModifier.PACKAGE:
            signature_parts.append(method.access_modifier.value)
        
        # Method modifiers
        if method.is_static:
            signature_parts.append("static")
        if method.is_final:
            signature_parts.append("final")
        if method.is_abstract:
            signature_parts.append("abstract")
        
        # Return type (not for constructors)
        if not is_constructor:
            signature_parts.append(method.return_type)
        
        # Method name
        signature_parts.append(method.name)
        
        # Parameters
        param_strings = []
        for param_name, param_type in method.parameters:
            param_strings.append(f"{param_type} {param_name}")
        
        signature = " ".join(signature_parts) + "(" + ", ".join(param_strings) + ")"
        
        # Throws clause
        if method.throws_exceptions:
            signature += " throws " + ", ".join(method.throws_exceptions)
        
        lines.append(signature)
        
        # Method body
        if method.is_abstract:
            lines[-1] += ";"
        else:
            lines[-1] += " {"
            
            # Method body lines
            for body_line in method.body:
                lines.append(self._indent(body_line))
            
            lines.append("}")
        
        return lines
    
    def _render_javadoc(self, javadoc: str, indent_level: int = 0) -> List[str]:
        """Render Javadoc comment"""
        lines = ["/**"]
        
        for line in javadoc.split('\n'):
            if line.strip():
                lines.append(f" * {line}")
            else:
                lines.append(" *")
        
        lines.append(" */")
        
        if indent_level > 0:
            return [self._indent(line, indent_level) for line in lines]
        
        return lines
    
    def _indent(self, line: str, level: int = 1) -> str:
        """Add indentation to line"""
        if not line.strip():
            return ""
        return " " * (self.indent_size * level) + line


class RedefinesCodeGenerator:
    """Main code generator for REDEFINES constructs"""
    
    def __init__(self):
        self.union_generator = UnionClassGenerator()
        self.code_renderer = JavaCodeRenderer()
        self.generated_files: Dict[str, str] = {}
    
    def generate_code_for_redefines_ir(self, redefines_ir: RedefinesIR,
                                     validation_strategy: ValidationStrategy = ValidationStrategy.RUNTIME_CHECK) -> Dict[str, str]:
        """
        Generate Java code for REDEFINES IR.
        
        Args:
            redefines_ir: REDEFINES IR from COBOL program
            validation_strategy: Validation strategy to use
            
        Returns:
            Dictionary mapping file names to Java source code
        """
        logger.info(f"Generating Java code for {len(redefines_ir.union_groups)} REDEFINES groups")
        
        self.generated_files.clear()
        
        # Generate union classes for each REDEFINES group
        for redefines_group in redefines_ir.union_groups:
            try:
                union_class = self.union_generator.generate_union_class(redefines_group, validation_strategy)
                java_code = self.code_renderer.render_class(union_class)
                
                file_name = f"{union_class.class_name}.java"
                self.generated_files[file_name] = java_code
                
                logger.info(f"Generated union class: {union_class.class_name}")
                
            except Exception as e:
                logger.error(f"Error generating code for REDEFINES group {redefines_group.base_field}: {str(e)}")
        
        # Generate utility classes if needed
        if redefines_ir.union_groups:
            self._generate_utility_classes()
        
        logger.info(f"Generated {len(self.generated_files)} Java files for REDEFINES")
        return self.generated_files.copy()
    
    def _generate_utility_classes(self):
        """Generate utility classes for COBOL data conversion"""
        # Generate CobolDataConverter utility class
        converter_class = self._create_cobol_data_converter_class()
        converter_code = self.code_renderer.render_class(converter_class)
        self.generated_files["CobolDataConverter.java"] = converter_code
    
    def _create_cobol_data_converter_class(self) -> JavaClass:
        """Create CobolDataConverter utility class"""
        converter_class = JavaClass(
            class_name="CobolDataConverter",
            package_name="com.cobol.conversion.utils"
        )
        
        converter_class.javadoc = "Utility class for converting between COBOL data formats and Java types"
        converter_class.class_annotations.append("@Generated(\"CobolRedefinesConverter\")")
        
        # Add utility methods
        self._add_bytes_to_big_decimal_method(converter_class)
        self._add_big_decimal_to_bytes_method(converter_class)
        self._add_generic_conversion_methods(converter_class)
        
        return converter_class
    
    def _add_bytes_to_big_decimal_method(self, converter_class: JavaClass):
        """Add bytesToBigDecimal method"""
        method = JavaMethod(
            name="bytesToBigDecimal",
            return_type="BigDecimal",
            parameters=[("bytes", "byte[]"), ("picClause", "String")],
            is_static=True,
            javadoc="Convert COBOL numeric bytes to BigDecimal"
        )
        
        method.body = [
            "// This is a simplified implementation",
            "// In a real implementation, you would parse the PIC clause",
            "// and handle packed decimal, zoned decimal, etc.",
            "",
            "if (bytes == null || bytes.length == 0) {",
            "    return BigDecimal.ZERO;",
            "}",
            "",
            "// For now, treat as string representation",
            "String numStr = new String(bytes, StandardCharsets.UTF_8).trim();",
            "try {",
            "    return new BigDecimal(numStr);",
            "} catch (NumberFormatException e) {",
            "    // Handle packed decimal or other formats here",
            "    return BigDecimal.ZERO;",
            "}"
        ]
        
        converter_class.methods.append(method)
    
    def _add_big_decimal_to_bytes_method(self, converter_class: JavaClass):
        """Add bigDecimalToBytes method"""
        method = JavaMethod(
            name="bigDecimalToBytes",
            return_type="byte[]",
            parameters=[("value", "BigDecimal"), ("length", "int"), ("picClause", "String")],
            is_static=True,
            javadoc="Convert BigDecimal to COBOL numeric bytes"
        )
        
        method.body = [
            "// This is a simplified implementation",
            "// In a real implementation, you would format according to PIC clause",
            "",
            "if (value == null) {",
            "    return new byte[length];",
            "}",
            "",
            "String numStr = value.toPlainString();",
            "byte[] strBytes = numStr.getBytes(StandardCharsets.UTF_8);",
            "",
            "// Pad or truncate to required length",
            "byte[] result = new byte[length];",
            "int copyLen = Math.min(strBytes.length, length);",
            "System.arraycopy(strBytes, 0, result, 0, copyLen);",
            "",
            "// Pad with zeros if necessary",
            "for (int i = copyLen; i < length; i++) {",
            "    result[i] = (byte) '0';",
            "}",
            "",
            "return result;"
        ]
        
        converter_class.methods.append(method)
    
    def _add_generic_conversion_methods(self, converter_class: JavaClass):
        """Add generic conversion methods"""
        # bytesToObject method
        bytes_to_object = JavaMethod(
            name="bytesToObject",
            return_type="Object",
            parameters=[("bytes", "byte[]"), ("targetClass", "Class<?>")],
            is_static=True,
            javadoc="Convert bytes to object of specified class"
        )
        
        bytes_to_object.body = [
            "// Generic conversion - implement based on target class",
            "if (targetClass == String.class) {",
            "    return new String(bytes, StandardCharsets.UTF_8).trim();",
            "} else if (targetClass == BigDecimal.class) {",
            "    return bytesToBigDecimal(bytes, \"\");",
            "} else {",
            "    throw new UnsupportedOperationException(\"Conversion to \" + targetClass + \" not implemented\");",
            "}"
        ]
        
        converter_class.methods.append(bytes_to_object)
        
        # objectToBytes method
        object_to_bytes = JavaMethod(
            name="objectToBytes",
            return_type="byte[]",
            parameters=[("value", "Object"), ("length", "int")],
            is_static=True,
            javadoc="Convert object to bytes with specified length"
        )
        
        object_to_bytes.body = [
            "// Generic conversion - implement based on object type",
            "if (value instanceof String) {",
            "    byte[] strBytes = ((String) value).getBytes(StandardCharsets.UTF_8);",
            "    byte[] result = new byte[length];",
            "    int copyLen = Math.min(strBytes.length, length);",
            "    System.arraycopy(strBytes, 0, result, 0, copyLen);",
            "    // Pad with spaces",
            "    for (int i = copyLen; i < length; i++) {",
            "        result[i] = (byte) ' ';",
            "    }",
            "    return result;",
            "} else if (value instanceof BigDecimal) {",
            "    return bigDecimalToBytes((BigDecimal) value, length, \"\");",
            "} else {",
            "    throw new UnsupportedOperationException(\"Conversion from \" + value.getClass() + \" not implemented\");",
            "}"
        ]
        
        converter_class.methods.append(object_to_bytes)


# =============================================================================
# UTILITY FUNCTIONS
# =============================================================================

def generate_redefines_java_code(redefines_ir: RedefinesIR,
                               validation_strategy: ValidationStrategy = ValidationStrategy.RUNTIME_CHECK) -> Dict[str, str]:
    """
    Convenience function to generate Java code for REDEFINES.
    
    Args:
        redefines_ir: REDEFINES IR from COBOL program
        validation_strategy: Validation strategy to use
        
    Returns:
        Dictionary mapping file names to Java source code
    """
    generator = RedefinesCodeGenerator()
    return generator.generate_code_for_redefines_ir(redefines_ir, validation_strategy)


def generate_union_class_for_group(redefines_group: RedefinesGroup,
                                 validation_strategy: ValidationStrategy = ValidationStrategy.RUNTIME_CHECK) -> str:
    """
    Convenience function to generate single union class.
    
    Args:
        redefines_group: Single REDEFINES group
        validation_strategy: Validation strategy to use
        
    Returns:
        Java source code for the union class
    """
    generator = UnionClassGenerator()
    renderer = JavaCodeRenderer()
    
    union_class = generator.generate_union_class(redefines_group, validation_strategy)
    return renderer.render_class(union_class)