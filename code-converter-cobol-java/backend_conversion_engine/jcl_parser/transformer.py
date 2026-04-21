"""
Lark Transformer — converts Lark parse trees into typed AST nodes.

Maps each grammar rule to the corresponding AST dataclass from
:mod:`jcl_parser.ast`, attaches :class:`SourceLocation` using the
preprocessor line map, and reassembles IF/ELSE/ENDIF sequences into
nested :class:`JclIf` nodes.

Requirements: 2.1–2.21, 4.1, 4.2, 11.1, 11.2, 11.3
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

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
    SourceLocation,
    TodoMarker,
)
from .parser import RawParseResult
from .preprocessor import PreprocessResult

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Lazy Lark import (mirrors parser.py pattern)
# ---------------------------------------------------------------------------

_Transformer = None
_Token = None
_Tree = None


def _ensure_lark():
    global _Transformer, _Token, _Tree
    if _Transformer is not None:
        return
    from lark import Token as _Token_cls  # noqa: N811
    from lark import Transformer as _Transformer_cls  # noqa: N811
    from lark import Tree as _Tree_cls  # noqa: N811

    _Token = _Token_cls
    _Transformer = _Transformer_cls
    _Tree = _Tree_cls


# ---------------------------------------------------------------------------
# Helper: extract string value from a Token or Tree
# ---------------------------------------------------------------------------


def _token_str(item: Any) -> str:
    """Return the string value of a Lark Token or Tree leaf."""
    if item is None:
        return ""
    if hasattr(item, "value"):  # Token
        return str(item.value)
    return str(item)


def _unescape_quoted(raw: str) -> str:
    """Strip surrounding quotes and unescape '' → ' in a JCL quoted string."""
    if raw.startswith("'") and raw.endswith("'"):
        inner = raw[1:-1]
        return inner.replace("''", "'")
    return raw


def _value_to_str(value: Any) -> str:
    """Convert a parsed parameter value to a clean string.

    Handles lists (tuples), Tokens, and plain strings.
    """
    if isinstance(value, list):
        inner = ",".join(_value_to_str(v) for v in value)
        return f"({inner})"
    if hasattr(value, "value"):  # Token
        return str(value.value)
    return str(value)


# ---------------------------------------------------------------------------
# IF condition helpers — extract step references and predicate kind
# ---------------------------------------------------------------------------

_PREDICATE_KINDS = {"RC", "ABEND", "ABENDCC", "RUN", "FLUSH"}

# Matches patterns like STEP1.RC, STEP1.STEP2.ABEND, etc.
_STEP_REF_RE = re.compile(
    r"\b([A-Z@#$][A-Z0-9@#$]{0,7})"
    r"(?:\.([A-Z@#$][A-Z0-9@#$]{0,7}))?"
    r"\.(RC|ABEND|ABENDCC|RUN|FLUSH)\b",
    re.IGNORECASE,
)


def _extract_if_metadata(condition_text: str) -> Tuple[List[str], Optional[str]]:
    """Extract referenced step names and predicate kind from IF condition text.

    Returns (referenced_steps, predicate_kind).
    """
    steps: List[str] = []
    kinds: set = set()
    for m in _STEP_REF_RE.finditer(condition_text):
        step_name = m.group(1)
        qualified = m.group(2)
        prop = m.group(3).upper()
        if qualified:
            steps.append(f"{step_name}.{qualified}")
        else:
            steps.append(step_name)
        if prop in ("RUN", "FLUSH"):
            kinds.add("RUN" if prop == "RUN" else "NOT_RUN")
        elif prop in ("ABEND", "ABENDCC"):
            kinds.add("ABEND")
        else:
            kinds.add(prop)

    predicate_kind: Optional[str] = None
    if len(kinds) == 1:
        predicate_kind = kinds.pop()
    elif kinds:
        predicate_kind = "RC"  # mixed — default to RC

    return steps, predicate_kind


