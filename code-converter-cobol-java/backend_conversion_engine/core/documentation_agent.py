"""
DocumentationAgent — async blueprint enrichment at Phase 4.5.

Produces a DocumentationPlan per program containing class-level Javadoc,
method-level Javadoc with @throws tags, inline comment anchors, and naming
hints that map ctx getters to meaningful local variable names.

CONTRACT: enrich() never mutates the blueprint dict passed in.  The caller
(ServiceGenerator.generate_service()) merges the resolved plan into each
paragraph's B.1 prompt.

Requirements traced: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.9, 5.10, 5.11
"""

from __future__ import annotations

import json
import logging
import re
from concurrent.futures import Future, ThreadPoolExecutor
from typing import TYPE_CHECKING

from core.deep_agent_models import (
    ComplexityTier,
    DocumentationPlan,
    MethodDocPlan,
)

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)


class DocumentationAgent:
    """Async/sync documentation enrichment agent.

    SIMPLE / STANDARD tiers: submits a batched LLM call to a thread-pool
    executor and returns a ``Future[DocumentationPlan]``.

    COMPLEX tier: executes the LLM call synchronously on the calling thread
    and returns a resolved ``DocumentationPlan`` directly.
    """

    def __init__(self, config: dict, llm_client, tier: ComplexityTier) -> None:
        self.config = config
        self.llm_client = llm_client
        self.tier = tier
        self.temperature: float = config.get('temperature', 0.2)
        self.max_tokens: int = config.get('max_tokens', 2000)
        self._executor = ThreadPoolExecutor(max_workers=1)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def enrich(
        self,
        blueprint: dict,
        ir_data: dict,
        program_summary: dict,
    ) -> "Future[DocumentationPlan] | DocumentationPlan":
        """Submit a batched LLM call and return the result handle.

        CONTRACT — caller-responsibility model:
          enrich() does NOT mutate *blueprint* in-place.  It returns either
          a ``Future`` (SIMPLE/STANDARD) or a resolved ``DocumentationPlan``
          (COMPLEX).  The caller merges the plan into each paragraph's B.1
          prompt at the point of generation.

        COMPLEX tier: synchronous — execute on calling thread.
        SIMPLE / STANDARD: async — submit to thread pool, return Future.
        """
        if self.tier == ComplexityTier.COMPLEX:
            # Synchronous — execute on calling thread
            prompt = self._build_prompt(blueprint, ir_data, program_summary)
            response = self.llm_client.generate(
                prompt,
                temperature=self.temperature,
                max_tokens=self.max_tokens,
            )
            return self._parse_response(response)
        else:
            # Async — submit to thread pool, return Future
            def _run() -> DocumentationPlan:
                prompt = self._build_prompt(blueprint, ir_data, program_summary)
                response = self.llm_client.generate(
                    prompt,
                    temperature=self.temperature,
                    max_tokens=self.max_tokens,
                )
                return self._parse_response(response)

            return self._executor.submit(_run)

    # ------------------------------------------------------------------
    # Prompt construction
    # ------------------------------------------------------------------

    def _build_prompt(
        self,
        blueprint: dict,
        ir_data: dict,
        program_summary: dict,
    ) -> str:
        """Build a single batched LLM prompt covering all methods.

        Requests a structured JSON response with:
          - class_javadoc: str
          - methods: dict mapping method name -> {javadoc, param_tags,
                naming_hints, has_stop_run, has_cics_return}
          - inline_comments: dict mapping method name -> list of comment strings
        """
        program_name = blueprint.get('program_name', 'UnknownProgram')
        paragraphs = ir_data.get('procedure_division', {}).get('paragraphs', [])
        summary_text = program_summary.get('summary', '')
        method_descriptions = program_summary.get('methods', {})

        # Build per-method context
        method_entries = []
        for para in paragraphs:
            para_name = para.get('name', '')
            method_name = self._strip_cobol_prefix(para_name) if para_name else para_name
            description = method_descriptions.get(para_name, '')
            statements = para.get('statements', [])

            # Detect STOP RUN and CICS RETURN
            has_stop_run = any(
                s.get('type') == 'STOP_RUN'
                or 'STOP RUN' in str(s.get('text', ''))
                for s in statements
            )
            has_cics_return = any(
                s.get('type') == 'EXEC_CICS'
                and 'RETURN' in str(s.get('text', ''))
                for s in statements
            )

            # Detect notable blocks for inline comments
            notable_blocks = []
            for s in statements:
                s_type = s.get('type', '')
                s_text = str(s.get('text', ''))
                if s_type == 'EXEC_CICS' or 'EXEC CICS' in s_text:
                    notable_blocks.append('EXEC CICS')
                elif s_type == 'EVALUATE' or 'EVALUATE' in s_text:
                    notable_blocks.append('EVALUATE')
                elif s_type == 'PERFORM_UNTIL' or 'PERFORM UNTIL' in s_text:
                    notable_blocks.append('PERFORM UNTIL')

            # Collect field names for naming hints
            field_names = []
            for s in statements:
                for ref in s.get('field_references', []):
                    if ref not in field_names:
                        field_names.append(ref)

            method_entries.append({
                'cobol_paragraph': para_name,
                'java_method': method_name,
                'description': description,
                'has_stop_run': has_stop_run,
                'has_cics_return': has_cics_return,
                'notable_blocks': notable_blocks,
                'field_names': field_names,
            })

        prompt = (
            f"You are a documentation expert for COBOL-to-Java conversions.\n"
            f"Program: {program_name}\n"
            f"Summary: {summary_text}\n\n"
            f"Generate documentation for the following methods.\n"
            f"Return a JSON object with this exact structure:\n"
            f'{{\n'
            f'  "class_javadoc": "<class-level Javadoc string>",\n'
            f'  "methods": {{\n'
            f'    "<method_name>": {{\n'
            f'      "javadoc": "<complete Javadoc block>",\n'
            f'      "param_tags": ["@param ctx ..."],\n'
            f'      "naming_hints": {{"ctxGetterName": "suggestedLocalName"}},\n'
            f'      "has_stop_run": true/false,\n'
            f'      "has_cics_return": true/false\n'
            f'    }}\n'
            f'  }},\n'
            f'  "inline_comments": {{\n'
            f'    "<method_name>": ["// comment for EXEC CICS block", ...]\n'
            f'  }}\n'
            f'}}\n\n'
            f"Methods:\n"
            f"{json.dumps(method_entries, indent=2)}\n"
        )
        return prompt

    # ------------------------------------------------------------------
    # Response parsing
    # ------------------------------------------------------------------

    def _parse_response(self, response: str) -> DocumentationPlan:
        """Parse structured JSON response into a DocumentationPlan.

        Raises ``ValueError`` with a descriptive message on any JSON parse
        failure (truncated response, mismatched brackets, plain text, etc.).
        """
        try:
            data = json.loads(response)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"Malformed JSON from Documentation Agent LLM response: {exc}"
            ) from exc

        if not isinstance(data, dict):
            raise ValueError(
                f"Expected JSON object from Documentation Agent, got {type(data).__name__}"
            )

        class_javadoc = data.get('class_javadoc', '')
        raw_methods = data.get('methods', {})
        raw_inline = data.get('inline_comments', {})

        # Build MethodDocPlan for each method entry
        method_plans: dict[str, MethodDocPlan] = {}
        for method_name, entry in raw_methods.items():
            if not isinstance(entry, dict):
                continue
            method_plans[method_name] = MethodDocPlan(
                javadoc=entry.get('javadoc', ''),
                param_tags=entry.get('param_tags', []),
                naming_hints=entry.get('naming_hints', {}),
                has_stop_run=bool(entry.get('has_stop_run', False)),
                has_cics_return=bool(entry.get('has_cics_return', False)),
            )

        # Build inline comments dict
        inline_comments: dict[str, list[str]] = {}
        for method_name, comments in raw_inline.items():
            if isinstance(comments, list):
                inline_comments[method_name] = [str(c) for c in comments]

        # Derive program_name from class_javadoc or use empty
        program_name = data.get('program_name', '')

        return DocumentationPlan(
            program_name=program_name,
            class_javadoc=class_javadoc,
            method_plans=method_plans,
            inline_comments=inline_comments,
        )

    # ------------------------------------------------------------------
    # Naming utilities
    # ------------------------------------------------------------------

    @staticmethod
    def _strip_cobol_prefix(field_name: str) -> str:
        """Strip WS-/WS_ prefixes and convert to camelCase.

        Same logic as in idiomatic_agent.py.

        Examples:
            WS-ACCOUNT-NUMBER   -> accountNumber
            WS_NET_PAY          -> netPay
            WS-GROSS-PAY-AMOUNT -> grossPayAmount
            SOME-FIELD          -> someField  (no WS prefix — just camelCase)
        """
        name = field_name
        # Strip WS- or WS_ prefix
        if name.upper().startswith('WS-'):
            name = name[3:]
        elif name.upper().startswith('WS_'):
            name = name[3:]

        if not name:
            return ''

        # Normalise separators: replace _ and - with a single separator
        # then convert to camelCase
        parts = re.split(r'[-_]+', name)
        parts = [p for p in parts if p]  # drop empty segments
        if not parts:
            return ''

        # First part lowercase, subsequent parts title-cased
        result = parts[0].lower()
        for part in parts[1:]:
            result += part.capitalize()

        return result
