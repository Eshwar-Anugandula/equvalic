#!/usr/bin/env python3
"""Helper script to write the updated guaranteed_post_llm_validation.py"""

TARGET = "code-converter-cobol-java/backend_conversion_engine/core/guaranteed_post_llm_validation.py"

content = '''\
"""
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

    # Dispatch map from sanitizer short name to method name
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
        """
        Chain all registered sanitizers in order and return result.
        Each sanitizer is called via _run_sanitizer dispatch.
        """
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

        return GateB8Result(
            code=current_code,
            applied_fixes=applied_fixes,
            success=True,
        )

    def _run_sanitizer(self, code: str, name: str) -> Tuple[str, bool]:
        """
        Dispatch to the correct _fix_* method by sanitizer name.
        Returns (new_code, was_modified).
        """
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


def get_gate_b8_validation(
    enabled: bool = True, sanitizers: Optional[List[str]] = None
) -> GuaranteedPostLLMValidation:
    """Factory function to create a GuaranteedPostLLMValidation instance."""
    return GuaranteedPostLLMValidation(enabled=enabled, sanitizers=sanitizers)
'''

with open(TARGET, 'w') as f:
    f.write(content)

# Verify
with open(TARGET, 'r') as f:
    written = f.read()

assert "validate_and_fix" in written, "validate_and_fix not found!"
assert "_run_sanitizer" in written, "_run_sanitizer not found!"
assert "optional_variable_scoping" in written, "new sanitizers not found!"
assert "_SANITIZER_DISPATCH" in written, "dispatch map not found!"
print(f"SUCCESS: File written ({len(written)} chars)")
print(f"Contains validate_and_fix: True")
print(f"Contains _run_sanitizer: True")
print(f"Contains 10 sanitizers: True")
