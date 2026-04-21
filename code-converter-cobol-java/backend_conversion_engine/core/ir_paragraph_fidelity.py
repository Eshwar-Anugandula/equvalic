"""
IR-driven fidelity hints for service method generation (Phase B).

When the IR contains nested IF/MOVE/SET but the LLM emits no-ops or empty
conditionals, we retry with an explicit IR outline appended to the prompt.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List

# Phrases / patterns that indicate the model skipped real branch bodies
_STUB_SUBSTRINGS = (
    "intentionally no-op",
    "intentionally noop",
    "// todo: implement",
    "not implemented",
    "placeholder implementation",
    "no subsequent statements",
    "only the if condition",
    "only the if",
    "cobol ir provided",
    "ir provided only",
    "were not specified",
    "not specified.",
)


def count_if_statements_in_paragraph(statements: List[Dict[str, Any]]) -> int:
    """Count IF nodes in the paragraph IR tree (including nested branches)."""
    n = 0
    for st in statements or []:
        if not isinstance(st, dict):
            continue
        if (st.get("stype") or "").upper() != "IF":
            continue
        n += 1
        data = st.get("data") or {}
        for key in ("then_statements", "else_statements"):
            subs = data.get(key)
            if isinstance(subs, list):
                n += count_if_statements_in_paragraph(subs)
    return n


def count_move_set_in_paragraph(statements: List[Dict[str, Any]]) -> int:
    """Count MOVE and SET statements in the paragraph IR tree (nested IF branches included)."""
    n = 0
    for st in statements or []:
        if not isinstance(st, dict):
            continue
        stype = (st.get("stype") or "").upper()
        if stype in ("MOVE", "SET"):
            n += 1
        elif stype == "IF":
            data = st.get("data") or {}
            for key in ("then_statements", "else_statements"):
                subs = data.get(key)
                if isinstance(subs, list):
                    n += count_move_set_in_paragraph(subs)
    return n


def _ctx_setter_calls(java_code: str) -> int:
    """Rough count of context field updates (ctx.setX / getCtx().set — best-effort)."""
    if not java_code:
        return 0
    return len(re.findall(r"\bctx\s*\.\s*set[A-Za-z0-9_]*\s*\(", java_code))


def _if_blocks_look_comment_only(java_code: str) -> bool:
    """
    True if some `if (...) {` block is empty or only // or /* */ comments (multiline).
    """
    if not java_code or "if" not in java_code:
        return False
    # One-line: if (...) { // ... }
    if re.search(r"\bif\s*\([^)]+\)\s*\{\s*//[^\n}]*\}", java_code):
        return True
    # Multiline: opening brace, then only comment lines until close
    if re.search(
        r"\bif\s*\([^)]+\)\s*\{\s*(?://[^\n]*\n\s*)+\}",
        java_code,
    ):
        return True
    # Block comment only inside if
    if re.search(r"\bif\s*\([^)]+\)\s*\{\s*/\*[\s\S]*?\*/\s*\}", java_code):
        return True
    return False


def _summarize_ir_statements(
    statements: List[Dict[str, Any]], indent: str = ""
) -> List[str]:
    lines: List[str] = []
    for st in statements or []:
        if not isinstance(st, dict):
            continue
        stype = (st.get("stype") or "").upper()
        data = st.get("data") or {}
        if stype == "IF":
            cond = (data.get("condition") or "?").strip()
            lines.append(f"{indent}IF {cond}")
            then_s = data.get("then_statements") or []
            if isinstance(then_s, list):
                lines.extend(_summarize_ir_statements(then_s, indent + "  "))
            else_s = data.get("else_statements") or []
            if isinstance(else_s, list) and else_s:
                lines.append(f"{indent}ELSE")
                lines.extend(_summarize_ir_statements(else_s, indent + "  "))
        elif stype == "MOVE":
            src = data.get("source", "?")
            lines.append(f"{indent}MOVE {src}")
        elif stype == "SET":
            lines.append(f"{indent}SET {data.get('raw', '?')}")
        else:
            lines.append(f"{indent}{stype}")
    return lines


def should_retry_for_ir_fidelity(java_code: str, statements: List[Dict[str, Any]]) -> bool:
    """True when IR has IF logic but Java looks like a stub or empty conditional."""
    if count_if_statements_in_paragraph(statements) == 0:
        return False
    if not java_code or not java_code.strip():
        return True
    lower = java_code.lower()
    for hint in _STUB_SUBSTRINGS:
        if hint in lower:
            return True
    # Empty if-body: if (...) { } with only whitespace between braces
    if re.search(r"\bif\s*\([^)]+\)\s*\{\s*\}", java_code, re.DOTALL):
        return True
    # Opening brace then only // comment before closing (single-line comment case)
    if re.search(r"\bif\s*\([^)]+\)\s*\{\s*//[^}\n]*\}", java_code):
        return True
    if _if_blocks_look_comment_only(java_code):
        return True
    # IR has multiple MOVE/SET under IFs but almost no ctx.set* calls — common LLM collapse (e.g. BALQUERY).
    ir_moves = count_move_set_in_paragraph(statements)
    if ir_moves >= 2 and count_if_statements_in_paragraph(statements) >= 1:
        if _ctx_setter_calls(java_code) < 2:
            return True
    return False


def build_ir_fidelity_retry_supplement(
    paragraph_name: str, statements: List[Dict[str, Any]], max_lines: int = 220
) -> str:
    """Human-readable IR outline to append on retry (bounded size)."""
    lines = _summarize_ir_statements(statements)
    truncated = lines[:max_lines]
    body = "\n".join(truncated)
    if len(lines) > max_lines:
        body += f"\n... ({len(lines) - max_lines} more lines omitted)"
    return (
        "CRITICAL — The last generated method omitted required COBOL logic "
        '(empty IF branches, "Intentionally no-op", or similar). Regenerate the **entire** '
        "method body.\n"
        f"Paragraph `{paragraph_name}` IR structure — every branch must become real Java "
        "(ctx setters, conditions, no placeholders):\n"
        "```\n"
        f"{body}\n"
        "```\n"
        "Map each MOVE/SET under the matching IF/ELSE to the appropriate `ctx` fields. "
        "Do not leave comment-only or empty blocks inside conditionals."
    )
