"""Property tests for prompt builder exception inclusion/exclusion (Task 6.4).

Property 6: Prompt builder includes taxonomy when enabled
Property 7: Prompt builder excludes taxonomy when disabled
Validates: Requirements 3.7, 7.1
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional
from unittest.mock import MagicMock

import pytest

from core.exception_mapping import TAXONOMY_SPECS, JavaExceptionSpec


# ---------------------------------------------------------------------------
# Lightweight ExceptionTemplate stand-in (avoids importing service_generator)
# ---------------------------------------------------------------------------

@dataclass
class _ExceptionTemplate:
    cobol_condition: str
    exception_spec: JavaExceptionSpec
    handler_statements: List[str] = field(default_factory=list)
    template_type: str = "PHRASE"
    sql_context: Optional[object] = None
    cics_context: Optional[object] = None
    has_resp2: bool = False


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_prompt_builder():
    from utils.prompt_builder import PromptBuilder
    return PromptBuilder()


def _minimal_method_def():
    return {
        "name": "processRecord",
        "parameters": [{"name": "ctx", "type": "ProgramContext"}],
    }


def _minimal_context():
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


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestProperty6IncludesTaxonomyWhenEnabled:
    """When exception_templates is non-empty, prompt contains taxonomy names."""

    def test_at_end_template_appears_in_prompt(self):
        pb = _make_prompt_builder()
        spec = TAXONOMY_SPECS["CobolAtEndException"]
        templates = [
            _ExceptionTemplate(
                cobol_condition="AT END",
                exception_spec=spec,
            )
        ]
        prompt = pb.build_prompt(
            _minimal_method_def(), _minimal_context(), "STANDARD",
            exception_templates=templates,
        )
        assert "CobolAtEndException" in prompt
        assert "EXCEPTION_MAPPINGS" in prompt
        assert "RuntimeException" in prompt  # prohibition mention
        assert "AT END" in prompt

    def test_only_applicable_classes_in_prompt(self):
        pb = _make_prompt_builder()
        spec = TAXONOMY_SPECS["CobolAtEndException"]
        templates = [
            _ExceptionTemplate(
                cobol_condition="AT END",
                exception_spec=spec,
            )
        ]
        prompt = pb.build_prompt(
            _minimal_method_def(), _minimal_context(), "STANDARD",
            exception_templates=templates,
        )
        # Should contain CobolAtEndException but NOT unrelated classes
        assert "CobolAtEndException" in prompt
        assert "CobolDeadlockException" not in prompt
        assert "CobolCicsQueueException" not in prompt

    def test_multiple_templates_all_appear(self):
        pb = _make_prompt_builder()
        templates = [
            _ExceptionTemplate(
                cobol_condition="AT END",
                exception_spec=TAXONOMY_SPECS["CobolAtEndException"],
            ),
            _ExceptionTemplate(
                cobol_condition="INVALID KEY",
                exception_spec=TAXONOMY_SPECS["CobolInvalidKeyException"],
            ),
        ]
        prompt = pb.build_prompt(
            _minimal_method_def(), _minimal_context(), "STANDARD",
            exception_templates=templates,
        )
        assert "CobolAtEndException" in prompt
        assert "CobolInvalidKeyException" in prompt

    def test_import_statement_included(self):
        pb = _make_prompt_builder()
        spec = TAXONOMY_SPECS["CobolAtEndException"]
        templates = [
            _ExceptionTemplate(cobol_condition="AT END", exception_spec=spec)
        ]
        prompt = pb.build_prompt(
            _minimal_method_def(), _minimal_context(), "STANDARD",
            exception_templates=templates,
        )
        assert f"import {spec.package}.{spec.class_name}" in prompt


class TestProperty7ExcludesTaxonomyWhenDisabled:
    """When exception_templates is empty/None, prompt has no taxonomy refs."""

    def test_no_templates_no_taxonomy(self):
        pb = _make_prompt_builder()
        prompt = pb.build_prompt(
            _minimal_method_def(), _minimal_context(), "STANDARD",
            exception_templates=[],
        )
        assert "EXCEPTION_MAPPINGS" not in prompt
        assert "CobolAtEndException" not in prompt

    def test_none_templates_no_taxonomy(self):
        pb = _make_prompt_builder()
        prompt = pb.build_prompt(
            _minimal_method_def(), _minimal_context(), "STANDARD",
            exception_templates=None,
        )
        assert "EXCEPTION_MAPPINGS" not in prompt

    def test_default_no_templates(self):
        pb = _make_prompt_builder()
        prompt = pb.build_prompt(
            _minimal_method_def(), _minimal_context(), "STANDARD",
        )
        assert "EXCEPTION_MAPPINGS" not in prompt
