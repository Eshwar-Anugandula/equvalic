"""Patch ir-schema/ir_schema/models.py to add exception handling dataclasses."""

import os

filepath = os.path.join("ir-schema", "ir_schema", "models.py")

with open(filepath, "r") as f:
    content = f.read()

# 1. Add EXEC_SQL and EXEC_CICS to IRStatementType enum (task 3.1)
if "EXEC_SQL" not in content:
    old_enum = '    UNKNOWN = "UNKNOWN"'
    new_enum = '    UNKNOWN = "UNKNOWN"\n    EXEC_SQL = "EXEC_SQL"\n    EXEC_CICS = "EXEC_CICS"'
    content = content.replace(old_enum, new_enum, 1)
    assert "EXEC_SQL" in content, "Failed to add EXEC_SQL"

# 2. Add IRErrorHandler, IRSqlContext, IRCicsContext before IRStatement (task 3.2)
if "class IRErrorHandler" not in content:
    old_stmt = """@dataclass
class IRStatement:
    \"\"\"Base statement class\"\"\"
    stmt_type: IRStatementType
    line_number: Optional[int] = None
    metadata: Dict[str, Any] = field(default_factory=dict)"""

    new_classes = '''@dataclass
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
    metadata: Dict[str, Any] = field(default_factory=dict)'''

    content = content.replace(old_stmt, new_classes, 1)
    assert "class IRErrorHandler" in content, "Failed to add IRErrorHandler"
    assert "class IRSqlContext" in content, "Failed to add IRSqlContext"
    assert "class IRCicsContext" in content, "Failed to add IRCicsContext"

with open(filepath, "w") as f:
    f.write(content)

print("Patch applied successfully!")
print(f"Total lines: {content.count(chr(10)) + 1}")
