"""
Post-healing structural repair (Phase 5).

Regex-based cleanup of generated Java: remove obvious garbage and
truncated-duplicate blocks with a safety guard so getters/setters
and same-prefix fields are not removed.
"""

import re
from typing import Optional

try:
    from utils.logging_config import get_logger
    logger = get_logger(__name__)
except Exception:
    import logging
    logger = logging.getLogger(__name__)

# Java keywords that often start a duplicate block (LLM retry). Require 2nd/3rd token match to avoid stripping get/set pairs.
_AMBIGUOUS_LEAD_TOKENS = frozenset({"public", "private", "protected", "final", "static", "return", "if", "for", "while"})


def post_healing_ast_cleanup(java_code: str) -> str:
    """Remove garbage, truncated duplicates, and close unclosed comments. Call after each LLM healing step."""
    if not java_code:
        return java_code
    code = remove_garbage_fragments(java_code)
    code = close_unclosed_block_comments(code)
    code = remove_truncated_duplicates(code, safety_guard=True)
    return code


def remove_garbage_fragments(java_code: str) -> str:
    """Remove obvious garbage: orphaned fragments, mid-word tokens (e.g. 2200BrowseLowStock)."""
    lines = java_code.split("\n")
    out = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            out.append(line)
            continue
        if re.match(r"^\d+[A-Za-z]+$", stripped) and len(stripped) > 5:
            continue
        if stripped in ("*", "*/", "/*") and out and "/*" not in "\n".join(out[-3:]):
            continue
        out.append(line)
    return "\n".join(out)


def close_unclosed_block_comments(java_code: str) -> str:
    """Close unclosed block comments (``/*`` or ``/**`` without ``*/``).

    The LLM sometimes truncates output mid-Javadoc, leaving an unclosed
    ``/**`` that causes javac to report "unclosed comment".  Everything
    after the unclosed ``/*`` is swallowed as comment text, which then
    causes cascading "reached end of file", "implicitly declared classes",
    and "compact source file should not have package declaration" errors.

    Strategy: scan for ``/*`` opens and ``*/`` closes.  If we find an
    open without a matching close, insert ``*/`` right before the next
    code line, or at EOF.
    """
    if not java_code:
        return java_code

    lines = java_code.split("\n")
    result = []
    in_block_comment = False
    comment_start_idx = -1

    _CODE_PREFIXES = (
        'public ', 'private ', 'protected ', '@', 'import ', 'package ',
        'if (', 'for (', 'try {', '} catch',
    )

    for i, line in enumerate(lines):
        stripped = line.strip()

        if in_block_comment:
            if '*/' in stripped:
                in_block_comment = False
                result.append(line)
                continue

            # Check if this line looks like code that shouldn't be inside a comment
            looks_like_code = (
                any(stripped.startswith(p) for p in _CODE_PREFIXES)
                or (stripped.startswith('return ') and not stripped.startswith('return *'))
            )

            if looks_like_code:
                indent = '    '
                if comment_start_idx >= 0:
                    prev = lines[comment_start_idx]
                    indent = prev[:len(prev) - len(prev.lstrip())]
                result.append(f"{indent} */")
                in_block_comment = False
                logger.debug(
                    f"[STRUCTURAL] Closed unclosed block comment "
                    f"(started line {comment_start_idx + 1}) before code at line {i + 1}")
            else:
                result.append(line)
                continue

        if '/*' in stripped and '*/' not in stripped:
            in_block_comment = True
            comment_start_idx = i

        result.append(line)

    if in_block_comment:
        result.append(' */')
        logger.debug(
            f"[STRUCTURAL] Closed unclosed block comment at EOF "
            f"(started line {comment_start_idx + 1})")

    return "\n".join(result)


def remove_truncated_duplicates(java_code: str, safety_guard: bool = True) -> str:
    """
    Remove consecutive duplicate lines that look like LLM retry (truncated then repeated).
    Safety guard: when the line starts with a Java keyword, require the next 2 tokens to match
    before considering it a duplicate (avoids stripping getter/setter pairs).
    """
    lines = java_code.split("\n")
    if len(lines) < 2:
        return java_code
    out = []
    i = 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        if i + 1 >= len(lines):
            i += 1
            continue
        next_line = lines[i + 1]
        if not _is_same_line_duplicate(line, next_line, safety_guard):
            i += 1
            continue
        skip = 1
        while i + skip + 1 < len(lines) and _is_same_line_duplicate(lines[i + skip], lines[i + skip + 1], safety_guard):
            skip += 1
        i += skip + 1
    return "\n".join(out)


def _is_same_line_duplicate(line: str, next_line: str, safety_guard: bool) -> bool:
    s1, s2 = line.strip(), next_line.strip()
    if s1 != s2 or not s1.endswith(";"):
        return False
    if not safety_guard:
        return True
    tokens1 = s1.split()
    tokens2 = s2.split()
    if not tokens1 or not tokens2:
        return False
    if tokens1[0] not in _AMBIGUOUS_LEAD_TOKENS:
        return True
    if len(tokens1) >= 3 and len(tokens2) >= 3:
        return tokens1[0] == tokens2[0] and tokens1[1] == tokens2[1] and tokens1[2] == tokens2[2]
    return tokens1[0] == tokens2[0]
