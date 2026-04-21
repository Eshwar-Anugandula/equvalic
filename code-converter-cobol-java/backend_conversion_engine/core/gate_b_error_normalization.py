"""
Compiler message normalization for Gate B error classification.

javac and Maven emit different prefixes, line breaks, and continuations
(symbol:/location:). Normalizing before substring checks reduces brittle
misclassification without changing the original message stored on errors
(for prompts and logging).
"""

from __future__ import annotations

import hashlib
import re
from typing import List

# Strip tool banners like [ERROR], [javac], [WARNING]
_TOOL_PREFIX_RE = re.compile(
    r"^\s*\[(?:ERROR|WARNING|INFO|javac|note)\]\s*",
    re.IGNORECASE,
)

# javac: path/to/File.java:line:col: error: message (Unix or Windows paths)
_JAVAC_FILE_LOCATION_PREFIX_RE = re.compile(
    r"^.*?\.java:\d+(?::\d+)?:\s*(?:error|warning)?:\s*",
    re.IGNORECASE | re.DOTALL,
)

# Maven: /path/File.java:[12,3] message
_MAVEN_BRACKET_FILE_RE = re.compile(
    r"^[^\s]+\.java:\[\d+,\d+\]\s*",
)

# Continuation lines often start with symbol: or location: (javac style)
_CONTINUATION_START_RE = re.compile(r"^(symbol|location)\s*:", re.IGNORECASE)


def normalize_compiler_message(text: str) -> str:
    """Lowercase, single-spaced text suitable for stable substring classification.

    - Removes [ERROR]/[javac] prefixes per line
    - Strips leading path:line:... prefixes when present
    - Merges symbol:/location: continuations into the previous line
    - Collapses all whitespace runs to a single space
    """
    if not text:
        return ""

    raw = text.replace("\r\n", "\n").strip()
    lines = raw.split("\n")
    merged: List[str] = []
    for line in lines:
        s = line.strip()
        if not s:
            continue
        s = _TOOL_PREFIX_RE.sub("", s)
        s = _JAVAC_FILE_LOCATION_PREFIX_RE.sub("", s)
        s = _MAVEN_BRACKET_FILE_RE.sub("", s)
        s = _TOOL_PREFIX_RE.sub("", s)
        if merged and _CONTINUATION_START_RE.match(s):
            merged[-1] = f"{merged[-1]} ({s})"
            continue
        merged.append(s)

    out = " ".join(merged)
    out = re.sub(r"\s+", " ", out).strip().lower()
    return out


def syntax_error_observability_tags(normalized_message: str) -> List[str]:
    """Cheap buckets for debug when classification falls through to SYNTAX_ERROR."""
    m = normalized_message
    tags: List[str] = []
    if "cannot find symbol" in m:
        tags.append("contains_cannot_find_symbol")
    if "override" in m or "@override" in m:
        tags.append("contains_override")
    if "cannot be applied" in m or "incompatible" in m:
        tags.append("contains_type_apply")
    if "not been initialized" in m or "not been assigned" in m:
        tags.append("contains_init_hint")
    if "already defined" in m or "duplicate" in m:
        tags.append("contains_duplicate_hint")
    if "unreported exception" in m:
        tags.append("contains_unreported_exception")
    if "package" in m and "does not exist" in m:
        tags.append("contains_package_missing")
    if not tags:
        tags.append("unbucketed")
    return tags


def syntax_error_observability_fingerprint(normalized_message: str) -> str:
    """Short stable hash for correlating recurring unknown messages in logs."""
    if not normalized_message:
        return "empty"
    return hashlib.md5(normalized_message.encode("utf-8")).hexdigest()[:12]
