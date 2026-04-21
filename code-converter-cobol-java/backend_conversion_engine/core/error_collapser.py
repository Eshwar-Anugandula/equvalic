"""
Error Collapser — groups cascading compilation errors by root symbol.

Extracts the root symbol (class name, package, variable, type, method
receiver) from each javac error message and groups errors sharing the
same root symbol into a single ErrorGroup.  The primary error is the
first occurrence; all subsequent errors referencing the same symbol are
derivatives.

File-proximity grouping is applied as a secondary pass: errors in the
same file within ``_LINE_PROXIMITY`` lines of each other are merged into
the earliest group (they usually cascade from the same root cause).

Standalone module with zero dependencies on Gate D internals.
"""

from __future__ import annotations

import hashlib
import logging
import re
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# ── Regex patterns for javac message parsing ─────────────────────────

_SYMBOL_RE = re.compile(
    r"symbol\s*:\s*(?:class|variable|method)\s+(\S+)", re.IGNORECASE
)

_PACKAGE_RE = re.compile(
    r"package\s+([\w.]+)\s+does\s+not\s+exist", re.IGNORECASE
)

_TYPE_MISMATCH_RE = re.compile(
    r"incompatible types.*?(?:cannot be converted to|required:)\s*([\w.<>\[\]]+)",
    re.IGNORECASE,
)

_CONSTRUCTOR_RE = re.compile(
    r"constructor\s+([\w]+)", re.IGNORECASE,
)

_METHOD_NOT_APPLICABLE_RE = re.compile(
    r"method\s+([\w]+)\s+in\s+(?:class|interface)\s+([\w.]+)\s+cannot be applied",
    re.IGNORECASE,
)

_ANNOTATION_RE = re.compile(
    r"annotation\s+@?([\w.]+)\s+", re.IGNORECASE,
)

_LINE_PROXIMITY = 5


@dataclass
class ErrorGroup:
    """A root cause symbol, its primary error, and all derivative errors."""

    root_symbol: str
    primary_error: Dict[str, Any]
    derivatives: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class CollapseSummary:
    """Summary statistics after collapsing errors."""

    original_count: int
    collapsed_count: int
    root_symbols: Dict[str, int]  # symbol -> derivative_count


class ErrorCollapser:
    """Groups cascading compilation errors by their root symbol."""

    def _extract_root_symbol(self, error: Dict[str, Any]) -> str:
        """Extract root symbol from a javac error message.

        Extended extraction chain (evaluated in order):
        1. ``cannot find symbol; symbol: class|variable|method X``
        2. ``package X does not exist``
        3. ``incompatible types … cannot be converted to T`` → target type T
        4. ``constructor ClassName …`` → ClassName
        5. ``method M in class C cannot be applied`` → C.M
        6. ``annotation @Ann …`` → Ann
        7. Fallback: SHA-1(message + file) — file is included so identical
           messages from different files stay separate.
        """
        msg = error.get("message", "") if isinstance(error, dict) else str(error)

        m = _SYMBOL_RE.search(msg)
        if m:
            return m.group(1)

        m = _PACKAGE_RE.search(msg)
        if m:
            return m.group(1)

        m = _TYPE_MISMATCH_RE.search(msg)
        if m:
            return f"type:{m.group(1)}"

        m = _CONSTRUCTOR_RE.search(msg)
        if m:
            return f"ctor:{m.group(1)}"

        m = _METHOD_NOT_APPLICABLE_RE.search(msg)
        if m:
            return f"{m.group(2)}.{m.group(1)}"

        m = _ANNOTATION_RE.search(msg)
        if m:
            return f"@{m.group(1)}"

        file_ctx = ""
        if isinstance(error, dict):
            file_ctx = error.get("file", "")
        key = (msg[:120] + "|" + file_ctx) if msg else "empty"
        return hashlib.sha1(key.encode("utf-8")).hexdigest()

    def collapse(self, errors: List[Dict[str, Any]]) -> List[ErrorGroup]:
        """Group errors by root symbol, then merge nearby file-level groups.

        - First error per symbol becomes the primary error.
        - Subsequent errors become derivatives.
        - After symbol grouping, errors in the same file within
          ``_LINE_PROXIMITY`` lines are merged.
        - Groups are sorted by len(derivatives) descending.
        """
        if not errors:
            return []

        normalised: List[Dict[str, Any]] = []
        for err in errors:
            if isinstance(err, dict):
                normalised.append(err)
            else:
                normalised.append({"message": str(err)})

        groups: OrderedDict[str, ErrorGroup] = OrderedDict()
        for err in normalised:
            symbol = self._extract_root_symbol(err)
            if symbol not in groups:
                groups[symbol] = ErrorGroup(
                    root_symbol=symbol,
                    primary_error=err,
                    derivatives=[],
                )
            else:
                groups[symbol].derivatives.append(err)

        merged = self._merge_nearby_groups(list(groups.values()))

        sorted_groups = sorted(
            merged,
            key=lambda g: len(g.derivatives),
            reverse=True,
        )
        return sorted_groups

    @staticmethod
    def _merge_nearby_groups(groups: List[ErrorGroup]) -> List[ErrorGroup]:
        """Merge groups whose primary errors are in the same file within a few lines."""
        if len(groups) <= 1:
            return groups

        def _file_line(err: Dict[str, Any]) -> Tuple[str, int]:
            return (err.get("file", ""), int(err.get("line", 0) or 0))

        absorbed: set = set()
        result: List[ErrorGroup] = []
        for i, g in enumerate(groups):
            if i in absorbed:
                continue
            f_i, l_i = _file_line(g.primary_error)
            if not f_i or l_i == 0:
                result.append(g)
                continue
            for j in range(i + 1, len(groups)):
                if j in absorbed:
                    continue
                gj = groups[j]
                f_j, l_j = _file_line(gj.primary_error)
                if f_j == f_i and l_j != 0 and abs(l_j - l_i) <= _LINE_PROXIMITY:
                    g.derivatives.append(gj.primary_error)
                    g.derivatives.extend(gj.derivatives)
                    absorbed.add(j)
            result.append(g)
        return result

    def summary(self, groups: List[ErrorGroup]) -> CollapseSummary:
        """Produce a CollapseSummary from a list of ErrorGroups."""
        original = sum(1 + len(g.derivatives) for g in groups)
        root_symbols = {g.root_symbol: len(g.derivatives) for g in groups}
        return CollapseSummary(
            original_count=original,
            collapsed_count=len(groups),
            root_symbols=root_symbols,
        )
