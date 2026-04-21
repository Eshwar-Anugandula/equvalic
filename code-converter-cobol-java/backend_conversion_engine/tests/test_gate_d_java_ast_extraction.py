"""Tests for Gate D Java method AST extraction via tree-sitter.

Validates that:
1. GateDTools.extract_java_method_ast() parses Java source and returns
   structured method info (params, return type, body, invocations, locals).
2. The _plan step populates java_method_ast for semantic errors.
3. The regeneration prompt includes the Java method AST when available.
4. Graceful fallback when tree-sitter is unavailable or method not found.
"""

from __future__ import annotations

import pytest
from unittest.mock import MagicMock, patch
from pathlib import Path


# ---------------------------------------------------------------------------
# Fixtures
# ------------------------------