"""
Advanced COBOL Features IR Models

Enhanced IR data structures for:
1. CICS (Customer Information Control System) integration patterns
2. DB2 embedded SQL statements and host variables
3. Complex REDEFINES data structures and union types

These models extend the base IR model to support enterprise-grade COBOL constructs.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Union
from ir_schema.models import IRExpression, IRStatement, IRStatementType, IRFieldType


# =============================================================================
# CICS IR DATA STRUCTURES
# =============================================================================

class CicsCommandType(str, Enum):
    """CICS command types"""
    # Terminal I/O
    SEND = "SEND"
    RECEIVE = "RECEIVE"
    
    # File/Data Access
    READ = "READ"
    WRITE = "WRITE"
    REWRITE = "REWRITE"
    DELETE = "DELETE"
    BROWSE = "BROWSE"
    READNEXT = "READNEXT"
    READPREV = "READPREV"
    RESETBR = "RESETBR"
    ENDBR = "ENDBR"
    
    # Program Control
    LINK = "LINK"
    XCTL = "XCTL"
    LOAD = "LOAD"
    RELEASE = "RELEASE"
    
    # Transaction Control
    SYNCPOINT = "SYNCPOINT"
    ROLLBACK = "ROLLBACK"
    
    # Storage Management
    GETMAIN = "GETMAIN"
    FREEMAIN = "FREEMAIN"
    
    # Interval Control
    START = "START"
    CANCEL = "CANCEL"
    DELAY = "DELAY"
    
    # Task Control
    SUSPEND = "SUSPEND"
    ENQ = "ENQ"
    DEQ = "DEQ"
    
    # Exception Handling
    HANDLE_CONDITION = "HANDLE_CONDITION"
    HANDLE_ABEND = "HANDLE_ABEND"
    PUSH = "PUSH"
    POP = "POP"
    
    # Miscellaneous
    RETURN = "RETURN"
    ABEND = "ABEND"
    DUMP = "DUMP"
    TRACE = "TRACE"


class CicsResourceType(str, Enum):
    """CICS resource types"""
    FILE = "FILE"
    DATASET = "DATASET"
    QUEUE = "QUEUE"
    PROGRAM = "PROGRAM"
    MAPSET = "MAPSET"
    TERMINAL = "TERMINAL"
    TRANSACTION = "TRANSACTION"


@dataclass
class CicsParameter:
    """CICS command parameter"""
    name: str  # Parameter name (e.g., INTO, FROM, LENGTH)
    value: Union[str, IRExpression]  # Parameter value
    is_expression: bool = False  # True if value is an IRExpression
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class CicsCommand:
    """CICS command representation"""
    command_type: CicsCommandType
    resource_name: Optional[str] = None  # File, program, or dataset name
    resource_type: Optional[CicsResourceType] = None
    parameters: List[CicsParameter] = field(default_factory=list)
    
    # Error handling
    resp_field: Optional[str] = None  # RESP field for return code
    resp2_field: Optional[str] = None  # RESP2 field for additional info
    
    # Exception conditions
    conditions: List[str] = field(default_factory=list)  # NOHANDLE, etc.
    handle_conditions: Dict[str, str] = field(default_factory=dict)  # HANDLE CONDITION mappings for control flow
    
    # Source location
    line_number: Optional[int] = None
    
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class TransactionBoundary:
    """CICS transaction boundary information"""
    start_command: Optional[CicsCommand] = None  # Command that starts transaction
    end_command: Optional[CicsCommand] = None    # Command that ends transaction
    syncpoint_commands: List[CicsCommand] = field(default_factory=list)
    rollback_commands: List[CicsCommand] = field(default_factory=list)
    
    # Transaction properties
    is_pseudo_conversational: bool = False
    conversation_id: Optional[str] = None
    
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ProgramLink:
    """CICS program linkage information"""
    source_program: str
    target_program: str
    link_type: str  # LINK, XCTL, START
    
    # Parameter passing
    commarea_field: Optional[str] = None
    commarea_length: Optional[int] = None
    
    # Channel/Container (modern CICS)
    channel_name: Optional[str] = None
    containers: List[Dict[str, Any]] = field(default_factory=list)
    
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class TerminalIO:
    """CICS terminal I/O operation"""
    operation_type: str  # SEND, RECEIVE
    map_name: Optional[str] = None
    mapset_name: Optional[str] = None
    
    # Data areas
    from_field: Optional[str] = None  # SEND FROM
    into_field: Optional[str] = None  # RECEIVE INTO
    
    # Terminal control
    cursor_position: Optional[str] = None
    erase_options: List[str] = field(default_factory=list)  # ERASE, ERASEAUP
    
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class CicsIR:
    """Complete CICS IR representation"""
    commands: List[CicsCommand] = field(default_factory=list)
    transaction_boundaries: List[TransactionBoundary] = field(default_factory=list)
    program_links: List[ProgramLink] = field(default_factory=list)
    terminal_io: List[TerminalIO] = field(default_factory=list)
    
    # Resource usage summary
    files_accessed: List[str] = field(default_factory=list)
    programs_called: List[str] = field(default_factory=list)
    maps_used: List[str] = field(default_factory=list)
    
    metadata: Dict[str, Any] = field(default_factory=dict)


# =============================================================================
# SQL IR DATA STRUCTURES  
# =============================================================================

class SqlStatementType(str, Enum):
    """SQL statement types"""
    SELECT = "SELECT"
    INSERT = "INSERT"
    UPDATE = "UPDATE"
    DELETE = "DELETE"
    
    # Cursor operations
    DECLARE_CURSOR = "DECLARE_CURSOR"
    OPEN_CURSOR = "OPEN_CURSOR"
    FETCH = "FETCH"
    CLOSE_CURSOR = "CLOSE_CURSOR"
    
    # Transaction control
    COMMIT = "COMMIT"
    ROLLBACK = "ROLLBACK"
    
    # DDL (less common in embedded SQL)
    CREATE_TABLE = "CREATE_TABLE"
    DROP_TABLE = "DROP_TABLE"
    ALTER_TABLE = "ALTER_TABLE"
    
    # Utility
    INCLUDE = "INCLUDE"  # INCLUDE SQLCA
    WHENEVER = "WHENEVER"  # WHENEVER SQLERROR
    
    # REQ-04: Dynamic SQL
    EXECUTE_IMMEDIATE = "EXECUTE_IMMEDIATE"  # EXECUTE IMMEDIATE :var
    PREPARE = "PREPARE"  # PREPARE stmt-name FROM :var


class HostVariableUsage(str, Enum):
    """How host variables are used in SQL"""
    INPUT = "INPUT"        # Variable provides input to SQL
    OUTPUT = "OUTPUT"      # SQL returns data to variable
    INPUT_OUTPUT = "INPUT_OUTPUT"  # Both input and output
    INDICATOR = "INDICATOR"  # Null indicator variable


@dataclass
class HostVariable:
    """COBOL host variable used in SQL"""
    cobol_name: str  # Variable name in COBOL
    sql_name: Optional[str] = None  # Name used in SQL (if different)
    cobol_type: IRFieldType = IRFieldType.UNKNOWN
    sql_type: Optional[str] = None  # Corresponding SQL type
    
    # Usage context
    usage: HostVariableUsage = HostVariableUsage.INPUT
    
    # Null handling
    indicator_variable: Optional[str] = None
    nullable: bool = False
    
    # Array handling
    is_array: bool = False
    array_size: Optional[int] = None
    
    # Type conversion info
    precision: Optional[int] = None
    scale: Optional[int] = None
    length: Optional[int] = None
    
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SqlStatement:
    """SQL statement representation"""
    sql_type: SqlStatementType
    sql_text: str  # Original SQL text
    
    # Host variables used
    host_variables: List[HostVariable] = field(default_factory=list)
    
    # Cursor information (for cursor operations)
    cursor_name: Optional[str] = None
    
    # Error handling
    sqlcode_field: Optional[str] = None
    sqlstate_field: Optional[str] = None
    
    # Source location
    line_number: Optional[int] = None
    
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class CursorDefinition:
    """SQL cursor definition"""
    cursor_name: str
    select_statement: SqlStatement
    
    # Cursor properties
    is_scrollable: bool = False
    is_updatable: bool = False
    with_hold: bool = False
    
    # FOR UPDATE clause
    update_columns: List[str] = field(default_factory=list)
    
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class TransactionBlock:
    """SQL transaction block"""
    statements: List[SqlStatement] = field(default_factory=list)
    commit_statement: Optional[SqlStatement] = None
    rollback_statement: Optional[SqlStatement] = None
    
    # Transaction properties
    isolation_level: Optional[str] = None
    
    metadata: Dict[str, Any] = field(default_factory=dict)


# =============================================================================
# REQ-05: CURSOR LIFECYCLE VALIDATION
# =============================================================================

@dataclass
class CursorLifecycle:
    """Tracks cursor lifecycle: DECLARE → OPEN → FETCH → CLOSE"""
    cursor_name: str
    declared_at: Optional[int] = None  # Line number
    opened_at: List[int] = field(default_factory=list)
    fetched_at: List[int] = field(default_factory=list)
    closed_at: List[int] = field(default_factory=list)
    is_valid: bool = True
    errors: List[str] = field(default_factory=list)


@dataclass
class CursorValidationError:
    """Cursor lifecycle validation error"""
    cursor_name: str
    error_type: str  # OPEN_BEFORE_DECLARE, FETCH_BEFORE_OPEN, etc.
    message: str
    line_number: Optional[int] = None
    severity: str = "ERROR"  # ERROR, WARNING


# =============================================================================
# REQ-04: DYNAMIC SQL SUPPORT
# =============================================================================

@dataclass
class DynamicSqlStatement:
    """
    REQ-04: Represents dynamic SQL that cannot be parsed statically
    
    Examples:
        EXEC SQL EXECUTE IMMEDIATE :WS-QUERY END-EXEC
        EXEC SQL PREPARE STMT1 FROM :WS-SQL END-EXEC
    """
    operation: str  # EXECUTE_IMMEDIATE or PREPARE
    source_variable: str  # Variable holding SQL string (e.g., WS-QUERY)
    statement_name: Optional[str] = None  # For PREPARE: name of prepared statement
    
    # Lineage tracing results
    target_tables: List[str] = field(default_factory=list)  # Tables affected (if traced)
    traced_sql: Optional[str] = None  # Actual SQL if traced from MOVE statements
    requires_lineage: bool = True  # True if tables are UNKNOWN
    
    # Source location
    line_number: Optional[int] = None
    
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ErrorHandling:
    """SQL error handling information"""
    sqlcode_checks: List[Dict[str, Any]] = field(default_factory=list)
    sqlstate_checks: List[Dict[str, Any]] = field(default_factory=list)
    whenever_clauses: List[Dict[str, Any]] = field(default_factory=list)
    
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SqlIR:
    """Complete SQL IR representation"""
    statements: List[SqlStatement] = field(default_factory=list)
    cursors: List[CursorDefinition] = field(default_factory=list)
    transactions: List[TransactionBlock] = field(default_factory=list)
    error_handling: ErrorHandling = field(default_factory=ErrorHandling)
    
    # Host variable summary
    all_host_variables: List[HostVariable] = field(default_factory=list)
    
    # Include statements
    includes: List[str] = field(default_factory=list)  # INCLUDE SQLCA, etc.
    
    metadata: Dict[str, Any] = field(default_factory=dict)


# =============================================================================
# REDEFINES IR DATA STRUCTURES
# =============================================================================

class UnionAccessType(str, Enum):
    """How union data is accessed"""
    DIRECT = "DIRECT"          # Direct field access
    CONDITIONAL = "CONDITIONAL"  # Based on condition check
    COMPUTED = "COMPUTED"      # Based on computed value


@dataclass
class RedefinedField:
    """A field that redefines memory"""
    name: str
    original_field: str  # The field being redefined
    data_type: IRFieldType
    
    # Memory layout
    offset: int  # Byte offset from start of redefined area
    length: int  # Length in bytes
    
    # COBOL information
    level: int
    pic: Optional[str] = None
    usage: Optional[str] = None
    
    # Hierarchy (for nested redefines)
    parent_redefine: Optional[str] = None
    child_redefines: List[str] = field(default_factory=list)
    
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class MemoryLayout:
    """Memory layout for REDEFINES area"""
    base_field: str  # The original field being redefined
    total_length: int  # Total bytes in the redefined area
    
    # All fields that share this memory
    overlapping_fields: List[RedefinedField] = field(default_factory=list)
    
    # Memory map (offset -> field_name)
    memory_map: Dict[int, str] = field(default_factory=dict)
    
    # Validation info
    has_conflicts: bool = False
    conflict_details: List[str] = field(default_factory=list)
    
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class UnionType:
    """Union type mapping for REDEFINES"""
    union_name: str  # Generated union class name
    base_field: str  # Original field name
    
    # All possible interpretations
    interpretations: List[RedefinedField] = field(default_factory=list)
    
    # Access patterns
    access_methods: List[Dict[str, Any]] = field(default_factory=list)
    
    # Type safety
    discriminator_field: Optional[str] = None  # Field that indicates active type
    discriminator_values: Dict[str, str] = field(default_factory=dict)  # value -> type
    
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class AccessPattern:
    """How REDEFINES data is accessed in the code"""
    field_name: str
    access_type: UnionAccessType
    
    # Conditional access
    condition_field: Optional[str] = None
    condition_values: List[Any] = field(default_factory=list)
    
    # Usage context
    read_locations: List[int] = field(default_factory=list)  # Line numbers
    write_locations: List[int] = field(default_factory=list)
    
    # Type conversion requirements
    requires_conversion: bool = False
    conversion_type: Optional[str] = None
    
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class RedefinesGroup:
    """A group of related REDEFINES"""
    base_field: str
    redefined_fields: List[RedefinedField] = field(default_factory=list)
    memory_layout: MemoryLayout = field(default_factory=MemoryLayout)
    
    # Nesting information
    is_nested: bool = False
    parent_group: Optional[str] = None
    child_groups: List[str] = field(default_factory=list)
    
    # Complexity indicators
    has_level_88: bool = False  # Contains condition names
    has_occurs: bool = False    # Contains arrays
    max_nesting_depth: int = 1
    
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class RedefinesIR:
    """Complete REDEFINES IR representation"""
    union_groups: List[RedefinesGroup] = field(default_factory=list)
    type_mappings: Dict[str, UnionType] = field(default_factory=dict)
    access_patterns: List[AccessPattern] = field(default_factory=list)
    
    # Analysis results
    memory_conflicts: List[Dict[str, Any]] = field(default_factory=list)
    type_safety_issues: List[Dict[str, Any]] = field(default_factory=list)
    
    # Code generation hints
    requires_runtime_validation: bool = False
    suggested_discriminators: Dict[str, str] = field(default_factory=dict)
    
    metadata: Dict[str, Any] = field(default_factory=dict)


# =============================================================================
# ENHANCED IR STATEMENT TYPES
# =============================================================================

class CicsStatement(IRStatement):
    """EXEC CICS statement"""
    
    def __init__(self, cics_command: CicsCommand):
        super().__init__(stmt_type=IRStatementType.UNKNOWN)  # Will be extended
        self.cics_command = cics_command


class SqlStatementIR(IRStatement):
    """EXEC SQL statement"""
    
    def __init__(self, sql_info):
        super().__init__(stmt_type=IRStatementType.UNKNOWN)  # Will be extended
        self.sql_info = sql_info


# =============================================================================
# ENHANCED IR PROGRAM MODEL
# =============================================================================

@dataclass
class EnhancedIRProgram:
    """Enhanced IR program with advanced features"""
    # Base program info (from ir_model_v2.IRProgram)
    base_program: Any  # IRProgram from ir_model_v2
    
    # Advanced features
    cics_ir: Optional[CicsIR] = None
    sql_ir: Optional[SqlIR] = None
    redefines_ir: Optional[RedefinesIR] = None
    
    # Feature flags
    uses_cics: bool = False
    uses_sql: bool = False
    uses_complex_redefines: bool = False
    
    # Integration metadata
    enterprise_patterns: List[str] = field(default_factory=list)
    framework_requirements: List[str] = field(default_factory=list)
    
    metadata: Dict[str, Any] = field(default_factory=dict)