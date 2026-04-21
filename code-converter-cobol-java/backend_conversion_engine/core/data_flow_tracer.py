"""
Data flow tracer: validates that COBOL data paths are preserved in generated Java.

Builds a lightweight data flow graph from the IR (source → transform → sink)
and checks that the generated Java has equivalent paths.  Catches bugs where
code compiles and has the right methods but data doesn't flow through them.

Flow model:
  - SOURCE: READ, ACCEPT, EXEC SQL SELECT, parameter input
  - TRANSFORM: MOVE, ADD, SUBTRACT, MULTIPLY, DIVIDE, COMPUTE, STRING, INSPECT
  - SINK: WRITE, REWRITE, DISPLAY, EXEC SQL INSERT/UPDATE/DELETE, CALL (output)

A "data path" is: SOURCE(field) → TRANSFORM*(field) → SINK(field).
The tracer checks that for each IR data path, the Java code contains
corresponding getter/setter/repository patterns.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

logger = logging.getLogger(__name__)


@dataclass
class DataFlowNode:
    """One node in the data flow graph."""
    role: str           # "source", "transform", "sink"
    stmt_type: str      # e.g. "READ", "MOVE", "WRITE"
    field_name: str     # COBOL field involved
    paragraph: str = ""


@dataclass
class DataFlowPath:
    """A source → transform* → sink chain for one field."""
    field_name: str
    source: Optional[DataFlowNode] = None
    transforms: List[DataFlowNode] = field(default_factory=list)
    sink: Optional[DataFlowNode] = None

    @property
    def is_complete(self) -> bool:
        return self.source is not None and self.sink is not None


@dataclass
class DataFlowReport:
    """Result of data flow validation for one program."""
    program_name: str
    total_paths: int
    complete_paths: int
    matched_in_java: int
    unmatched_paths: List[Dict[str, Any]] = field(default_factory=list)
    coverage_pct: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "program_name": self.program_name,
            "total_paths": self.total_paths,
            "complete_paths": self.complete_paths,
            "matched_in_java": self.matched_in_java,
            "unmatched_paths": self.unmatched_paths[:20],
            "coverage_pct": round(self.coverage_pct, 1),
        }


_SOURCE_TYPES = frozenset({"READ", "ACCEPT", "EXEC_SQL_SELECT", "RECEIVE"})
_TRANSFORM_TYPES = frozenset({
    "MOVE", "ADD", "SUBTRACT", "MULTIPLY", "DIVIDE", "COMPUTE",
    "STRING", "UNSTRING", "INSPECT", "SET",
})
_SINK_TYPES = frozenset({
    "WRITE", "REWRITE", "DISPLAY", "EXEC_SQL_INSERT", "EXEC_SQL_UPDATE",
    "EXEC_SQL_DELETE", "SEND", "CALL",
})


def _classify_stmt(stmt: Dict[str, Any]) -> Optional[str]:
    stype = (stmt.get("type") or stmt.get("stmt_type") or "").upper().replace(" ", "_")
    if stype in _SOURCE_TYPES or stype.startswith("EXEC_SQL") and "SELECT" in stype:
        return "source"
    if stype in _TRANSFORM_TYPES:
        return "transform"
    if stype in _SINK_TYPES or stype.startswith("EXEC_SQL") and any(k in stype for k in ("INSERT", "UPDATE", "DELETE")):
        return "sink"
    return None


def _extract_fields(stmt: Dict[str, Any]) -> List[str]:
    """Extract field names referenced by a statement."""
    fields: List[str] = []
    for key in ("target", "targets", "source", "from", "to", "identifier",
                "into", "from_field", "sending", "receiving"):
        val = stmt.get(key)
        if isinstance(val, str) and val:
            fields.append(val.upper().replace("-", "_"))
        elif isinstance(val, list):
            for v in val:
                if isinstance(v, str) and v:
                    fields.append(v.upper().replace("-", "_"))
    return fields


def build_data_flow_graph(ir_data: Dict[str, Any]) -> Dict[str, DataFlowPath]:
    """Build per-field data flow paths from IR paragraphs.

    Returns ``{FIELD_NAME: DataFlowPath}``.
    """
    paths: Dict[str, DataFlowPath] = {}
    pd = ir_data.get("procedure_division") or {}
    paragraphs = pd.get("paragraphs") or (ir_data.get("control_flow") or {}).get("paragraphs") or []

    for para in paragraphs:
        para_name = para.get("name", "?")
        for stmt in para.get("statements") or []:
            role = _classify_stmt(stmt)
            if not role:
                continue
            stype = (stmt.get("type") or stmt.get("stmt_type") or "").upper()
            for field_name in _extract_fields(stmt):
                path = paths.setdefault(field_name, DataFlowPath(field_name=field_name))
                node = DataFlowNode(role=role, stmt_type=stype, field_name=field_name, paragraph=para_name)
                if role == "source" and path.source is None:
                    path.source = node
                elif role == "transform":
                    path.transforms.append(node)
                elif role == "sink" and path.sink is None:
                    path.sink = node

    return paths


def _camel(cobol_name: str) -> str:
    parts = cobol_name.lower().replace("_", "-").split("-")
    return parts[0] + "".join(p.capitalize() for p in parts[1:])


def check_java_has_data_path(
    field_name: str,
    path: DataFlowPath,
    java_code: str,
) -> bool:
    """Check if the Java code contains patterns corresponding to this data path."""
    java_lower = java_code.lower()
    camel = _camel(field_name).lower()

    # Source check: getter or repository.find or scanner
    has_source = (
        f"get{camel}" in java_lower
        or "findby" in java_lower
        or "findall" in java_lower
        or "scanner" in java_lower
    ) if path.source else True

    # Sink check: setter or repository.save or println
    has_sink = (
        f"set{camel}" in java_lower
        or ".save(" in java_lower
        or "println" in java_lower
        or "insert" in java_lower
    ) if path.sink else True

    return has_source and has_sink


def validate_data_flow(
    ir_data: Dict[str, Any],
    java_code: str,
    program_name: str = "",
) -> DataFlowReport:
    """Validate that COBOL data paths are preserved in generated Java."""
    graph = build_data_flow_graph(ir_data)
    complete = {k: v for k, v in graph.items() if v.is_complete}
    matched = 0
    unmatched: List[Dict[str, Any]] = []

    for field_name, path in complete.items():
        if check_java_has_data_path(field_name, path, java_code):
            matched += 1
        else:
            unmatched.append({
                "field": field_name,
                "source": path.source.stmt_type if path.source else None,
                "sink": path.sink.stmt_type if path.sink else None,
                "transforms": len(path.transforms),
            })

    total = len(complete)
    pct = (matched / total * 100) if total > 0 else 100.0

    if unmatched:
        logger.warning(
            "[DataFlow] %s: %d/%d complete paths matched in Java (%.1f%%), %d unmatched",
            program_name, matched, total, pct, len(unmatched),
        )

    return DataFlowReport(
        program_name=program_name,
        total_paths=len(graph),
        complete_paths=total,
        matched_in_java=matched,
        unmatched_paths=unmatched,
        coverage_pct=pct,
    )