# ---------------------------------------------------------------------------
# Core Transformer class
# ---------------------------------------------------------------------------


def _make_transformer_class():
    """Build the JclTransformer class dynamically after lark is imported."""
    _ensure_lark()

    class JclTransformer(_Transformer):
        """Converts Lark parse trees into typed AST dataclasses.

        The transformer is instantiated with the preprocessor result so it
        can attach :class:`SourceLocation` and instream data to nodes.
        """

        def __init__(
            self,
            preprocess_result: PreprocessResult,
            statement_index: int = 0,
        ):
            super().__init__()
            self._preprocess = preprocess_result
            self._stmt_idx = statement_index

        # -- helpers --------------------------------------------------------

        def _location(self) -> SourceLocation:
            """Build a SourceLocation for the current statement."""
            stmts = self._preprocess.statements
            if 0 <= self._stmt_idx < len(stmts):
                stmt = stmts[self._stmt_idx]
                return SourceLocation(
                    line=stmt.source_lines[0] if stmt.source_lines else 0,
                    source_lines=list(stmt.source_lines),
                )
            return SourceLocation(line=0, source_lines=[])

        def _inline_comment(self) -> Optional[str]:
            stmts = self._preprocess.statements
            if 0 <= self._stmt_idx < len(stmts):
                return stmts[self._stmt_idx].inline_comment
            return None

        def _instream_data(self) -> Tuple[Optional[str], Optional[str]]:
            """Return (instream_content, delimiter) for current statement."""
            block = self._preprocess.instream_blocks.get(self._stmt_idx)
            if block is not None:
                return block.content, block.delimiter
            return None, None

        # -- top-level rule -------------------------------------------------

        def jcl_file(self, items):
            """Return the list of transformed AST nodes."""
            return [item for item in items if item is not None]

        # -- JOB statement (Req 2.1) ----------------------------------------

        def job_stmt(self, items):
            name = _token_str(items[0])
            raw_params = items[1] if len(items) > 1 and isinstance(items[1], dict) else {}

            # Extract well-known fields from params
            job_class = raw_params.pop("CLASS", "A")
            accounting = None
            # First positional param is accounting info
            positionals = raw_params.pop("__positional__", [])
            if positionals:
                accounting = _value_to_str(positionals[0])

            return JclJob(
                job_name=name,
                job_class=_value_to_str(job_class) if job_class else "A",
                accounting=accounting,
                params=raw_params,
                location=self._location(),
                inline_comment=self._inline_comment(),
            )

        # -- EXEC statement (Req 2.2) ---------------------------------------

        def exec_stmt(self, items):
            name = _token_str(items[0])
            raw_params = items[1] if len(items) > 1 and isinstance(items[1], dict) else {}

            pgm = raw_params.pop("PGM", None)
            proc_name = raw_params.pop("PROC", None)
            cond = raw_params.pop("COND", None)
            parm = raw_params.pop("PARM", None)

            # If no PGM= and no PROC=, first positional is the proc name
            positionals = raw_params.pop("__positional__", [])
            if pgm is None and proc_name is None and positionals:
                proc_name = _value_to_str(positionals[0])

            if cond is not None:
                cond = _value_to_str(cond)
            if parm is not None:
                parm = _value_to_str(parm)

            return JclStep(
                step_name=name,
                pgm=_value_to_str(pgm) if pgm else None,
                proc=_value_to_str(proc_name) if proc_name else None,
                cond=cond,
                parm=parm,
                params=raw_params,
                location=self._location(),
                inline_comment=self._inline_comment(),
            )

        # -- DD statement (Req 2.3, 2.18, 2.19) -----------------------------

        def dd_stmt(self, items):
            # items come from the grammar: dd_name (Token/Tree), params (dict)
            # dd_name is either:
            #   - a STEP_OVERRIDE_NAME Token ("STEP.DD")
            #   - a NAME Token ("DD1")
            #   - a Tree("dd_name", []) with no children (blank name → concat)
            #   - already transformed to a string/dict by sub-rules
            dd_name_raw = None
            raw_params = {}

            for item in items:
                if isinstance(item, dict):
                    raw_params = item
                elif hasattr(item, "data") and item.data == "dd_name":
                    # Tree node from the dd_name rule
                    if item.children:
                        dd_name_raw = item.children[0]
                    else:
                        dd_name_raw = None  # blank name → concat
                elif hasattr(item, "type") and item.type in (
                    "STEP_OVERRIDE_NAME",
                    "NAME",
                ):
                    dd_name_raw = item
                elif isinstance(item, str) and not isinstance(item, type(None)):
                    # Could be a transformed dd_name string
                    if dd_name_raw is None and not raw_params:
                        dd_name_raw = item

            dd_name = ""
            is_concat = False

            if dd_name_raw is None:
                is_concat = True
            else:
                dd_name = _token_str(dd_name_raw)
                if not dd_name.strip():
                    is_concat = True

            if not isinstance(raw_params, dict):
                raw_params = {}

            # Extract well-known DD fields
            dsn = raw_params.pop("DSN", raw_params.pop("DSNAME", None))
            disp = raw_params.pop("DISP", None)
            sysout = raw_params.pop("SYSOUT", None)
            space = raw_params.pop("SPACE", None)

            if dsn is not None:
                dsn = _value_to_str(dsn)
            if disp is not None:
                disp = _value_to_str(disp)
            if sysout is not None:
                sysout = _value_to_str(sysout)
            if space is not None:
                space = _value_to_str(space)

            # Attach instream data (Req 2.10–2.14)
            instream_content, instream_delim = self._instream_data()

            dd_node = JclDD(
                dd_name=dd_name,
                dsn=dsn,
                disp=disp,
                sysout=sysout,
                space=space,
                params=raw_params,
                instream_data=instream_content,
                instream_delimiter=instream_delim,
                location=self._location(),
                inline_comment=self._inline_comment(),
            )

            if is_concat:
                return JclConcatDD(
                    dd=dd_node,
                    location=self._location(),
                    inline_comment=self._inline_comment(),
                )

            return dd_node

        # -- SET statement (Req 2.4) ----------------------------------------

        def set_stmt(self, items):
            # items: [optional NAME, set_assignments dict]
            assignments = {}
            for item in items:
                if isinstance(item, dict):
                    assignments.update(item)
            return JclSet(
                assignments=assignments,
                location=self._location(),
                inline_comment=self._inline_comment(),
            )

        def set_assignments(self, items):
            result = {}
            for item in items:
                if isinstance(item, tuple) and len(item) == 2:
                    result[item[0]] = item[1]
            return result

        def set_assignment(self, items):
            key = _token_str(items[0])
            value = _token_str(items[1]) if len(items) > 1 else ""
            return (key, value)

        # -- PROC / PEND statements (Req 2.5) --------------------------------

        def proc_stmt(self, items):
            name = ""
            defaults = {}
            for item in items:
                if isinstance(item, dict):
                    defaults = item
                elif isinstance(item, str) or (hasattr(item, "type") and item.type == "NAME"):
                    name = _token_str(item)
            return JclProc(
                proc_name=name,
                defaults=defaults,
                location=self._location(),
                inline_comment=self._inline_comment(),
            )

        def proc_defaults(self, items):
            result = {}
            for item in items:
                if isinstance(item, tuple) and len(item) == 2:
                    result[item[0]] = item[1]
            return result

        def proc_default(self, items):
            key = _token_str(items[0])
            value = _token_str(items[1]) if len(items) > 1 else ""
            return (key, value)

        def pend_stmt(self, items):
            # PEND marks end of inline PROC — return a sentinel
            return _PendMarker(
                location=self._location(),
                inline_comment=self._inline_comment(),
            )

        # -- INCLUDE statement (Req 2.6) ------------------------------------

        def include_stmt(self, items):
            member = ""
            for item in items:
                if isinstance(item, str):
                    member = item
                elif hasattr(item, "type") and item.type == "NAME":
                    member = _token_str(item)
                elif hasattr(item, "data") and item.data == "member_name":
                    member = _token_str(item.children[0]) if item.children else ""
            return JclInclude(
                member_name=member,
                location=self._location(),
                inline_comment=self._inline_comment(),
            )

        def member_name(self, items):
            return _token_str(items[0]) if items else ""

        # -- JCLLIB statement (Req 2.7) -------------------------------------

        def jcllib_stmt(self, items):
            order = []
            for item in items:
                if isinstance(item, list):
                    order = item
            return JclJcllib(
                order=order,
                location=self._location(),
                inline_comment=self._inline_comment(),
            )

        def jcllib_order(self, items):
            return [_token_str(i) for i in items if i is not None]

        def jcllib_dsn(self, items):
            return _token_str(items[0]) if items else ""

        # -- IF / ELSE / ENDIF (Req 2.8, 11.1–11.3) -------------------------
        # These arrive as separate statements.  We emit sentinel markers
        # here; the post-transform assembly step reassembles them.

        def if_stmt(self, items):
            # Reconstruct condition text from tokens
            condition_parts = []
            for item in items:
                if hasattr(item, "type") and item.type == "NAME":
                    continue  # skip optional label name
                if isinstance(item, str):
                    condition_parts.append(item)
                elif hasattr(item, "value"):
                    condition_parts.append(str(item.value))
                elif hasattr(item, "data"):
                    # It's a Tree — flatten it
                    condition_parts.append(_flatten_tree_text(item))

            condition_text = " ".join(condition_parts).strip()
            steps, pred_kind = _extract_if_metadata(condition_text)

            return _IfMarker(
                condition_text=condition_text,
                referenced_steps=steps,
                predicate_kind=pred_kind,
                location=self._location(),
                inline_comment=self._inline_comment(),
            )

        def else_stmt(self, items):
            return _ElseMarker(
                location=self._location(),
                inline_comment=self._inline_comment(),
            )

        def endif_stmt(self, items):
            return _EndifMarker(
                location=self._location(),
                inline_comment=self._inline_comment(),
            )

        # -- IF condition sub-rules (flattened to text) ----------------------

        def if_condition(self, items):
            return " ".join(_token_str(i) for i in items)

        def if_comparison(self, items):
            return " ".join(_token_str(i) for i in items)

        def step_rc_ref(self, items):
            return ".".join(_token_str(i) for i in items)

        # -- NULL statement (Req 2.9) ----------------------------------------

        def null_stmt(self, items):
            return JclNull(
                location=self._location(),
                inline_comment=self._inline_comment(),
            )

        # -- JES control statement (Req 2.20) --------------------------------

        def jes_control_stmt(self, items):
            text = _token_str(items[0]) if items else ""
            # Extract verb from "/*VERB ..." pattern
            verb = ""
            stripped = text.lstrip()
            if stripped.startswith("/*"):
                rest = stripped[2:].strip()
                verb_match = re.match(r"([A-Z@#$][A-Z0-9@#$]*)", rest, re.IGNORECASE)
                if verb_match:
                    verb = verb_match.group(1).upper()

            return JclJesControl(
                verb=verb,
                original_text=text,
                location=self._location(),
                inline_comment=self._inline_comment(),
            )

        # -- Parameter rules (Req 2.15, 2.16, 2.17) -------------------------

        def params(self, items):
            """Collect parameters into a dict.

            Keyword params go by key name.  Positional params accumulate
            under the ``__positional__`` key.
            """
            result: Dict[str, Any] = {}
            positionals: List[Any] = []
            for item in items:
                if isinstance(item, tuple) and len(item) == 2:
                    key, val = item
                    result[key] = val
                elif item is not None:
                    positionals.append(item)
            if positionals:
                result["__positional__"] = positionals
            return result

        def key_value_param(self, items):
            key = _token_str(items[0]).upper()
            value = items[1] if len(items) > 1 else ""
            return (key, value)

        def positional_param(self, items):
            return items[0] if items else ""

        def tuple(self, items):
            """Nested parenthesized tuple → Python list (Req 2.16)."""
            if items and isinstance(items[0], list):
                return items[0]
            return list(items)

        def tuple_inner(self, items):
            return list(items)

        def string(self, items):
            """Quoted string → unescaped Python str (Req 2.17)."""
            raw = _token_str(items[0])
            return _unescape_quoted(raw)

        def symbolic_ref(self, items):
            """&NAME reference → SymbolicRef string marker."""
            parts = [_token_str(i) for i in items if i is not None]
            # Reconstruct as &NAME or &NAME.
            name = parts[0] if parts else ""
            has_period = len(parts) > 1 and parts[-1] == "."
            return f"&{name}{'.' if has_period else ''}"

        def temp_dsn_ref(self, items):
            """&&NAME reference → string marker."""
            name = _token_str(items[0]) if items else ""
            return f"&&{name}"

        def compound_value(self, items):
            """Symbolic ref mixed with literal text → concatenated string."""
            return "".join(_token_str(i) for i in items)

    return JclTransformer


