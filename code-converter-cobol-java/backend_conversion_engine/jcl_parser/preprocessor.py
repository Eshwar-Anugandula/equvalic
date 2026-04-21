"""
JCL Preprocessor — Continuation assembly, comment stripping, line mapping.

Normalises raw JCL source before grammar parsing.  Produces clean,
single-line logical statements with accurate source-line tracking.

Column conventions (1-based JCL → 0-based Python):
    JCL col 1  → index 0
    JCL col 72 → index 71   (continuation indicator)
    JCL cols 73-80 → indices 72-79  (sequence numbers)
"""

from __future__ import annotations

import logging
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------


@dataclass
class LogicalStatement:
    """A single assembled logical JCL statement."""

    text: str                              # Assembled single-line statement
    source_lines: List[int]                # Original 1-based line numbers
    inline_comment: Optional[str] = None
    statement_type: str = "statement"      # "statement" | "jes_control" | "null"


@dataclass
class InstreamBlock:
    """Verbatim instream data captured from DD *, DD DATA, DLM=xx."""

    content: str                           # Verbatim instream data
    source_lines: List[int] = field(default_factory=list)
    delimiter: str = "/*"                  # "/*", "//", or custom DLM=xx
    spooled_path: Optional[Path] = None    # Set if block exceeded memory threshold


@dataclass
class PreprocessResult:
    """Output of the preprocessor stage."""

    statements: List[LogicalStatement] = field(default_factory=list)
    instream_blocks: Dict[int, InstreamBlock] = field(default_factory=dict)
    line_map: Dict[int, List[int]] = field(default_factory=dict)
    full_line_comments: List[Tuple[int, str]] = field(default_factory=list)



# ---------------------------------------------------------------------------
# Instream trigger detection
# ---------------------------------------------------------------------------

# Matches DD * or DD DATA with optional DLM= parameter.
# Group 1: "DATA" or None (for DD *)
# Group 2: DLM value if present
_DD_INSTREAM_RE = re.compile(
    r"""
    \bDD\s+
    (?:
        (DATA)                     # group 1: DATA keyword
        (?:\s*,\s*DLM\s*=\s*      # optional DLM= parameter
            (?:'([^']*)'|(\S{1,2}))  # group 2: quoted dlm, group 3: unquoted dlm
        )?
    |
        \*                         # DD * (no DATA keyword)
    )
    \s*(?:$|\s)                    # end of operands
    """,
    re.IGNORECASE | re.VERBOSE,
)


def _detect_instream_trigger(text: str) -> Optional[Tuple[str, str]]:
    """Detect if a statement triggers instream data capture.

    Returns ``(mode, delimiter)`` or ``None``.
    *mode* is ``"star"`` for ``DD *``, ``"data"`` for ``DD DATA``.
    *delimiter* is the termination string (``/*``, ``//``, or custom DLM value).
    """
    m = _DD_INSTREAM_RE.search(text)
    if m is None:
        return None

    has_data = m.group(1) is not None
    dlm = m.group(2) or m.group(3)

    if dlm:
        return ("data", dlm)
    if has_data:
        # DD DATA — terminated only by //
        return ("data", "//")
    # DD * — terminated by /* or //
    return ("star", "/*")


# ---------------------------------------------------------------------------
# Quote tracking helper
# ---------------------------------------------------------------------------


def _count_open_quotes(text: str) -> bool:
    """Return True if *text* has an unmatched opening single-quote.

    Escaped quotes ('' inside a string) are handled: two consecutive
    single-quotes inside an open string do NOT close it.
    """
    in_string = False
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "'":
            if in_string:
                # Check for '' escape
                if i + 1 < len(text) and text[i + 1] == "'":
                    i += 2  # skip escaped quote
                    continue
                in_string = False
            else:
                in_string = True
        i += 1
    return in_string


# ---------------------------------------------------------------------------
# In-statement comment extraction
# ---------------------------------------------------------------------------


