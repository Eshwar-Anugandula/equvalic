"""
Lark parser wrapper with per-statement error recovery.

Wraps the Lark parser instantiation, loads ``grammar.lark`` as package
data, and provides per-statement error recovery: on parse failure the
wrapper emits a :class:`TodoMarker` and continues with remaining
statements.

Requirements: 2.1–2.21, 9.1, 9.2, 9.3, 10.2
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .ast import TodoMarker
from .preprocessor import LogicalStatement, PreprocessResult

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Lazy Lark import  (Req 10.2)
# ---------------------------------------------------------------------------

_lark_module = None
_Lark = None
_Tree = None
_UnexpectedInput = None


def _ensure_lark():
    """Lazily import lark so the package works without it installed."""
    global _lark_module, _Lark, _Tree, _UnexpectedInput
    if _lark_module is not None:
        return
    import lark as _lark_module  # noqa: N811 — intentional module alias
    _Lark = _lark_module.Lark
    _Tree = _lark_module.Tree
    _UnexpectedInput = _lark_module.exceptions.UnexpectedInput


# ---------------------------------------------------------------------------
# Grammar loading
# ---------------------------------------------------------------------------

_parser_instance = None


def _get_parser():
    """Return a cached Lark parser instance (lazy-loaded)."""
    global _parser_instance
    if _parser_instance is not None:
        return _parser_instance

    _ensure_lark()

    grammar_path = Path(__file__).with_name("grammar.lark")
    grammar_text = grammar_path.read_text(encoding="utf-8")

    _parser_instance = _Lark(
        grammar_text,
        parser="earley",
        start="jcl_file",
    )
    logger.debug("[JCL Parser] Lark grammar loaded from %s", grammar_path)
    return _parser_instance


# ---------------------------------------------------------------------------
# Parse result
# ---------------------------------------------------------------------------


@dataclass
class RawParseResult:
    """Output of the raw Lark parsing stage (before transformation).

    Attributes
    ----------
    trees:
        One Lark ``Tree`` per successfully parsed statement, keyed by
        the statement index in the preprocessor output.
    todo_markers:
        ``TodoMarker`` instances for statements that failed to parse.
    preprocess_result:
        The original preprocessor output (for downstream stages).
    """

    trees: Dict[int, Any] = field(default_factory=dict)
    todo_markers: List[TodoMarker] = field(default_factory=list)
    preprocess_result: Optional[PreprocessResult] = None


# ---------------------------------------------------------------------------
# Per-statement parsing with error recovery  (Req 9.2)
# ---------------------------------------------------------------------------


def parse_statements(preprocess_result: PreprocessResult) -> RawParseResult:
    """Parse preprocessed JCL statements into Lark trees.

    Each statement is parsed independently.  If a statement fails to
    parse, a :class:`TodoMarker` is emitted and parsing continues with
    the remaining statements.

    Parameters
    ----------
    preprocess_result:
        Output of :func:`preprocessor.preprocess`.

    Returns
    -------
    RawParseResult
        Lark trees keyed by statement index, plus any ``TodoMarker``
        instances for failed statements.
    """
    parser = _get_parser()
    result = RawParseResult(preprocess_result=preprocess_result)

    for idx, stmt in enumerate(preprocess_result.statements):
        # JES control statements are opaque — pass through without parsing
        if stmt.statement_type == "jes_control":
            _ensure_lark()
            # Wrap in a minimal tree so the transformer can handle it
            tree = _Tree("jcl_file", [_Tree("jes_control_stmt", [stmt.text])])
            result.trees[idx] = tree
            continue

        # Null statements
        if stmt.statement_type == "null":
            _ensure_lark()
            tree = _Tree("jcl_file", [_Tree("null_stmt", [])])
            result.trees[idx] = tree
            continue

        # Regular statements — parse through the grammar
        try:
            tree = parser.parse(stmt.text)
            result.trees[idx] = tree
        except Exception as exc:
            # Per-statement error recovery  (Req 9.2)
            source_line = stmt.source_lines[0] if stmt.source_lines else 0

            # Extract error details when available
            expected: List[str] = []
            actual: Optional[str] = None
            column: Optional[int] = None

            if _UnexpectedInput and isinstance(exc, _UnexpectedInput):
                column = getattr(exc, "column", None)
                expected = list(getattr(exc, "expected", []))
                actual = getattr(exc, "token", None)
                if actual is not None:
                    actual = str(actual)

            marker = TodoMarker(
                kind="parse_error",
                reason=str(exc),
                original_text=stmt.text,
                source_line=source_line,
            )
            result.todo_markers.append(marker)

            logger.warning(
                "[JCL Parser] Statement parse failure at line %d "
                "(col %s): %s | expected=%s actual=%s | text=%.80s",
                source_line,
                column,
                exc,
                expected,
                actual,
                stmt.text,
            )

    logger.debug(
        "[JCL Parser] Parsed %d/%d statements successfully, %d TODO markers",
        len(result.trees),
        len(preprocess_result.statements),
        len(result.todo_markers),
    )
    return result
