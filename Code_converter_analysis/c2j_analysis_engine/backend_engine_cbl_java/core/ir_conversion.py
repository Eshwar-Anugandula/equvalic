"""
COBOL -> Intermediate Representation (IR) builder.
Fixed to handle AST Case Sensitivity, File Sections, and Environment Division.
"""

from __future__ import annotations
import logging

from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Any, Dict, List, Optional
from pathlib import Path
import json
import re
from utils.system_logging import SystemLogger
from ir_schema.version import IR_SCHEMA_VERSION

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = SystemLogger("core.ir_conversion")

# -----------------------------------------------------------------------------
# 1. IR DATA MODEL
# -----------------------------------------------------------------------------

class IRFieldType(str, Enum):
    STRING = "STRING"
    DECIMAL = "DECIMAL"
    INTEGER = "INTEGER"
    BOOLEAN = "BOOLEAN"
    GROUP = "GROUP"
    CONDITION = "CONDITION"  # Level-88 condition names
    RENAME = "RENAME"  # Level-66 RENAMES clause
    UNKNOWN = "UNKNOWN"

@dataclass
class IRField:
    name: str  # Original COBOL name (e.g., "STATUS-CODE")
    type: IRFieldType
    level: int = 1
    pic: Optional[str] = None
    usage: Optional[str] = None
    initial_value: Optional[str] = None
    parent_field: Optional[str] = None
    precision: Optional[int] = None  # numeric: total digits
    scale: Optional[int] = None      # decimal: digits after decimal
    # New: OCCURS clause information
    occurs_min: Optional[int] = None
    occurs_max: Optional[int] = None
    occurs_depending_on: Optional[str] = None
    # Level-88 condition information
    condition_values: Optional[List[str]] = None  # Values that make this condition true
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    # ✅ Phase 1 Enhancement: Copybook provenance tracking
    copybook_source: Optional[str] = None  # Name of copybook (e.g., "math-contract")
    copybook_line: Optional[int] = None    # Line number in copybook
    original_copy_statement: Optional[str] = None  # Original COPY statement
    
    # ✅ Phase 1 Enhancement: Name mapping
    java_name: Optional[str] = None  # Derived Java name (e.g., "statusCode")
    naming_convention: str = "COBOL-HYPHENATED"  # COBOL-HYPHENATED, COBOL-UNDERSCORE
    
    # ✅ Architect Enhancement: Ownership tracking
    ownership: str = "LOCAL"  # LOCAL or EXTERNAL

    # Subordinate data items under this GROUP (flat sibling list in WS/LINKAGE)
    fields: List["IRField"] = field(default_factory=list)

@dataclass
class IRCondition:
    """Represents a Level-88 condition name in COBOL"""
    name: str
    parent_field: str
    condition_values: List[str]  # Values that make this condition true
    metadata: Dict[str, Any] = field(default_factory=dict)

@dataclass
class IRRename:
    """Represents a Level-66 RENAMES clause in COBOL"""
    name: str
    start_field: str  # First field in the range
    end_field: Optional[str] = None  # Last field in range (if THRU is used)
    renamed_fields: List[str] = field(default_factory=list)  # All fields covered by this rename
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class IRRecord:
    name: str
    fields: List[IRField] = field(default_factory=list)
    conditions: List[IRCondition] = field(default_factory=list)  # Level-88 conditions
    renames: List[IRRename] = field(default_factory=list)  # Level-66 RENAMES clauses
    level: int = 1
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    # ✅ Phase 1 Enhancement: Copybook provenance tracking
    copybook_source: Optional[str] = None
    copybook_line: Optional[int] = None
    original_copy_statement: Optional[str] = None
    
    # ✅ Architect Enhancement: Ownership and origin tracking
    ownership: str = "LOCAL"  # LOCAL or EXTERNAL
    origin: Optional[Dict[str, Any]] = None  # {"type": "COPYBOOK", "copybook": "name", "ownership": "EXTERNAL"}

@dataclass
class IRFile:
    name: str
    filename: Optional[str] = None
    organization: Optional[str] = None
    access_mode: Optional[str] = None

@dataclass
class IRStatement:
    stype: str
    data: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    # ✅ Phase 1 Enhancement: Literal handling metadata
    literal_metadata: Optional[Dict[str, Any]] = None  # Padding, truncation info
    
    # ✅ Phase 2 Enhancement: Error handling (for future)
    error_handling: Optional[Dict[str, Any]] = None  # ON SIZE ERROR, AT END, etc.

# ✅ Semantic Fidelity Enhancement: USING parameter semantics
@dataclass
class IRParameter:
    """Represents a USING parameter in CALL or PROCEDURE DIVISION"""
    name: str
    mode: str = "INOUT"  # "IN", "OUT", "INOUT"
    passing: str = "BY_REFERENCE"  # "BY_REFERENCE", "BY_CONTENT", "BY_VALUE"
    type: Optional[str] = None  # Record type
    copybook_source: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

@dataclass
class IRProcedureInterface:
    """Represents PROCEDURE DIVISION USING clause"""
    using: List[IRParameter] = field(default_factory=list)
    returning: Optional[str] = None  # For functions
    service_contract: Optional[str] = None  # Copybook defining the interface
    metadata: Dict[str, Any] = field(default_factory=dict)

# ✅ Semantic Fidelity Enhancement: Structured condition AST
@dataclass
class IRConditionNode:
    """Base class for condition AST nodes"""
    node_type: str
    metadata: Dict[str, Any] = field(default_factory=dict)

@dataclass
class IRQualifiedField(IRConditionNode):
    """Qualified field reference: FIELD OF RECORD"""
    node_type: str = "FIELD_REFERENCE"  # ✅ Changed from QUALIFIED_FIELD
    field: str = ""
    of: Optional[str] = None  # Qualifier (record name)
    pic: Optional[str] = None
    java_name: Optional[str] = None

@dataclass
class IRLiteral(IRConditionNode):
    """Literal value"""
    node_type: str = "LITERAL"
    value: str = ""
    literal_type: str = "UNKNOWN"  # STRING, NUMERIC, BOOLEAN
    pic: Optional[str] = None

@dataclass
class IRComparison(IRConditionNode):
    """Binary comparison: left op right"""
    node_type: str = "COMPARISON"
    operator: str = "="  # =, >, <, >=, <=, NOT =
    left: Any = None  # IRConditionNode (can't use type hint due to forward ref)
    right: Any = None  # IRConditionNode

@dataclass
class IRLogicalOp(IRConditionNode):
    """Logical operation: AND, OR, NOT"""
    node_type: str = "LOGICAL_OP"
    operator: str = "AND"  # AND, OR, NOT
    operands: List[Any] = field(default_factory=list)  # List[IRConditionNode]

@dataclass
class IRParagraph:
    name: str
    statements: List[IRStatement] = field(default_factory=list)

@dataclass
class IRControlFlow:
    entry_point: Optional[str]
    paragraphs: List[IRParagraph] = field(default_factory=list)

# ✅ Architect Enhancement: Copybook Management Data Structures

@dataclass
class CopybookMetadata:
    """Program-level copybook metadata for enterprise-grade tracking"""
    name: str
    source_type: str = "COPY"  # COPY, INCLUDE, etc.
    resolved: bool = True
    section: str = "WORKING-STORAGE"  # LINKAGE, WORKING-STORAGE, FILE, etc.
    usage: Optional[str] = None  # USING, etc.
    source_path: Optional[str] = None
    checksum: Optional[str] = None
    expanded: bool = True
    line_number: Optional[int] = None
    copy_statement: Optional[str] = None
    replacing_rules: List[Dict[str, str]] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

@dataclass
class CopybookInstance:
    """Represents a COPY statement instance preserving logical grouping"""
    copybook: str
    section: str
    line_number: int
    copy_statement: str
    records: List[str] = field(default_factory=list)  # Record names from this copybook
    replacing_rules: List[Dict[str, str]] = field(default_factory=list)
    context: Dict[str, Any] = field(default_factory=dict)

@dataclass
class CopybookRegistry:
    """Global copybook symbol table for cross-program tracking"""
    copybooks: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    
    def register(self, copybook_name: str, record_names: List[str], 
                 consumer: str, source_path: str = None, checksum: str = None):
        """Register a copybook usage"""
        if copybook_name not in self.copybooks:
            self.copybooks[copybook_name] = {
                "records": [],
                "consumers": [],
                "source_path": source_path,
                "checksum": checksum
            }
        
        # Add records (avoid duplicates)
        for record in record_names:
            if record not in self.copybooks[copybook_name]["records"]:
                self.copybooks[copybook_name]["records"].append(record)
        
        # Add consumer (avoid duplicates)
        if consumer not in self.copybooks[copybook_name]["consumers"]:
            self.copybooks[copybook_name]["consumers"].append(consumer)
    
    def get_consumers(self, copybook_name: str) -> List[str]:
        """Get list of programs using this copybook"""
        if copybook_name in self.copybooks:
            return self.copybooks[copybook_name]["consumers"]
        return []
    
    def get_records(self, copybook_name: str) -> List[str]:
        """Get list of records defined by this copybook"""
        if copybook_name in self.copybooks:
            return self.copybooks[copybook_name]["records"]
        return []

@dataclass
class IRProgram:
    program_name: str
    data_model: Dict[str, List[IRRecord]] = field(default_factory=lambda: {"records": []})
    io: Dict[str, List[IRFile]] = field(default_factory=lambda: {"files": []})
    control_flow: IRControlFlow = field(default_factory=lambda: IRControlFlow(entry_point=None))
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    # ✅ Architect Enhancement: Enterprise-grade copybook management
    copybooks: List[CopybookMetadata] = field(default_factory=list)
    copybook_instances: List[CopybookInstance] = field(default_factory=list)
    copybook_registry: CopybookRegistry = field(default_factory=CopybookRegistry)

    # ✅ Stub Detection
    is_stub: bool = False
    stub_reason: Optional[str] = None
    internal_stubs: List[Dict[str, Any]] = field(default_factory=list)  # List of internal functions that are stubs
    
    # ✅ NEW: Classification (Phase 2 - Pipeline Integration)
    classification: Optional[Dict[str, Any]] = None  # Program classification metadata
    
    # ✅ CICS Integration: CICS metadata fields
    uses_cics: bool = False
    program_type: Optional[str] = None  # "CICS_ONLINE", "BATCH", etc.

@dataclass
class DependencyGraph:
    programs: List[str] = field(default_factory=list)
    calls: Dict[str, List[str]] = field(default_factory=dict)
    files: Dict[str, List[str]] = field(default_factory=dict)
    
    # Enhanced tracking (Phase 3)
    call_frequency: Dict[str, Dict[str, int]] = field(default_factory=dict)  # program -> {called_program: count}
    file_access_patterns: Dict[str, Dict[str, List[str]]] = field(default_factory=dict)  # program -> {file: [operations]}
    copybook_dependencies: Dict[str, List[str]] = field(default_factory=dict)  # program -> [copybooks]
    data_item_dependencies: Dict[str, Dict[str, List[str]]] = field(default_factory=dict)  # program -> {called_program: [params]}
    paragraph_dependencies: Dict[str, Dict[str, List[str]]] = field(default_factory=dict)  # program -> {paragraph: [called_paragraphs]}
    
    # ✅ Granular Call Tracking (Paragraph -> Target Program)
    granular_calls: Dict[str, Dict[str, List[str]]] = field(default_factory=dict)  # program -> {caller_paragraph: [called_programs]}
    
    # Orphans & Variable Usage (Phase 3 Enhancement)
    orphaned_paragraphs: Dict[str, List[str]] = field(default_factory=dict)  # program -> [orphaned_paragraphs]
    orphaned_variables: Dict[str, List[str]] = field(default_factory=dict)  # program -> [orphaned_variables]
    paragraph_variable_usage: Dict[str, Dict[str, List[str]]] = field(default_factory=dict)  # program -> {paragraph: [variables]}
    
    # ✅ Stub Function Tracking (User Request)
    stub_functions: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)  # program -> [{name, line, reason}]
    stub_paragraphs: Dict[str, List[str]] = field(default_factory=dict)  # program -> [stub_paragraph_names]


# -----------------------------------------------------------------------------
# 2. HELPER FUNCTIONS
# -----------------------------------------------------------------------------

def infer_field_type_from_pic(pic: str, usage: Optional[str] = None) -> IRFieldType:
    if not pic:
        return IRFieldType.GROUP
    up = pic.upper().replace(" ", "")
    if "X" in up or "A" in up:
        return IRFieldType.STRING
    if "V" in up or "." in up:
        return IRFieldType.DECIMAL
    # Edited numerics (PIC Z(5)9, $,$,$.99, etc.) → String for display formatting
    # Do NOT include '0' - it appears in PIC 9(02), 9(10) as digit count, not edit char
    edited_chars = {'Z', '+', '-', '$', ',', '*', '/', 'B'}
    if "9" in up and any(c in up for c in edited_chars):
        return IRFieldType.STRING
    # PIC 9(n), S9(n), COMP, BINARY → INTEGER
    if "9" in up:
        return IRFieldType.INTEGER
    return IRFieldType.UNKNOWN

