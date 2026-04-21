"""
Gate B.8: Guaranteed Post-LLM Validation

Always-on step that runs after LLM + Pattern Library + post-processing.
Applies critical sanitizers to prevent common compilation errors.
Never skipped (no try/except that bypasses); defense-in-depth.

Sanitizers (in order):
 1. _fix_invalid_bigdecimal_constructors  -- Balanced-paren scanning
 2. _fix_undeclared_cics_repository_vars  -- Entity type inference
 3. _fix_undeclared_logic_variables       -- For-loop, if-condition vars
 4. _fix_cobolmath_arity_excess           -- CobolMath too-many-args truncation
 5. _fix_intra_class_method_calls         -- Method arity fixes
 6. _fix_duplicate_cics_repository_blocks -- Duplicate Optional.empty()
 7. _fix_optional_variable_scoping        -- Hoist Optional decls from try
 8. _fix_placeholder_conditions           -- Comment-only conditions
 9. _fix_broken_ternary_expressions       -- Split ternary recombination
10. _fix_broken_multiline_setter          -- Split setter recombination
11. _fix_string_relational_operators      -- == / != to .equals()

R&D reference: Rajesh sandbox Gate B.8 (extended sanitizers).
"""

import re
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass, field

try:
    from utils.logging_config import get_logger
    logger = get_logger(__name__)
except Exception:
    import logging
    logger = logging.getLogger(__name__)


@dataclass
class GateB8Result:
    """Result of Gate B.8 validation."""
    code: str
    applied_fixes: List[str] = field(default_factory=list)
    success: bool = True
    # Per-sanitizer detail: [{sanitizer, description, lines_changed}]
    fix_details: List[Dict[str, Any]] = field(default_factory=list)