# ---------------------------------------------------------------------------
# Sentinel markers for IF/ELSE/ENDIF reassembly
# ---------------------------------------------------------------------------


class _IfMarker:
    """Temporary marker emitted by the transformer for IF statements."""

    __slots__ = (
        "condition_text",
        "referenced_steps",
        "predicate_kind",
        "location",
        "inline_comment",
    )

    def __init__(
        self,
        condition_text: str = "",
        referenced_steps: Optional[List[str]] = None,
        predicate_kind: Optional[str] = None,
        location: Optional[SourceLocation] = None,
        inline_comment: Optional[str] = None,
    ):
        self.condition_text = condition_text
        self.referenced_steps = referenced_steps or []
        self.predicate_kind = predicate_kind
        self.location = location
        self.inline_comment = inline_comment


class _ElseMarker:
    __slots__ = ("location", "inline_comment")

    def __init__(self, location=None, inline_comment=None):
        self.location = location
        self.inline_comment = inline_comment


class _EndifMarker:
    __slots__ = ("location", "inline_comment")

    def __init__(self, location=None, inline_comment=None):
        self.location = location
        self.inline_comment = inline_comment


class _PendMarker:
    """Temporary marker for PEND statements (end of inline PROC)."""

    __slots__ = ("location", "inline_comment")

    def __init__(self, location=None, inline_comment=None):
        self.location = location
        self.inline_comment = inline_comment


