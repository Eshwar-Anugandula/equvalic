"""Shared Java source helpers for Gate B agents (method span, brace scan, splice).

Used by GateBDeepAgent and GateBSpecCheckerAgent without constructing a dummy agent.
"""

from __future__ import annotations

import re
from typing import Optional, Tuple

try:
    from utils.logging_config import get_logger
    logger = get_logger(__name__)
except Exception:
    import logging
    logger = logging.getLogger(__name__)


def scan_balanced_brace(source: str, open_idx: int) -> int:
    """Return the index *after* the closing ``}`` matching ``open_idx``.

    Lexer-aware for strings, chars, ``//`` and ``/* */`` comments.
    Returns ``-1`` if braces are unbalanced.
    """
    depth = 1
    pos = open_idx + 1
    in_str = False
    in_char = False
    str_escape = False
    char_escape = False
    in_line_comment = False
    in_block_comment = False
    while pos < len(source) and depth > 0:
        ch = source[pos]
        prev = source[pos - 1] if pos > 0 else ""
        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
        elif in_block_comment:
            if prev == "*" and ch == "/":
                in_block_comment = False
        elif in_str:
            if str_escape:
                str_escape = False
            elif ch == "\\":
                str_escape = True
            elif ch == '"':
                in_str = False
        elif in_char:
            if char_escape:
                char_escape = False
            elif ch == "\\":
                char_escape = True
            elif ch == "'":
                in_char = False
        else:
            if ch == "/" and pos + 1 < len(source):
                nxt = source[pos + 1]
                if nxt == "/":
                    in_line_comment = True
                elif nxt == "*":
                    in_block_comment = True
            elif ch == '"':
                in_str = True
            elif ch == "'":
                in_char = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
        pos += 1
    return pos if depth == 0 else -1


def find_method_span(service_code: str, method_name: str) -> Optional[Tuple[int, int]]:
    """Return ``(sig_start, body_open_idx)`` or ``None`` if not found."""
    name_pattern = re.compile(
        rf"((?:public|protected|private|static|\s)*\s+\w[\w<>\[\],\s]*\s+)"
        rf"{re.escape(method_name)}\s*\(",
        re.MULTILINE,
    )
    for m in name_pattern.finditer(service_code):
        sig_start = m.start()
        paren_open = m.end() - 1
        depth = 1
        pos = paren_open + 1
        while pos < len(service_code) and depth > 0:
            ch = service_code[pos]
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            pos += 1
        if depth != 0:
            continue

        rest = service_code[pos:]
        brace_match = re.match(r"\s*(?:throws\s+[\w,\s]+)?\s*\{", rest)
        if brace_match:
            body_open_idx = pos + brace_match.end() - 1
            return sig_start, body_open_idx
    return None


def extract_java_method_from_response(llm_output: str, method_name: str) -> str:
    """Strip fences and extract a single method from LLM output."""
    text = llm_output.strip()
    text = re.sub(r"^```(?:java|Java)?\s*\n", "", text, flags=re.MULTILINE)
    text = re.sub(r"\n```\s*$", "", text, flags=re.MULTILINE)
    text = text.strip()

    sig_pattern = re.compile(
        rf"(?:@[\w.]+(?:\([^)]*\))?\s*)*"
        rf"(?:public|protected|private|static|\s)*\s+\w[\w<>\[\],\s]*\s+"
        rf"{re.escape(method_name)}\s*\(",
    )
    m = sig_pattern.search(text)
    if m:
        method_start = m.start()
        while method_start > 0 and text[method_start - 1] in (" ", "\t", "\n"):
            method_start -= 1
            line_start = text.rfind("\n", 0, method_start)
            if line_start >= 0:
                candidate = text[line_start + 1 : method_start + 1].strip()
                if candidate.startswith("@"):
                    method_start = line_start + 1

        brace_start = text.find("{", m.end())
        if brace_start >= 0:
            end_pos = scan_balanced_brace(text, brace_start)
            if end_pos >= 0:
                return text[method_start:end_pos].strip()

    return text


def replace_method_body(
    service_code: str, method_name: str, new_body: str,
) -> Optional[str]:
    """Replace a method body or full method; returns None if the method is not found."""
    span = find_method_span(service_code, method_name)
    if span is None:
        logger.warning("Could not find method '%s' for replacement", method_name)
        return None

    sig_start, body_open_idx = span
    pos = scan_balanced_brace(service_code, body_open_idx)
    if pos < 0:
        return None

    new_body_stripped = extract_java_method_from_response(new_body, method_name)

    if re.match(
        rf"(?:@[\w.]+(?:\([^)]*\))?\s*)*"
        rf"(?:public|protected|private|static|\s)*\s+\w[\w<>\[\],\s]*\s+"
        rf"{re.escape(method_name)}\s*\(",
        new_body_stripped,
    ):
        return service_code[:sig_start] + new_body_stripped + service_code[pos:]

    if new_body_stripped.startswith("{"):
        new_body_stripped = new_body_stripped[1:].lstrip()
    if new_body_stripped.endswith("}"):
        new_body_stripped = new_body_stripped[:-1].rstrip()

    return (
        service_code[: body_open_idx + 1]
        + "\n        "
        + new_body_stripped
        + "\n    }"
        + service_code[pos:]
    )