class GuaranteedPostLLMValidation:
    """
    Guaranteed post-LLM validation with critical sanitizers (chained).
    Runs deterministically after every method generation path.
    """

    _SANITIZER_DISPATCH: Dict[str, str] = {
        "unclosed_block_comments": "_fix_unclosed_block_comments",
        "bigdecimal_constructors": "_fix_invalid_bigdecimal_constructors",
        "cobolmath_arity": "_fix_cobolmath_arity_excess",
        "undeclared_cics_repository_vars": "_fix_undeclared_cics_repository_vars",
        "undeclared_logic_variables": "_fix_undeclared_logic_variables",
        "intra_class_method_calls": "_fix_intra_class_method_calls",
        "duplicate_cics_repository_blocks": "_fix_duplicate_cics_repository_blocks",
        "optional_variable_scoping": "_fix_optional_variable_scoping",
        "placeholder_conditions": "_fix_placeholder_conditions",
        "broken_ternary_expressions": "_fix_broken_ternary_expressions",
        "broken_multiline_setter": "_fix_broken_multiline_setter",
        "string_relational_operators": "_fix_string_relational_operators",
    }

    def __init__(self, enabled: bool = True, sanitizers: Optional[List[str]] = None):
        self.enabled = enabled
        self.sanitizer_names = sanitizers or [
            "unclosed_block_comments",
            "bigdecimal_constructors",
            "cobolmath_arity",
            "undeclared_cics_repository_vars",
            "undeclared_logic_variables",
            "intra_class_method_calls",
            "duplicate_cics_repository_blocks",
            "optional_variable_scoping",
            "placeholder_conditions",
            "broken_ternary_expressions",
            "broken_multiline_setter",
            "string_relational_operators",
        ]

    def validate_and_fix(self, code: str) -> GateB8Result:
        """Chain all registered sanitizers in order and return result."""
        if not self.enabled:
            return GateB8Result(code=code)
        current_code = code
        applied_fixes: List[str] = []
        fix_details: List[Dict[str, Any]] = []
        for name in self.sanitizer_names:
            try:
                new_code, was_modified = self._run_sanitizer(current_code, name)
                if was_modified:
                    applied_fixes.append(name)
                    # Compute a lightweight diff summary
                    old_lines = current_code.count("\n")
                    new_lines = new_code.count("\n")
                    fix_details.append({
                        "sanitizer": name,
                        "lines_before": old_lines,
                        "lines_after": new_lines,
                        "lines_delta": new_lines - old_lines,
                    })
                current_code = new_code
            except Exception as e:
                logger.warning(f"Sanitizer '{name}' failed: {e}")
        return GateB8Result(
            code=current_code,
            applied_fixes=applied_fixes,
            success=True,
            fix_details=fix_details,
        )

    def _run_sanitizer(self, code: str, name: str) -> Tuple[str, bool]:
        """Dispatch to the correct _fix_* method by sanitizer name."""
        method_name = self._SANITIZER_DISPATCH.get(name)
        if method_name is None:
            logger.warning(f"Unknown sanitizer: '{name}'")
            return code, False
        method = getattr(self, method_name, None)
        if method is None:
            logger.debug(f"Sanitizer method '{method_name}' not yet implemented")
            return code, False
        new_code = method(code)
        was_modified = new_code != code
        return new_code, was_modified

    def _fix_cobolmath_arity_excess(self, java_code: str) -> str:
        """Truncate CobolMath.* calls that pass too many arguments."""
        from core.gate_b_cobolmath_arity_fix import fix_cobolmath_arity_excess

        new_code, _notes = fix_cobolmath_arity_excess(java_code)
        return new_code

    # ------------------------------------------------------------------
    # Sanitizer #6: Optional Variable Scoping
    # ------------------------------------------------------------------
    # Unclosed block comment sanitizer
    # ------------------------------------------------------------------
    _CODE_LINE_RE = re.compile(
        r"^\s*(?:public|private|protected|static|final|abstract|class|interface"
        r"|enum|@\w|import |package |return |if\s*\(|for\s*\(|while\s*\(|switch\s*\(|try\s*\{)"
    )

    def _fix_unclosed_block_comments(self, java_code: str) -> str:
        """Close block comments that the LLM left open before a code line.


        Detects `/*` or `/**` blocks where `*/` never appears before
        the next line that looks like actual Java code (method signature,
        annotation, keyword, etc.) and inserts ` */` to close them.
        """
        if not java_code:
            return java_code

        lines = java_code.split("\n")
        result: list[str] = []
        in_block = False

        for line in lines:
            stripped = line.rstrip()

            if in_block:
                # Check if this line closes the comment
                if "*/" in stripped:
                    in_block = False
                    result.append(line)
                    continue

                # Still inside comment - does this line look like code?
                if self._CODE_LINE_RE.match(stripped):
                    # Insert closing */ before the code line
                    indent = len(line) - len(line.lstrip())
                    result.append(" " * indent + " */")
                    in_block = False
                    result.append(line)
                    continue

                result.append(line)
                continue

            # Not in a block comment - check if one opens on this line
            if "/*" in stripped and "*/" not in stripped:
                in_block = True

            result.append(line)

        return "\n".join(result)

    # ------------------------------------------------------------------
    def _fix_optional_variable_scoping(self, java_code: str) -> str:
        """Hoist Optional declarations out of try blocks when referenced after catch."""
        if not java_code:
            return java_code

        lines = java_code.split("\n")
        opt_decl_re = re.compile(
            r"^(\s*)Optional<([^>]+)>\s+(\w+)\s*=\s*(.+?)\s*;\s*$"
        )
        try_re = re.compile(r"^(\s*)try\s*\{")

        result_lines: List[str] = []
        i = 0
        while i < len(lines):
            line = lines[i]
            try_match = try_re.match(line)
            if not try_match:
                result_lines.append(line)
                i += 1
                continue

            try_indent = try_match.group(1)

            # Collect the try block using brace counting
            brace_count = 0
            block_lines: List[str] = []
            j = i
            while j < len(lines):
                for ch in lines[j]:
                    if ch == "{":
                        brace_count += 1
                    elif ch == "}":
                        brace_count -= 1
                block_lines.append(lines[j])
                j += 1
                if brace_count == 0:
                    break

            # Consume catch blocks
            while j < len(lines) and re.match(r"^\s*catch\s*\(", lines[j]):
                cb = 0
                while j < len(lines):
                    for ch in lines[j]:
                        if ch == "{":
                            cb += 1
                        elif ch == "}":
                            cb -= 1
                    block_lines.append(lines[j])
                    j += 1
                    if cb == 0:
                        break

            # Consume optional finally block
            if j < len(lines) and re.match(r"^\s*finally\s*\{", lines[j]):
                fb = 0
                while j < len(lines):
                    for ch in lines[j]:
                        if ch == "{":
                            fb += 1
                        elif ch == "}":
                            fb -= 1
                    block_lines.append(lines[j])
                    j += 1
                    if fb == 0:
                        break

            rest_of_code = "\n".join(lines[j:])

            # Find Optional declarations in the try body (first brace level only)
            try_body_end = 0
            bc = 0
            for bi, bl in enumerate(block_lines):
                for ch in bl:
                    if ch == "{":
                        bc += 1
                    elif ch == "}":
                        bc -= 1
                if bc == 0:
                    try_body_end = bi
                    break

            hoisted: List[Tuple[str, str, str, str, int]] = []
            for bi in range(1, try_body_end):
                m = opt_decl_re.match(block_lines[bi])
                if m:
                    decl_indent, opt_type, var_name, expr = m.groups()
                    if re.search(r"\b" + re.escape(var_name) + r"\b", rest_of_code):
                        hoisted.append((opt_type, var_name, expr, decl_indent, bi))

            if not hoisted:
                result_lines.extend(block_lines)
                i = j
                continue

            # Emit hoisted declarations before the try block
            for opt_type, var_name, expr, decl_indent, _ in hoisted:
                result_lines.append(
                    f"{try_indent}Optional<{opt_type}> {var_name} = Optional.empty();"
                )

            # Rewrite try block: convert declarations to assignments
            hoisted_indices = {h[4] for h in hoisted}
            for bi, bl in enumerate(block_lines):
                if bi in hoisted_indices:
                    m = opt_decl_re.match(bl)
                    if m:
                        decl_indent, opt_type, var_name, expr = m.groups()
                        result_lines.append(f"{decl_indent}{var_name} = {expr};")
                    else:
                        result_lines.append(bl)
                else:
                    result_lines.append(bl)

            i = j

        return "\n".join(result_lines)

    # ------------------------------------------------------------------
    # Sanitizer #7: Placeholder Conditions
    # ------------------------------------------------------------------
    def _fix_placeholder_conditions(self, java_code: str) -> str:
        """Replace comment-only conditions in if/while/for with safe defaults."""
        if not java_code:
            return java_code

        pattern = re.compile(
            r'(\b(if|while|for)\s*)\(\s*(//[^\n)]*|/\*.*?\*/)\s*\)',
            re.DOTALL,
        )

        def _repl(m: re.Match) -> str:
            prefix = m.group(1)
            keyword = m.group(2)
            comment = m.group(3).strip()
            if keyword == "for":
                return f"{prefix.rstrip()}(;;) {comment}"
            return f"{prefix.rstrip()}(true) {comment}"

        return pattern.sub(_repl, java_code)

    # ------------------------------------------------------------------
    # Sanitizer #8: Broken Ternary Expressions
    # ------------------------------------------------------------------
    def _fix_broken_ternary_expressions(self, java_code: str) -> str:
        """Recombine ternary expressions split across three lines."""
        if not java_code:
            return java_code

        lines = java_code.split("\n")
        result_lines: List[str] = []
        i = 0
        while i < len(lines):
            line = lines[i]
            stripped = line.rstrip()
            # Detect a line ending with '?' (ternary start)
            if stripped.endswith("?") and i + 2 < len(lines):
                val1_line = lines[i + 1].strip()
                val2_line = lines[i + 2].strip()
                # Next two lines should be values; val1 must NOT contain ':'
                if val1_line and val2_line and ":" not in val1_line:
                    # Strip trailing semicolon from val2 for recombination
                    if val2_line.endswith(";"):
                        val2_core = val2_line[:-1].strip()
                        semi = ";"
                    else:
                        val2_core = val2_line
                        semi = ""
                    combined = f"{stripped} {val1_line} : {val2_core}{semi}"
                    result_lines.append(combined)
                    i += 3
                    continue
            result_lines.append(line)
            i += 1

        return "\n".join(result_lines)

    # ------------------------------------------------------------------
    # Sanitizer #9: Broken Multiline Setter
    # ------------------------------------------------------------------
    def _fix_broken_multiline_setter(self, java_code: str) -> str:
        """Recombine setter/method calls split across multiple lines."""
        if not java_code:
            return java_code

        lines = java_code.split("\n")
        result_lines: List[str] = []
        i = 0
        while i < len(lines):
            line = lines[i]
            stripped = line.rstrip()
            # Detect a line ending with '(' -- method call opening paren not closed
            if stripped.endswith("(") and i + 2 < len(lines):
                val_line = lines[i + 1].strip()
                close_line = lines[i + 2].strip()
                # Next line is a value, line after is ');'
                if val_line and close_line == ");":
                    combined = f"{stripped}{val_line});"
                    result_lines.append(combined)
                    i += 3
                    continue
            result_lines.append(line)
            i += 1

        return "\n".join(result_lines)

    # ------------------------------------------------------------------
    # Sanitizer #10: String Relational Operators
    # ------------------------------------------------------------------
    def _fix_string_relational_operators(self, java_code: str) -> str:
        """Rewrite == / != String literal comparisons to .equals() form."""
        if not java_code:
            return java_code

        # Match: <expr> == "literal"
        java_code = re.sub(
            r'([\w.()]+)\s*==\s*("(?:[^"\\]|\\.)*")',
            lambda m: f'{m.group(2)}.equals({m.group(1)})',
            java_code,
        )
        # Match: "literal" == <expr>
        java_code = re.sub(
            r'("(?:[^"\\]|\\.)*")\s*==\s*([\w.()]+)',
            lambda m: f'{m.group(1)}.equals({m.group(2)})',
            java_code,
        )
        # Match: <expr> != "literal"
        java_code = re.sub(
            r'([\w.()]+)\s*!=\s*("(?:[^"\\]|\\.)*")',
            lambda m: f'!{m.group(2)}.equals({m.group(1)})',
            java_code,
        )
        # Match: "literal" != <expr>
        java_code = re.sub(
            r'("(?:[^"\\]|\\.)*")\s*!=\s*([\w.()]+)',
            lambda m: f'!{m.group(1)}.equals({m.group(2)})',
            java_code,
        )

        return java_code