# ---------------------------------------------------------------------------
# Helper: flatten a Lark Tree to text
# ---------------------------------------------------------------------------


def _flatten_tree_text(tree) -> str:
    """Recursively flatten a Lark Tree into a space-separated string."""
    if hasattr(tree, "children"):
        parts = []
        for child in tree.children:
            parts.append(_flatten_tree_text(child))
        return " ".join(p for p in parts if p)
    return _token_str(tree)


# ---------------------------------------------------------------------------
# IF / ELSE / ENDIF reassembly  (Req 11.1, 11.2, 11.3)
# ---------------------------------------------------------------------------


def _reassemble_if_constructs(nodes: List[Any]) -> List[AstNode]:
    """Walk a flat list of AST nodes + markers and nest IF/ELSE/ENDIF.

    The grammar delivers IF, ELSE, ENDIF as separate statements.  This
    function reassembles them into recursive :class:`JclIf` nodes with
    ``then_body`` and ``else_body`` lists.

    Unmatched ELSE/ENDIF markers are silently dropped (they would have
    been caught as parse errors upstream).
    """
    result: List[AstNode] = []
    idx = 0

    while idx < len(nodes):
        node = nodes[idx]

        if isinstance(node, _IfMarker):
            jcl_if, idx = _collect_if_body(nodes, idx)
            result.append(jcl_if)
        elif isinstance(node, (_ElseMarker, _EndifMarker)):
            # Orphaned ELSE/ENDIF — skip
            logger.warning(
                "[JCL Transformer] Orphaned %s at line %s",
                type(node).__name__,
                getattr(node, "location", None),
            )
            idx += 1
        elif isinstance(node, _PendMarker):
            # PEND markers are consumed during PROC body collection
            idx += 1
        else:
            result.append(node)
            idx += 1

    return result