def _extract_inline_comment(text: str) -> Tuple[str, Optional[str]]:
    """Split *text* into (operand_text, inline_comment).

    An in-statement comment is text after the operand field, separated by
    one or more spaces.  We must skip spaces inside quoted strings and
    parenthesised tuples.
    """
    in_string = False
    paren_depth = 0
    i = 0
    # Skip the name + operation fields at the start (// NAME OP ...)
    # We look for the first space-separated token after operands.
    # Strategy: walk through the text tracking quotes and parens.
    # After the operand field ends (we're outside quotes/parens and hit
    # a space), the rest is the inline comment.

    # First, skip leading "// NAME OP " prefix to find operand start.
    # The preprocessor has already stripped the // prefix and name/op
    # fields are part of the text.  We need to find where operands end.

    # Walk character by character.
    operand_started = False
    while i < len(text):
        ch = text[i]

        if ch == "'" and not in_string:
            in_string = True
            operand_started = True
            i += 1
            continue
        if ch == "'" and in_string:
            if i + 1 < len(text) and text[i + 1] == "'":
                i += 2  # skip ''
                continue
            in_string = False
            i += 1
            continue
        if in_string:
            i += 1
            continue

        if ch == "(":
            paren_depth += 1
            operand_started = True
            i += 1
            continue
        if ch == ")":
            paren_depth = max(0, paren_depth - 1)
            i += 1
            continue
        if paren_depth > 0:
            i += 1
            continue

        # Outside quotes and parens
        if ch == " ":
            if operand_started:
                # Potential comment start — but only if we're past the
                # operation keyword.  Look for the pattern: after operands
                # there's a space followed by non-space text.
                rest = text[i:].lstrip(" ")
                if rest:
                    return (text[:i].rstrip(), rest)
                # Trailing spaces only — no comment
                return (text.rstrip(), None)
            # Haven't started operands yet — skip leading spaces
            i += 1
            continue

        if ch == ",":
            # Comma means more operands follow — reset
            operand_started = True
            i += 1
            continue

        operand_started = True
        i += 1

    return (text.rstrip(), None)



# ---------------------------------------------------------------------------
# Strip sequence numbers (columns 73-80)
# ---------------------------------------------------------------------------


def _split_statement_fields(text: str) -> Optional[Dict[str, str]]:
    """Split a JCL statement into its constituent fields.

    Returns a dict with keys ``prefix``, ``name``, ``operation``,
    ``operands`` (any may be empty/None), or ``None`` if the text
    doesn't look like a JCL statement.

    The *text* is expected to start with ``//``.
    """
    if not text.startswith("//"):
        return None

    rest = text[2:]
    if not rest or rest.isspace():
        return {"prefix": "//", "name": "", "operation": "", "operands": ""}

    # Name field: starts at column 3 (index 0 of rest).
    # If column 3 is blank, there's no name.
    name = ""
    pos = 0
    if rest[0] != " ":
        # Read name (up to 8 chars, alphanumeric + @#$)
        while pos < len(rest) and rest[pos] != " ":
            pos += 1
        name = rest[:pos]

    # Skip blanks to find operation
    while pos < len(rest) and rest[pos] == " ":
        pos += 1

    # Operation field
    op_start = pos
    while pos < len(rest) and rest[pos] != " ":
        pos += 1
    operation = rest[op_start:pos]

    # Skip blanks to find operands
    while pos < len(rest) and rest[pos] == " ":
        pos += 1

    operands = rest[pos:]

    return {
        "prefix": "//",
        "name": name,
        "operation": operation,
        "operands": operands,
    }


def _rebuild_without_comment(
    full_text: str, original_operands: str, clean_operands: str
) -> str:
    """Rebuild statement text replacing operands (removing inline comment)."""
    # Find where the original operands start in the full text
    idx = full_text.find(original_operands)
    if idx == -1:
        return full_text
    return full_text[:idx] + clean_operands


# ---------------------------------------------------------------------------
# Strip sequence numbers (columns 73-80)
# ---------------------------------------------------------------------------


def _strip_sequence_numbers(line: str) -> str:
    """Remove columns 73-80 (0-based indices 72-79) from a line.

    Only strips if the line is long enough to have sequence numbers.
    Returns the content from columns 1-72 (indices 0-71).
    """
    if len(line) > 72:
        return line[:72]
    return line


# ---------------------------------------------------------------------------
# Continuation detection
# ---------------------------------------------------------------------------


