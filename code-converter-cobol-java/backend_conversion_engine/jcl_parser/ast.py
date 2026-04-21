"""
Typed AST node dataclasses for the JCL Lark grammar parser.

Extends the existing JclJob / JclStep / JclDD types from jcl_plugin.py
with additional fields while preserving full backward compatibility:
all new fields default to ``None`` or empty collections so that
downstream consumers that only read the original fields continue to
work unchanged.

New node types (JclProc, JclSet, JclIf, JclInclude, JclConcatDD,
JclJesControl, JclJcllib, JclNull) are purely additive.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


# ---------------------------------------------------------------------------
# Source-tracking helpers
# ---------------------------------------------------------------------------


@dataclass
class SourceLocation:
    """Maps an AST node back to original source."""

    line: int                              # 1-based logical line
    source_lines: List[int]                # Original physical lines
    source_member: Optional[str] = None    # INCLUDE member name, if expanded


@dataclass
class TodoMarker:
    """Sentinel for unresolvable constructs.

    Emitted when the parser cannot resolve or interpret a construct,
    carrying structured context for downstream Gate D handling.
    """

    kind: str              # "unresolved_proc" | "unresolved_include" | "parse_error" | …
    reason: str
    original_text: str
    source_line: int
    source_member: Optional[str] = None


# ---------------------------------------------------------------------------
# Base AST node
# ---------------------------------------------------------------------------


@dataclass
class AstNode:
    """Base for all JCL AST nodes."""

    location: Optional[SourceLocation] = None
    inline_comment: Optional[str] = None


# ---------------------------------------------------------------------------
# Existing types — extended with new fields (backward-compatible)
#
# Original required positional fields (e.g. dd_name, step_name, job_name)
# now default to "" because dataclass inheritance requires defaults after
# the parent's optional fields.  All NEW fields default to None or empty.
# ---------------------------------------------------------------------------


@dataclass
class JclDD(AstNode):
    """A single DD statement within a JCL step."""

    dd_name: str = ""
    dsn: Optional[str] = None
    disp: Optional[str] = None          # "SHR" | "(NEW,CATLG)" etc.
    sysout: Optional[str] = None        # Non-automatable -> TODO
    space: Optional[str] = None         # Non-automatable -> TODO
    params: Dict[str, Any] = field(default_factory=dict)
    instream_data: Optional[str] = None
    instream_delimiter: Optional[str] = None


@dataclass
class JclStep(AstNode):
    """A single EXEC step within a JCL job."""

    step_name: str = ""
    pgm: Optional[str] = None
    proc: Optional[str] = None
    dd_statements: List[JclDD] = field(default_factory=list)
    cond: Optional[str] = None
    parm: Optional[str] = None
    params: Dict[str, Any] = field(default_factory=dict)
    overrides: List[JclDD] = field(default_factory=list)


@dataclass
class JclJob(AstNode):
    """Top-level JCL job parsed from a JCL source file."""

    job_name: str = ""
    job_class: str = "A"
    steps: List[JclStep] = field(default_factory=list)
    symbolic_vars: Dict[str, str] = field(default_factory=dict)
    accounting: Optional[str] = None
    params: Dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# New types — all fields Optional or defaulted
# ---------------------------------------------------------------------------


@dataclass
class JclProc(AstNode):
    """Inline or cataloged PROC definition."""

    proc_name: str = ""
    defaults: Dict[str, str] = field(default_factory=dict)
    body: List[AstNode] = field(default_factory=list)


@dataclass
class JclSet(AstNode):
    """SET statement assigning symbolic variables."""

    assignments: Dict[str, str] = field(default_factory=dict)


@dataclass
class JclIf(AstNode):
    """IF/THEN/ELSE/ENDIF conditional construct."""

    condition_text: str = ""
    referenced_steps: List[str] = field(default_factory=list)
    predicate_kind: Optional[str] = None   # "RC" | "ABEND" | "RUN" | "NOT_RUN"
    then_body: List[AstNode] = field(default_factory=list)
    else_body: List[AstNode] = field(default_factory=list)


@dataclass
class JclInclude(AstNode):
    """INCLUDE MEMBER= directive."""

    member_name: str = ""
    resolved: bool = False
    expanded_body: List[AstNode] = field(default_factory=list)


@dataclass
class JclConcatDD(AstNode):
    """A DD with blank name field, concatenated to the preceding named DD."""

    dd: JclDD = field(default_factory=JclDD)


@dataclass
class JclJesControl(AstNode):
    """Opaque JES2/JES3 control statement."""

    verb: str = ""                  # "JOBPARM" | "OUTPUT" | "ROUTE" | etc.
    original_text: str = ""


@dataclass
class JclJcllib(AstNode):
    """JCLLIB ORDER= statement."""

    order: List[str] = field(default_factory=list)


@dataclass
class JclNull(AstNode):
    """Null statement (// followed by whitespace only)."""

    pass


# ---------------------------------------------------------------------------
# Diagnostic / warning types
# ---------------------------------------------------------------------------


@dataclass
class ParseWarning:
    """Non-fatal diagnostic emitted during parsing."""

    code: str              # "W001" | "W002" | …
    message: str
    line: int
    severity: str = "warning"


@dataclass
class ParseError:
    """Structured parse error with source context."""

    message: str
    line: int
    column: Optional[int] = None
    expected: List[str] = field(default_factory=list)
    actual: Optional[str] = None
    source_member: Optional[str] = None
