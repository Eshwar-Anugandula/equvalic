"""
Shared IR (Intermediate Representation) Model V2

Canonical superset of IR model classes used by both the Analysis Engine
and the Conversion Engine. This module is the single source of truth
for all IR dataclasses.

Addresses 4 key improvements:
1. Structured data model with hierarchical records and complete file descriptors
2. Proper MOVE statement extraction with source/target tracking
3. Structured PERFORM statements (not duplicated)
4. Expression trees instead of raw AST

This is a complete rewrite of the IR model for better COBOL representation.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Union


# =============================================================================
# IMPROVED DATA MODEL (Issue #1 Fix)
# =============================================================================

class IRFieldType(str, Enum):
    """Field data types"""
    STRING = "STRING"
    ALPHANUMERIC = "ALPHANUMERIC"      # PIC X — alias for STRING in COBOL context
    NUMERIC = "NUMERIC"                # PIC 9 — generic numeric
    DECIMAL = "DECIMAL"
    INTEGER = "INTEGER"
    BOOLEAN = "BOOLEAN"
    DATE = "DATE"
    TIME = "TIME"
    DATETIME = "DATETIME"
    BINARY = "BINARY"
    PACKED_DECIMAL = "PACKED_DECIMAL"  # COMP-3
    BINARY_SIGNED = "BINARY_SIGNED"    # COMP
    FLOAT = "FLOAT"                    # COMP-1
    DOUBLE = "DOUBLE"                  # COMP-2
    UNKNOWN = "UNKNOWN"


@dataclass
class IRField:
    """Elementary data item (lowest level field)"""
    name: str
    type: IRFieldType
    level: int
    
    # Size information
    length: Optional[int] = None
    precision: Optional[int] = None
    scale: Optional[int] = None
    
    # COBOL-specific
    pic: Optional[str] = None
    usage: Optional[str] = None
    is_signed: bool = False
    
    # Relationships
    parent: Optional[str] = None  # Parent group name
    
    # Special clauses
    value: Optional[Any] = None  # VALUE IS
    redefines: Optional[str] = None  # REDEFINES
    
    # Array support
    occurs: Optional[int] = None
    occurs_depending: Optional[str] = None  # OCCURS DEPENDING ON
    
    # Index info
    indexed_by: List[str] = field(default_factory=list)
    
    metadata: Dict[str, Any] = field(default_factory=dict)

    # Semantic hints for conversion (money, date, …) — optional IR extension
    semantic_tags: List[str] = field(default_factory=list)

    # === Type Resolution (Req 1) ===
    java_type: str = ""                              # Resolved Java type name
    java_precision: Optional[int] = None             # BigDecimal total digits
    java_scale: Optional[int] = None                 # BigDecimal decimal digits
    rounding_mode: Optional[str] = None              # Java RoundingMode enum name
    resolution_source: str = ""                      # How type was resolved
    resolution_confidence: float = 0.0               # 0.0-1.0 confidence

    # === REDEFINES Overlay (Req 2) ===
    redefines_target: Optional[str] = None           # Name of redefined field
    redefines_interpretations: List[dict] = field(default_factory=list)

    # === OCCURS Array (Req 3) ===
    occurs_max: Optional[int] = None                 # Max array size
    occurs_depending_on: Optional[str] = None        # Controlling field name


@dataclass
class IRFieldGroup:
    """Group item containing sub-fields (non-elementary)"""
    name: str
    level: int
    
    # Hierarchy
    children: List[Union[IRFieldGroup, IRField]] = field(default_factory=list)
    parent: Optional[str] = None
    
    # Special clauses
    redefines: Optional[str] = None
    
    # Array support
    occurs: Optional[int] = None
    occurs_depending: Optional[str] = None
    indexed_by: List[str] = field(default_factory=list)
    
    metadata: Dict[str, Any] = field(default_factory=dict)

    # === REDEFINES Overlay (Req 2) ===
    redefines_target: Optional[str] = None           # Name of redefined field
    redefines_interpretations: List[dict] = field(default_factory=list)

    # === OCCURS Array (Req 3) ===
    occurs_max: Optional[int] = None                 # Max array size
    occurs_depending_on: Optional[str] = None        # Controlling field name


@dataclass
class IRCondition:
    """
    88-level condition name with enhanced metadata and linking capabilities.
    
    Represents a COBOL 88-level condition that tests whether a parent field
    contains specific values. Enhanced to support Java domain class generation
    with boolean fields and explicit getter methods.
    """
    name: str
    parent_field: str  # The field this condition tests
    level: int = 88
    values: List[Any] = field(default_factory=list)  # VALUE IS / VALUES ARE
    value_ranges: List[tuple] = field(default_factory=list)  # THROUGH ranges
    
    # Enhanced metadata for Java generation
    original_cobol_name: Optional[str] = None  # Original COBOL identifier
    java_field_name: Optional[str] = None  # Transformed Java field name
    java_getter_name: Optional[str] = None  # JavaBean getter method name
    parent_field_type: Optional[str] = None  # Type of parent field (e.g., "String")
    parent_record_name: Optional[str] = None  # Name of the record containing parent field
    
    # Condition semantics
    is_negated: bool = False  # For NOT conditions
    condition_expression: Optional[str] = None  # Full condition expression
    
    # Traceability
    line_number: Optional[int] = None
    source_file: Optional[str] = None
    
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def get_parent_field_qualified_name(self) -> str:
        """
        Get the fully qualified name of the parent field.
        
        Returns:
            Qualified name in format 'RecordName.FieldName' or just 'FieldName'
        """
        if self.parent_record_name:
            return f"{self.parent_record_name}.{self.parent_field}"
        return self.parent_field
    
    def get_java_field_name(self) -> str:
        """
        Get the Java field name for this condition.
        Uses cached value or generates from COBOL name.
        
        Returns:
            Java-compatible field name in camelCase
        """
        if self.java_field_name:
            return self.java_field_name
        
        # Generate from COBOL name if not cached
        return self._transform_to_java_identifier(self.name)
    
    def get_java_getter_name(self) -> str:
        """
        Get the JavaBean getter method name for this boolean condition.
        Follows JavaBean convention with 'is' prefix.
        
        Returns:
            Getter method name like 'isConvertFahrenheitToCelsius'
        """
        if self.java_getter_name:
            return self.java_getter_name
        
        # Generate getter name with 'is' prefix
        field_name = self.get_java_field_name()
        # Capitalize first letter for getter
        return f"is{field_name[0].upper()}{field_name[1:]}" if field_name else "isCondition"
    
    def link_to_parent(self, parent_field_name: str, parent_record_name: Optional[str] = None, 
                       parent_field_type: Optional[str] = None) -> None:
        """
        Link this condition to its parent field with full metadata.
        
        Args:
            parent_field_name: Name of the parent field
            parent_record_name: Name of the record containing the parent field
            parent_field_type: Data type of the parent field (e.g., "String", "Integer")
        """
        self.parent_field = parent_field_name
        self.parent_record_name = parent_record_name
        self.parent_field_type = parent_field_type
    
    def set_java_names(self, field_name: str, getter_name: Optional[str] = None) -> None:
        """
        Set the Java field and getter names for this condition.
        
        Args:
            field_name: Java field name in camelCase
            getter_name: Optional explicit getter name (auto-generated if not provided)
        """
        self.java_field_name = field_name
        if getter_name:
            self.java_getter_name = getter_name
        else:
            # Auto-generate getter with 'is' prefix
            self.java_getter_name = f"is{field_name[0].upper()}{field_name[1:]}" if field_name else None
    
    def to_dict(self) -> Dict[str, Any]:
        """
        Serialize condition to dictionary for JSON output.
        Ensures all metadata is properly captured.
        
        Returns:
            Dictionary representation suitable for JSON serialization
        """
        return {
            "name": self.name,
            "original_cobol_name": self.original_cobol_name or self.name,
            "parent_field": self.parent_field,
            "parent_field_qualified": self.get_parent_field_qualified_name(),
            "parent_field_type": self.parent_field_type,
            "parent_record_name": self.parent_record_name,
            "level": self.level,
            "values": self.values,
            "value_ranges": self.value_ranges,
            "is_negated": self.is_negated,
            "condition_expression": self.condition_expression,
            "java_field_name": self.get_java_field_name(),
            "java_getter_name": self.get_java_getter_name(),
            "line_number": self.line_number,
            "source_file": self.source_file,
            "metadata": self.metadata
        }
    
    @staticmethod
    def _transform_to_java_identifier(cobol_name: str) -> str:
        """
        Transform a COBOL identifier to a valid Java identifier in camelCase.
        
        Args:
            cobol_name: COBOL identifier (may contain hyphens, underscores)
            
        Returns:
            Valid Java identifier in camelCase
        """
        if not cobol_name:
            return "condition"
        
        # Remove leading/trailing whitespace
        name = cobol_name.strip()
        
        # Split on hyphens and underscores
        parts = name.replace('-', '_').split('_')
        
        # Convert to camelCase
        if not parts:
            return "condition"
        
        # First part lowercase, rest capitalized
        result = parts[0].lower()
        for part in parts[1:]:
            if part:  # Skip empty parts
                result += part.capitalize()
        
        # Remove any remaining invalid characters
        result = ''.join(c for c in result if c.isalnum())
        
        # Ensure it starts with a letter (prepend 'c' if it starts with a digit or is empty)
        if not result or result[0].isdigit():
            result = 'c' + result if result else "condition"
        
        return result
    
    def __repr__(self) -> str:
        """String representation for debugging."""
        return (f"IRCondition(name='{self.name}', parent_field='{self.parent_field}', "
                f"values={self.values}, java_field='{self.get_java_field_name()}')")


@dataclass
class IRRecord:
    """
    Complete record structure (01-level with hierarchy) with enhanced condition management.
    
    Supports 88-level conditions with proper linking to parent fields and
    serialization for Java domain class generation.
    """
    name: str
    structure: Union[IRFieldGroup, IRField]  # Root of the hierarchy
    section: str  # WORKING-STORAGE, FILE, LINKAGE, etc.
    level: int = 1
    conditions: List[IRCondition] = field(default_factory=list)  # All 88-levels
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def add_condition(self, condition: IRCondition) -> None:
        """
        Add an 88-level condition to this record.
        
        Args:
            condition: The IRCondition to add
        """
        # Set the parent record name if not already set
        if not condition.parent_record_name:
            condition.parent_record_name = self.name
        
        self.conditions.append(condition)
    
    def get_conditions_for_field(self, field_name: str) -> List[IRCondition]:
        """
        Get all 88-level conditions for a specific field in this record.
        
        Args:
            field_name: Name of the parent field
            
        Returns:
            List of conditions for the field
        """
        return [condition for condition in self.conditions 
                if condition.parent_field == field_name]
    
    def get_all_field_names(self) -> List[str]:
        """
        Get all field names in this record structure.
        
        Returns:
            List of all field names (including nested fields)
        """
        return self._extract_field_names(self.structure)
    
    def validate_conditions(self) -> List[str]:
        """
        Validate that all conditions reference valid parent fields in this record.
        
        Returns:
            List of validation error messages (empty if all valid)
        """
        errors = []
        field_names = self.get_all_field_names()
        
        for condition in self.conditions:
            if condition.parent_field not in field_names:
                errors.append(
                    f"Condition '{condition.name}' in record '{self.name}' "
                    f"references non-existent field '{condition.parent_field}'"
                )
        
        return errors
    
    def to_dict(self) -> Dict[str, Any]:
        """
        Serialize record to dictionary with proper condition serialization.
        
        Returns:
            Dictionary representation suitable for JSON serialization
        """
        return {
            "name": self.name,
            "section": self.section,
            "level": self.level,
            "structure": self._structure_to_dict(self.structure),
            "conditions": [condition.to_dict() for condition in self.conditions],
            "field_names": self.get_all_field_names(),
            "metadata": self.metadata
        }
    
    def _extract_field_names(self, structure: Union[IRFieldGroup, IRField]) -> List[str]:
        """
        Recursively extract all field names from the record structure.
        
        Args:
            structure: The structure to extract names from
            
        Returns:
            List of field names
        """
        names = []
        
        if isinstance(structure, IRField):
            names.append(structure.name)
        elif isinstance(structure, IRFieldGroup):
            names.append(structure.name)
            for child in structure.children:
                names.extend(self._extract_field_names(child))
        
        return names
    
    def _structure_to_dict(self, structure: Union[IRFieldGroup, IRField]) -> Dict[str, Any]:
        """
        Convert structure to dictionary for serialization.
        
        Args:
            structure: The structure to convert
            
        Returns:
            Dictionary representation of the structure
        """
        if isinstance(structure, IRField):
            return {
                "type": "field",
                "name": structure.name,
                "field_type": structure.type.value if structure.type else None,
                "level": structure.level,
                "length": structure.length,
                "pic": structure.pic,
                "usage": structure.usage,
                "parent": structure.parent,
                "value": structure.value,
                "redefines": structure.redefines,
                "occurs": structure.occurs,
                "metadata": structure.metadata,
                "java_type": structure.java_type,
                "java_precision": structure.java_precision,
                "java_scale": structure.java_scale,
                "rounding_mode": structure.rounding_mode,
                "resolution_source": structure.resolution_source,
                "resolution_confidence": structure.resolution_confidence,
                "redefines_target": structure.redefines_target,
                "redefines_interpretations": structure.redefines_interpretations,
                "occurs_max": structure.occurs_max,
                "occurs_depending_on": structure.occurs_depending_on,
            }
        elif isinstance(structure, IRFieldGroup):
            return {
                "type": "group",
                "name": structure.name,
                "level": structure.level,
                "parent": structure.parent,
                "children": [self._structure_to_dict(child) for child in structure.children],
                "redefines": structure.redefines,
                "occurs": structure.occurs,
                "metadata": structure.metadata,
                "redefines_target": structure.redefines_target,
                "redefines_interpretations": structure.redefines_interpretations,
                "occurs_max": structure.occurs_max,
                "occurs_depending_on": structure.occurs_depending_on,
            }
        else:
            return {"type": "unknown", "data": str(structure)}


class IRFileRole(str, Enum):
    """File usage role"""
    INPUT = "INPUT"
    OUTPUT = "OUTPUT"
    I_O = "I-O"
    EXTEND = "EXTEND"


class IRFileOrganization(str, Enum):
    """File organization"""
    SEQUENTIAL = "SEQUENTIAL"
    LINE_SEQUENTIAL = "LINE SEQUENTIAL"
    INDEXED = "INDEXED"
    RELATIVE = "RELATIVE"


class IRAccessMode(str, Enum):
    """File access mode"""
    SEQUENTIAL = "SEQUENTIAL"
    RANDOM = "RANDOM"
    DYNAMIC = "DYNAMIC"


@dataclass
class IRFileDescriptor:
    """Complete file descriptor (FD + SELECT)"""
    name: str
    role: IRFileRole
    
    # File organization
    organization: IRFileOrganization
    access_mode: Optional[IRAccessMode] = None
    
    # Record information
    record_name: Optional[str] = None  # FD record name
    record_contains: Optional[int] = None  # RECORD CONTAINS
    record_varying: Optional[tuple] = None  # (min, max) for varying records
    block_contains: Optional[int] = None  # BLOCK CONTAINS
    
    # File properties
    label_records: Optional[str] = None  # STANDARD/OMITTED
    value_of_id: Optional[str] = None
    data_records: List[str] = field(default_factory=list)
    
    # External file mapping
    assign_to: Optional[str] = None  # ASSIGN TO clause
    file_status: Optional[str] = None  # FILE STATUS IS
    
    # Key information (for indexed files)
    record_key: Optional[str] = None
    alternate_keys: List[Dict[str, Any]] = field(default_factory=list)  # {key, duplicates}
    
    metadata: Dict[str, Any] = field(default_factory=dict)


# =============================================================================
# EXPRESSION MODEL (Issue #4 Fix)
# =============================================================================

class IRExpressionType(str, Enum):
    """Expression types"""
    LITERAL = "LITERAL"
    IDENTIFIER = "IDENTIFIER"
    BINARY_OP = "BINARY_OP"
    UNARY_OP = "UNARY_OP"
    FUNCTION_CALL = "FUNCTION_CALL"
    CONDITION_NAME = "CONDITION_NAME"  # 88-level
    SUBSCRIPT = "SUBSCRIPT"  # Array access


@dataclass
class IRExpression:
    """Base expression class"""
    expr_type: IRExpressionType
    data_type: Optional[IRFieldType] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


class IRLiteral(IRExpression):
    """Literal value"""
    
    def __init__(self, value: Any, literal_type: str = "STRING", data_type: Optional[IRFieldType] = None):
        super().__init__(expr_type=IRExpressionType.LITERAL, data_type=data_type)
        self.value = value
        self.literal_type = literal_type


class IRIdentifier(IRExpression):
    """Variable/field reference"""
    
    def __init__(self, name: str, qualifiers: List[str] = None, data_type: Optional[IRFieldType] = None):
        super().__init__(expr_type=IRExpressionType.IDENTIFIER, data_type=data_type)
        self.name = name
        self.qualifiers = qualifiers or []
        self.subscripts = []


class IRBinaryOperation(IRExpression):
    """Binary operation (A + B, X > Y, etc.)"""
    
    def __init__(self, operator: str, left: IRExpression, right: IRExpression):
        super().__init__(expr_type=IRExpressionType.BINARY_OP)
        self.operator = operator
        self.left = left
        self.right = right


class IRUnaryOperation(IRExpression):
    """Unary operation (NOT X, -Y)"""
    
    def __init__(self, operator: str, operand: IRExpression):
        super().__init__(expr_type=IRExpressionType.UNARY_OP)
        self.operator = operator
        self.operand = operand


class IRFunctionCall(IRExpression):
    """Intrinsic function call"""
    
    def __init__(self, function_name: str, arguments: List[IRExpression] = None):
        super().__init__(expr_type=IRExpressionType.FUNCTION_CALL)
        self.function_name = function_name
        self.arguments = arguments or []


class IRConditionName(IRExpression):
    """88-level condition reference"""
    
    def __init__(self, condition_name: str, parent_field: str):
        super().__init__(expr_type=IRExpressionType.CONDITION_NAME, data_type=IRFieldType.BOOLEAN)
        self.condition_name = condition_name
        self.parent_field = parent_field


# =============================================================================
# STATEMENT MODEL (Issues #2 and #3 Fix)
# =============================================================================

class IRStatementType(str, Enum):
    """Statement types"""
    MOVE = "MOVE"
    MOVE_CORRESPONDING = "MOVE_CORRESPONDING"
    COMPUTE = "COMPUTE"
    ADD = "ADD"
    SUBTRACT = "SUBTRACT"
    MULTIPLY = "MULTIPLY"
    DIVIDE = "DIVIDE"
    IF = "IF"
    EVALUATE = "EVALUATE"
    PERFORM = "PERFORM"
    CALL = "CALL"
    DISPLAY = "DISPLAY"
    ACCEPT = "ACCEPT"
    OPEN = "OPEN"
    CLOSE = "CLOSE"
    READ = "READ"
    WRITE = "WRITE"
    REWRITE = "REWRITE"
    DELETE = "DELETE"
    START = "START"
    SEARCH = "SEARCH"
    SET = "SET"
    INITIALIZE = "INITIALIZE"
    INSPECT = "INSPECT"
    STRING = "STRING"
    UNSTRING = "UNSTRING"
    STOP = "STOP"
    EXIT = "EXIT"
    GOBACK = "GOBACK"
    GOTO = "GOTO"
    CONTINUE = "CONTINUE"
    UNKNOWN = "UNKNOWN"
    EXEC_SQL = "EXEC_SQL"
    EXEC_CICS = "EXEC_CICS"


@dataclass
class IRErrorHandler:
    """
    Represents a single COBOL error handler (AT END, INVALID KEY, ON SIZE ERROR, etc.).

    Captures the handler type and the body of statements executed when the
    error condition fires.
    """
    handler_type: str  # "AT_END", "INVALID_KEY", "NOT_AT_END", "NOT_INVALID_KEY", "ON_SIZE_ERROR"
    body: List[IRStatement] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to dictionary for JSON output."""
        return {
            "handler_type": self.handler_type,
            "body": [
                s.metadata if hasattr(s, 'metadata') else {}
                for s in self.body
            ],
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'IRErrorHandler':
        """Create IRErrorHandler from dictionary representation."""
        return cls(
            handler_type=data.get("handler_type", "UNKNOWN"),
            body=[],  # Statements reconstructed by caller if needed
        )


@dataclass
class IRSqlContext:
    """
    SQL context for EXEC SQL blocks.

    Tracks the three independent WHENEVER directives that can be active
    simultaneously in a COBOL program (e.g., WHENEVER NOT FOUND CONTINUE
    and WHENEVER SQLERROR GOTO error-para at the same time).
    """
    whenever_not_found: Optional[str] = None    # e.g., "CONTINUE", "GOTO error-para"
    whenever_sqlerror: Optional[str] = None     # e.g., "CONTINUE", "GOTO error-para"
    whenever_sqlwarning: Optional[str] = None   # e.g., "CONTINUE", "GOTO error-para"
    host_variables: List[str] = field(default_factory=list)
    cursor_name: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to dictionary for JSON output."""
        return {
            "whenever_not_found": self.whenever_not_found,
            "whenever_sqlerror": self.whenever_sqlerror,
            "whenever_sqlwarning": self.whenever_sqlwarning,
            "host_variables": self.host_variables,
            "cursor_name": self.cursor_name,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'IRSqlContext':
        """Create IRSqlContext from dictionary representation."""
        return cls(
            whenever_not_found=data.get("whenever_not_found"),
            whenever_sqlerror=data.get("whenever_sqlerror"),
            whenever_sqlwarning=data.get("whenever_sqlwarning"),
            host_variables=data.get("host_variables", []),
            cursor_name=data.get("cursor_name"),
        )


@dataclass
class IRCicsContext:
    """
    CICS context for EXEC CICS blocks.

    Captures the RESP/RESP2 field references, the CICS command, and
    per-RESP-value checks extracted from ANTLR AST EXEC CICS child nodes.
    """
    resp_field: Optional[str] = None    # COBOL field name for RESP
    resp2_field: Optional[str] = None   # COBOL field name for RESP2
    command: Optional[str] = None       # e.g., "READ", "WRITE", "SEND"
    resp_checks: List[Dict] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to dictionary for JSON output."""
        return {
            "resp_field": self.resp_field,
            "resp2_field": self.resp2_field,
            "command": self.command,
            "resp_checks": self.resp_checks,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'IRCicsContext':
        """Create IRCicsContext from dictionary representation."""
        return cls(
            resp_field=data.get("resp_field"),
            resp2_field=data.get("resp2_field"),
            command=data.get("command"),
            resp_checks=data.get("resp_checks", []),
        )


@dataclass
class IRStatement:
    """Base statement class"""
    stmt_type: IRStatementType
    line_number: Optional[int] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


class IRMoveStatement(IRStatement):
    """MOVE statement with proper source and target tracking"""
    
    def __init__(self, source: IRExpression, targets: List[IRIdentifier]):
        super().__init__(stmt_type=IRStatementType.MOVE)
        self.source = source
        self.targets = targets


class IRMoveCorrespondingStatement(IRStatement):
    """MOVE CORRESPONDING statement"""
    
    def __init__(self, source_group: IRIdentifier, target_group: IRIdentifier):
        super().__init__(stmt_type=IRStatementType.MOVE_CORRESPONDING)
        self.source_group = source_group
        self.target_group = target_group


class IRComputeStatement(IRStatement):
    """COMPUTE statement with expression tree"""
    
    def __init__(self, target: IRIdentifier, expression: IRExpression):
        super().__init__(stmt_type=IRStatementType.COMPUTE)
        self.target = target
        self.expression = expression
        self.on_size_error = []


class IRPerformStatement(IRStatement):
    """Enhanced PERFORM statement (no duplication)"""
    
    def __init__(self, paragraph_name: str, thru_paragraph: Optional[str] = None):
        super().__init__(stmt_type=IRStatementType.PERFORM)
        self.paragraph_name = paragraph_name
        self.thru_paragraph = thru_paragraph
        
        # PERFORM types
        self.is_inline = False
        self.inline_statements = []
        
        # PERFORM TIMES
        self.times_expression = None
        
        # PERFORM UNTIL
        self.until_condition = None
        self.test_before = True  # TEST BEFORE (default) vs TEST AFTER
        
        # PERFORM VARYING
        self.varying_clauses = []  # Each clause: {variable, from, by, until}


class IRIfStatement(IRStatement):
    """IF statement with structured condition"""
    
    def __init__(self, condition: IRExpression):
        super().__init__(stmt_type=IRStatementType.IF)
        self.condition = condition
        self.then_statements = []
        self.else_statements = []


@dataclass
class IRWhenClause:
    """WHEN clause for EVALUATE"""
    conditions: List[IRExpression]  # Can have multiple conditions
    statements: List[IRStatement] = field(default_factory=list)


class IREvaluateStatement(IRStatement):
    """EVALUATE statement"""
    
    def __init__(self, subjects: List[IRExpression]):
        super().__init__(stmt_type=IRStatementType.EVALUATE)
        self.subjects = subjects
        self.when_clauses = []
        self.when_other_statements = []


class IRCallStatement(IRStatement):
    """CALL statement"""
    
    def __init__(self, program_name: Union[str, IRExpression]):
        super().__init__(stmt_type=IRStatementType.CALL)
        self.program_name = program_name
        self.using_parameters = []
        self.returning = None
        self.on_exception = []
        self.on_overflow = []


class IRDisplayStatement(IRStatement):
    """DISPLAY statement"""
    
    def __init__(self, items: List[IRExpression]):
        super().__init__(stmt_type=IRStatementType.DISPLAY)
        self.items = items
        self.upon = None
        self.with_no_advancing = False


class IRFileIOStatement(IRStatement):
    """Base class for file I/O statements"""
    
    def __init__(self, stmt_type: IRStatementType, file_name: str):
        super().__init__(stmt_type=stmt_type)
        self.file_name = file_name


class IRReadStatement(IRFileIOStatement):
    """READ statement"""
    
    def __init__(self, file_name: str):
        super().__init__(stmt_type=IRStatementType.READ, file_name=file_name)
        self.into_identifier = None
        self.key_field = None
        self.at_end = []
        self.not_at_end = []
        self.invalid_key = []


class IRWriteStatement(IRFileIOStatement):
    """WRITE statement"""
    
    def __init__(self, file_name: str, record_name: str):
        super().__init__(stmt_type=IRStatementType.WRITE, file_name=file_name)
        self.record_name = record_name
        self.from_identifier = None
        self.advancing = None
        self.invalid_key = []
        self.not_invalid_key = []  # Added for NOT INVALID KEY


class IRRewriteStatement(IRFileIOStatement):
    """REWRITE statement"""
    
    def __init__(self, file_name: str, record_name: str):
        super().__init__(stmt_type=IRStatementType.REWRITE, file_name=file_name)
        self.record_name = record_name
        self.from_identifier = None
        self.invalid_key = []
        self.not_invalid_key = []


class IRDeleteStatement(IRFileIOStatement):
    """DELETE statement"""
    
    def __init__(self, file_name: str):
        super().__init__(stmt_type=IRStatementType.DELETE, file_name=file_name)
        self.invalid_key = []
        self.not_invalid_key = []




class IRExecSqlStatement(IRStatement):
    """EXEC SQL statement with SQL context."""

    def __init__(self, sql_text: str):
        super().__init__(stmt_type=IRStatementType.EXEC_SQL)
        self.sql_text = sql_text
        self.sql_context: Optional[IRSqlContext] = None


class IRExecCicsStatement(IRStatement):
    """EXEC CICS statement with CICS context."""

    def __init__(self, command: str):
        super().__init__(stmt_type=IRStatementType.EXEC_CICS)
        self.command = command
        self.cics_context: Optional[IRCicsContext] = None


# =============================================================================
# CONTROL FLOW MODEL
# =============================================================================

@dataclass
class IRParagraph:
    """COBOL paragraph with statements"""
    name: str
    statements: List[IRStatement] = field(default_factory=list)
    is_section: bool = False
    section_name: Optional[str] = None
    logic_summary: Optional[Dict[str, Any]] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class IRSection:
    """COBOL section containing paragraphs"""
    name: str
    paragraphs: List[IRParagraph] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class IRControlFlow:
    """Complete procedure division structure"""
    entry_point: Optional[str] = None
    sections: List[IRSection] = field(default_factory=list)
    paragraphs: List[IRParagraph] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


# =============================================================================
# TOP-LEVEL PROGRAM MODEL
# =============================================================================

@dataclass
class IRProgram:
    """
    Complete IR for a COBOL program with enhanced 88-level condition management.

    Provides methods to manage and query 88-level conditions for Java domain
    class generation with proper linking and serialization support.
    """
    program_name: str

    # Data structures (hierarchical)
    working_storage: List[IRRecord] = field(default_factory=list)
    file_section: List[IRRecord] = field(default_factory=list)
    linkage_section: List[IRRecord] = field(default_factory=list)
    local_storage: List[IRRecord] = field(default_factory=list)

    # All conditions (88-levels) indexed by parent field
    conditions_by_field: Dict[str, List[IRCondition]] = field(default_factory=dict)

    # File descriptors
    files: List[IRFileDescriptor] = field(default_factory=list)

    # Control flow
    control_flow: IRControlFlow = field(default_factory=lambda: IRControlFlow())

    # Metadata
    author: Optional[str] = None
    date_written: Optional[str] = None
    date_compiled: Optional[str] = None
    security: Optional[str] = None

    metadata: Dict[str, Any] = field(default_factory=dict)

    def add_condition(self, condition: IRCondition) -> None:
        """Add an 88-level condition to the program and index it by parent field."""
        parent_field = condition.parent_field
        if parent_field not in self.conditions_by_field:
            self.conditions_by_field[parent_field] = []
        self.conditions_by_field[parent_field].append(condition)

    def get_conditions_for_field(self, field_name: str) -> List[IRCondition]:
        """Get all 88-level conditions for a specific parent field."""
        return self.conditions_by_field.get(field_name, [])

    def get_all_conditions(self) -> List[IRCondition]:
        """Get all 88-level conditions in the program."""
        all_conditions = []
        for conditions in self.conditions_by_field.values():
            all_conditions.extend(conditions)
        return all_conditions

    def get_conditions_by_record(self, record_name: str) -> List[IRCondition]:
        """Get all 88-level conditions that belong to fields in a specific record."""
        return [
            condition for condition in self.get_all_conditions()
            if condition.parent_record_name == record_name
        ]

    def link_condition_to_parent(self, condition_name: str, parent_field_name: str,
                                 parent_record_name: Optional[str] = None,
                                 parent_field_type: Optional[str] = None) -> bool:
        """Link an existing condition to its parent field with metadata."""
        for conditions in self.conditions_by_field.values():
            for condition in conditions:
                if condition.name == condition_name:
                    condition.link_to_parent(parent_field_name, parent_record_name, parent_field_type)
                    return True
        return False

    def validate_condition_links(self) -> List[str]:
        """Validate that all conditions have proper parent field links."""
        errors = []
        for parent_field, conditions in self.conditions_by_field.items():
            for condition in conditions:
                if condition.parent_field != parent_field:
                    errors.append(
                        f"Condition '{condition.name}' indexed under '{parent_field}' "
                        f"but references parent field '{condition.parent_field}'"
                    )
                parent_exists = self._field_exists_in_records(condition.parent_field)
                if not parent_exists:
                    errors.append(
                        f"Condition '{condition.name}' references non-existent "
                        f"parent field '{condition.parent_field}'"
                    )
        return errors

    def to_dict(self) -> Dict[str, Any]:
        """Serialize the entire program to dictionary with proper condition serialization."""
        return {
            "program_name": self.program_name,
            "working_storage": [r.to_dict() if hasattr(r, 'to_dict') else r.__dict__
                                for r in self.working_storage],
            "file_section": [r.to_dict() if hasattr(r, 'to_dict') else r.__dict__
                             for r in self.file_section],
            "linkage_section": [r.to_dict() if hasattr(r, 'to_dict') else r.__dict__
                                for r in self.linkage_section],
            "local_storage": [r.to_dict() if hasattr(r, 'to_dict') else r.__dict__
                              for r in self.local_storage],
            "conditions_by_field": {
                fn: [c.to_dict() for c in cs]
                for fn, cs in self.conditions_by_field.items()
            },
            "all_conditions": [c.to_dict() for c in self.get_all_conditions()],
            "files": [fd.__dict__ for fd in self.files],
            "control_flow": self.control_flow.__dict__ if self.control_flow else None,
            "author": self.author,
            "date_written": self.date_written,
            "date_compiled": self.date_compiled,
            "security": self.security,
            "metadata": self.metadata,
        }

    def _field_exists_in_records(self, field_name: str) -> bool:
        """Check if a field exists in any of the program's records."""
        all_records = (self.working_storage + self.file_section +
                       self.linkage_section + self.local_storage)
        for record in all_records:
            if self._field_exists_in_structure(field_name, record.structure):
                return True
        return False

    def _field_exists_in_structure(self, field_name: str,
                                   structure: Union[IRFieldGroup, IRField]) -> bool:
        """Recursively search for a field in a record structure."""
        if isinstance(structure, IRField):
            return structure.name == field_name
        elif isinstance(structure, IRFieldGroup):
            if structure.name == field_name:
                return True
            for child in structure.children:
                if self._field_exists_in_structure(field_name, child):
                    return True
        return False

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'IRProgram':
        """Create IRProgram instance from dictionary representation."""
        program = cls(
            program_name=data.get("program_name", "UNKNOWN"),
            author=data.get("author"),
            date_written=data.get("date_written"),
            date_compiled=data.get("date_compiled"),
            security=data.get("security"),
            metadata=data.get("metadata", {})
        )
        program.data_division = type('DataDivision', (), {})()
        program.data_division.working_storage = []
        program.data_division.file_section = []
        program.data_division.linkage = []
        program.procedure_division = type('ProcedureDivision', (), {})()
        program.procedure_division.paragraphs = data.get("control_flow", {}).get("paragraphs", [])
        data_model = data.get("data_model", {})
        records = data_model.get("records", [])
        for record in records:
            record_structure = cls._create_structure_from_fields(record.get("fields", []))
            record_obj = IRRecord(
                name=record.get("name", "UNKNOWN"),
                structure=record_structure,
                section="WORKING_STORAGE",
                level=record.get("level", 1),
                conditions=[],
                metadata=record.get("metadata", {})
            )
            program.data_division.working_storage.append(record_obj)
        return program

    @classmethod
    def _create_structure_from_fields(cls, fields):
        if not fields:
            return IRField(name="UNKNOWN", type=IRFieldType.STRING, level=1)
        if len(fields) == 1:
            fd = fields[0]
            if not fd.get("children") and not cls._is_group_field(fd):
                return cls._create_elementary_field(fd)
        children = []
        for fd in fields:
            if fd.get("children") or cls._is_group_field(fd):
                if fd.get("children"):
                    cs = cls._create_structure_from_fields(fd["children"])
                    cl = [cs] if not isinstance(cs, list) else cs
                else:
                    cl = []
                children.append(IRFieldGroup(
                    name=fd.get("name", "UNKNOWN"), level=fd.get("level", 1),
                    children=cl, metadata=fd.get("metadata", {}),
                    redefines_target=fd.get("redefines_target", None),
                    redefines_interpretations=fd.get("redefines_interpretations", []),
                    occurs_max=fd.get("occurs_max", None),
                    occurs_depending_on=fd.get("occurs_depending_on", None)))
            else:
                children.append(cls._create_elementary_field(fd))
        if len(children) == 1:
            return children[0]
        return IRFieldGroup(name="ROOT", level=1, children=children)

    @classmethod
    def _is_group_field(cls, fd):
        ft = fd.get("type", "").upper()
        return ft == "GROUP" or fd.get("children") is not None or fd.get("is_group", False)

    @classmethod
    def _create_elementary_field(cls, fd):
        fts = fd.get("type", "STRING").upper()
        if fts == "GROUP":
            fts = "STRING"
        try:
            ft = IRFieldType(fts)
        except ValueError:
            ft = IRFieldType.STRING
        return IRField(
            name=fd.get("name", "UNKNOWN"), type=ft, level=fd.get("level", 1),
            pic=fd.get("pic"), usage=fd.get("usage"), length=fd.get("length"),
            precision=fd.get("precision"), scale=fd.get("scale"),
            value=fd.get("value"), metadata=fd.get("metadata", {}),
            java_type=fd.get("java_type", ""),
            java_precision=fd.get("java_precision", None),
            java_scale=fd.get("java_scale", None),
            rounding_mode=fd.get("rounding_mode", None),
            resolution_source=fd.get("resolution_source", ""),
            resolution_confidence=fd.get("resolution_confidence", 0.0),
            redefines_target=fd.get("redefines_target", None),
            redefines_interpretations=fd.get("redefines_interpretations", []),
            occurs_max=fd.get("occurs_max", None),
            occurs_depending_on=fd.get("occurs_depending_on", None))


# =============================================================================
# DEPENDENCY GRAPH
# =============================================================================

@dataclass
class IRDependencyGraph:
    """Program dependencies"""
    programs: List[str] = field(default_factory=list)
    calls: Dict[str, List[str]] = field(default_factory=dict)
    files: Dict[str, List[str]] = field(default_factory=dict)
    copybooks: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
