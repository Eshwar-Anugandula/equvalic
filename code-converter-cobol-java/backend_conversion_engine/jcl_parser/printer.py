"""
Pretty printer for JCL AST nodes.

Formats typed AST nodes back into syntactically valid JCL source text,
respecting column alignment rules, continuation line limits, and
in-statement comment preservation.

Rules (from IBM z/OS JCL Reference):
- Columns 1–2: ``//`` for JCL statements, ``/*`` for JES control.
- Name field: columns 3–10 (right-padded with spaces).
- Operation keyword: starts at column 12 (or after name + space).
- Operand field: starts after operation + space.
- Content must not exceed column 71; continuation lines are emitted
  when parameters would overflow.
- Continuation lines start with ``//`` in columns 1–2, blanks through
  column 15, and continued content at column 16.

Requirements: 3.1, 3.2, 3.3, 3.4
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from .ast import (
    AstNode,
    JclConcatDD,
    JclDD,
    JclIf,
    JclInclude,
    JclJcllib,
    JclJesControl,
    JclJob,
    JclNull,
    JclProc,
    JclSet,
    JclStep,
)

# Column limits (1-indexed in JCL, 0-indexed in Python strings)
_MAX_CONTENT_COL = 71  # last usable content column
_CONT_START_COL = 15   # 0-indexed column where continuation content begins
_OP_START_COL = 11     # 0-indexed column where operation keyword begins


# ---------------------------------------------------------------------------
# Value serialisation helpers
# ---------------------------------------------------------------------------


def _escape_string(value: str) -> str:
    """Re-escape a string value for JCL output.

    If the value contains spaces, commas, parentheses, or single quotes
    it must be wrapped in single quotes with internal quotes doubled.
    """
    needs_quoting = (
        " " in value
        or "," in value
        or "(" in value
        or ")" in value
        or "'" in value
    )
    if needs_quoting:
        escaped = value.replace("'", "''")
        return f"'{escaped}'"
    return value


def _format_value(value: Any) -> str:
    """Serialize a parameter value back to JCL text.

    Handles plain strings, lists (tuples), and nested structures.
    """
    if isinstance(value, list):
        inner = ",".join(_format_value(v) for v in value)
        return f"({inner})"
    if isinstance(value, tuple) and len(value) == 2:
        # key=value inside a tuple
        return f"{value[0]}={_format_value(value[1])}"
    s = str(value)
    # Symbolic refs and temp DSN refs pass through as-is
    if s.startswith("&"):
        return s
    return _escape_string(s)


def _format_params(params: Dict[str, Any], positionals: Optional[List[Any]] = None) -> str:
    """Build a comma-separated parameter string from a params dict.

    Positional params (stored under ``__positional__``) are emitted first,
    followed by keyword params in insertion order.
    """
    parts: List[str] = []

    # Positional params first
    pos = positionals or params.pop("__positional__", None)
    if pos:
        for v in pos:
            parts.append(_format_value(v))

    # Keyword params
    for key, val in params.items():
        if key == "__positional__":
            continue
        parts.append(f"{key}={_format_value(val)}")

    return ",".join(parts)


# ---------------------------------------------------------------------------
# Line-wrapping with continuation
# ---------------------------------------------------------------------------


def _wrap_statement(prefix: str, operands: str, comment: Optional[str] = None) -> List[str]:
    """Wrap a JCL statement into lines respecting the column 71 limit.

    Parameters
    ----------
    prefix : str
        Everything before the operand field, e.g. ``"//JOBNAME  JOB "``.
    operands : str
        The comma-separated operand string.
    comment : str, optional
        In-statement comment to append after operands.

    Returns
    -------
    list of str
        One or more JCL lines, each at most 71 characters of content.
    """
    if not operands and not comment:
        line = prefix.rstrip()
        return [line]

    # Try fitting everything on one line
    full = prefix + operands
    if comment:
        full = full + " " + comment
    if len(full) <= _MAX_CONTENT_COL:
        return [full]

    # Need continuation — split on comma boundaries
    lines: List[str] = []
    cont_prefix = "//" + " " * (_CONT_START_COL - 2)  # "//             "

    # Split operands by top-level commas (not inside parens/quotes)
    fragments = _split_operands(operands)

    current = prefix
    for i, frag in enumerate(fragments):
        sep = "," if i < len(fragments) - 1 else ""
        candidate = current + frag + sep

        if len(candidate) <= _MAX_CONTENT_COL:
            current = candidate
        elif current.rstrip() == prefix.rstrip() or current.rstrip() == cont_prefix.rstrip():
            # First fragment on this line — must emit it even if long,
            # but try to break it at column 71 with a continuation.
            current = candidate
            # Force-break if the single fragment overflows
            while len(current) > _MAX_CONTENT_COL:
                # Break at column 71 boundary
                break_at = _MAX_CONTENT_COL
                lines.append(current[:break_at])
                current = cont_prefix + current[break_at:]
        else:
            # Flush current line and start a new continuation
            lines.append(current.rstrip())
            current = cont_prefix + frag + sep

    # Append comment to last line if it fits
    if comment:
        with_comment = current + " " + comment
        if len(with_comment) <= _MAX_CONTENT_COL:
            current = with_comment
        else:
            lines.append(current.rstrip())
            current = cont_prefix + comment

    lines.append(current.rstrip())
    return lines


def _split_operands(operands: str) -> List[str]:
    """Split an operand string on top-level commas.

    Commas inside parentheses or quoted strings are not split points.
    Each returned fragment does NOT include the trailing comma.
    """
    fragments: List[str] = []
    depth = 0
    in_quote = False
    start = 0

    for i, ch in enumerate(operands):
        if in_quote:
            if ch == "'" and i + 1 < len(operands) and operands[i + 1] == "'":
                pass  # escaped quote — skip
            elif ch == "'":
                in_quote = False
        else:
            if ch == "'":
                in_quote = True
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth = max(0, depth - 1)
            elif ch == "," and depth == 0:
                fragments.append(operands[start:i])
                start = i + 1

    # Last fragment
    if start <= len(operands):
        fragments.append(operands[start:])

    return fragments


# ---------------------------------------------------------------------------
# Statement prefix builder
# ---------------------------------------------------------------------------


def _stmt_prefix(name: str, operation: str) -> str:
    """Build the ``//NAME    OP `` prefix for a JCL statement.

    The name field occupies columns 3–10 (indices 2–9), right-padded.
    The operation keyword starts at column 12 (index 11) at the earliest.
    """
    # Columns 1-2 are "//"
    if name:
        # Pad name to at least 8 chars so operation lands at column 12
        padded_name = name.ljust(8)
        prefix = f"//{padded_name} {operation} "
    else:
        # Blank name — pad to column 12
        prefix = f"//{'':8s} {operation} "
    return prefix


# ---------------------------------------------------------------------------
# Per-node formatters
# ---------------------------------------------------------------------------


def _print_job(node: JclJob) -> List[str]:
    """Format a JclJob node."""
    prefix = _stmt_prefix(node.job_name, "JOB")

    # Rebuild params: accounting as first positional, then keyword params
    params = dict(node.params) if node.params else {}
    positionals: List[Any] = []
    if node.accounting:
        positionals.append(node.accounting)
    if node.job_class and node.job_class != "A":
        params["CLASS"] = node.job_class
    elif "CLASS" not in params and node.job_class != "A":
        params["CLASS"] = node.job_class

    operands = _format_params(params, positionals)
    return _wrap_statement(prefix, operands, node.inline_comment)


def _print_step(node: JclStep) -> List[str]:
    """Format a JclStep (EXEC) node."""
    prefix = _stmt_prefix(node.step_name, "EXEC")

    params = dict(node.params) if node.params else {}
    positionals: List[Any] = []

    if node.pgm:
        params["PGM"] = node.pgm
    elif node.proc:
        # If proc is set and no PGM, emit as positional proc name
        positionals.append(node.proc)

    if node.cond:
        params["COND"] = node.cond
    if node.parm:
        params["PARM"] = node.parm

    operands = _format_params(params, positionals)
    return _wrap_statement(prefix, operands, node.inline_comment)


def _print_dd(node: JclDD, name: str = "") -> List[str]:
    """Format a JclDD node.

    Parameters
    ----------
    name : str
        Override for the DD name (used by JclConcatDD which has blank name).
    """
    dd_name = name if name is not None else node.dd_name
    if dd_name is None:
        dd_name = ""
    prefix = _stmt_prefix(dd_name or node.dd_name, "DD")

    params = dict(node.params) if node.params else {}

    # Re-inject well-known fields that were extracted by the transformer
    if node.dsn:
        params["DSN"] = node.dsn
    if node.disp:
        params["DISP"] = node.disp
    if node.sysout is not None:
        params["SYSOUT"] = node.sysout
    if node.space:
        params["SPACE"] = node.space

    # Instream data: emit DD * or DD DATA,DLM=xx
    if node.instream_data is not None:
        if node.instream_delimiter and node.instream_delimiter not in ("/*", "//"):
            operands = f"DATA,DLM={node.instream_delimiter}"
        elif node.instream_delimiter == "//":
            operands = "DATA"
        else:
            operands = "*"
        lines = _wrap_statement(prefix, operands, node.inline_comment)
        # Append verbatim instream data
        for data_line in node.instream_data.splitlines(keepends=False):
            lines.append(data_line)
        # Append delimiter
        if node.instream_delimiter and node.instream_delimiter not in ("/*", "//"):
            lines.append(node.instream_delimiter)
        elif node.instream_delimiter == "//":
            pass  # DATA blocks end at next // line — no explicit delimiter
        else:
            lines.append("/*")
        return lines

    operands = _format_params(params)
    return _wrap_statement(prefix, operands, node.inline_comment)


def _print_concat_dd(node: JclConcatDD) -> List[str]:
    """Format a concatenated DD (blank name field)."""
    return _print_dd(node.dd, name="")


def _print_set(node: JclSet) -> List[str]:
    """Format a SET statement."""
    prefix = _stmt_prefix("", "SET")
    assignments = ",".join(f"{k}={_escape_string(v)}" for k, v in node.assignments.items())
    return _wrap_statement(prefix, assignments, node.inline_comment)


def _print_proc(node: JclProc) -> List[str]:
    """Format a PROC statement (just the PROC line, not the body)."""
    prefix = _stmt_prefix(node.proc_name, "PROC")
    defaults = ",".join(f"{k}={_escape_string(v)}" for k, v in node.defaults.items())
    lines = _wrap_statement(prefix, defaults, node.inline_comment)

    # Print body statements
    for child in node.body:
        lines.extend(_print_node(child))

    # PEND
    lines.extend(_wrap_statement(_stmt_prefix("", "PEND"), ""))
    return lines


def _print_if(node: JclIf) -> List[str]:
    """Format an IF/THEN/ELSE/ENDIF construct."""
    prefix = _stmt_prefix("", "IF")
    operands = f"({node.condition_text}) THEN"
    lines = _wrap_statement(prefix, operands, node.inline_comment)

    # Then body
    for child in node.then_body:
        lines.extend(_print_node(child))

    # Else body
    if node.else_body:
        lines.extend(_wrap_statement(_stmt_prefix("", "ELSE"), ""))
        for child in node.else_body:
            lines.extend(_print_node(child))

    # ENDIF
    lines.extend(_wrap_statement(_stmt_prefix("", "ENDIF"), ""))
    return lines


def _print_include(node: JclInclude) -> List[str]:
    """Format an INCLUDE MEMBER= statement."""
    prefix = _stmt_prefix("", "INCLUDE")
    operands = f"MEMBER={node.member_name}"
    return _wrap_statement(prefix, operands, node.inline_comment)


def _print_jcllib(node: JclJcllib) -> List[str]:
    """Format a JCLLIB ORDER= statement."""
    prefix = _stmt_prefix("", "JCLLIB")
    if len(node.order) == 1:
        operands = f"ORDER={node.order[0]}"
    else:
        inner = ",".join(node.order)
        operands = f"ORDER=({inner})"
    return _wrap_statement(prefix, operands, node.inline_comment)


def _print_jes_control(node: JclJesControl) -> List[str]:
    """Format a JES control statement — preserved as original text."""
    return [node.original_text.rstrip()]


def _print_null(node: JclNull) -> List[str]:
    """Format a null statement."""
    line = "//"
    if node.inline_comment:
        line = line + " " + node.inline_comment
    return [line]


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------

_PRINTERS = {
    JclJob: _print_job,
    JclStep: _print_step,
    JclDD: _print_dd,
    JclConcatDD: _print_concat_dd,
    JclSet: _print_set,
    JclProc: _print_proc,
    JclIf: _print_if,
    JclInclude: _print_include,
    JclJcllib: _print_jcllib,
    JclJesControl: _print_jes_control,
    JclNull: _print_null,
}


def _print_node(node: AstNode) -> List[str]:
    """Dispatch a single AST node to its formatter."""
    printer = _PRINTERS.get(type(node))
    if printer is None:
        # Unknown node type — emit as a comment with the repr
        return [f"//* UNKNOWN NODE: {type(node).__name__}"]
    return printer(node)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def print_jcl(nodes: Sequence[AstNode]) -> str:
    """Format a list of AST nodes back into syntactically valid JCL source.

    Parameters
    ----------
    nodes : sequence of AstNode
        The AST nodes to print (typically from ``ParseResult.jobs`` or the
        full flat AST list).

    Returns
    -------
    str
        JCL source text with newlines.  Each line respects the column 71
        content limit.
    """
    lines: List[str] = []
    for node in nodes:
        lines.extend(_print_node(node))
    return "\n".join(lines) + "\n" if lines else ""