def _collect_if_body(
    nodes: List[Any], start: int
) -> Tuple[JclIf, int]:
    """Collect the then-body and optional else-body for an IF construct.

    Parameters
    ----------
    nodes:
        Flat list of AST nodes and markers.
    start:
        Index of the ``_IfMarker`` in *nodes*.

    Returns
    -------
    (JclIf, next_index)
    """
    marker: _IfMarker = nodes[start]
    then_body: List[Any] = []
    else_body: List[Any] = []
    in_else = False
    idx = start + 1

    while idx < len(nodes):
        node = nodes[idx]

        if isinstance(node, _EndifMarker):
            idx += 1  # consume ENDIF
            break
        elif isinstance(node, _ElseMarker):
            in_else = True
            idx += 1
            continue
        elif isinstance(node, _IfMarker):
            # Nested IF — recurse
            nested_if, idx = _collect_if_body(nodes, idx)
            if in_else:
                else_body.append(nested_if)
            else:
                then_body.append(nested_if)
            continue
        else:
            if in_else:
                else_body.append(node)
            else:
                then_body.append(node)
            idx += 1

    return (
        JclIf(
            condition_text=marker.condition_text,
            referenced_steps=marker.referenced_steps,
            predicate_kind=marker.predicate_kind,
            then_body=then_body,
            else_body=else_body,
            location=marker.location,
            inline_comment=marker.inline_comment,
        ),
        idx,
    )


