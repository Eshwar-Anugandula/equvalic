"""Gate B.7 — CobolMath Arity Fix.

Detects CobolMath calls with wrong arity via balanced-parenthesis scanning.
When there are *too many* top-level arguments, truncates to the expected
count (deterministic). Too few arguments are logged only — cannot be fixed
safely without an LLM.

Gate B.8 also runs ``fix_cobolmath_arity_excess`` as a sanitizer.

Requirements: 5.4, 5.5, 12.10
"""

import re
import logging
from typing import List, Optional, Tuple

from core.gate_c.engine import find_balanced_parentheses

logger = logging.getLogger(__name__)

COBOLMATH_METHODS = {
    "CobolMath.add": 2,
    "CobolMath.subtract": 2,
    "CobolMath.multiply": 2,
    "CobolMath.divide": 2,
    "CobolMath.addRounded": 2,
    "CobolMath.divideRounded": 2,
}


def _count_top_level_args(args_str: str) -> int:
    """Count comma-separated arguments at top level (depth 0)."""
    stripped = args_str.strip()
    if not stripped:
        return 0
    depth = 0
    count = 1
    for ch in stripped:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "," and depth == 0:
            count += 1
    return count


def _split_top_level_args(args_str: str) -> List[str]:
    """Split argument list at depth-0 commas (empty segments dropped)."""
    stripped = args_str.strip()
    if not stripped:
        return []
    depth = 0
    start = 0
    parts: List[str] = []
    for i, ch in enumerate(stripped):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "," and depth == 0:
            seg = stripped[start:i].strip()
            if seg:
                parts.append(seg)
            start = i + 1
    tail = stripped[start:].strip()
    if tail:
        parts.append(tail)
    return parts


def _join_first_n_args(args_str: str, n: int) -> Optional[str]:
    """Return argument substring keeping the first *n* top-level arguments."""
    if n <= 0:
        return ""
    parts = _split_top_level_args(args_str)
    if len(parts) < n:
        return None
    return ", ".join(parts[:n])


def fix_cobolmath_arity_excess(code: str) -> Tuple[str, List[str]]:
    """Truncate CobolMath calls that pass too many arguments. Returns (code, notes)."""
    out = code
    notes: List[str] = []
    for method, expected in COBOLMATH_METHODS.items():
        pattern = re.compile(re.escape(method) + r"\s*\(")
        spans: List[Tuple[int, int, str]] = []
        for match in pattern.finditer(out):
            start = match.end() - 1
            bp = find_balanced_parentheses(out, start)
            if bp is None:
                continue
            _, end = bp
            args_str = out[start + 1 : end]
            actual = _count_top_level_args(args_str)
            if actual > expected:
                joined = _join_first_n_args(args_str, expected)
                if joined is not None:
                    spans.append((start, end, joined))
        for start, end, joined in reversed(spans):
            out = out[: start + 1] + joined + out[end:]
            notes.append(f"truncated {method} to {expected} args")
    return out, notes


def apply_cobolmath_arity_fixes(
    code: str,
    arity_warnings: Optional[List[str]] = None,
) -> str:
    """Gate B.7: fix excess CobolMath arity; log when arity is still wrong."""
    fixed, notes = fix_cobolmath_arity_excess(code)
    for n in notes:
        logger.info("B.7 CobolMath arity fix: %s", n)
    for method, expected in COBOLMATH_METHODS.items():
        pattern = re.compile(re.escape(method) + r"\s*\(")
        for match in pattern.finditer(fixed):
            start = match.end() - 1
            result = find_balanced_parentheses(fixed, start)
            if result is None:
                continue
            _, end = result
            args_str = fixed[start + 1 : end]
            actual = _count_top_level_args(args_str)
            if actual != expected:
                logger.warning(
                    "B.7 arity mismatch: %s expected %d args, got %d",
                    method,
                    expected,
                    actual,
                )
                if arity_warnings is not None:
                    arity_warnings.append(
                        f"{method}: expected {expected} args, got {actual}"
                    )
    return fixed
