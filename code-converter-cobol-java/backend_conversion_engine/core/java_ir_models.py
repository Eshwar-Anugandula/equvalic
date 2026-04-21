"""
Java Intermediate Representation (IR) Data Models

Parallel structure to COBOL IR for consistency.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional
from core.java_syntax_validator import validate_java_file


class JavaIRFieldType(str, Enum):
    """Java field types - parallel to COBOL IRFieldType"""
    STRING = "STRING"
    DECIMAL = "DECIMAL"  # BigDecimal
    INTEGER = "INTEGER"  # int, Integer, long, Long
    BOOLEAN = "BOOLEAN"
    DATE = "DATE"  # LocalDate, Date
    TIME = "TIME"  # LocalTime
    DATETIME = "DATETIME"  # LocalDateTime, ZonedDateTime
    BINARY = "BINARY"  # byte[], ByteBuffer
    OBJECT = "OBJECT"  # Custom classes
    COLLECTION = "COLLECTION"  # List, Set, Map
    UNKNOWN = "UNKNOWN"


@dataclass
class JavaIRField:
    """Represents a Java field/variable - parallel to COBOL IRField"""
    
    name: str
    type: str  # Java type name (e.g., "String", "int", "BigDecimal")
    ir_type: JavaIRFieldType  # Normalized type
    modifiers: List[str] = field(default_factory=list)  # public, private, static, final, etc.
    annotations: List[str] = field(default_factory=list)  # @Entity, @Autowired, etc.
    is_array: bool = False
    array_dimensions: int = 0
    generic_types: List[str] = field(default_factory=list)  # For List<String>, Map<String, Integer>
    initial_value: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class JavaIRParameter:
    """Represents a method parameter"""
    
    name: str
    type: str  # Java type name
    ir_type: JavaIRFieldType
    annotations: List[str] = field(default_factory=list)  # @RequestBody, @PathVariable, etc.
    is_final: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class JavaIRStatement:
    """Represents a Java statement - parallel to COBOL IRStatement"""
    
    stype: str  # IF, FOR, WHILE, RETURN, ASSIGNMENT, METHOD_CALL, etc.
    data: Dict[str, Any] = field(default_factory=dict)  # Statement-specific data
    line_number: Optional[int] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class JavaIRMethod:
    """Represents a Java method - parallel to COBOL IRParagraph"""
    
    name: str
    return_type: str  # Java return type
    return_ir_type: JavaIRFieldType
    parameters: List[JavaIRParameter] = field(default_factory=list)
    modifiers: List[str] = field(default_factory=list)  # public, private, static, etc.
    annotations: List[str] = field(default_factory=list)  # @GetMapping, @Transactional, etc.
    statements: List[JavaIRStatement] = field(default_factory=list)
    exceptions: List[str] = field(default_factory=list)  # throws clauses
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class JavaIRClass:
    """Represents a Java class - parallel to COBOL IRRecord"""
    
    name: str
    package: str
    fields: List[JavaIRField] = field(default_factory=list)
    methods: List[JavaIRMethod] = field(default_factory=list)
    modifiers: List[str] = field(default_factory=list)  # public, abstract, final, etc.
    annotations: List[str] = field(default_factory=list)  # @Entity, @Service, @RestController, etc.
    superclass: Optional[str] = None
    interfaces: List[str] = field(default_factory=list)
    inner_classes: List['JavaIRClass'] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class JavaIRControlFlow:
    """Represents Java control flow - parallel to COBOL IRControlFlow"""
    
    entry_point: Optional[str]  # main method or @PostConstruct method
    methods: List[JavaIRMethod] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class JavaIRProgram:
    """Top-level Java IR - parallel to COBOL IRProgram"""
    
    program_name: str  # Main class name
    package: str
    data_model: Dict[str, List[JavaIRClass]] = field(default_factory=lambda: {"classes": []})
    control_flow: JavaIRControlFlow = field(default_factory=lambda: JavaIRControlFlow(entry_point=None))
    imports: List[str] = field(default_factory=list)  # import statements
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class JavaDependencyGraph:
    """Java dependency graph - parallel to COBOL DependencyGraph"""
    
    classes: List[str] = field(default_factory=list)  # All class names
    packages: List[str] = field(default_factory=list)  # All packages
    calls: Dict[str, List[str]] = field(default_factory=dict)  # class -> [called methods]
    dependencies: Dict[str, List[str]] = field(default_factory=dict)  # class -> [imported classes]
    inheritance: Dict[str, List[str]] = field(default_factory=dict)  # class -> [superclass, interfaces]
    metadata: Dict[str, Any] = field(default_factory=dict)

