"""
Gate E: derive lightweight behavioral assertions from program summaries + Java source.

Terms are only emitted when they appear as substrings of public method names (and the
simple class name), so generated tests stay aligned with post-healing code.
"""

from __future__ import annotations

import re
from typing import List, Optional

# Common English tokens to avoid weak / noisy matches
_STOP = frozenset(
    """
    that this with from have been will their when where these those such only some
    also into upon the and for are but not you all can her was one our out day get
    has him his how its may new now old see two way who boy did let put say she too
    use any each both more most less very than then them they would could should
    might must about again against among within without other while which there
    being every such than into onto
    """.split()
)


def merged_summary_text(program_summary: Optional[dict]) -> str:
    """Concatenate human-readable fields from a program_summary artifact."""
    if not program_summary:
        return ""
    parts: List[str] = []
    for key in ("purpose", "overview", "summary", "description"):
        v = program_summary.get(key)
        if isinstance(v, str) and v.strip():
            parts.append(v.strip())
    methods = program_summary.get("methods")
    if isinstance(methods, dict):
        for v in methods.values():
            if isinstance(v, str) and v.strip():
                parts.append(v.strip())
    return " ".join(parts)


def public_method_names_from_java(java_text: str) -> List[str]:
    """Rough extraction of method names from Java source (service bodies)."""
    # Constructors and methods; avoid matching too much of generics
    return re.findall(
        r"\bpublic\s+(?:static\s+)?(?:final\s+)?(?:[\w.<>,\s\[\]]+\s+)?(\w+)\s*\(",
        java_text,
    )


def summary_terms_for_api_alignment(
    summary_text: str,
    method_names: List[str],
    *,
    max_terms: int = 8,
) -> List[str]:
    """
    Words (length >= 4) from the summary that appear as substrings of the
    concatenated public method names (case-insensitive).
    """
    if not summary_text.strip():
        return []
    blob = " ".join(method_names).lower()
    words = re.findall(r"[A-Za-z]{4,}", summary_text)
    seen: set = set()
    out: List[str] = []
    for w in words:
        lw = w.lower()
        if lw in _STOP or lw in seen:
            continue
        if lw in blob:
            seen.add(lw)
            out.append(lw)
        if len(out) >= max_terms:
            break
    return out


def build_gate_e_alignment_terms(
    program_summary: Optional[dict],
    service_java_text: str,
    *,
    max_terms: int = 8,
) -> List[str]:
    """Summary keywords that are evidenced by public method names in the Java file."""
    text = merged_summary_text(program_summary or {})
    names = public_method_names_from_java(service_java_text)
    return summary_terms_for_api_alignment(text, names, max_terms=max_terms)


def java_string_literal(s: str) -> str:
    """Escape a Python string for use inside a Java string literal."""
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


# ---------------------------------------------------------------------------
# Behavior-based assertion hints from program summary (Gate E Gap 2 fix)
# ---------------------------------------------------------------------------

_BEHAVIOR_PATTERNS = re.compile(
    r"(?:returns?|produces?|outputs?|sets?|updates?|writes?|calculates?|computes?)"
    r"\s+(?:the\s+)?(?:a\s+)?(\w[\w\s]{2,40}?)(?:\s+(?:to|as|for|from|when|if)\b|[.,;]|$)",
    re.IGNORECASE,
)

_STATUS_PATTERNS = re.compile(
    r"(?:status|flag|code|result)\s+(?:is\s+|=\s*|should\s+be\s+)?['\"]?(\w+)['\"]?",
    re.IGNORECASE,
)


def extract_behavioral_assertions(
    program_summary: Optional[dict],
    method_names: List[str],
    *,
    max_assertions: int = 5,
) -> List[dict]:
    """Derive assertion hints from the program summary's business logic description.

    Returns a list of dicts:
    ``[{"method": "processAccount", "assertion_type": "not_null"|"status_check"|"side_effect",
        "description": "...", "hint": "..."}]``

    These are *hints* for test generation — not executable assertions — because
    the summary is natural language.  The test generator can use them to produce
    ``assertNotNull`` / ``assertEquals`` / ``verify(...)`` calls.
    """
    text = merged_summary_text(program_summary or {})
    if not text:
        return []

    lower_methods = {m.lower(): m for m in method_names}
    assertions: List[dict] = []

    # 1. Extract "returns X" / "produces Y" patterns
    for match in _BEHAVIOR_PATTERNS.finditer(text):
        outcome = match.group(1).strip()
        # Try to match to a method name
        for lm, original in lower_methods.items():
            # Check if any word in the outcome appears in the method name
            for word in re.findall(r"\w{4,}", outcome.lower()):
                if word in lm:
                    assertions.append({
                        "method": original,
                        "assertion_type": "not_null",
                        "description": f"Method {original} should produce: {outcome}",
                        "hint": f"assertNotNull(result, \"{original} should produce {outcome}\")",
                    })
                    break
            if len(assertions) >= max_assertions:
                break
        if len(assertions) >= max_assertions:
            break

    # 2. Extract status/flag checks
    for match in _STATUS_PATTERNS.finditer(text):
        status_value = match.group(1).strip()
        if len(status_value) < 2 or status_value.lower() in _STOP:
            continue
        assertions.append({
            "method": method_names[0] if method_names else "execute",
            "assertion_type": "status_check",
            "description": f"Expected status/flag value: {status_value}",
            "hint": f"assertEquals(\"{status_value}\", result.getStatus())",
        })
        if len(assertions) >= max_assertions:
            break

    return assertions[:max_assertions]
