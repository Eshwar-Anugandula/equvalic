"""
Automatic Type Consistency Engine — Backward-Compatible Facade.

This file is a thin facade that re-exports everything from the new
gate_c/ sub-package.  All production code that imports from this module
will continue to work unchanged.

The actual implementation lives in:
  core/gate_c/engine.py              (orchestrator)
  core/gate_c/error_classifier.py
  core/gate_c/type_fixers.py
  core/gate_c/structural_fixers.py
  core/gate_c/cics_fixers.py
  core/gate_c/db2_fixers.py
  core/gate_c/convergence.py
  core/gate_c/compatibility_fixers.py
  core/gate_c/fast_javac_compiler.py
  core/gate_c/_method_library.py
"""

import logging
from pathlib import Path
from typing import Dict, Any

try:
    from .gate_c.engine import (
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

logger = logging.getLogger(__name__)

# Re-export everything that production code imports
__all__ = [
    "AutomaticTypeConsistencyEngine",
    "find_balanced_parentheses",
    "extract_method_call_robust",
    "split_arguments_robust",
    "extract_balanced_argument",
    "ensure_java_project_compiles_with_registry",
    "ensure_java_project_compiles",
]


# ======================================================================
# Module-level convenience functions (backward compatibility)
# ======================================================================


def ensure_java_project_compiles_with_registry(java_project_path: str, ir_program=None) -> Dict[str, Any]:
    """Standalone function to ensure a Java project compiles with registry integration."""
    engine = AutomaticTypeConsistencyEngine()
    return engine.ensure_compilation_success(java_project_path, ir_program=ir_program)


def ensure_java_project_compiles(java_project_path: str) -> Dict[str, Any]:
    """Backward compatibility alias."""
    return ensure_java_project_compiles_with_registry(java_project_path)


if __name__ == "__main__":
    import sys

    if len(sys.argv) != 2:
        print("Usage: python automatic_type_consistency_engine.py <java_project_path>")
        sys.exit(1)

    result = ensure_java_project_compiles(sys.argv[1])
    if result["success"]:
        print("✅ Project compiles successfully!")
    else:
        print("❌ Compilation issues remain")