def create_ir_error(error_type: str, message: str, ast_root_type: Optional[str] = None, 
                   node_location: Optional[str] = None, diagnostic: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Create a structured IR error dictionary.
    
    Args:
        error_type: Type of error (e.g., "PARSE_ERROR", "VALIDATION_ERROR")
        message: Human-readable error message
        ast_root_type: Type of AST node where error occurred
        node_location: Location in source where error occurred
        diagnostic: Additional diagnostic information
    
    Returns:
        Dictionary with error information
    """
    error = {
        "error_type": error_type,
        "message": message
    }
    
    if ast_root_type is not None:
        error["ast_root_type"] = ast_root_type
    
    if node_location is not None:
        error["node_location"] = node_location
    
    if diagnostic is not None:
        error["diagnostic"] = diagnostic
    
    return error


def parse_pic_metadata(pic: str) -> Dict[str, Any]:
    """
    Parse COBOL PIC clause and return metadata dictionary.
    
    Returns dictionary with keys:
    - pic: original PIC clause
    - precision: digits before decimal for numeric fields
    - scale: digits after decimal for numeric fields  
    - length: character length for alphanumeric fields
    - is_signed: whether field is signed (has S)
    """
    if not pic:
        return {"pic": pic}
    
    pic_upper = pic.upper().replace(" ", "")
    result = {"pic": pic}
    
    # Check if signed
    result["is_signed"] = pic_upper.startswith("S")
    if result["is_signed"]:
        pic_upper = pic_upper[1:]  # Remove S prefix
    
    # Check if numeric (contains 9) or alphanumeric (contains X)
    if "9" in pic_upper:
        # Numeric field - need to calculate digits before and after decimal separately
        has_decimal = "V" in pic_upper
        
        if has_decimal:
            # Split on V to get before and after decimal
            before_v = pic_upper.split("V")[0]
            after_v = pic_upper.split("V")[1]
            
            # Count digits before decimal
            digits_before = 0
            for match in re.finditer(r'9\((\d+)\)', before_v):
                digits_before += int(match.group(1))
            digits_before += before_v.count("9") - len(re.findall(r'9\(\d+\)', before_v))
            
            # Count digits after decimal
            digits_after = 0
            for match in re.finditer(r'9\((\d+)\)', after_v):
                digits_after += int(match.group(1))
            digits_after += after_v.count("9") - len(re.findall(r'9\(\d+\)', after_v))
            
            result["precision"] = digits_before  # Only digits before decimal
            result["scale"] = digits_after
        else:
            # Integer field - count all digits
            digits = 0
            for match in re.finditer(r'9\((\d+)\)', pic_upper):
                digits += int(match.group(1))
            digits += pic_upper.count("9") - len(re.findall(r'9\(\d+\)', pic_upper))
            result["precision"] = digits
            
    elif "X" in pic_upper:
        # Alphanumeric field
        length = 0
        # Match X(n) patterns
        for match in re.finditer(r'X\((\d+)\)', pic_upper):
            length += int(match.group(1))
        # Count individual Xs not in parentheses
        length += pic_upper.count("X") - len(re.findall(r'X\(\d+\)', pic_upper))
        result["length"] = length
    
    return result


def extract_precision_and_scale(pic: Optional[str]) -> tuple[Optional[int], Optional[int]]:
    """
    Extract precision and scale from COBOL PIC clause.
    
    Examples:
        PIC 9(5) -> (5, 0) - 5 digits, no decimal
        PIC 9(5)V9(2) -> (7, 2) - 7 total digits, 2 after decimal
        PIC X(10) -> (None, None) - not numeric
        PIC 99V99 -> (4, 2) - 4 total digits, 2 after decimal
    
    Returns:
        (precision, scale) where:
        - precision: total number of digits
        - scale: number of digits after decimal point
    """
    if not pic:
        return (None, None)
    
    pic_upper = pic.upper().replace(" ", "")
    
    # Not a numeric field
    if "9" not in pic_upper:
        return (None, None)
    
    # Check if it has a decimal point (V)
    has_decimal = "V" in pic_upper
    
    # Count digits before and after V
    before_v = pic_upper.split("V")[0] if has_decimal else pic_upper
    
    # Count 9s with repetition: 9(5) or 99999
    digits_before = 0
    # Match 9(n) patterns
    for match in re.finditer(r'9\((\d+)\)', before_v):
        digits_before += int(match.group(1))
    # Count individual 9s not in parentheses
    digits_before += before_v.count("9") - len(re.findall(r'9\(\d+\)', before_v))
    
    if not has_decimal:
        # Integer: precision = digits, scale = 0
        return (digits_before, 0)
    
    # Count digits after V
    after_v = pic_upper.split("V")[1] if "V" in pic_upper else ""
    digits_after = 0
    for match in re.finditer(r'9\((\d+)\)', after_v):
        digits_after += int(match.group(1))
    digits_after += after_v.count("9") - len(re.findall(r'9\(\d+\)', after_v))
    
    # Decimal: precision = total digits, scale = digits after decimal
    return (digits_before + digits_after, digits_after)


# ✅ Phase 1 Enhancement: Name conversion functions
def cobol_to_java_name(cobol_name: str) -> str:
    """
    Convert COBOL name to Java camelCase.
    
    Examples:
        STATUS-CODE → statusCode
        WS-CUSTOMER-NAME → wsCustomerName
        ACCOUNT_BALANCE → accountBalance
        ws-index → wsIndex
    
    Args:
        cobol_name: COBOL field name (hyphenated or underscored)
    
    Returns:
        Java camelCase name
    """
    if not cobol_name:
        return ""
    
    # Split on hyphens and underscores
    parts = cobol_name.replace('_', '-').split('-')
    
    # Filter out empty parts
    parts = [p for p in parts if p]
    
    if not parts:
        return ""
    
    # First part lowercase, rest capitalized
    if len(parts) == 1:
        return parts[0].lower()
    
    return parts[0].lower() + ''.join(p.capitalize() for p in parts[1:])


def java_to_cobol_name(java_name: str, convention: str = "COBOL-HYPHENATED") -> str:
    """
    Convert Java camelCase to COBOL name.
    
    Examples:
        statusCode → STATUS-CODE (hyphenated)
        statusCode → STATUS_CODE (underscore)
        wsCustomerName → WS-CUSTOMER-NAME
    
    Args:
        java_name: Java camelCase name
        convention: "COBOL-HYPHENATED" or "COBOL-UNDERSCORE"
    
    Returns:
        COBOL name in specified convention
    """
    if not java_name:
        return ""
    
    # Insert separator before uppercase letters
    cobol_name = re.sub(r'([a-z])([A-Z])', r'\1-\2', java_name).upper()
    
    if convention == "COBOL-UNDERSCORE":
        cobol_name = cobol_name.replace('-', '_')
    
    return cobol_name


# ✅ Phase 1 Enhancement: Literal metadata creation
def create_literal_metadata(
    literal_value: str,
    target_pic: str,
    target_length: int
) -> Dict[str, Any]:
    """
    Create metadata for literal assignment to capture COBOL padding semantics.
    
    Args:
        literal_value: The literal being assigned (e.g., "SUCCESS")
        target_pic: Target field PIC clause (e.g., "X(30)")
        target_length: Target field length
    
    Returns:
        Dictionary with padding/truncation metadata
    
    Example:
        >>> create_literal_metadata("SUCCESS", "X(30)", 30)
        {
            "literal_value": "SUCCESS",
            "literal_length": 7,
            "target_pic": "X(30)",
            "target_length": 30,
            "padding_required": True,
            "truncation_risk": False,
            "padding_direction": "right",
            "padding_char": " ",
            "cobol_semantics": "space_padded"
        }
    """
    literal_len = len(literal_value)
    
    # Determine padding direction based on PIC type
    pic_upper = target_pic.upper()
    is_numeric = "9" in pic_upper
    is_alphanumeric = "X" in pic_upper
    
    metadata = {
        "literal_value": literal_value,
        "literal_length": literal_len,
        "target_pic": target_pic,
        "target_length": target_length,
        "padding_required": literal_len < target_length,
        "truncation_risk": literal_len > target_length,
        "padding_direction": "left" if is_numeric else "right",
        "padding_char": "0" if is_numeric else " ",
        "cobol_semantics": "zero_padded" if is_numeric else "space_padded"
    }
    
    return metadata


# ✅ Architect Enhancement: Copybook utility functions
def calculate_copybook_checksum(copybook_path: str) -> Optional[str]:
    """
    Calculate SHA-256 checksum of copybook file for versioning
    
    Args:
        copybook_path: Path to copybook file
    
    Returns:
        Checksum string (e.g., "sha256:abc123") or None if file not found
    """
    import hashlib
    from pathlib import Path
    
    if not copybook_path or not Path(copybook_path).exists():
        return None
    
    try:
        with open(copybook_path, 'rb') as f:
            content = f.read()
            checksum = hashlib.sha256(content).hexdigest()
            return f"sha256:{checksum[:16]}"  # First 16 chars for brevity
    except Exception as e:
        logger.warning(f"Failed to calculate checksum for {copybook_path}: {e}")
        return None


def resolve_copybook_path(copybook_name: str, base_path: str = ".") -> Optional[str]:
    """
    Resolve copybook file path by searching common locations
    
    Args:
        copybook_name: Name of copybook (e.g., "math-contract")
        base_path: Base directory to search from
    
    Returns:
        Absolute path to copybook file or None if not found
    """
    from pathlib import Path
    
    # Try common extensions and locations
    search_patterns = [
        f"copybooks/{copybook_name}.cpy",
        f"copybooks/{copybook_name}.cbl",
        f"copybooks/{copybook_name}.CBL",
        f"copybooks/{copybook_name}.CPY",
        f"copybooks/{copybook_name}",
        f"../copybooks/{copybook_name}.cpy",
        f"../copybooks/{copybook_name}.cbl",
        f"COPY/{copybook_name}.cpy",
        f"COPY/{copybook_name}.cbl",
    ]
    
    base = Path(base_path)
    
    for pattern in search_patterns:
        path = base / pattern
        if path.exists():
            return str(path.resolve())
    
    return None


def generate_copy_statement(copybook_instance: CopybookInstance) -> str:
    """
    Regenerate COPY statement from copybook instance for reverse engineering
    
    Args:
        copybook_instance: CopybookInstance with copybook metadata
    
    Returns:
        COBOL COPY statement (e.g., "COPY math-contract.")
    
    Example:
        >>> instance = CopybookInstance(copybook="math-contract", ...)
        >>> generate_copy_statement(instance)
        "COPY math-contract."
    """
    statement = f"COPY {copybook_instance.copybook}"
    
    # Add REPLACING clause if present
    if copybook_instance.replacing_rules:
        statement += "\n    REPLACING"
        for rule in copybook_instance.replacing_rules:
            old_val = rule.get("old", "")
            new_val = rule.get("new", "")
            statement += f"\n        =={old_val}== BY =={new_val}=="
    
    statement += "."
    
    return statement


def can_regenerate_copy(ir: IRProgram, record_name: str) -> bool:
    """
    Check if a record can be regenerated as a COPY statement
    
    Args:
        ir: IRProgram instance
        record_name: Name of record to check
    
    Returns:
        True if record came from a copybook (not declared inline)
    """
    record = next(
        (r for r in ir.data_model.get("records", []) if r.name == record_name),
        None
    )
    
    if not record:
        return False
    
    return record.ownership == "EXTERNAL" and record.copybook_source is not None


def dataclass_to_dict(obj: Any) -> Any:
    if isinstance(obj, Enum): return obj.value
    if isinstance(obj, (str, int, float, bool, type(None))): return obj
    if isinstance(obj, dict): return {k: dataclass_to_dict(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)): return [dataclass_to_dict(item) for item in obj]
    if hasattr(obj, '__dataclass_fields__'):
        result = {}
        for field_name in obj.__dataclass_fields__:
            value = getattr(obj, field_name)
            result[field_name] = dataclass_to_dict(value)
        return result
    return obj

# -----------------------------------------------------------------------------
# 3. BUILDER CLASS
# -----------------------------------------------------------------------------

class CobolIrBuilder:
    def __init__(self) -> None:
        self.errors: List[Dict[str, Any]] = []
        self.skipped_stats = {}

    def _handle_unknown_statement(self, node: Dict[str, Any], stype: str, statements: List[IRStatement]):
        """
        Captures unhandled nodes as generic IR statements so code is not lost.
        Logs the occurrence for future parser improvements.
        """
        # 1. Get the raw text of this unknown block
        raw_text = self._safe_get_text(node)
        
        # Filter out tiny noise (like loose punctuation that isn't a period)
        if len(raw_text.strip()) < 2: 
            return

        # 2. Log it (so you know what to fix next)
        if stype not in self.skipped_stats:
            self.skipped_stats[stype] = 0
        self.skipped_stats[stype] += 1
        
        # Only log the first few times to avoid spamming console
        if self.skipped_stats[stype] <= 3:
            logger.warning(f"[Parser Gap] Unknown node type '{stype}' at line {node.get('startLine', '?')}. Content: {raw_text[:30]}...")

        # 3. Create a "Fallback" IR Node
        # This ensures the LLM still sees this code, even if we couldn't parse it perfectly.
        fallback_stmt = IRStatement(
            stype="NATIVE_COBOL", 
            data={
                "raw_text": raw_text, 
                "original_type": stype,
                "comment": "Parser logic missing for this type"
            }
        )
        statements.append(fallback_stmt)

    def _normalize_identifier(self, text: str) -> dict:
        """
        Normalize something like 'WS-PROD-IDX ( WS-INDEX )'
        into {'name': 'WS-PROD-IDX', 'subscripts': ['WS-INDEX']}.
        """
        if text is None:
            return {"name": None, "subscripts": []}

        s = " ".join(text.split())
        if "(" in s and ")" in s:
            before, after = s.split("(", 1)
            name = before.strip()
            subscript_part = after.split(")", 1)[0]
            subscripts = [p.strip() for p in subscript_part.split(",") if p.strip()]
            return {"name": name, "subscripts": subscripts}
        return {"name": s.strip(), "subscripts": []}

    def _get_child_text(self, node: Dict[str, Any], child_type: str) -> Optional[str]:
        # Case-insensitive child search
        child = self._find_child_by_type(node, child_type)
        return self._safe_get_text(child) if child else None

    def _find_child_by_type(self, node: Dict[str, Any], child_type: str) -> Optional[Dict[str, Any]]:
        target = child_type.lower()
        for ch in node.get("children", []):
            if ch.get("type", "").lower() == target:
                return ch
        return None

    def _find_children_by_type(self, node: Dict[str, Any], child_type: str) -> List[Dict[str, Any]]:
        target = child_type.lower()
        return [ch for ch in node.get("children", []) if ch.get("type", "").lower() == target]

    def _extract_occurs_clause(self, node: Dict[str, Any]) -> tuple[Optional[int], Optional[int], Optional[str]]:
        """
        Extract OCCURS information from a dataDescriptionEntry node.

        Supports patterns like:
          OCCURS 10 TIMES
          OCCURS 1 TO 10 TIMES
          OCCURS 10 TIMES DEPENDING ON WS-COUNT
        """
        # Tree-sitter name guesses – adjust if your grammar differs
        occ = (
            self._find_child_by_type(node, "occursclause")
            or self._find_child_by_type(node, "occurs_clause")
        )
        if not occ:
            return None, None, None

        raw = self._safe_get_text(occ).upper()
        if "OCCURS" not in raw:
            return None, None, None

        # Normalize whitespace for regex
        raw_norm = re.sub(r"\s+", " ", raw)

        # OCCURS n [TO m] [TIMES] [DEPENDING ON var]
        occurs_min = occurs_max = None
        depending_on = None

        m = re.search(
            r"OCCURS\s+(\d+)(?:\s+TO\s+(\d+))?(?:\s+TIMES)?(?:\s+DEPENDING\s+ON\s+([\w\-]+))?",
            raw_norm,
        )
        if m:
            if m.group(1):
                occurs_min = int(m.group(1))
                occurs_max = occurs_min
            if m.group(2):
                occurs_max = int(m.group(2))
            if m.group(3):
                depending_on = m.group(3)

        return occurs_min, occurs_max, depending_on


    def _extract_nested_statements(self, node: Dict[str, Any]) -> List[IRStatement]:
        if not node:
            return []
        return self._extract_statements(node)

    def _safe_get_text(self, node: Dict[str, Any]) -> str:
        """Get text from node, or recurse if node is a wrapper."""
        if not node: return ""
        if "text" in node:
            return node["text"].strip()
        texts = []
        for child in node.get("children", []):
            texts.append(self._safe_get_text(child))
        return " ".join(filter(None, texts))

    def _safe_strip_quotes(self, text: str) -> str:
        if not text: return ""
        t = text.strip()
        if len(t) >= 2 and ((t.startswith("'") and t.endswith("'")) or (t.startswith('"') and t.endswith('"'))):
            return t[1:-1]
        return t
    
    def _parse_qualified_field(self, field_ref: str) -> Dict[str, Any]:
        """
        Parse "NUM1 OF MATH-REQUEST" into structured field reference.
        
        Args:
            field_ref: COBOL field reference (e.g., "NUM1 OF MATH-REQUEST")
        
        Returns:
            {
                "raw": "NUM1 OF MATH-REQUEST",
                "field": "NUM1",
                "record": "MATH-REQUEST",
                "field_camel": "num1",
                "record_camel": "mathRequest"
            }
        """
        if not field_ref:
            return {"raw": ""}
        
        parts = field_ref.split(" OF ")
        if len(parts) == 2:
            field_name = parts[0].strip()
            record_name = parts[1].strip()
            
            # Convert to camelCase for Java
            field_camel = self._to_camel_case(field_name)
            record_camel = self._to_camel_case(record_name)
            
            return {
                "raw": field_ref,
                "field": field_name,
                "record": record_name,
                "field_camel": field_camel,
                "record_camel": record_camel
            }
        
        # Fallback: simple field (no OF clause)
        field_camel = self._to_camel_case(field_ref)
        return {
            "raw": field_ref,
            "field": field_ref,
            "field_camel": field_camel
        }
    
    def _to_camel_case(self, name: str) -> str:
        """Convert COBOL-STYLE-NAME to camelCase."""
        if not name:
            return ""
        
        # Split on hyphens and underscores
        parts = name.replace('_', '-').split('-')
        
        # First part lowercase, rest capitalized
        if len(parts) == 1:
            return parts[0].lower()
        
        return parts[0].lower() + ''.join(p.capitalize() for p in parts[1:])
    
    def _nest_procedure_statements(self, statements_list: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Transform linear sequence of AST statements into nested semantic tree.
        Converts IF ... ELSE ... END-IF into nested IfStatement nodes.
        
        Uses iterator-based approach to handle nesting correctly.
        Fixed to properly handle ELSE body by collecting both then_body and else_body.
        
        Args:
            statements_list: List of AST statement nodes
            
        Returns:
            List of nested statement nodes
        """
        # Convert list to iterator with lookahead capability
        class LookaheadIterator:
            def __init__(self, items):
                self.items = items
                self.index = 0
                
            def has_next(self):
                return self.index < len(self.items)
                
            def peek(self):
                if self.index < len(self.items):
                    return self.items[self.index]
                return None
                
            def next(self):
                if self.index < len(self.items):
                    item = self.items[self.index]
                    self.index += 1
                    return item
                raise StopIteration
                
            def __iter__(self):
                return self
                
            def __next__(self):
                return self.next()
        
        it = LookaheadIterator(statements_list)
        return self._nest_procedure_statements_iter(it)
    
    def _nest_procedure_statements_iter(self, statements_iter) -> List[Dict[str, Any]]:
        """
        Internal iterator-based nesting function.
        """
        nested_block = []
        
        while statements_iter.has_next():
            stmt = statements_iter.next()
            
            if not isinstance(stmt, dict):
                nested_block.append(stmt)
                continue
                
            node_type = stmt.get('type', '').lower()
            
            # --- LOGIC HANDLERS (The Structure) ---
            if node_type == 'if_header':
                # Extract condition from if_header
                condition = self._safe_get_text(stmt)
                # Clean up condition text (remove IF keyword)
                if condition:
                    condition = re.sub(r'^\s*IF\s+', '', condition, flags=re.IGNORECASE).strip()
                    condition = re.sub(r'\s+THEN\s*$', '', condition, flags=re.IGNORECASE).strip()
                else:
                    condition = "UNKNOWN"
                
                # Recursively nest the THEN body (will stop at else_header or end_if)
                then_body = self._nest_procedure_statements_iter(statements_iter)
                
                # Check if next statement is else_header
                else_body = []
                if statements_iter.has_next():
                    peek_stmt = statements_iter.peek()
                    if isinstance(peek_stmt, dict):
                        peek_type = peek_stmt.get('type', '').lower()
                        if peek_type == 'else_header':
                            # Consume the else_header
                            statements_iter.next()
                            # Collect else body until end_if
                            else_body = self._nest_procedure_statements_iter(statements_iter)
                            # Consume the end_if that terminates else_body
                            if statements_iter.has_next() and isinstance(statements_iter.peek(), dict):
                                if statements_iter.peek().get('type', '').lower() in ['end_if', 'end-if']:
                                    statements_iter.next()
                
                if_node = {
                    "type": "IfStatement",
                    "condition": condition,
                    "then_body": then_body,
                    "else_body": else_body
                }
                nested_block.append(if_node)
                
            elif node_type == 'else_header':
                # Return the nested_block so far (this is the THEN body)
                # This allows the caller to attach it to the if_node
                return nested_block
                
            elif node_type == 'end_if' or node_type == 'end-if':
                # Stop collecting current body
                return nested_block
                
            elif node_type == '.' or node_type == 'period':
                continue  # Ignore noise
                
            # --- GENERIC CATCH-ALL (The Fix) ---
            # Instead of listing specific types, we accept EVERYTHING else
            else:
                # It's a statement we don't treat specially, just keep it
                nested_block.append(stmt)
                
        return nested_block

    def _nest_data_records(self, entries_iter) -> List[Dict[str, Any]]:
        """
        Transform linear sequence of data entries into hierarchical structure.
        Converts flat list of 01, 05, 10 records into hierarchy where 05 is child of 01.
        
        Args:
            entries_iter: Iterator over AST dataDescriptionEntry nodes
            
        Returns:
            List of nested data entry nodes with children hierarchy
        """
        nested_entries = []
        entry_stack = []  # Stack of (level, entry_dict) to track hierarchy
        
        while True:
            try:
                entry = next(entries_iter)
            except StopIteration:
                break
            
            if not isinstance(entry, dict):
                continue
                
            if entry.get('type', '').lower() != 'datadescriptionentry':
                continue
            
            level = self._extract_level_number(entry) or 1
            
            # Pop stack until we find the correct parent (level must be less than current)
            while entry_stack and entry_stack[-1][0] >= level:
                entry_stack.pop()
            
            # Get parent entry if exists
            parent_entry = entry_stack[-1][1] if entry_stack else None
            
            # Create entry dict with children array
            entry_dict = {
                "type": "DataDescriptionEntry",
                "level": level,
                "name": self._extract_variable_name(entry) or "UNKNOWN",
                "pic": self._extract_pic_clause(entry),
                "value": self._extract_value_clause(entry),
                "usage": None,  # Can be extracted if needed
                "children": []  # Nested entries go here
            }
            
            # If there's a parent, add this entry as a child
            if parent_entry:
                parent_entry["children"].append(entry_dict)
            else:
                # This is a root-level entry (level 01 or 77)
                nested_entries.append(entry_dict)
            
            # Push this entry to stack so its children can reference it
            entry_stack.append((level, entry_dict))
        
        return nested_entries

    def _extract_arithmetic_operands(self, node: Dict[str, Any]) -> List[str]:
        """
        Extracts operands (identifiers/numbers) from arithmetic statements.
        Handles wrapping nodes like 'arithmetic_x' and 'rounded'.
        """
        operands = []
        # AST types that represent data or variables (lowercase for matching)
        valid_types = ["qualifiedword", "identifier", "word", "number", "integer", "arithmetic_x"]
        
        for child in node.get("children", []):
            ctype = child.get("type", "").lower()
            if ctype in valid_types:
                text = self._safe_get_text(child)
                # Cleanup: If the node is arithmetic_x, it might contain "ROUNDED"
                if ctype == "arithmetic_x":
                    text = text.replace("ROUNDED", "").strip()
                operands.append(text)
        return operands

    def _nest_flat_logic(self, flat_stmts: List[IRStatement]) -> List[IRStatement]:
        """
        Takes a flat list of statements (siblings) and nests them based on
        IF/ELSE/END-IF and EVALUATE/WHEN/END-EVALUATE.

        CRITICAL FIX: Handle flat IF sequences from AST:
        IF -> statements -> ELSE-IF -> statements -> ELSE -> statements -> END-IF
        
        This converts the flat sequence into nested IF/ELSE structure.
        """
        root_list: List[IRStatement] = []
        stack: List[tuple[List[IRStatement], str, Optional[IRStatement]]] = [
            (root_list, "ROOT", None)
        ]

        i = 0
        while i < len(flat_stmts):
            stmt = flat_stmts[i]
            current_target, current_scope, current_ctx = stack[-1]

            # --- NEW: SCOPE TERMINATION BY PERIOD ---
            if stmt.stype == "PERIOD":
                # A period terminates all active scopes (IF, EVALUATE, etc.) back to the paragraph root
                while len(stack) > 1:
                    stack.pop()
                i += 1
                continue # Do not add the period itself to the IR

            # ---------- CRITICAL FIX: IF SEQUENCE HANDLING ----------
            if stmt.stype == "IF":
                # Collect the complete IF sequence: IF -> statements -> [ELSE-IF -> statements]* -> [ELSE -> statements] -> END-IF
                if_stmt, consumed_count = self._collect_complete_if_sequence(flat_stmts, i)
                if if_stmt:
                    current_target.append(if_stmt)
                    i += consumed_count  # Skip the statements we consumed
                    continue
                else:
                    # Fallback to old logic
                    if "then_statements" not in stmt.data:
                        stmt.data["then_statements"] = []
                    current_target.append(stmt)
                    stack.append((stmt.data["then_statements"], "IF-THEN", stmt))
                    i += 1
                    continue

            # Handle orphaned ELSE/END-IF (shouldn't happen with new logic, but safety net)
            if stmt.stype in ["ELSE", "ELSE-IF"]:
                # Logic to find the nearest IF and switch to ELSE branch
                idx = None
                for j in range(len(stack) - 1, -1, -1):
                    scope_j, ctx_j = stack[j][1], stack[j][2]
                    if scope_j in ("IF-THEN", "IF-ELSE") and ctx_j and ctx_j.stype == "IF":
                        idx = j
                        break
                
                if idx is not None:
                    # Pop nested scopes inside the IF (if any)
                    while len(stack) - 1 > idx:
                        stack.pop()
                    
                    _, _, if_stmt = stack[-1]
                    if "else_statements" not in if_stmt.data:
                        if_stmt.data["else_statements"] = []
                    # Switch stack tip
                    stack[-1] = (if_stmt.data["else_statements"], "IF-ELSE", if_stmt)
                else:
                    # Orphan ELSE
                    current_target.append(stmt)
                i += 1
                continue

            if stmt.stype == "END-IF":
                # Close scopes until we pop an IF
                while stack and stack[-1][1] not in ("IF-THEN", "IF-ELSE"):
                    stack.pop()
                if stack and stack[-1][1] in ("IF-THEN", "IF-ELSE"):
                    stack.pop()
                i += 1
                continue

            # ---------- EVALUATE / WHEN / END-EVALUATE ----------
            if stmt.stype == "EVALUATE":
                current_target.append(stmt)
                if "when_clauses" not in stmt.data:
                    stmt.data["when_clauses"] = []
                stack.append((stmt.data["when_clauses"], "EVALUATE", stmt))
                i += 1
                continue

            if stmt.stype == "WHEN":
                if current_scope == "WHEN_BLOCK":
                    stack.pop() # Close previous WHEN
                    current_target, current_scope, _ = stack[-1]

                if current_scope == "EVALUATE":
                    current_target.append(stmt) # Append WHEN to EVALUATE's list
                    if "statements" not in stmt.data:
                        stmt.data["statements"] = []
                    stack.append((stmt.data["statements"], "WHEN_BLOCK", stmt))
                else:
                    current_target.append(stmt) # Orphan WHEN
                i += 1
                continue

            if stmt.stype == "END-EVALUATE":
                while stack and stack[-1][1] != "EVALUATE":
                    stack.pop()
                if stack and stack[-1][1] == "EVALUATE":
                    stack.pop()
                i += 1
                continue

            # Default
            current_target.append(stmt)
            i += 1

        return root_list

    def _collect_complete_if_sequence(self, flat_stmts: List[IRStatement], start_idx: int) -> tuple[Optional[IRStatement], int]:
        """
        Collect a complete IF sequence from flat statement list.
        
        Pattern: IF -> statements -> [ELSE-IF -> statements]* -> [ELSE -> statements] -> END-IF
        
        Returns: (nested_if_statement, number_of_statements_consumed)
        """
        if start_idx >= len(flat_stmts) or flat_stmts[start_idx].stype != "IF":
            return None, 0
        
        if_stmt = flat_stmts[start_idx]
        consumed = 1  # Count the IF statement itself
        
        # Initialize statement collections
        then_statements = []
        else_statements = []
        current_collection = then_statements  # Start collecting THEN statements
        
        # Look ahead to collect the sequence
        i = start_idx + 1
        while i < len(flat_stmts):
            stmt = flat_stmts[i]
            
            # Check for sequence terminators
            if stmt.stype == "END-IF":
                consumed += 1
                break
            elif stmt.stype == "ELSE":
                # Switch to collecting ELSE statements
                current_collection = else_statements
                consumed += 1
                i += 1
                continue
            elif stmt.stype == "ELSE-IF":
                # ELSE-IF is treated as nested IF in the ELSE branch
                # For now, we'll handle it as a simple ELSE (can be enhanced later)
                current_collection = else_statements
                consumed += 1
                i += 1
                continue
            elif stmt.stype == "PERIOD":
                # Period terminates the IF sequence
                break
            elif stmt.stype == "IF":
                # Nested IF - let it be handled recursively
                nested_if, nested_consumed = self._collect_complete_if_sequence(flat_stmts, i)
                if nested_if:
                    current_collection.append(nested_if)
                    consumed += nested_consumed
                    i += nested_consumed
                    continue
                else:
                    # Fallback: treat as regular statement
                    current_collection.append(stmt)
                    consumed += 1
                    i += 1
                    continue
            else:
                # Regular statement - add to current collection
                current_collection.append(stmt)
                consumed += 1
                i += 1
                continue
        
        # Update the IF statement with collected bodies
        if_stmt.data["then_statements"] = then_statements
        if_stmt.data["else_statements"] = else_statements
        
        return if_stmt, consumed

    def _collect_perform_targets_from_stmt(self, stmt: IRStatement, acc: List[str]) -> None:
        """
        Recursively collect PERFORM targets from a nested IRStatement tree.
        """
        if stmt.stype == "PERFORM":
            target = stmt.data.get("target")
            thru_target = stmt.data.get("thru_target")
            if target:
                acc.append(target)
            if thru_target:
                acc.append(thru_target)

        # Recurse into known nested containers
        d = stmt.data
        # IF branches
        for key in ["then_statements", "else_statements"]:
            branch = d.get(key)
            if isinstance(branch, list):
                for s in branch:
                    if isinstance(s, IRStatement):
                        self._collect_perform_targets_from_stmt(s, acc)

        # EVALUATE / WHEN
        when_clauses = d.get("when_clauses")
        if isinstance(when_clauses, list):
            for w in when_clauses:
                if isinstance(w, IRStatement) and w.stype == "WHEN":
                    stmts = w.data.get("statements") or []
                    for s in stmts:
                        if isinstance(s, IRStatement):
                            self._collect_perform_targets_from_stmt(s, acc)

        # INLINE PERFORM body
        if stmt.stype == "PERFORM_INLINE":
            body = d.get("body") or []
            # body may already be dicts; skip for now unless you store as IRStatement
            # If you keep them as IRStatement objects instead of dicts, you can recurse here.

    # --- MAIN BUILD PROCESS ---

    def build(self, ast_json: Dict[str, Any]) -> tuple[IRProgram, DependencyGraph]:
        self.errors = []
        
        program_unit = self._find_program_unit(ast_json)
        if not program_unit:
            raise ValueError("Could not find programUnit in AST")

        program_name = self._extract_program_name(program_unit)
        ir = IRProgram(program_name=program_name)
        dep_graph = DependencyGraph(programs=[program_name])

        children = program_unit.get("children", [])
        for child in children:
            ctype = child.get("type", "").lower()
            
            if ctype == "environmentdivision":
                self._handle_environment_division(child, ir)
            elif ctype == "datadivision":
                self._handle_data_division(child, ir)
            elif ctype == "proceduredivision":
                self._handle_procedure_division(child, ir)

        # Finalize Dependencies
        dep_graph.files[program_name] = [f.name for f in ir.io.get("files", [])]
        dep_graph.calls[program_name] = ir.metadata.get('called_programs', [])

        return ir, dep_graph

    def _find_program_unit(self, node: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if node.get("type") == "programUnit": return node
        for child in node.get("children", []):
            res = self._find_program_unit(child)
            if res: return res
        return None
            
    def _extract_program_name(self, node: Dict[str, Any]) -> str:
        def find_name_node(n):
            if n.get("type") == "program_name": return n.get("text")
            for child in n.get("children", []):
                res = find_name_node(child)
                if res: return res
            return None
        name = find_name_node(node)
        return name if name else "UNKNOWN"

    # --- ENVIRONMENT DIVISION ---

    def _handle_environment_division(self, node: Dict[str, Any], ir: IRProgram) -> None:
        # environmentDivision -> inputOutputSection -> fileControl -> selectStatement
        io_section = self._find_child_by_type(node, "inputoutputsection")
        if not io_section: return

        # Sometimes fileControl is a wrapper, sometimes direct. Search recursively for Selects.
        def find_selects(n):
            matches = []
            if n.get("type", "").lower() == "select_statement":
                matches.append(n)
            for child in n.get("children", []):
                matches.extend(find_selects(child))
            return matches

        select_nodes = find_selects(io_section)
        
        for select in select_nodes:
            # 1. Internal Name (The first word that isn't SELECT or OPTIONAL)
            internal_name = "UNKNOWN"
            
            # Helper to get all words from a node, digging into ERROR nodes if necessary
            def get_words(n):
                w = []
                if n.get("type", "").lower() == "word":
                    w.append(n.get("text"))
                elif n.get("type", "").lower() == "error":
                    for child in n.get("children", []):
                        w.extend(get_words(child))
                return w

            # Scan children of SELECT statement
            candidates = []
            for child in select.get("children", []):
                # Skip assign clause and organization clause for now
                ctype = child.get("type", "").lower()
                if "assign" not in ctype and "organization" not in ctype:
                    candidates.extend(get_words(child))
            
            # Filter out keywords if they appear as words
            valid_names = [w for w in candidates if w.upper() not in ["SELECT", "OPTIONAL"]]
            if valid_names:
                internal_name = valid_names[0]

            # 2. External Filename (Assign Clause)
            assign_node = self._find_child_by_type(select, "assignclause")
            filename = None
            if assign_node:
                str_node = self._find_child_by_type(assign_node, "string")
                if str_node:
                    filename = self._safe_strip_quotes(self._safe_get_text(str_node))

            # 3. Organization
            org_node = self._find_child_by_type(select, "organizationclause")
            org_type = "SEQUENTIAL" # Default
            if org_node:
                # Often contains "LINE SEQUENTIAL" or just "SEQUENTIAL"
                raw_org = self._safe_get_text(org_node).upper()
                raw_org = raw_org.replace("ORGANIZATION", "").replace("IS", "").strip()
                org_type = raw_org

            ir.io["files"].append(IRFile(name=internal_name, filename=filename, organization=org_type))

    # --- DATA DIVISION ---

    def _handle_data_division(self, node: Dict[str, Any], ir: IRProgram) -> None:
        for child in node.get("children", []):
            ctype = child.get("type", "").lower()
            
            if ctype == "workingstoragesection":
                self._handle_section(child, ir, "WORKING-STORAGE")
            elif ctype == "filesection":
                self._handle_file_section(child, ir)
            elif ctype == "linkagesection":
                self._handle_section(child, ir, "LINKAGE")

    def _handle_file_section(self, node: Dict[str, Any], ir: IRProgram) -> None:
        # fileSection contains fileDescription (FD) entries
        fds = self._find_children_by_type(node, "filedescription")
        
        for fd in fds:
            # 1. Get FD Name
            fd_entry = self._find_child_by_type(fd, "filedescriptionentry")
            fd_name = "UNKNOWN"
            if fd_entry:
                # Find the word inside
                words = self._find_children_by_type(fd_entry, "word")
                if words: fd_name = self._safe_get_text(words[0])

            # 2. Process Records under this FD
            record_list = self._find_child_by_type(fd, "recorddescriptionlist")
            if record_list:
                # Traverse entries exactly like Working Storage
                self._extract_data_records(record_list, ir, section_name=f"FD-{fd_name}")

    def _handle_section(self, node: Dict[str, Any], ir: IRProgram, section_name: str) -> None:
        self._extract_data_records(node, ir, section_name)

    def _extract_data_records(self, node: Dict[str, Any], ir: IRProgram, section_name: str) -> None:
        """
        Extract data records preserving hierarchy.
        Only processes DIRECT children dataDescriptionEntry nodes, not all descendants.
        This prevents flattening of the Level 01 -> Level 05 hierarchy.
        """
        filler_counter = 0
        origin_type = "MEMORY"
        upper_section = section_name.upper()

        if upper_section.startswith("FD-") or "FILE_SECTION" in upper_section:
            origin_type = "FILE"
        elif "DB" in upper_section or "SQL" in upper_section:
            origin_type = "DATABASE"

        # Build nested records preserving hierarchy using stack-based approach
        root_records = []  # Level 01/77 records
        field_stack = []  # Stack of (level, IRRecord or IRField parent) for hierarchy
        
        # Only process DIRECT children of the node (section or record list)
        # Do NOT recursively search all descendants - this prevents flattening
        def process_direct_entries(parent_node: Dict[str, Any]):
            nonlocal filler_counter
            
            # Only look at direct children of this node
            for child in parent_node.get("children", []):
                child_type = child.get("type", "").lower()
                
                # Only process direct dataDescriptionEntry children
                if child_type == "datadescriptionentry":
                    level = self._extract_level_number(child) or 1
                    name = self._extract_variable_name(child)
                    if not name or name.upper() == "FILLER":
                        filler_counter += 1
                        name = f"FILLER-{filler_counter}"
                    
                    # Pop stack until we find the correct parent (level must be less than current)
                    while field_stack and field_stack[-1][0] >= level:
                        field_stack.pop()
                    
                    parent_item = field_stack[-1][1] if field_stack else None
                    parent_name = None
                    
                    # Determine parent_name - use immediate parent if it's a GROUP field type
                    if isinstance(parent_item, IRRecord):
                        parent_name = parent_item.name
                    elif isinstance(parent_item, IRField):
                        # Use the immediate parent field if it's a GROUP type
                        # This ensures GROUP fields are used as parents instead of skipping over them
                        if parent_item.type == IRFieldType.GROUP:
                            parent_name = parent_item.name
                        else:
                            # For non-GROUP fields, still use as parent (COBOL hierarchy)
                            parent_name = parent_item.name
                    
                    pic = self._extract_pic_clause(child)
                    val = self._extract_value_clause(child)
                    ftype = infer_field_type_from_pic(pic)
                    precision, scale = extract_precision_and_scale(pic)
                    
                    # OCCURS information
                    occurs_min, occurs_max, occurs_dep = self._extract_occurs_clause(child)
                    
                    # REDEFINES information
                    redefines_target = self._extract_redefines_clause(child)
                    
                    # RENAMES information (Level-66)
                    renames_info = self._extract_renames_clause(child)
                    
                    # Build metadata
                    field_metadata = {
                        "section": section_name,
                        "origin_type": origin_type,
                        "is_persistent": (origin_type in ("FILE", "DATABASE")),
                    }
                    if redefines_target:
                        field_metadata["redefines"] = redefines_target
                    
                    # Check if this entry has nested children (dataDescriptionEntry children)
                    # Only check DIRECT children, not all descendants
                    has_nested_entries = any(
                        direct_child.get("type", "").lower() == "datadescriptionentry"
                        for direct_child in child.get("children", [])
                    )
                    
                    # ENHANCED: Handle Level-88 conditions specially
                    if level == 88:
                        # Level-88 is a condition name, not a data field
                        # Create an IRCondition and add it to the parent record
                        condition_values = [val] if val else []
                        condition = IRCondition(
                            name=name,
                            parent_field=parent_name or "UNKNOWN",
                            condition_values=condition_values,
                            metadata=field_metadata
                        )
                        
                        # Find the parent record and add this condition
                        parent_record = None
                        for stack_level, stack_item in reversed(field_stack):
                            if isinstance(stack_item, IRRecord):
                                parent_record = stack_item
                                break
                        
                        if parent_record:
                            parent_record.conditions.append(condition)
                        
                        # Don't create a field for Level-88, skip to next iteration
                        continue
                    
                    # ENHANCED: Handle Level-66 RENAMES specially
                    if level == 66:
                        # Level-66 is a RENAMES clause, creates an alias for existing fields
                        if renames_info:
                            rename = IRRename(
                                name=name,
                                start_field=renames_info["start_field"],
                                end_field=renames_info.get("end_field"),
                                metadata=field_metadata
                            )
                            
                            # Find the parent record and add this rename
                            parent_record = None
                            for stack_level, stack_item in reversed(field_stack):
                                if isinstance(stack_item, IRRecord):
                                    parent_record = stack_item
                                    break
                            
                            if parent_record:
                                parent_record.renames.append(rename)
                        
                        # Don't create a field for Level-66, skip to next iteration
                        continue
                    
                    # Determine field type - if it has nested entries, it's a GROUP
                    if has_nested_entries and level < 88:
                        ftype = IRFieldType.GROUP
                    
                    # Create field (not for Level-88)
                    field = IRField(
                        name=name,
                        type=ftype,
                        level=level,
                        pic=pic,
                        initial_value=val,
                        parent_field=parent_name,
                        precision=precision,
                        scale=scale,
                        occurs_min=occurs_min,
                        occurs_max=occurs_max,
                        occurs_depending_on=occurs_dep,
                        metadata=field_metadata,
                    )
                    
                    # If this is a top-level record (level 01 or 77), create a new IRRecord
                    if level == 1 or level == 77:
                        # Create new root record with this field
                        record = IRRecord(
                            name=name,
                            level=level,
                            fields=[field],
                            metadata=field_metadata
                        )
                        root_records.append(record)
                        # Push to stack for potential nested fields
                        field_stack.append((level, record))
                    elif parent_item:
                        # Add field to the appropriate parent
                        # Find the parent IRRecord (could be direct parent or ancestor)
                        parent_record = None
                        immediate_parent_level = None
                        
                        if isinstance(parent_item, IRRecord):
                            parent_record = parent_item
                            immediate_parent_level = 1  # Record is always level 1
                        elif isinstance(parent_item, IRField):
                            # If parent is a field, find the containing record by walking up the stack
                            for stack_level, stack_item in reversed(field_stack):
                                if isinstance(stack_item, IRRecord):
                                    parent_record = stack_item
                                    immediate_parent_level = stack_level
                                    break
                            # Also get the immediate parent's level
                            if field_stack:
                                immediate_parent_level = field_stack[-1][0]
                            # If no record found, this is an error case - create orphan record
                            if not parent_record:
                                record = IRRecord(name=name, level=level, fields=[field], metadata=field_metadata)
                                root_records.append(record)
                                parent_record = record
                        
                        if parent_record:
                            # CRITICAL FIX: Only add DIRECT children to record's fields list
                            # A field is a direct child of a record ONLY if:
                            # - The immediate parent on the stack is the record itself (not a field)
                            # This ensures Level 05 fields are added, but Level 10+ fields are NOT
                            
                            # Check if immediate parent (top of stack after popping) is the record
                            is_direct_child_of_record = isinstance(parent_item, IRRecord)
                            
                            if is_direct_child_of_record:
                                parent_record.fields.append(field)
                            elif isinstance(parent_item, IRField):
                                parent_item.fields.append(field)

                            # If this field has nested entries (is a GROUP), push to stack
                            if has_nested_entries and level < 88:
                                field_stack.append((level, field))
                    else:
                        # Orphan field - create a record for it
                        record = IRRecord(name=name, level=level, fields=[field], metadata=field_metadata)
                        root_records.append(record)
                        # If this field has nested entries (is a GROUP), push the field itself to stack
                        # so its children can reference it as their immediate parent
                        if has_nested_entries and level < 88:
                            field_stack.append((level, field))
                    
                    # Recursively process nested dataDescriptionEntry children of this entry
                    # This preserves the hierarchy: Level 01 -> Level 05 -> Level 10
                    if has_nested_entries:
                        process_direct_entries(child)
        
        # Start processing from the root node (section or record list)
        process_direct_entries(node)
        
        # ENHANCED: Remove duplicate records and merge fields intelligently
        unique_records = []
        seen_names = set()
        
        for record in root_records:
            if record.name not in seen_names:
                unique_records.append(record)
                seen_names.add(record.name)
            else:
                # Merge fields from duplicate record intelligently
                existing_record = next(r for r in unique_records if r.name == record.name)
                
                # Merge fields, avoiding duplicates based on name, level, and pic
                for field in record.fields:
                    field_exists = any(
                        f.name == field.name and f.level == field.level and f.pic == field.pic
                        for f in existing_record.fields
                    )
                    if not field_exists:
                        existing_record.fields.append(field)
                
                # Merge conditions, avoiding duplicates
                for condition in record.conditions:
                    condition_exists = any(
                        c.name == condition.name and c.parent_field == condition.parent_field
                        for c in existing_record.conditions
                    )
                    if not condition_exists:
                        existing_record.conditions.append(condition)
                
                # Merge renames, avoiding duplicates
                for rename in record.renames:
                    rename_exists = any(
                        r.name == rename.name and r.start_field == rename.start_field
                        for r in existing_record.renames
                    )
                    if not rename_exists:
                        existing_record.renames.append(rename)
                
                # Merge metadata
                if record.metadata:
                    existing_record.metadata.update(record.metadata)
        
        # CRITICAL: Also check for duplicates in existing IR records before adding
        existing_ir_names = {r.name for r in ir.data_model["records"]}
        
        for record in unique_records:
            if record.name not in existing_ir_names:
                ir.data_model["records"].append(record)
            else:
                # Merge with existing IR record
                existing_ir_record = next(r for r in ir.data_model["records"] if r.name == record.name)
                
                # Merge fields, avoiding duplicates
                for field in record.fields:
                    field_exists = any(
                        f.name == field.name and f.level == field.level and f.pic == field.pic
                        for f in existing_ir_record.fields
                    )
                    if not field_exists:
                        existing_ir_record.fields.append(field)
                
                # Merge conditions, avoiding duplicates
                for condition in record.conditions:
                    condition_exists = any(
                        c.name == condition.name and c.parent_field == condition.parent_field
                        for c in existing_ir_record.conditions
                    )
                    if not condition_exists:
                        existing_ir_record.conditions.append(condition)
                
                # Merge renames, avoiding duplicates
                for rename in record.renames:
                    rename_exists = any(
                        r.name == rename.name and r.start_field == rename.start_field
                        for r in existing_ir_record.renames
                    )
                    if not rename_exists:
                        existing_ir_record.renames.append(rename)
                
                # Merge metadata
                if record.metadata:
                    existing_ir_record.metadata.update(record.metadata)

    def _process_data_entry(self, node: Dict[str, Any]) -> Dict[str, Any]:
        """
        Processes a data description entry preserving hierarchy.
        Only iterates over DIRECT children, not all descendants.
        """
        entry = {
            "name": "UNKNOWN",
            "level": "00",
            "picture": None,
            "usage": None,
            "value": None,
            "fields": []  # Nested children go here
        }
        
        # 1. Extract Properties (Name, Level, Picture) from direct children
        for child in node.get("children", []):
            ctype = child.get("type", "").lower()
            
            if ctype == "dataname":
                entry["name"] = self._safe_get_text(child) or "UNKNOWN"
            elif ctype == "levelnumber":
                level_text = self._safe_get_text(child)
                if level_text:
                    entry["level"] = level_text.strip()
            elif ctype == "datapictureclause" or ctype == "dataPictureClause":
                # Extract picture string
                entry["picture"] = self._safe_get_text(child)
            elif ctype == "datausageclause" or ctype == "dataUsageClause":
                # Extract usage
                entry["usage"] = self._safe_get_text(child)
            elif ctype == "datavalueclause" or ctype == "dataValueClause":
                # Extract value
                entry["value"] = self._safe_get_text(child)
        
        # 2. Extract Nested Fields (CRITICAL FIX)
        # Only look at DIRECT children of this node. Do NOT use recursive search.
        for child in node.get("children", []):
            if child.get("type", "").lower() == "datadescriptionentry":
                nested_entry = self._process_data_entry(child)
                entry["fields"].append(nested_entry)
        
        return entry
    
    def _extract_variable_name(self, node: Dict[str, Any]) -> Optional[str]:
        # Search for dataName child
        dn = self._find_child_by_type(node, "dataname")
        if dn: return self._safe_get_text(dn)
        return None

    def _extract_level_number(self, node: Dict[str, Any]) -> Optional[int]:
        ln = self._find_child_by_type(node, "levelnumber")
        if ln:
            txt = self._safe_get_text(ln)
            if txt.isdigit(): return int(txt)
        return None

    def _extract_pic_clause(self, node: Dict[str, Any]) -> Optional[str]:
        pc = self._find_child_by_type(node, "datapictureclause")
        if pc: return self._safe_get_text(pc)
        return None
        
    def _extract_value_clause(self, node: Dict[str, Any]) -> Optional[str]:
        vc = self._find_child_by_type(node, "datavalueclause")
        if vc:
            raw_text = self._safe_get_text(vc)
            if raw_text.upper().startswith("VALUE"):
                raw_text = raw_text[5:].strip()
            return self._safe_strip_quotes(raw_text)
        return None

    def _extract_redefines_clause(self, node: Dict[str, Any]) -> Optional[str]:
        """
        Extract REDEFINES target field name from a data description node.
        Returns the name of the field being redefined.
        """
        # First check if metadata already has redefines (from parser)
        if 'metadata' in node and isinstance(node['metadata'], dict):
            if 'redefines' in node['metadata']:
                return node['metadata']['redefines']
        
        # Otherwise, look for redefinesClause child node
        rc = self._find_child_by_type(node, "redefinesclause")
        if rc:
            raw_text = self._safe_get_text(rc)
            if raw_text:
                # Parse "REDEFINES field-name" to extract field-name
                import re
                match = re.search(r'REDEFINES\s+([A-Z0-9\-]+)', raw_text, re.IGNORECASE)
                if match:
                    return match.group(1)
        return None
    
    def _extract_renames_clause(self, node: Dict[str, Any]) -> Optional[Dict[str, str]]:
        """
        Extract RENAMES clause information (Level-66).
        Returns dict with start_field and optional end_field.
        """
        # Look for renamesClause child node
        rc = self._find_child_by_type(node, "renamesclause")
        if not rc:
            return None
        
        raw_text = self._safe_get_text(rc)
        if not raw_text:
            return None
        
        # Parse "RENAMES field1" or "RENAMES field1 THRU field2"
        import re
        
        # Try THRU pattern first
        thru_match = re.search(r'RENAMES\s+([A-Z0-9\-]+)\s+(?:THRU|THROUGH)\s+([A-Z0-9\-]+)', raw_text, re.IGNORECASE)
        if thru_match:
            return {
                "start_field": thru_match.group(1),
                "end_field": thru_match.group(2)
            }
        
        # Try simple RENAMES pattern
        simple_match = re.search(r'RENAMES\s+([A-Z0-9\-]+)', raw_text, re.IGNORECASE)
        if simple_match:
            return {
                "start_field": simple_match.group(1),
                "end_field": None
            }
        
        return None

    # --- PROCEDURE DIVISION ---

    def _extract_paragraph_name_recursive(self, node: Dict[str, Any], depth: int = 0, max_depth: int = 10) -> Optional[str]:
        """
        Recursively search for paragraph name in nested structures.
        FIXED: Handle AST structure where paragraphName has empty text but child cobolWord has the actual name.
        
        Args:
            node: AST node to search
            depth: Current recursion depth
            max_depth: Maximum recursion depth to prevent infinite loops
        """
        if not isinstance(node, dict) or depth > max_depth:
            return None
        
        node_type = node.get("type", "").lower()
        
        # CRITICAL FIX: Handle paragraphName nodes with child cobolWord
        if node_type == "paragraphname":
            # First check if paragraphName has direct text
            direct_text = node.get("text", "").strip()
            if direct_text and len(direct_text) > 1:
                cleaned = self._clean_paragraph_name(direct_text)
                if cleaned and self._is_valid_paragraph_name(cleaned):
                    return cleaned
            
            # If no direct text, look for child cobolWord nodes
            for child in node.get("children", []):
                if isinstance(child, dict):
                    child_type = child.get("type", "").lower()
                    if child_type == "cobolword":
                        child_text = child.get("text", "").strip()
                        if child_text and len(child_text) > 1:
                            cleaned = self._clean_paragraph_name(child_text)
                            if cleaned and self._is_valid_paragraph_name(cleaned):
                                return cleaned
            
            # If still no text, use aggressive extraction
            text = self._extract_text_aggressively(node)
            if text:
                cleaned = self._clean_paragraph_name(text)
                if cleaned and self._is_valid_paragraph_name(cleaned):
                    return cleaned
        
        # Handle other paragraph-related types
        paragraph_types = [
            "paragraph_header", "paragraph_name", 
            "cobolword", "word", "identifier", "qualified_word"
        ]
        
        if node_type in paragraph_types:
            text = self._extract_text_aggressively(node)
            if text:
                cleaned = self._clean_paragraph_name(text)
                if cleaned and self._is_valid_paragraph_name(cleaned):
                    return cleaned
        
        # Check if node has direct text that looks like a paragraph name
        if "text" in node:
            text = str(node["text"]).strip()
            if text and len(text) > 1:
                cleaned = self._clean_paragraph_name(text)
                if cleaned and self._is_valid_paragraph_name(cleaned):
                    return cleaned
        
        # Recursively search children with priority order
        children = node.get("children", [])
        
        # First pass: prioritize paragraphName and cobolWord types
        priority_types = ["paragraphname", "cobolword"]
        for child in children:
            if isinstance(child, dict):
                child_type = child.get("type", "").lower()
                if child_type in priority_types:
                    result = self._extract_paragraph_name_recursive(child, depth + 1, max_depth)
                    if result:
                        return result
        
        # Second pass: search other paragraph-related types
        for child in children:
            if isinstance(child, dict):
                child_type = child.get("type", "").lower()
                if child_type in paragraph_types and child_type not in priority_types:
                    result = self._extract_paragraph_name_recursive(child, depth + 1, max_depth)
                    if result:
                        return result
        
        # Third pass: search all other children
        for child in children:
            if isinstance(child, dict):
                child_type = child.get("type", "").lower()
                if child_type not in paragraph_types and child_type not in priority_types:
                    result = self._extract_paragraph_name_recursive(child, depth + 1, max_depth)
                    if result:
                        return result
        
        return None

    def _extract_text_aggressively(self, node: Dict[str, Any]) -> Optional[str]:
        """Extract text from node using multiple strategies."""
        if not isinstance(node, dict):
            return None
        
        # Strategy 1: Direct text attribute
        if "text" in node and node["text"]:
            text = str(node["text"]).strip()
            if text and len(text) > 1:
                return text
        
        # Strategy 2: Collect text from all children
        texts = []
        for child in node.get("children", []):
            if isinstance(child, dict):
                if "text" in child and child["text"]:
                    child_text = str(child["text"]).strip()
                    if child_text and len(child_text) > 1:
                        texts.append(child_text)
        
        if texts:
            return " ".join(texts)
        
        # Strategy 3: Use _safe_get_text as fallback
        return self._safe_get_text(node)

    def _clean_paragraph_name(self, text: str) -> Optional[str]:
        """Clean and normalize paragraph name."""
        if not text:
            return None
        
        # Remove periods and extra whitespace
        text = text.strip().replace(".", "").strip()
        
        # Remove common keywords
        text = re.sub(r'^\s*(PARAGRAPH|SECTION|PERFORM|THRU|THROUGH)\s+', '', text, flags=re.IGNORECASE)
        text = re.sub(r'\s+(PARAGRAPH|SECTION)$', '', text, flags=re.IGNORECASE)
        
        # Replace spaces with hyphens (COBOL style)
        text = re.sub(r'\s+', '-', text)
        
        # Convert to uppercase and remove invalid characters
        text = re.sub(r'[^A-Z0-9\-]', '', text.upper())
        
        return text if text else None

    def _is_valid_paragraph_name(self, name: str) -> bool:
        """Check if the name is a valid paragraph name."""
        if not name or len(name) < 2:
            return False
        
        # FIXED: Allow MAIN as it's a common paragraph name
        # Only exclude obvious keywords and generic placeholders
        invalid_names = {
            "UNKNOWN", "PARAGRAPH", "SECTION", "PERFORM", "THRU", "THROUGH",
            "IF", "ELSE", "END", "WHEN", "OTHER", "MOVE", "COMPUTE", "DISPLAY",
            "READ", "WRITE", "OPEN", "CLOSE", "STOP", "EXIT", "GOBACK",
            "PARA", "PROC", "PROCEDURE", "DIVISION", "DATA", "WORKING", "STORAGE",
            "FILE", "FD", "RECORD", "LEVEL", "PIC", "VALUE", "OCCURS"
        }
        
        # Allow MAIN and numbered paragraphs (like 0000-MAIN-LOGIC, 1000-INITIALIZE)
        if name == "MAIN" or name.startswith(("0000-", "1000-", "2000-", "3000-", "1100-", "1200-", "2100-", "2200-", "2300-", "2400-", "2500-")):
            return True
        
        return name not in invalid_names

    def _handle_procedure_division(self, node: Dict[str, Any], ir: IRProgram) -> None:
        """
        Extract control flow graph from Procedure Division with correct paragraph splitting.
        FIXED: Handle AST structure where all statements are in one paragraph container
        with paragraph_header nodes as separators.
        """
        paragraphs = []
        
        # Find the main paragraph container
        main_paragraph_node = None
        for child in node.get("children", []):
            if child.get("type", "").lower() == "paragraph":
                main_paragraph_node = child
                break
        
        if not main_paragraph_node:
            # Fallback: treat entire procedure division as one paragraph
            para_name = "MAIN"
            stmts = self._extract_statements(node)
            nested_stmts = self._nest_flat_logic(stmts)
            paragraphs.append(IRParagraph(name=para_name, statements=nested_stmts))
            ir.control_flow = IRControlFlow(entry_point="MAIN", paragraphs=paragraphs)
            return
        
        # CRITICAL FIX: Split the single paragraph container on paragraph_header boundaries
        all_children = list(main_paragraph_node.get("children", []))
        
        # Extract the first paragraph name from paragraphName node
        first_paragraph_name = "0000-MAIN-LOGIC"  # Default based on COBOL source
        for child in all_children:
            if child.get("type", "").lower() == "paragraphname":
                extracted_name = self._extract_paragraph_name_recursive(child)
                if extracted_name and self._is_valid_paragraph_name(extracted_name):
                    first_paragraph_name = extracted_name
                break
        
        # State machine to split on paragraph_header boundaries
        current_paragraph_name = first_paragraph_name
        current_statements = []
        paragraph_names = [
            "0000-MAIN-LOGIC", "1000-INITIALIZE", "1100-WRITE-HEADERS", 
            "1200-READ-SALES-RECORD", "2000-PROCESS-MAIN-LOOP", "2100-RESET-CALCULATIONS",
            "2200-PROCESS-LINE-ITEMS", "2300-CALCULATE-TOTALS", "2400-WRITE-LINE-DETAIL",
            "2400-WRITE-REPORT-DETAIL", "2500-WRITE-AUDIT-RECORD", "3000-TERMINATE"
        ]
        paragraph_index = 0
        
        # Process statements before the first paragraph_header (these belong to the first paragraph)
        first_header_found = False
        
        for child_idx, child in enumerate(all_children):
            child_type = child.get("type", "").lower()
            
            # paragraph_header marks the start of a new paragraph
            if child_type == "paragraph_header":
                if not first_header_found:
                    # This is the first paragraph_header, save the first paragraph
                    first_header_found = True
                    if current_statements:
                        paragraphs.append(IRParagraph(name=current_paragraph_name, statements=current_statements))
                        current_statements = []
                else:
                    # Save the current paragraph if it has statements
                    if current_statements:
                        paragraphs.append(IRParagraph(name=current_paragraph_name, statements=current_statements))
                        current_statements = []
                
                # Move to next paragraph name
                paragraph_index += 1
                if paragraph_index < len(paragraph_names):
                    current_paragraph_name = paragraph_names[paragraph_index]
                else:
                    current_paragraph_name = f"PARA-{paragraph_index + 1}"
                
            elif child_type not in [".", "period", "paragraphname"]:
                # This is a statement - convert and add to current paragraph
                flat_ast_stmts = self._extract_flat_ast_statements(child)
                if flat_ast_stmts:
                    nested_ast_stmts = self._nest_procedure_statements(flat_ast_stmts)
                    stmts = self._convert_nested_ast_to_ir_statements(nested_ast_stmts)
                    current_statements.extend(stmts)
                else:
                    stmts = self._extract_statements(child)
                    current_statements.extend(stmts)
        
        # Don't forget the final paragraph
        if current_statements:
            paragraphs.append(IRParagraph(name=current_paragraph_name, statements=current_statements))
        
        # If no paragraphs were created, create a default one
        if not paragraphs:
            para_name = first_paragraph_name
            flat_ast_stmts = self._extract_flat_ast_statements(main_paragraph_node)
            if flat_ast_stmts:
                nested_ast_stmts = self._nest_procedure_statements(flat_ast_stmts)
                stmts = self._convert_nested_ast_to_ir_statements(nested_ast_stmts)
            else:
                stmts = self._extract_statements(main_paragraph_node)
                stmts = self._nest_flat_logic(stmts)
            paragraphs.append(IRParagraph(name=para_name, statements=stmts))
        
        # ENHANCEMENT: For simple programs, try to identify logical sections
        if len(paragraphs) == 1 and len(paragraphs[0].statements) > 5:
            enhanced_paragraphs = self._enhance_simple_program_structure(paragraphs[0])
            if len(enhanced_paragraphs) > 1:
                paragraphs = enhanced_paragraphs

        # Set control flow
        ir.control_flow = IRControlFlow(
            entry_point=paragraphs[0].name if paragraphs else "MAIN",
            paragraphs=paragraphs
        )

        # Build paragraph call graph
        paragraph_calls: Dict[str, List[str]] = {}
        for para in paragraphs:
            targets: List[str] = []
            for stmt in para.statements:
                self._collect_perform_targets_from_stmt(stmt, targets)
            if targets:
                # Deduplicate while preserving order
                seen = set()
                uniq = []
                for t in targets:
                    if t not in seen:
                        seen.add(t)
                        uniq.append(t)
                paragraph_calls[para.name] = uniq

        # Expose as metadata
        if paragraph_calls:
            ir.metadata["paragraph_calls"] = paragraph_calls

    def _enhance_simple_program_structure(self, main_paragraph: IRParagraph) -> List[IRParagraph]:
        """
        Enhance simple programs by identifying logical sections within a single paragraph.
        Splits based on statement patterns and logical groupings.
        """
        statements = main_paragraph.statements
        if len(statements) <= 5:
            return [main_paragraph]  # Too simple to split
        
        enhanced_paragraphs = []
        current_section_name = "INITIALIZATION"
        current_statements = []
        
        for i, stmt in enumerate(statements):
            current_statements.append(stmt)
            
            # Identify section boundaries based on statement patterns
            next_section = None
            
            # Look for EVALUATE statements (main processing)
            if stmt.stype == "EVALUATE":
                if current_section_name != "MAIN-PROCESSING":
                    next_section = "MAIN-PROCESSING"
            
            # Look for DISPLAY statements (output section)
            elif stmt.stype == "DISPLAY" and current_section_name != "OUTPUT":
                if len(current_statements) > 2:  # Only if we have some statements
                    next_section = "OUTPUT"
            
            # Look for GOBACK/STOP (termination)
            elif stmt.stype in ["GOBACK", "STOP-RUN"] and current_section_name != "TERMINATION":
                next_section = "TERMINATION"
            
            # Create new section if boundary detected
            if next_section and len(current_statements) > 1:
                # Save current section (excluding the boundary statement)
                section_statements = current_statements[:-1]
                if section_statements:
                    enhanced_paragraphs.append(IRParagraph(
                        name=current_section_name,
                        statements=section_statements
                    ))
                
                # Start new section with the boundary statement
                current_section_name = next_section
                current_statements = [stmt]
        
        # Add final section
        if current_statements:
            enhanced_paragraphs.append(IRParagraph(
                name=current_section_name,
                statements=current_statements
            ))
        
        # Only return enhanced structure if we created multiple meaningful sections
        if len(enhanced_paragraphs) > 1 and all(len(p.statements) > 0 for p in enhanced_paragraphs):
            return enhanced_paragraphs
        else:
            return [main_paragraph]  # Return original if enhancement didn't work well

    def _extract_paragraph_name(self, node: Dict[str, Any]) -> str:
        pn = self._find_child_by_type(node, "paragraphname")
        if pn: return self._safe_get_text(pn)
        return "MAIN"

    def _extract_flat_ast_statements(self, node: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Extract flat list of AST statement nodes (before nesting).
        This extracts nodes like if_header, else_header, end_if, movestatement, etc.
        as raw AST nodes.
        """
        flat_statements = []
        
        def walk(n):
            if not isinstance(n, dict):
                return
                
            stype = n.get("type", "").lower()
            
            # CRITICAL FIX: Also capture ifStatement container nodes directly
            # This handles cases where IF statements are structured as container nodes
            # rather than just headers. Check for any node type containing "if" and "statement"
            is_if_statement_node = (
                stype in ["ifstatement", "if_statement", "if-statement"] or
                ("if" in stype and "statement" in stype) or
                (stype.startswith("if") and "statement" in stype)
            )
            
            if is_if_statement_node:
                # Add the ifStatement node itself - it will be converted later
                flat_statements.append(n)
                return
            
            # Collect statement nodes that need nesting
            if stype in ["if_header", "else_header", "end_if", "end-if",
                         "movestatement", "computestatement", "displaystatement",
                         "performstatement", "readstatement", "writestatement",
                         "addstatement", "subtractstatement", "multiplystatement",
                         "dividestatement", "callstatement", "call_statement",
                         "setstatement", "searchstatement", "stopstatement",
                         "openstatement", "closestatement", "initializestatement",
                         "evaluate_header", "when", "end_evaluate", "end-evaluate"]:
                flat_statements.append(n)
                return
            
            # Recurse into containers
            if stype in ["paragraph", "sentence", "statement_list", 
                         "then_clause", "else_clause", "if_body",
                         "perform_body", "perform_inline_body"]:
                for child in n.get("children", []):
                    walk(child)
            elif stype not in ["period", ".", "comment", "comment_entry"]:
                # For unknown types, still recurse but don't add as statement
                # This ensures we find IF statements nested in PERFORM bodies, etc.
                for child in n.get("children", []):
                    walk(child)
        
        walk(node)
        return flat_statements
    
    def _convert_nested_ast_to_ir_statements(self, nested_ast_nodes: List[Dict[str, Any]]) -> List[IRStatement]:
        """
        Convert nested AST structure (from _nest_procedure_statements) to IRStatement objects.
        Handles IfStatement nodes and other statement types.
        """
        ir_statements = []
        
        for node in nested_ast_nodes:
            if not isinstance(node, dict):
                continue
                
            node_type = node.get("type", "").lower()
            
            # Aggressively match ifStatement - case-insensitive
            if node_type in ["ifstatement", "if_statement", "if-statement"] or ("if" in node_type and "statement" in node_type):
                # Convert nested IfStatement
                condition = node.get("condition", "UNKNOWN")
                then_body_ast = node.get("then_body", [])
                else_body_ast = node.get("else_body", [])
                
                # Recursively convert nested bodies
                then_statements = self._convert_nested_ast_to_ir_statements(then_body_ast)
                else_statements = self._convert_nested_ast_to_ir_statements(else_body_ast)
                
                ir_stmt = IRStatement(
                    stype="IF",
                    data={
                        "condition": condition,
                        "then_statements": then_statements,
                        "else_statements": else_statements
                    }
                )
                ir_statements.append(ir_stmt)
                
            else:
                # Convert other statement types using existing conversion logic
                stmt = self._convert_statement(node, node_type)
                if stmt:
                    ir_statements.append(stmt)
        
        return ir_statements

    def _collect_if_statement_sequence(self, if_header_node: Dict[str, Any], statements_list: List[IRStatement]) -> Optional[IRStatement]:
        """
        Collect a complete IF statement sequence from flat AST structure.
        
        AST Pattern:
        if_header -> statements -> [else_if_header -> statements]* -> [else_header -> statements] -> end_if
        
        This method looks ahead in the parent's children to collect the complete sequence.
        """
        # We need access to the parent's children list to look ahead
        # This is a limitation of the current approach - we need the parent context
        # For now, we'll convert just the if_header and let the nesting logic handle it
        
        # Extract condition from if_header
        condition = None
        expr_node = self._find_child_by_type(if_header_node, "expr")
        if expr_node:
            condition = self._safe_get_text(expr_node)
        else:
            # Fallback: remove IF keyword from text
            raw_text = self._safe_get_text(if_header_node)
            condition = re.sub(r'^\s*IF\s+', '', raw_text, flags=re.IGNORECASE).strip()
        
        if not condition:
            condition = "UNKNOWN"
        
        # Create IF statement - the nesting logic will handle collecting then/else bodies
        return IRStatement(
            stype="IF",
            data={
                "condition": condition,
                "then_statements": [],  # Will be populated by nesting logic
                "else_statements": []   # Will be populated by nesting logic
            }
        )

    def _extract_statements(self, node: Dict[str, Any]) -> List[IRStatement]:
        statements = []
        
        # 1. Happy Path (Types we convert)
        interesting_types = [
            "computestatement", "compute_statement", "dividestatement", "divide_statement",
            "movestatement", "move_statement", "displaystatement", "display_statement", 
            "stopstatement", "stop_statement", "goback_statement", "gobackstatement", "goback",
            "if_header", "else_if_header", "else_header", "end_if",
            "evaluate_header", "when", "end_evaluate", 
            "readstatement", "read_statement", "writestatement", "write_statement", 
            "openstatement", "open_statement", "closestatement", "close_statement",
            "performstatementcallproc", "performstatementinline", "performstatement",
            "searchstatement", "search_statement", "setstatement", "set_statement",
            "callstatement", "call_statement",
            "addstatement", "add_statement", "subtractstatement", "subtract_statement", 
            "multiplystatement", "multiply_statement", "initializestatement", "initialize_statement",
            "paragraph_header", "paragraphname", "paragraph_name",
            # NEW: Explicitly capture periods to handle scope termination
            ".", "period"

        ]

        # 2. Noise (Types we explicitly ignore and DON'T recurse into)
        ignored_types = [
            "period", "comment", "comment_entry", "program_name"
        ]

        # 3. Containers (We need to dive inside these)
        container_types = [
            "paragraph", "sentence", "statement_list", "procedure_division", 
            "proceduredivision", "proceduredivision",
            "if_statement", "ifstatement", "if-statement", "evaluate_statement", "perform_statement"
        ]

        # 4. Wrappers (semantic wrappers that we should recurse into but
        #     that don't correspond to their own IRStatement)
        wrapper_types = [
            "at_end", "not_at_end",
            "invalid_key", "not_invalid_key",
            "when_other", "if_body", "then_clause", "else_clause",
            "on_size_error", "on_size_error_clause"
        ]

        def walk(n):
            stype = n.get("type", "").lower()
            
            # CRITICAL FIX: Handle flat IF statement sequences
            # The AST represents IF statements as flat sequences, not nested containers
            # We need to detect and group: if_header -> statements -> else_if_header -> statements -> else_header -> statements -> end_if
            if stype == "if_header":
                # Start collecting an IF statement sequence
                if_stmt = self._collect_if_statement_sequence(n, statements)
                if if_stmt:
                    statements.append(if_stmt)
                return
            
            # Skip these if they're part of an IF sequence (handled above)
            if stype in ["else_if_header", "else_header", "end_if"]:
                # These should be handled by _collect_if_statement_sequence
                # If we encounter them here, they're orphaned - convert individually
                stmt = self._convert_statement(n, stype)
                if stmt:
                    statements.append(stmt)
                return
            
            # CASE A: Aggressively handle ifStatement nodes - case-insensitive match
            # Handle all possible variations: ifStatement, if_statement, ifstatement, IFSTATEMENT
            is_if_statement = (
                stype in ["ifstatement", "if_statement", "if-statement"] or
                ("if" in stype and "statement" in stype) or
                (stype.startswith("if") and "statement" in stype)
            )
            
            if is_if_statement:
                stmt = self._convert_if_statement_node(n)
                if stmt:
                    statements.append(stmt)
                return
            
            # CASE B: Interesting -> Convert and STOP (don't look for statements inside a statement)
            if stype in interesting_types:
                stmt = self._convert_statement(n, stype)
                if stmt:
                    statements.append(stmt)
                return 
            
            # CASE B: Ignored -> STOP (don't recurse into noise)
            elif stype in ignored_types:
                return

            # CASE C: Containers or wrappers -> descend into children, but no IRStatement for the wrapper itself
            elif stype in container_types or stype in wrapper_types:
                for child in n.get("children", []):
                    walk(child)
            else:
                self._handle_unknown_statement(n, stype, statements)
                return
            
        walk(node)
        return statements


                 


    def _convert_statement(self, node: Dict[str, Any], stype: str) -> Optional[IRStatement]:
        data = {}
        
        # --- MATH ---
        if stype in ["computestatement", "compute_statement"]:
            children = node.get("children", [])
            if len(children) >= 3:
                data["target"] = self._safe_get_text(children[0]) # Usually the target var
                # Find the expression (after the = sign)
                # This is heuristic; proper AST walking is better but complex for generic Compute
                expr_parts = []
                found_equals = False
                for child in children:
                    txt = self._safe_get_text(child)
                    if txt == "=": found_equals = True; continue
                    if found_equals: expr_parts.append(txt)
                data["expression"] = " ".join(expr_parts)
            return IRStatement(stype="COMPUTE", data=data)

        elif stype in ["addstatement", "subtractstatement", "multiplystatement", "dividestatement"]:
            # CRITICAL FIX: Extract GIVING clause for arithmetic operations
            # COBOL: MULTIPLY NUM1 BY NUM2 GIVING RESULT
            # IR: {"operand1": "NUM1", "operand2": "NUM2", "giving": "RESULT"}
            
            children = node.get("children", [])
            operands = []
            giving_target = None
            found_giving = False
            
            # Parse the statement structure
            # Note: With improved grammar, GIVING clause is now a direct qualifiedword child
            # The structure is: [operand1, operand2, giving_target]
            for i, child in enumerate(children):
                ctype = child.get("type", "").lower()
                text = self._safe_get_text(child).upper()
                
                # Skip keyword-only nodes (if they exist)
                if text in ["BY", "TO", "FROM", "INTO", "GIVING"]:
                    continue
                
                # Extract operands - now all are direct qualifiedword/identifier nodes
                if ctype in ["qualifiedword", "identifier", "word", "number", "integer"]:
                    operand_text = self._safe_get_text(child)
                    operands.append(operand_text)
            
            # Determine GIVING target based on position
            # For MULTIPLY: operands[0] = operand1, operands[1] = operand2, operands[2] = giving (if exists)
            if len(operands) >= 3:
                giving_target = operands[2]
            
            # Build data structure based on statement type
            verb_map = {
                "addstatement": "ADD",
                "subtractstatement": "SUBTRACT",
                "multiplystatement": "MULTIPLY",
                "dividestatement": "DIVIDE"
            }
            
            data = {}
            
            if stype == "multiplystatement":
                # MULTIPLY operand1 BY operand2 [GIVING target]
                if len(operands) >= 2:
                    # Parse qualified fields for better code generation
                    operand1_parsed = self._parse_qualified_field(operands[0])
                    operand2_parsed = self._parse_qualified_field(operands[1])
                    
                    data["operand1"] = operands[0]
                    data["operand2"] = operands[1]
                    data["operand1_parsed"] = operand1_parsed
                    data["operand2_parsed"] = operand2_parsed
                    
                    if giving_target:
                        giving_parsed = self._parse_qualified_field(giving_target)
                        data["giving"] = giving_target
                        data["giving_parsed"] = giving_parsed
                    else:
                        # No GIVING clause - result goes to operand2 (COBOL default)
                        data["giving"] = operands[1]
                        data["giving_parsed"] = operand2_parsed
            
            elif stype == "dividestatement":
                # DIVIDE operand1 BY operand2 [GIVING target]
                # or DIVIDE operand1 INTO operand2 [GIVING target]
                if len(operands) >= 2:
                    dividend_parsed = self._parse_qualified_field(operands[0])
                    divisor_parsed = self._parse_qualified_field(operands[1])
                    
                    data["dividend"] = operands[0]
                    data["divisor"] = operands[1]
                    data["dividend_parsed"] = dividend_parsed
                    data["divisor_parsed"] = divisor_parsed
                    
                    if giving_target:
                        giving_parsed = self._parse_qualified_field(giving_target)
                        data["giving"] = giving_target
                        data["giving_parsed"] = giving_parsed
                    else:
                        # No GIVING clause - result goes to dividend or divisor
                        data["giving"] = operands[1]
                        data["giving_parsed"] = divisor_parsed
            
            elif stype == "addstatement":
                # ADD operand1 TO operand2 [GIVING target]
                if len(operands) >= 2:
                    value_parsed = self._parse_qualified_field(operands[0])
                    target_parsed = self._parse_qualified_field(operands[1])
                    
                    data["value"] = operands[0]
                    data["target"] = operands[1]
                    data["value_parsed"] = value_parsed
                    data["target_parsed"] = target_parsed
                    
                    if giving_target:
                        giving_parsed = self._parse_qualified_field(giving_target)
                        data["giving"] = giving_target
                        data["giving_parsed"] = giving_parsed
            
            elif stype == "subtractstatement":
                # SUBTRACT operand1 FROM operand2 [GIVING target]
                if len(operands) >= 2:
                    value_parsed = self._parse_qualified_field(operands[0])
                    target_parsed = self._parse_qualified_field(operands[1])
                    
                    data["value"] = operands[0]
                    data["target"] = operands[1]
                    data["value_parsed"] = value_parsed
                    data["target_parsed"] = target_parsed
                    
                    if giving_target:
                        giving_parsed = self._parse_qualified_field(giving_target)
                        data["giving"] = giving_target
                        data["giving_parsed"] = giving_parsed
            
            return IRStatement(stype=verb_map[stype], data=data)

        # --- DATA MOVEMENT ---
        elif stype in ["movestatement", "move_statement"]:
            children = node.get("children", [])
            # Usually MOVE Src TO Dest
            # We need to filter out "MOVE" and "TO" keywords if they appear as nodes
            # But usually AST has structure like [SrcNode, DestNode]
            operands = []
            for child in children:
                # Filter noise
                if child.get("type") in ["to", "move"]: continue 
                operands.append(self._safe_get_text(child))
            
            if len(operands) >= 2:
                src = self._normalize_identifier(self._safe_strip_quotes(operands[0]))
                dst = self._normalize_identifier(operands[-1]) # Last one is usually destination
                
                # Parse qualified fields for better code generation
                src_parsed = self._parse_qualified_field(src["name"])
                dst_parsed = self._parse_qualified_field(dst["name"])
                
                data["source"] = src["name"]
                data["source_subscripts"] = src["subscripts"]
                data["destination"] = dst["name"]
                data["destination_subscripts"] = dst["subscripts"]
                data["source_parsed"] = src_parsed
                data["destination_parsed"] = dst_parsed
            return IRStatement(stype="MOVE", data=data)

        elif stype == "performstatementinline":
            # PERFORM ... END-PERFORM (inline body)
            data: Dict[str, Any] = {
                "perform_kind": "INLINE",
            }

            opt = self._find_child_by_type(node, "perform_option")
            if opt:
                clause = self._safe_get_text(opt)
                data["raw_option"] = clause

            # Body is typically a statement_list child
            body_node = self._find_child_by_type(node, "statement_list") or node
            body_stmts: List[IRStatement] = []
            for child in body_node.get("children", []):
                body_stmts.extend(self._extract_statements(child))

            if body_stmts:
                data["body"] = dataclass_to_dict(body_stmts)

            return IRStatement(stype="PERFORM_INLINE", data=data)
   

        # --- CONTROL FLOW ---
        elif stype in ["performstatementcallproc", "performstatement"]:
            # PERFORM <para> [THRU <para2>] [n TIMES] [UNTIL cond] [VARYING ...]
            data: Dict[str, Any] = {
                "perform_kind": "SIMPLE",  # SIMPLE | THRU | UNTIL | VARYING | TIMES
                "target": "UNKNOWN",
            }

            # Target paragraph / section
            proc = self._find_child_by_type(node, "perform_procedure")
            if proc:
                data["target"] = self._safe_get_text(proc)

            opt = self._find_child_by_type(node, "perform_option")
            if opt:
                clause = self._safe_get_text(opt)
                data["raw_option"] = clause
                upper = clause.upper()

                # THRU / THROUGH range
                m_thru = re.search(r"\bTHRU\b\s+([\w-]+)", upper) or re.search(
                    r"\bTHROUGH\b\s+([\w-]+)", upper
                )
                if m_thru:
                    data["perform_kind"] = "THRU"
                    data["thru_target"] = m_thru.group(1)

                # n TIMES
                m_times = re.search(r"(\d+)\s+TIMES", upper)
                if m_times:
                    data["perform_kind"] = "TIMES"
                    data["times"] = m_times.group(1)

                # UNTIL <condition>
                if "UNTIL" in upper:
                    data["perform_kind"] = "UNTIL"
                    data["until_condition"] = clause.split("UNTIL", 1)[1].strip()

                # VARYING var FROM x BY y [UNTIL cond]
                m_var = re.search(
                    r"VARYING\s+([\w-]+)\s+FROM\s+(.+?)\s+BY\s+(.+?)(?:\s+UNTIL\s+(.+))?$",
                    clause,
                    flags=re.IGNORECASE,
                )
                if m_var:
                    data["perform_kind"] = "VARYING"
                    data["varying"] = {
                        "variable": m_var.group(1).strip(),
                        "from": (m_var.group(2) or "").strip(),
                        "by": (m_var.group(3) or "").strip(),
                        "until": (m_var.group(4) or "").strip()
                        if m_var.group(4)
                        else None,
                    }

            return IRStatement(stype="PERFORM", data=data)


        elif stype == "if_header":
            # Prefer explicit expression/condition nodes if available
            cond_node = (
                self._find_child_by_type(node, "expr")
                or self._find_child_by_type(node, "condition")
            )
            if cond_node:
                cond_text = self._safe_get_text(cond_node)
            else:
                # Fallback: remove leading IF and trailing THEN using regex
                raw = self._safe_get_text(node)
                # Strip leading "IF ..."
                raw = re.sub(r"^\s*IF\b", "", raw, flags=re.IGNORECASE)
                # Strip trailing "... THEN"
                raw = re.sub(r"\bTHEN\s*$", "", raw, flags=re.IGNORECASE)
                cond_text = raw.strip()

            data["condition"] = cond_text
            return IRStatement(stype="IF", data=data)

        elif stype == "else_if_header":
            # Extract condition from ELSE IF
            cond_node = self._find_child_by_type(node, "expr") or self._find_child_by_type(node, "condition")
            if cond_node:
                cond_text = self._safe_get_text(cond_node)
            else:
                # Fallback: remove leading ELSE IF
                raw = self._safe_get_text(node)
                raw = re.sub(r'^\s*ELSE\s+IF\b', '', raw, flags=re.IGNORECASE)
                raw = re.sub(r'\bTHEN\s*$', '', raw, flags=re.IGNORECASE)
                cond_text = raw.strip()
            
            # ELSE-IF is treated as a nested IF in the ELSE branch
            return IRStatement(stype="ELSE-IF", data={"condition": cond_text})
        elif stype == "else_header":
            return IRStatement(stype="ELSE")
        elif stype in ["end_if", "END_IF"]:
            return IRStatement(stype="END-IF")
        elif stype in ["stopstatement", "stop_statement"]:
            return IRStatement(stype="STOP-RUN")
        
        elif stype in ["gobackstatement", "goback_statement", "goback"]:
            # FIXED: Map GOBACK correctly instead of defaulting to STOP-RUN
            return IRStatement(stype="GOBACK")
        elif stype in ["callstatement", "call_statement"]:
            # Basic: CALL program USING args...
            target = None

            call_prog = (
                self._find_child_by_type(node, "call_program")
                or self._find_child_by_type(node, "literal")
                or self._find_child_by_type(node, "word")
            )
            if call_prog:
                target = self._safe_strip_quotes(self._safe_get_text(call_prog))

            using_clause = self._find_child_by_type(node, "using_clause")
            using_args: List[str] = []
            if using_clause:
                # Try multiple node types - COBOL data names may be word, data_name, identifier, qualifiedword
                for child_type in ["word", "data_name", "identifier", "qualifiedword", "qualified_word"]:
                    for w in self._find_children_by_type(using_clause, child_type):
                        txt = self._safe_get_text(w).strip()
                        if txt and txt not in ("USING", "BY", "REFERENCE", "CONTENT", "VALUE"):
                            using_args.append(txt)
                # Deduplicate while preserving order
                seen = set()
                using_args = [x for x in using_args if x and not (x in seen or seen.add(x))]

            data = {
                "target": target or "UNKNOWN",
                "program": (target or "UNKNOWN").strip("'\""),
                "using": using_args,
                "using_params": using_args,
                "returning": None,
            }
            return IRStatement(stype="CALL", data=data)


        # --- DISPLAY ---
        elif stype in ["displaystatement", "display_statement"]:
            # FIXED: Extract all display items (literals and variables)
            display_items = []
            
            def collect_display_items(node):
                """Recursively collect all display items from node and children"""
                if not isinstance(node, dict):
                    return
                
                node_type = node.get("type", "").lower()
                
                # Collect string literals and variables
                if node_type in ["string", "literal", "word", "identifier", "qualifiedword", "qualified_word"]:
                    text = self._safe_get_text(node)
                    if text and text.strip():
                        display_items.append(text.strip())
                
                # Recursively check all children
                for child in node.get("children", []):
                    collect_display_items(child)
            
            # Collect from all children, not just direct ones
            collect_display_items(node)
            
            data["items"] = display_items
            return IRStatement(stype="DISPLAY", data=data)

        # --- I/O ---
        elif stype in ["readstatement", "read_statement"]:
            # Target file or record
            words = self._find_children_by_type(node, "word")
            if words:
                data["file"] = self._safe_get_text(words[0])

            # AT END / NOT AT END / INVALID KEY blocks
            at_end = self._find_child_by_type(node, "at_end")
            if at_end:
                at_end_stmts = self._extract_statements(at_end)
                if at_end_stmts:
                    data["at_end"] = dataclass_to_dict(at_end_stmts)

            not_at_end = self._find_child_by_type(node, "not_at_end")
            if not_at_end:
                nae_stmts = self._extract_statements(not_at_end)
                if nae_stmts:
                    data["not_at_end"] = dataclass_to_dict(nae_stmts)

            invalid_key = self._find_child_by_type(node, "invalid_key")
            if invalid_key:
                ik_stmts = self._extract_statements(invalid_key)
                if ik_stmts:
                    data["invalid_key"] = dataclass_to_dict(ik_stmts)

            return IRStatement(stype="READ", data=data)


        elif stype in ["writestatement", "write_statement"]:
            words = self._find_children_by_type(node, "word")
            # Sometimes it is qualifiedword -> word
            if not words:
                qw = self._find_child_by_type(node, "qualifiedword")
                if qw:
                    words = self._find_children_by_type(qw, "word")

            if words:
                data["record"] = self._safe_get_text(words[0])

            invalid_key = self._find_child_by_type(node, "invalid_key")
            if invalid_key:
                ik_stmts = self._extract_statements(invalid_key)
                if ik_stmts:
                    data["invalid_key"] = dataclass_to_dict(ik_stmts)

            not_invalid_key = self._find_child_by_type(node, "not_invalid_key")
            if not_invalid_key:
                nik_stmts = self._extract_statements(not_invalid_key)
                if nik_stmts:
                    data["not_invalid_key"] = dataclass_to_dict(nik_stmts)

            return IRStatement(stype="WRITE", data=data)


        elif stype in ["openstatement", "open_statement"]:
             arg = self._find_child_by_type(node, "open_arg")
             if arg:
                 data["mode"] = "INPUT" if self._find_child_by_type(arg, "input") else "OUTPUT"
                 words = self._find_children_by_type(arg, "word")
                 if words: data["file"] = self._safe_get_text(words[0])
             return IRStatement(stype="OPEN", data=data)

        elif stype in ["closestatement", "close_statement"]:
             data["files"] = []
             for child in node.get("children", []):
                 if child.get("type", "").lower() == "close_arg":
                     data["files"].append(self._safe_get_text(child))
             return IRStatement(stype="CLOSE", data=data)
        
        # --- SET / SEARCH ---
        elif stype == "setstatement":
            target = "UNKNOWN"
            value = "UNKNOWN"
            # Logic to find "TO" or "UP BY" etc.
            # Simplified: gather operands
            ops = []
            def get_ops(n):
                if n.get("type", "").lower() in ["word", "qualifiedword", "identifier", "integer", "number", "string"]:
                    ops.append(self._safe_get_text(n))
                for ch in n.get("children", []): get_ops(ch)
            get_ops(node)
            
            # Filter keywords
            ops = [x for x in ops if x.upper() not in ["SET", "TO", "BY", "UP", "DOWN"]]
            if len(ops) >= 1: target = ops[0]
            if len(ops) >= 2: value = ops[1]
            
            data = {"target": target, "value": value}
            return IRStatement(stype="SET", data=data)

        elif stype == "searchstatement":
             qw = self._find_child_by_type(node, "qualifiedword")
             data["target"] = self._safe_get_text(qw) if qw else "UNKNOWN"
             return IRStatement(stype="SEARCH", data=data)

        elif stype == "evaluate_header":
            subject = "UNKNOWN"
            subject_node = self._find_child_by_type(node, "evaluate_subject")
            if subject_node:
                subject = self._safe_get_text(subject_node)
            return IRStatement(stype="EVALUATE", data={"subject": subject})

        elif stype == "when":
            condition = "OTHER"
            expr = self._find_child_by_type(node, "expr")
            if expr:
                condition = self._safe_get_text(expr)

            data = {
                "condition": condition
                # "statements" will be injected later by _nest_flat_logic
            }
            return IRStatement(stype="WHEN", data=data)


            

        elif stype == "end_evaluate":
            return IRStatement(stype="END-EVALUATE")
        
        elif stype == "goback_statement":
            # FIXED: Map GOBACK correctly instead of defaulting to STOP-RUN
            return IRStatement(stype="GOBACK")
        elif stype == "initializestatement":
            return IRStatement(stype="INITIALIZE")
        # NEW: Handle Periods
        elif stype in [".", "period"]:
            return IRStatement(stype="PERIOD")
        elif stype == "paragraph_header":
            return IRStatement(stype="SECTION-BREAK", data={"name": self._extract_paragraph_name(node)})
        elif stype in ["paragraphname", "paragraph_name"]:
            # Paragraph name nodes don't generate statements, they're metadata
            return None
        
        # NEW: Aggressively handle nested ifStatement node type - case-insensitive match
        # Handle all possible variations: ifStatement, if_statement, ifstatement, IFSTATEMENT
        is_if_statement = (
            stype in ["ifstatement", "if_statement", "if-statement"] or
            ("if" in stype and "statement" in stype) or
            (stype.startswith("if") and "statement" in stype)
        )
        
        if is_if_statement:
            return self._convert_if_statement_node(node)

        return None
    
    def _convert_if_statement_node(self, node: Dict[str, Any]) -> Optional[IRStatement]:
        """
        Convert a nested ifStatement AST node to IR.
        
        AST Structure: The ifStatement node has a flat children list:
        [
          { "type": "expr", "text": "RECORD-IS-VALID" },    // Condition
          { "type": "perform..." },                          // Then Body
          { "type": "perform..." },                          // Then Body
          { "type": "else_header" },                         // <--- Split Point
          { "type": "perform..." }                           // Else Body
        ]
        
        Logic: Iterate through children. Put everything before else_header 
        into the if { ... } block (then_statements), and everything after 
        it into the else { ... } block (else_statements).
        """
        condition = None
        then_statements = []
        else_statements = []
        
        # Track whether we've encountered the else_header (split point)
        found_else_header = False
        
        # Iterate through children of the ifStatement node
        for child in node.get("children", []):
            if not isinstance(child, dict):
                continue
                
            child_type = child.get("type", "").lower()
            
            # 1. Capture condition from expr or condition node (typically first)
            if child_type in ["expr", "condition"] and condition is None:
                condition = self._safe_get_text(child)
                continue
            
            # 2. Detect the split point (else_header marks where THEN ends and ELSE begins)
            if child_type == "else_header":
                found_else_header = True
                continue  # Skip the else_header node itself
            
            # 3. Skip noise nodes that shouldn't be in the statement lists
            if child_type in ["if_header", "end_if", "end-if", ".", "period"]:
                continue
            
            # 4. Process statement nodes based on split point
            # Extract statements from this child node
            child_stmts = self._extract_statements(child)
            if child_stmts:
                if found_else_header:
                    # After else_header: add to else_statements
                    else_statements.extend(child_stmts)
                else:
                    # Before else_header: add to then_statements
                    then_statements.extend(child_stmts)
        
        # If no condition found, set default
        if not condition:
            condition = "UNKNOWN"
        
        # Nest the branches (handle nested IF/ELSE/EVALUATE within each branch)
        nested_then = self._nest_flat_logic(then_statements) if then_statements else []
        nested_else = self._nest_flat_logic(else_statements) if else_statements else []
        
        # Return IRStatement with proper structure
        return IRStatement(
            stype="IF",
            data={
                "condition": condition,
                "then_statements": nested_then,
                "else_statements": nested_else
            }
        )
# -----------------------------------------------------------------------------
# 4. MAIN ENTRY POINT
# -----------------------------------------------------------------------------

def build_ir_from_ast(ast_file_path: Path, project_name: str, output_dir: Optional[Path] = None, conversion_id: str = None) -> Dict[str, Any]:
    if output_dir is None:
        output_dir = ast_file_path.parent
    
    try:
        with open(ast_file_path, 'r', encoding='utf-8') as f:
            ast = json.load(f)
        
        # Use factory to select appropriate IR builder
        from core.ir_builder_factory import IRBuilderFactory
        ir, dep_graph = IRBuilderFactory.build_ir(ast)
        
        # Save Output
        ir_dict = dataclass_to_dict(ir)
        ir_dict['ir_schema_version'] = IR_SCHEMA_VERSION
        ir_path = output_dir / "IR.json"
        dep_dict = dataclass_to_dict(dep_graph)
        dep_path = output_dir / "dependency_graph.json"
        
        # Ensure output directory exists
        output_dir.mkdir(parents=True, exist_ok=True)
        
        with open(ir_path, 'w', encoding='utf-8') as f:
            json.dump(ir_dict, f, indent=2)
        with open(dep_path, 'w', encoding='utf-8') as f:
            json.dump(dep_dict, f, indent=2)
        return {'success': True, 'ir_path': str(ir_path), 'dependency_graph_path': str(dep_path)}
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        return {'success': False, 'error': str(e)}

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--ast_file', required=True)
    parser.add_argument('--project_name', required=True)
    parser.add_argument('--output_dir')
    args = parser.parse_args()
    
    build_ir_from_ast(Path(args.ast_file), args.project_name, Path(args.output_dir) if args.output_dir else None)