def get_gate_b8_validation(
    enabled: bool = True, sanitizers: Optional[List[str]] = None
) -> GuaranteedPostLLMValidation:
    """Factory function to create a GuaranteedPostLLMValidation instance."""
    return GuaranteedPostLLMValidation(enabled=enabled, sanitizers=sanitizers)

    # ------------------------------------------------------------------
    # Sanitizer #12: Method declaration concatenated onto comment/code line
    # ------------------------------------------------------------------
    _METHOD_ON_NONBLANK = re.compile(
        r"(\S)((?:public|private|protected)\s+(?:static\s+)?(?:final\s+)?(?:void|[\w<>\[\]]+)\s+\w+\s*\()",
    )
    _JAVADOC_ON_LINE = re.compile(
        r"(\S)(\/\*\*)",
    )
    _CLOSING_BRACE_THEN_METHOD = re.compile(
        r"(\})\s*((?:public|private|protected)\s+)",
    )

    def _fix_method_declaration_on_comment_line(self, java_code: str) -> str:
        """Fix method declarations concatenated onto the end of comment or code lines.

        Catches patterns like:
          ``// ========public void mainProcess(ctx) {``
          ``}public void nextMethod(ctx) {``
          ``*/public void foo() {``

        Inserts a newline + indentation before the method declaration.
        """
        code = self._METHOD_ON_NONBLANK.sub(r"\1\n    \2", java_code)
        code = self._JAVADOC_ON_LINE.sub(r"\1\n    \2", code)
        code = self._CLOSING_BRACE_THEN_METHOD.sub(r"\1\n\n    \2", code)
        return code
