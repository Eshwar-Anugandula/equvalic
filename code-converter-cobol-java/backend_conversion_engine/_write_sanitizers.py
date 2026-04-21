"""Helper script to write the complete guaranteed_post_llm_validation.py file."""
import os

TARGET = os.path.join(os.path.dirname(__file__), "core", "guaranteed_post_llm_validation.py")

CONTENT = r'''"""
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
'''

with open(TARGET, "w", encoding="utf-8") as f:
    f.write(CONTENT)

print(f"Phase 1 written: {os.path.getsize(TARGET)} bytes")
