"""COBOL-related data models."""

from dataclasses import dataclass
from typing import List, Dict, Any
from dataclasses_json import dataclass_json


@dataclass_json
@dataclass
class FieldReference:
    """Represents a field reference in COBOL IR."""
    
    field_name: str
    reference_type: str
    position: int


@dataclass_json
@dataclass
class CobolStatement:
    """Represents a COBOL statement in the IR."""
    
    statement_type: str
    content: str
    line_number: int
    metadata: Dict[str, Any]


@dataclass_json
@dataclass
class CobolIRParagraph:
    """Represents a COBOL IR paragraph with statements and metadata."""
    
    paragraph_name: str
    statements: List[CobolStatement]
    metadata: Dict[str, Any]
    field_references: List[FieldReference]