def _has_continuation(line: str) -> bool:
    """Return True if *line* signals that the next line is a continuation.

    Two triggers:
    1. Non-blank character in column 72 (index 71).
    2. Trailing comma in the operand content before column 72.
    """
    # Column 72 continuation indicator (index 71)
    if len(line) > 71 and line[71] != " ":
        return True

    # Trailing comma before column 72
    # Strip the line up to column 72 and check for trailing comma
    content = line[:72] if len(line) > 72 else line
    stripped = content.rstrip()
    if stripped.endswith(","):
        return True

    return False


def _is_continuation_line(line: str) -> bool:
    """Return True if *line* is a valid continuation line.

    Continuation lines have ``//`` in columns 1-2 and blanks through
    at least column 3 (index 2).
    """
    if len(line) < 3:
        return False
    if line[0:2] != "//":
        return False
    # Column 3 (index 2) must be blank for a continuation line
    if line[2] != " ":
        return False
    return True


def _extract_continuation_content(line: str) -> str:
    """Extract the continued operand content from a continuation line.

    Content starts between columns 4 and 16 (indices 3-15).
    We find the first non-blank character in that range.
    """
    # The line has // in cols 1-2, blank in col 3.
    # Content starts at the first non-blank between indices 3 and 15.
    content_area = line[3:72] if len(line) > 72 else line[3:]
    return content_area.lstrip(" ")


# ---------------------------------------------------------------------------
# Main preprocess function
# ---------------------------------------------------------------------------


