"""Integration tests for end-to-end exception handling flows (Task 12.3).

Tests:
- COBOL AT END -> IR -> Gate B prompt -> verify prompt contains CobolAtEndException
- COBOL EXEC SQL with WHENEVER SQLERROR -> IR -> Gate B prompt -> verify prompt
- Gate D healing with catch(RuntimeException) -> verify replacement
- Full suite with exception_hierarchy_enabled: false -> no taxonomy references
Validates: Requirements 3.1, 3.4, 4.1, 7.1, 7.4
"""

from __future__ import annotations

import pytest

from core.exception_mapping import TAXONOMY_SPECS, _ensure_exception_imports
from core.gate_d_deep_agent import (
    detect_exception_mismatches,
    heal_exception_violation,
)
from core.deep_agent_models import ExceptionAntiPattern
from utils.prompt_builder import PromptBuilder


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_pb():
    return PromptBuilder()


def _method_def():
    return {
        "name": "processRecord",
        "parameters": [{"name": "ctx", "type": "ProgramContext"}],
    }


def _context():
    return {
        "ir_statements": [],
        "paragraph_summary": {},
        "perform_calls": [],
        "all_paragraphs": [],
        "variable_mapping": {},
        "entities": [],
        "repositories": [],
        "service_dependencies": [],
    }


# Lightweight ExceptionTemplate stand-in
from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class _ET:
    cobol_condition: str
    exception_spec: object
    handler_statements: List[str] = field(default_factory=list)
    template_type: str = "PHRASE"
    sql_context: Optional[object] = None
    cics_context: Optional[object] = None
    has_resp2: bool = False


# ---------------------------------------------------------------------------
# Test: AT END -> prompt contains CobolAtEndException
# ---------------------------------------------------------------------------

class TestAtEndE2E:
    def test_at_end_in_prompt(self):
        pb = _make_pb()
        spec = TAXONOMY_SPECS["CobolAtEndException"]
        templates = [_ET(cobol_condition="AT END", exception_spec=spec)]
        prompt = pb.build_prompt(_method_def(), _context(), "STANDARD",
                                 exception_templates=templates)
        assert "CobolAtEndException" in prompt
        assert "AT END" in prompt

    def test_at_end_not_in_prompt_when_disabled(self):
        pb = _make_pb()
        prompt = pb.build_prompt(_method_def(), _context(), "STANDARD",
                                 exception_templates=None)
        assert "CobolAtEndException" not in prompt


# ---------------------------------------------------------------------------
# Test: EXEC SQL WHENEVER SQLERROR -> prompt contains CobolSqlGenericException
# ---------------------------------------------------------------------------

class TestSqlE2E:
    def test_sql_in_prompt(self):
        pb = _make_pb()
        spec = TAXONOMY_SPECS["CobolSqlGenericException"]
        templates = [_ET(cobol_condition="EXEC SQL", exception_spec=spec,
                         template_type="SQL")]
        prompt = pb.build_prompt(_method_def(), _context(), "STANDARD",
                                 exception_templates=templates)
        assert "CobolSqlGenericException" in prompt
        # Should not contain unrelated classes
        assert "CobolAtEndException" not in prompt
        assert "CobolCicsGenericException" not in prompt


# ---------------------------------------------------------------------------
# Test: Gate D healing — RuntimeException -> CobolAtEndException
# ---------------------------------------------------------------------------

class TestGateDHealing:
    def test_runtime_replaced_with_at_end(self):
        java = """package com.example;
public class Svc {
    public void processRecord(ProgramContext ctx) {
        try {
            // read file
        } catch (RuntimeException e) {
            // handle
        }
    }
}"""
        ir = [{"name": "PROCESS-RECORD", "statements": [
            {"stype": "READ", "data": {"at_end": True}}
        ]}]
        violations = detect_exception_mismatches(java, ir)
        assert any(v[0] == ExceptionAntiPattern.SWALLOWED_GENERIC for v in violations)

        swallowed = [v for v in violations if v[0] == ExceptionAntiPattern.SWALLOWED_GENERIC][0]
        corrected = heal_exception_violation(swallowed, java, ir[0], {})
        assert corrected is not None
        assert "CobolAtEndException" in corrected


# ---------------------------------------------------------------------------
# Test: exception_hierarchy_enabled=false -> no taxonomy in output
# ---------------------------------------------------------------------------

class TestFeatureFlagDisabled:
    def test_no_taxonomy_when_disabled(self):
        pb = _make_pb()
        prompt = pb.build_prompt(_method_def(), _context(), "STANDARD")
        # No taxonomy class names should appear
        for spec in TAXONOMY_SPECS.values():
            assert spec.class_name not in prompt, f"{spec.class_name} found in prompt"


# ---------------------------------------------------------------------------
# Test: _ensure_exception_imports three-tier fallback
# ---------------------------------------------------------------------------

class TestEnsureExceptionImports:
    def test_tier1_after_last_import(self):
        java = "package com.example;\nimport java.util.List;\n\npublic class Svc {}"
        spec = TAXONOMY_SPECS["CobolAtEndException"]
        result = _ensure_exception_imports(java, [spec])
        assert f"import {spec.package}.{spec.class_name};" in result
        # Should be after the existing import
        import_pos = result.index("import java.util.List;")
        new_import_pos = result.index(f"import {spec.package}.{spec.class_name};")
        assert new_import_pos > import_pos

    def test_tier2_after_package(self):
        java = "package com.example;\n\npublic class Svc {}"
        spec = TAXONOMY_SPECS["CobolAtEndException"]
        result = _ensure_exception_imports(java, [spec])
        assert f"import {spec.package}.{spec.class_name};" in result

    def test_tier3_prepend(self):
        java = "public class Svc {}"
        spec = TAXONOMY_SPECS["CobolAtEndException"]
        result = _ensure_exception_imports(java, [spec])
        assert result.startswith(f"import {spec.package}.{spec.class_name};")

    def test_idempotent(self):
        java = "package com.example;\nimport com.migration.runtime.exception.CobolAtEndException;\n\npublic class Svc {}"
        spec = TAXONOMY_SPECS["CobolAtEndException"]
        result = _ensure_exception_imports(java, [spec])
        assert result == java  # no change

    def test_empty_specs(self):
        java = "public class Svc {}"
        result = _ensure_exception_imports(java, [])
        assert result == java

    def test_multiple_specs(self):
        java = "package com.example;\nimport java.util.List;\n\npublic class Svc {}"
        specs = [TAXONOMY_SPECS["CobolAtEndException"], TAXONOMY_SPECS["CobolSqlGenericException"]]
        result = _ensure_exception_imports(java, specs)
        assert "CobolAtEndException" in result
        assert "CobolSqlGenericException" in result
