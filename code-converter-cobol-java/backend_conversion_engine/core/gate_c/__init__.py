"""
Gate C — Automatic Type Consistency Engine (split into focused sub-modules).

Sub-modules:
  engine              – Main orchestrator (AutomaticTypeConsistencyEngine)
  error_classifier    – Maven compilation, error parsing, error classification
  type_fixers         – BigDecimal↔String, Integer↔String, PIC X type fixes
  structural_fixers   – Missing imports/packages/classes, DAO stubs, domain generation
  cics_fixers         – CICS-specific repository error fixes (safety net)
  convergence         – Multi-iteration convergence strategy & LLM RCA
  compatibility_fixers – Self-contained Java compatibility, EBCDIC, toString, Spring fixes

The main engine class lives in engine.py and delegates to these sub-modules.
"""

try:
    from .engine import (
        AutomaticTypeConsistencyEngine,
        find_balanced_parentheses,
        extract_method_call_robust,
        split_arguments_robust,
        extract_balanced_argument,
    )
except ImportError:
    from core.gate_c.engine import (
        AutomaticTypeConsistencyEngine,
        find_balanced_parentheses,
        extract_method_call_robust,
        split_arguments_robust,
        extract_balanced_argument,
    )

__all__ = [
    "AutomaticTypeConsistencyEngine",
    "find_balanced_parentheses",
    "extract_method_call_robust",
    "split_arguments_robust",
    "extract_balanced_argument",
]