# ---------------------------------------------------------------------------
# Public API: transform()
# ---------------------------------------------------------------------------


def transform(raw_result: RawParseResult) -> Tuple[List[AstNode], List[TodoMarker]]:
    """Transform raw Lark parse trees into typed AST nodes.

    Processes each successfully parsed statement through the
    :class:`JclTransformer`, then reassembles IF/ELSE/ENDIF constructs
    into nested :class:`JclIf` nodes.

    Parameters
    ----------
    raw_result:
        Output of :func:`parser.parse_statements`.

    Returns
    -------
    (nodes, todo_markers)
        The ordered list of AST nodes and any TODO markers from both
        parse failures and transform failures.
    """
    _ensure_lark()
    JclTransformer = _make_transformer_class()

    preprocess_result = raw_result.preprocess_result
    todo_markers = list(raw_result.todo_markers)  # copy parse-stage markers
    flat_nodes: List[Any] = []

    # Process trees in statement order
    num_statements = len(preprocess_result.statements) if preprocess_result else 0
    for idx in range(num_statements):
        tree = raw_result.trees.get(idx)
        if tree is None:
            # This statement had a parse error — already in todo_markers
            continue

        try:
            transformer = JclTransformer(preprocess_result, statement_index=idx)
            result = transformer.transform(tree)

            # result is a list from jcl_file rule
            if isinstance(result, list):
                flat_nodes.extend(result)
            else:
                flat_nodes.append(result)

        except Exception as exc:
            stmt = preprocess_result.statements[idx]
            source_line = stmt.source_lines[0] if stmt.source_lines else 0
            marker = TodoMarker(
                kind="transform_error",
                reason=str(exc),
                original_text=stmt.text,
                source_line=source_line,
            )
            todo_markers.append(marker)
            logger.warning(
                "[JCL Transformer] Transform failure at line %d: %s | text=%.80s",
                source_line,
                exc,
                stmt.text,
            )

    # Reassemble IF/ELSE/ENDIF into nested JclIf nodes
    nodes = _reassemble_if_constructs(flat_nodes)

    return nodes, todo_markers
