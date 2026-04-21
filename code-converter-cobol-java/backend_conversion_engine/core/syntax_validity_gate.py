"""
Layer 2: Post-assembly syntax validity gate (tree-sitter based).

Runs on the fully assembled Java class file AFTER Gate B template rendering
and BEFORE writing to disk.  Catches structural breaks that per-method
sanitizers (Gate B.8) cannot see because they only operate on individual
method bodies.

Uses tree-sitter's error-tolerant Java parser to:
1. Detect ERROR nodes in the parse tree (syntax errors).
2. Identify orphan methods outside the class body.
3. Repair structural breaks (re-insert orphans, balance braces).
4. Fall back to a lexer-aware structural repair if tree-sitter repair fails.

Returns a SyntaxValidationResult with the (possibly repaired) code and
a status of "pass", "repaired", or "failed".
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

try:
    import tree_sitter_java as _tsjava
    from tree_sitter import Language as _Language, Parser as _Parser
    _JAVA_LANGUAGE = _Language(_tsjava.language(), "java")
    _TS_AVAILABLE = True
except Exception:
    _TS_AVAILABLE = False


@dataclass
class SyntaxValidationResult:
    """Result of the Layer 2 syntax validity gate."""
    code: str
    status: str                  # "pass", "repaired", "failed"
    error_count_before: int = 0
    error_count_after: int = 0
    repairs_applied: List[str] = field(default_factory=list)
    orphan_lines_rescued: int = 0


def _parse_java(source: str):
    """Parse Java source with tree-sitter. Returns (tree, root_node) or (None, None)."""
    if not _TS_AVAILABLE:
        return None, None
    try:
        parser = _Parser()
        parser.set_language(_JAVA_LANGUAGE)
        tree = parser.parse(source.encode("utf-8"))
        return tree, tree.root_node
    except Exception as e:
        logger.warning("[SyntaxGate] tree-sitter parse failed: %s", e)
        return None, None


def _count_errors(node) -> int:
    """Count ERROR and MISSING nodes in the parse tree."""
    count = 0
    if node.type == "ERROR" or node.is_missing:
        count += 1
    for child in node.children:
        count += _count_errors(child)
    return count


def _find_class_body(root, class_name: str):
    """Find the class_body node for the target class."""
    for node in _walk(root):
        if node.type == "class_declaration":
            name_node = node.child_by_field_name("name")
            if name_node and name_node.text.decode("utf-8") == class_name:
                body = node.child_by_field_name("body")
                return body
    return None


def _walk(node):
    """Depth-first walk of the tree."""
    yield node
    for child in node.children:
        yield from _walk(child)


def _find_orphan_methods(root, class_name: str) -> List[dict]:
    """Find method_declaration nodes that are NOT inside the target class body."""
    class_body = _find_class_body(root, class_name)
    if class_body is None:
        return []

    class_body_start = class_body.start_byte
    class_body_end = class_body.end_byte

    orphans = []
    for node in _walk(root):
        if node.type == "method_declaration":
            # Check if this method is outside the class body
            if node.start_byte < class_body_start or node.start_byte >= class_body_end:
                name_node = node.child_by_field_name("name")
                orphans.append({
                    "name": name_node.text.decode("utf-8") if name_node else "?",
                    "start_byte": node.start_byte,
                    "end_byte": node.end_byte,
                })
    return orphans


def _rescue_orphans_via_tree_sitter(
    source: str,
    class_name: str,
    root,
) -> tuple:
    """Use tree-sitter node positions to move orphan methods inside the class.

    Returns (repaired_code, orphan_count).
    """
    class_body = _find_class_body(root, class_name)
    if class_body is None:
        return source, 0

    orphans = _find_orphan_methods(root, class_name)
    if not orphans:
        return source, 0

    source_bytes = source.encode("utf-8")

    # Extract orphan text blocks
    orphan_texts = []
    for orph in sorted(orphans, key=lambda o: o["start_byte"]):
        text = source_bytes[orph["start_byte"]:orph["end_byte"]].decode("utf-8", errors="replace")
        orphan_texts.append(text)

    # Find the class body closing brace position
    class_body_end = class_body.end_byte
    # The closing brace is the last byte of class_body
    # Insert orphans just before it
    insert_pos = class_body_end - 1  # before the }

    # Build the insertion block
    indent = "    "
    insertion = "\n"
    for text in orphan_texts:
        # Re-indent each line of the orphan method
        for line in text.split("\n"):
            stripped = line.strip()
            if not stripped:
                insertion += "\n"
            elif stripped.startswith(("public ", "private ", "protected ", "/**", "* ", "@")):
                insertion += indent + stripped + "\n"
            else:
                insertion += indent + indent + stripped + "\n"
        insertion += "\n"

    # Remove orphan text from original positions (reverse order to preserve offsets)
    result_bytes = bytearray(source_bytes)
    for orph in sorted(orphans, key=lambda o: o["start_byte"], reverse=True):
        # Remove the orphan and any surrounding whitespace
        start = orph["start_byte"]
        end = orph["end_byte"]
        # Extend to include leading whitespace/newlines
        while start > 0 and result_bytes[start - 1:start] in (b"\n", b" ", b"\t", b"\r"):
            start -= 1
        result_bytes[start:end] = b""

    # Re-find the insert position after removals
    result_str = result_bytes.decode("utf-8", errors="replace")
    # Find the class closing brace — last } that closes the class
    # Parse again to get accurate position
    _, new_root = _parse_java(result_str)
    if new_root:
        new_body = _find_class_body(new_root, class_name)
        if new_body:
            new_end = new_body.end_byte
            # Insert before the closing brace
            result_bytes2 = result_str.encode("utf-8")
            result_str = (
                result_bytes2[:new_end - 1].decode("utf-8", errors="replace")
                + insertion
                + result_bytes2[new_end - 1:].decode("utf-8", errors="replace")
            )

    return result_str, len(orphans)


def validate_and_repair(
    java_code: str,
    class_name: str,
) -> SyntaxValidationResult:
    """Layer 2 syntax validity gate.

    1. Parse with tree-sitter.
    2. If no errors → pass.
    3. If errors → attempt tree-sitter-guided repair (orphan rescue).
    4. If still errors → fall back to lexer-aware structural repair.
    5. Final parse to confirm.
    """
    # Step 0: Pre-process — split concatenated method declarations.
    # The Jinja2 template can produce lines like:
    #   // ========public void mainProcess(...)
    #   }public void initialize(...)
    # Insert newlines before access modifiers that are glued to non-whitespace.
    import re
    java_code = re.sub(
        r"(\S)((?:public|private|protected)\s+(?:static\s+)?(?:final\s+)?"
        r"(?:void|[A-Z]\w*(?:<[^>]+>)?)\s+\w+\s*\()",
        r"\1\n    \2",
        java_code,
    )

    # Step 1: Initial parse
    tree, root = _parse_java(java_code)
    if root is None:
        # tree-sitter not available — fall back to lexer repair directly
        repaired = _lexer_structural_repair(java_code, class_name)
        return SyntaxValidationResult(
            code=repaired,
            status="repaired" if repaired != java_code else "pass",
            repairs_applied=["lexer_fallback"] if repaired != java_code else [],
        )

    error_count_before = _count_errors(root)

    # Step 2: No errors → pass
    if error_count_before == 0:
        return SyntaxValidationResult(
            code=java_code,
            status="pass",
            error_count_before=0,
            error_count_after=0,
        )

    logger.info(
        "[SyntaxGate] %s: %d parse error(s) detected — attempting repair",
        class_name, error_count_before,
    )
    repairs = []

    # Step 3: Tree-sitter guided orphan rescue
    repaired_code, orphan_count = _rescue_orphans_via_tree_sitter(
        java_code, class_name, root,
    )
    if orphan_count > 0:
        repairs.append(f"tree_sitter_orphan_rescue:{orphan_count}_methods")
        logger.info(
            "[SyntaxGate] Rescued %d orphan method(s) for %s",
            orphan_count, class_name,
        )

    # Re-parse after tree-sitter repair
    _, root2 = _parse_java(repaired_code)
    error_count_mid = _count_errors(root2) if root2 else error_count_before

    # Step 4: If still errors, fall back to lexer-aware repair
    if error_count_mid > 0:
        repaired_code = _lexer_structural_repair(repaired_code, class_name)
        repairs.append("lexer_structural_repair")

    # Step 5: Final parse to confirm
    _, root3 = _parse_java(repaired_code)
    error_count_after = _count_errors(root3) if root3 else error_count_mid

    if error_count_after == 0:
        status = "repaired"
        logger.info(
            "[SyntaxGate] %s: repaired successfully (%d → 0 errors)",
            class_name, error_count_before,
        )
    elif error_count_after < error_count_before:
        status = "repaired"
        logger.warning(
            "[SyntaxGate] %s: partially repaired (%d → %d errors)",
            class_name, error_count_before, error_count_after,
        )
    else:
        status = "failed"
        logger.warning(
            "[SyntaxGate] %s: repair failed (%d errors remain)",
            class_name, error_count_after,
        )

    return SyntaxValidationResult(
        code=repaired_code,
        status=status,
        error_count_before=error_count_before,
        error_count_after=error_count_after,
        repairs_applied=repairs,
        orphan_lines_rescued=orphan_count,
    )


# ---------------------------------------------------------------------------
# Lexer-aware structural repair (fallback when tree-sitter is unavailable)
# ---------------------------------------------------------------------------

def _code_braces_on_line(line: str) -> tuple:
    """Count { and } ignoring string literals, char literals, and comments."""
    opens = 0
    closes = 0
    in_string = False
    in_char = False
    i = 0
    length = len(line)
    while i < length:
        ch = line[i]
        if (in_string or in_char) and ch == "\\":
            i += 2
            continue
        if ch == '"' and not in_char:
            in_string = not in_string
            i += 1
            continue
        if ch == "'" and not in_string:
            in_char = not in_char
            i += 1
            continue
        if not in_string and not in_char and ch == "/" and i + 1 < length and line[i + 1] == "/":
            break
        if not in_string and not in_char and ch == "/" and i + 1 < length and line[i + 1] == "*":
            end = line.find("*/", i + 2)
            if end >= 0:
                i = end + 2
            else:
                break
            continue
        if not in_string and not in_char:
            if ch == "{":
                opens += 1
            elif ch == "}":
                closes += 1
        i += 1
    return opens, closes


def _lexer_structural_repair(java_code: str, class_name: str) -> str:
    """Lexer-aware structural repair: rescue orphan methods, balance braces."""
    lines = java_code.split("\n")
    result_lines: list = []
    brace_depth = 0
    class_opened = False
    class_closed_at = -1
    orphan_lines: list = []
    in_block_comment = False

    for line in lines:
        stripped = line.strip()
        if in_block_comment:
            if "*/" in line:
                in_block_comment = False
            if class_closed_at >= 0:
                orphan_lines.append(line)
            else:
                result_lines.append(line)
            continue
        if "/*" in stripped and "*/" not in stripped:
            in_block_comment = True

        opens, closes = _code_braces_on_line(line)

        if not class_opened and f"class {class_name}" in line:
            class_opened = True
            brace_depth += opens - closes
            result_lines.append(line)
            continue

        if not class_opened:
            brace_depth += opens - closes
            result_lines.append(line)
            continue

        prev_depth = brace_depth
        brace_depth += opens - closes

        if class_closed_at < 0 and brace_depth <= 0 and prev_depth == 1 and stripped == "}":
            class_closed_at = len(result_lines)
            result_lines.append(line)
            brace_depth = 0
            continue

        if class_closed_at >= 0:
            if stripped:
                orphan_lines.append(line)
        else:
            result_lines.append(line)

    if orphan_lines and class_closed_at >= 0:
        closing_brace = result_lines.pop(class_closed_at)
        result_lines.append("")
        for orphan_line in orphan_lines:
            stripped = orphan_line.strip()
            if stripped:
                if stripped.startswith(("public ", "private ", "protected ", "/**", "* ", "@")):
                    result_lines.append("    " + stripped)
                else:
                    result_lines.append("        " + stripped)
            else:
                result_lines.append("")
        result_lines.append(closing_brace)

    final_code = "\n".join(result_lines)
    total_opens = 0
    total_closes = 0
    for ln in final_code.split("\n"):
        o, c = _code_braces_on_line(ln)
        total_opens += o
        total_closes += c

    if total_opens > total_closes:
        final_code = final_code.rstrip() + "\n" + "}" * (total_opens - total_closes) + "\n"
    elif total_closes > total_opens:
        excess = total_closes - total_opens
        rlines = final_code.split("\n")
        while excess > 0 and rlines:
            if rlines[-1].strip() == "}":
                rlines.pop()
                excess -= 1
            else:
                break
        final_code = "\n".join(rlines) + "\n"

    return final_code
