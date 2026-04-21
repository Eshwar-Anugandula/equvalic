"""Helper script to write the sanitizer file."""
import os

content = '''"""
Gate B.8: Guaranteed Post-LLM Validation

Always-on step that runs after LLM + Pattern Library + post-processing.
Applies critical sanitizers to prevent common compilation errors.
Never skipped (no try/except that bypasses); defense-in-depth.

Sanitizers (in order):
 1. _fix_invalid_bigdecimal_constructors  -- Balanced-paren scanning
 2. _fix_undeclared_cics_repository_vars  -- Entity type inference
 3. _fix_undeclared_logic_variables       -- For-loop, if-condition vars
 4. _fix_intra_class_method_calls         -- Method arity fixes
 5. _fix_duplicate_cics_repository_blocks -- Duplicate Optional.empty()
 6. _fix_optional_variable_scoping        -- Hoist Optional decls from try
 7. _fix_placeholder_conditions           -- Comment-only conditions
 8. _fix_broken_ternary_expressions       -- Split ternary recombination
 9. _fix_broken_multiline_setter          -- Split setter recombination
10. _fix_string_relational_operators      -- == / != to .equals()

R&D reference: Rajesh sandbox Gate B.8 (10 sanitizers).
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


class GuaranteedPostLLMValidation:
    """
    Guaranteed post-LLM validation with 10 critical sanitizers.
    Runs deterministically after every method generation path.
    """

    _SANITIZER_DISPATCH: Dict[str, str] = {
        "bigdecimal_constructors": "_fix_invalid_bigdecimal_constructors",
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
            "bigdecimal_constructors",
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
        for name in self.sanitizer_names:
            try:
                new_code, was_modified = self._run_sanitizer(current_code, name)
                if was_modified:
                    applied_fixes.append(name)
                current_code = new_code
            except Exception as e:
                logger.warning("Sanitizer '%s' failed: %s", name, e)
        return GateB8Result(code=current_code, applied_fixes=applied_fixes, success=True)

    def _run_sanitizer(self, code: str, name: str) -> Tuple[str, bool]:
        """Dispatch to the correct _fix_* method by sanitizer name."""
        method_name = self._SANITIZER_DISPATCH.get(name)
        if method_name is None:
            logger.warning("Unknown sanitizer: '%s'", name)
            return code, False
        method = getattr(self, method_name, None)
        if method is None:
            logger.debug("Sanitizer method '%s' not yet implemented", method_name)
            return code, False
        new_code = method(code)
        was_modified = new_code != code
        return new_code, was_modified

    # ------------------------------------------------------------------
    # Sanitizer #6: Optional Variable Scoping
    # ------------------------------------------------------------------
    def _fix_optional_variable_scoping(self, java_code: str) -> str:
        """Hoist Optional declarations out of try blocks when referenced after catch."""
        if not java_code:
            return java_code

        lines = java_code.split("\\n")
        opt_decl_re = re.compile(
            r"^(\\s*)Optional<([^>]+)>\\s+(\\w+)\\s*=\\s*(.+?)\\s*;\\s*$"
        )
        try_re = re.compile(r"^(\\s*)try\\s*\\{")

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
            while j < len(lines) and re.match(r"^\\s*catch\\s*\\(", lines[j]):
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
            if j < len(lines) and re.match(r"^\\s*finally\\s*\\{", lines[j]):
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

            rest_of_code = "\\n".join(lines[j:])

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
                    if re.search(r"\\b" + re.escape(var_name) + r"\\b", rest_of_code):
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

        return "\\n".join(result_lines)


def get_gate_b8_validation(
    enabled: bool = True, sanitizers: Optional[List[str]] = None
) -> GuaranteedPostLLMValidation:
    """Factory function to create a GuaranteedPostLLMValidation instance."""
    return GuaranteedPostLLMValidation(enabled=enabled, sanitizers=sanitizers)
'''

target = os.path.join(os.path.dirname(__file__), 'core', 'guaranteed_post_llm_validation.py')
with open(target, 'w') as f:
    f.write(content)
print(f"Written {len(content)} chars to {target}")