def preprocess(
    source: str,
    *,
    max_instream_bytes: int = 10_485_760,
) -> PreprocessResult:
    """Preprocess raw JCL source into logical statements.

    Parameters
    ----------
    source:
        Raw JCL source text (UTF-8).
    max_instream_bytes:
        Maximum bytes for an instream block before spooling to a temp
        file (default 10 MB).

    Returns
    -------
    PreprocessResult
        Assembled logical statements, instream blocks, line map, and
        full-line comments.
    """
    physical_lines = source.splitlines()
    result = PreprocessResult()

    # State tracking
    current_text: Optional[str] = None
    current_source_lines: List[int] = []
    pending_continuation = False
    pending_quote_continuation = False

    # Instream state
    in_instream = False
    instream_mode: Optional[str] = None       # "star" or "data"
    instream_delimiter: str = "/*"
    instream_lines: List[str] = []
    instream_source_lines: List[int] = []
    instream_stmt_index: int = -1
    instream_bytes: int = 0
    instream_spooled_path: Optional[Path] = None
    instream_tmpfile = None

    def _flush_statement() -> None:
        """Emit the current accumulated logical statement."""
        nonlocal current_text, current_source_lines
        nonlocal pending_continuation, pending_quote_continuation

        if current_text is None:
            return

        text = current_text
        stmt_type = "statement"

        # Detect null statement: just "//" with optional trailing blanks
        # At this point current_text still has the // prefix
        if text.rstrip() == "//":
            stmt_type = "null"

        # Extract inline comment from the statement text
        inline_comment: Optional[str] = None
        if stmt_type == "statement":
            # Only extract comments from regular statements, not null/jes.
            # Skip comment extraction for IF/ELSE/ENDIF — their operands
            # (the condition + THEN keyword) naturally contain spaces that
            # would be misidentified as inline comments.
            parts = _split_statement_fields(text)
            _op = (parts.get("operation") or "").upper() if parts else ""
            _skip_comment = _op in ("IF", "ELSE", "ENDIF")

            if not _skip_comment and parts and parts.get("operands"):
                operands = parts["operands"]
                clean_operands, comment = _extract_inline_comment(operands)
                if comment is not None:
                    inline_comment = comment
                    # Rebuild text without the inline comment
                    text = _rebuild_without_comment(text, operands, clean_operands)

        stmt = LogicalStatement(
            text=text.rstrip(),
            source_lines=list(current_source_lines),
            inline_comment=inline_comment,
            statement_type=stmt_type,
        )
        result.statements.append(stmt)
        idx = len(result.statements) - 1
        result.line_map[idx] = list(current_source_lines)

        current_text = None
        current_source_lines = []
        pending_continuation = False
        pending_quote_continuation = False

    def _flush_instream() -> None:
        """Emit the current instream block."""
        nonlocal in_instream, instream_lines, instream_source_lines
        nonlocal instream_bytes, instream_spooled_path, instream_tmpfile

        content: str
        spooled: Optional[Path] = None

        if instream_tmpfile is not None:
            # Finish writing to temp file
            instream_tmpfile.close()
            spooled = instream_spooled_path
            # Read back for the content field (or leave empty for large)
            content = ""
            logger.warning(
                "[JCL Preprocessor] Instream block at statement %d "
                "spooled to %s (%d bytes)",
                instream_stmt_index,
                spooled,
                instream_bytes,
            )
        else:
            content = "\n".join(instream_lines)

        block = InstreamBlock(
            content=content,
            source_lines=list(instream_source_lines),
            delimiter=instream_delimiter,
            spooled_path=spooled,
        )
        result.instream_blocks[instream_stmt_index] = block

        # Reset instream state
        in_instream = False
        instream_lines = []
        instream_source_lines = []
        instream_bytes = 0
        instream_spooled_path = None
        instream_tmpfile = None

    for line_idx, raw_line in enumerate(physical_lines):
        line_no = line_idx + 1  # 1-based

        # ---------------------------------------------------------------
        # Instream data mode — accumulate verbatim
        # ---------------------------------------------------------------
        if in_instream:
            terminated = False

            if instream_delimiter not in ("/*", "//"):
                # Custom DLM=xx — check if line starts with delimiter
                if raw_line.rstrip() == instream_delimiter or raw_line.startswith(instream_delimiter):
                    terminated = True
            elif instream_mode == "star":
                # DD * — terminated by /* or any line starting with //
                if raw_line.startswith("/*") or raw_line.startswith("//"):
                    terminated = True
            else:
                # DD DATA — terminated only by // (not /*)
                if raw_line.startswith("//"):
                    terminated = True

            if terminated:
                # Save delimiter before flush resets it
                was_custom_delimiter = instream_delimiter not in ("/*", "//")
                _flush_instream()
                # For custom delimiters, the delimiter line is consumed
                # and should not be processed as a JCL statement.
                # For /* and // delimiters, fall through to process as
                # a normal JCL line.
                if was_custom_delimiter:
                    continue
            else:
                # Accumulate verbatim — no stripping, no continuation
                instream_source_lines.append(line_no)
                line_bytes = len(raw_line.encode("utf-8")) + 1  # +1 for newline

                if instream_tmpfile is not None:
                    # Already spooling to disk
                    instream_tmpfile.write(raw_line + "\n")
                    instream_bytes += line_bytes
                elif instream_bytes + line_bytes > max_instream_bytes:
                    # Threshold exceeded — spool to temp file
                    tmp = tempfile.NamedTemporaryFile(
                        mode="w",
                        suffix=".jcl_instream",
                        delete=False,
                        encoding="utf-8",
                    )
                    instream_spooled_path = Path(tmp.name)
                    # Write accumulated lines so far
                    for prev_line in instream_lines:
                        tmp.write(prev_line + "\n")
                    tmp.write(raw_line + "\n")
                    instream_tmpfile = tmp
                    instream_lines = []
                    instream_bytes += line_bytes
                else:
                    instream_lines.append(raw_line)
                    instream_bytes += line_bytes
                continue

        # ---------------------------------------------------------------
        # Full-line comment: //* in columns 1-3
        # ---------------------------------------------------------------
        if len(raw_line) >= 3 and raw_line[0:3] == "//*":
            # Flush any pending statement first
            if pending_continuation or pending_quote_continuation:
                # Comments can appear between continuation lines in some
                # JCL dialects — we skip them but don't break continuation
                pass
            else:
                _flush_statement()
            result.full_line_comments.append((line_no, raw_line))
            continue

        # ---------------------------------------------------------------
        # JES control statement: /* in columns 1-2 (but not //*)
        # ---------------------------------------------------------------
        if len(raw_line) >= 2 and raw_line[0:2] == "/*":
            _flush_statement()
            stmt = LogicalStatement(
                text=raw_line.rstrip(),
                source_lines=[line_no],
                inline_comment=None,
                statement_type="jes_control",
            )
            result.statements.append(stmt)
            idx = len(result.statements) - 1
            result.line_map[idx] = [line_no]
            continue

        # ---------------------------------------------------------------
        # Strip sequence numbers (columns 73-80) for non-instream lines
        # ---------------------------------------------------------------
        line = _strip_sequence_numbers(raw_line)

        # ---------------------------------------------------------------
        # Continuation of previous statement
        # ---------------------------------------------------------------
        if pending_continuation or pending_quote_continuation:
            if _is_continuation_line(line):
                current_source_lines.append(line_no)
                cont_content = _extract_continuation_content(line)

                if pending_quote_continuation:
                    # Quoted string continuation — content starts at col 16
                    # (index 15), but we use whatever is there
                    current_text += cont_content
                else:
                    current_text += cont_content

                # Check if this continuation line itself continues
                pending_continuation = _has_continuation(line)
                # Check for open quotes spanning this line
                if not pending_continuation:
                    pending_quote_continuation = _count_open_quotes(current_text)
                    if pending_quote_continuation:
                        pending_continuation = True

                # If continuation is complete, check for instream trigger
                if not pending_continuation:
                    trigger = _detect_instream_trigger(current_text)
                    _flush_statement()
                    if trigger:
                        instream_mode, instream_delimiter = trigger
                        in_instream = True
                        instream_stmt_index = len(result.statements) - 1
                        instream_lines = []
                        instream_source_lines = []
                        instream_bytes = 0
                        instream_spooled_path = None
                        instream_tmpfile = None
                continue
            else:
                # Not a valid continuation line — flush what we have
                # and process this line as a new statement.
                # Check for instream trigger on the assembled statement.
                trigger = _detect_instream_trigger(current_text) if current_text else None
                _flush_statement()
                if trigger:
                    instream_mode, instream_delimiter = trigger
                    in_instream = True
                    instream_stmt_index = len(result.statements) - 1
                    instream_lines = []
                    instream_source_lines = []
                    instream_bytes = 0
                    instream_spooled_path = None
                    instream_tmpfile = None

        # ---------------------------------------------------------------
        # New statement
        # ---------------------------------------------------------------
        # Check if line starts with //
        if len(line) >= 2 and line[0:2] == "//":
            _flush_statement()

            # Null statement: // followed by whitespace only
            rest_after_slashes = line[2:]
            if rest_after_slashes.strip() == "":
                stmt = LogicalStatement(
                    text=line.rstrip(),
                    source_lines=[line_no],
                    inline_comment=None,
                    statement_type="null",
                )
                result.statements.append(stmt)
                idx = len(result.statements) - 1
                result.line_map[idx] = [line_no]
                continue

            # Regular JCL statement
            current_text = line.rstrip()
            current_source_lines = [line_no]

            # Check for continuation
            pending_continuation = _has_continuation(line)
            if not pending_continuation:
                pending_quote_continuation = _count_open_quotes(current_text)
                if pending_quote_continuation:
                    pending_continuation = True

            # If no continuation, check for instream trigger before flushing
            if not pending_continuation:
                trigger = _detect_instream_trigger(current_text)
                _flush_statement()
                if trigger:
                    instream_mode, instream_delimiter = trigger
                    in_instream = True
                    instream_stmt_index = len(result.statements) - 1
                    instream_lines = []
                    instream_source_lines = []
                    instream_bytes = 0
                    instream_spooled_path = None
                    instream_tmpfile = None
            continue

        # Lines that don't start with // or /* — could be data or
        # orphaned lines.  In strict JCL these shouldn't appear outside
        # instream blocks, but we preserve them as statements.
        _flush_statement()
        stmt = LogicalStatement(
            text=line.rstrip(),
            source_lines=[line_no],
            inline_comment=None,
            statement_type="statement",
        )
        result.statements.append(stmt)
        idx = len(result.statements) - 1
        result.line_map[idx] = [line_no]

    # Flush any remaining state
    if in_instream:
        _flush_instream()
    _flush_statement()

    return result


