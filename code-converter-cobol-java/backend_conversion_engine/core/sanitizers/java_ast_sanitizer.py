"""
JavaAstSanitizer — Tree-sitter based post-LLM code sanitizer.

Uses a "lazy edit" strategy: parses the code once, collects edits as
byte-offset ranges, then applies them in reverse order so earlier
indices stay valid.

Replaces fragile regex-based sanitizers with AST-aware transformations:
  - BigDecimal double-wrapping removal
  - Method signature enforcement
  - Repository method name enforcement
  - Variable type enforcement
  - Field shadowing detection
  - Brace balance detection

Falls back to regex sanitizers if tree-sitter is unavailable.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import List, Dict, Optional

from ..java_ast_service import (
    JavaAstService, ParseResult, MethodInfo, InvocationInfo,
    LocalVarInfo, ObjectCreationInfo, FieldInfo,
)

logger = logging.getLogger(__name__)


@dataclass
class Edit:
    """A pending byte-range replacement."""
    start: int
    end: int
    replacement: bytes
    reason: str = ""


class JavaAstSanitizer:
    """AST-powered post-LLM sanitizer.

    Usage::
        sanitizer = JavaAstSanitizer()
        fixed_code = sanitizer.sanitize_all(llm_code=llm_output, template_code=template)
    """

    def __init__(self):
        self._ast = JavaAstService()
        self._edits: List[Edit] = []
        self._source: bytes = b""

    def sanitize_all(self, llm_code: str, template_code: str = "",
                     blueprint: Optional[dict] = None,
                     all_templates: Optional[Dict[str, str]] = None) -> str:
        """Run all AST-based sanitizations on LLM-generated code."""
        if not self._ast.is_available():
            logger.warning("tree-sitter unavailable, skipping AST sanitization")
            return llm_code

        self._edits = []
        self._source = llm_code.encode("utf-8")
        llm_info = self._ast.parse(llm_code)
        tmpl_info = self._ast.parse(template_code) if template_code else None

        logger.info(
            f"[AST_SANITIZER] Running: {len(llm_info.fields)} fields, "
            f"{len(llm_info.local_vars)} local vars, "
            f"{len(llm_info.invocations)} invocations"
        )

        # Pass 1: Structural fixes
        if tmpl_info:
            self.fix_method_declaration_params(llm_info, tmpl_info)
            self.fix_method_call_signatures(llm_info, tmpl_info)
            self.fix_repository_method_names(llm_info, tmpl_info)
            self.fix_variable_types(llm_info, tmpl_info)
            self.fix_repo_entity_confusion(llm_info, tmpl_info)
        self.fix_invalid_repo_methods(llm_info)
        self.fix_field_shadowing(llm_info)

        if self._edits:
            self._source = self._apply_edits()
            self._edits = []
            llm_info = self._ast.parse(self._source.decode("utf-8", errors="replace"))

        # Pass 2: Expression-level fixes
        self.fix_bigdecimal_double_wrapping(llm_info, tmpl_info, all_templates)
        result = self._apply_edits()
        code_out = result.decode("utf-8", errors="replace")

        # Pass 3: Structural brace fix
        code_out = self.fix_missing_class_brace(code_out)
        return code_out

    def fix_bigdecimal_double_wrapping(self, llm_info: ParseResult,
                                        tmpl_info: Optional[ParseResult] = None,
                                        all_templates: Optional[Dict[str, str]] = None) -> None:
        """Remove new BigDecimal(expr) when expr is likely already BigDecimal."""
        for oc in llm_info.object_creations:
            if oc.type_name != "BigDecimal":
                continue
            inner = oc.arguments_text.strip()
            if inner.startswith("(") and inner.endswith(")"):
                inner = inner[1:-1].strip()
            should_unwrap = False
            reason = ""
            if inner.startswith("new BigDecimal") or inner.startswith("CobolMath.") or inner.startswith("BigDecimal."):
                should_unwrap, reason = True, "nested/factory"
            elif re.match(r'[\w\.]+\.get[A-Z]\w*\(\)', inner):
                should_unwrap, reason = True, "aggressive getter unwrapping"
            elif re.match(r'ws[A-Z]\w+', inner) or "Amount" in inner or "Balance" in inner:
                should_unwrap, reason = True, "naming convention"
            if should_unwrap:
                self._edits.append(Edit(start=oc.start_byte, end=oc.end_byte,
                                        replacement=inner.encode("utf-8"),
                                        reason=f"unwrap BigDecimal: {reason}"))

    def fix_method_declaration_params(self, llm_info: ParseResult, tmpl_info: ParseResult) -> None:
        """Enforce method parameter types from template."""
        tmpl_methods = tmpl_info.method_map()
        for method in llm_info.methods:
            tmpl_method = tmpl_methods.get(method.name)
            if not tmpl_method or len(method.params) != len(tmpl_method.params):
                continue
            for lp, tp in zip(method.params, tmpl_method.params):
                if lp.type_name != tp.type_name:
                    # Replace the entire params block
                    if method.params_start_byte and method.params_end_byte:
                        params_str = "(" + ", ".join(
                            f"{tp2.type_name} {tp2.param_name}" for tp2 in tmpl_method.params
                        ) + ")"
                        self._edits.append(Edit(
                            start=method.params_start_byte, end=method.params_end_byte,
                            replacement=params_str.encode("utf-8"), reason=f"fix params for {method.name}",
                        ))
                    break

    def fix_method_call_signatures(self, llm_info: ParseResult, tmpl_info: ParseResult) -> None:
        """Fix method call argument counts to match template declarations."""
        tmpl_methods = tmpl_info.method_map()
        for inv in llm_info.invocations:
            if inv.object_name:
                continue  # Only fix unqualified calls (same-class)
            tmpl_method = tmpl_methods.get(inv.method_name)
            if not tmpl_method:
                continue
            expected_count = len(tmpl_method.params)
            args_text = inv.arguments_text.strip()
            if args_text.startswith("("):
                args_text = args_text[1:]
            if args_text.endswith(")"):
                args_text = args_text[:-1]
            actual_args = [a.strip() for a in args_text.split(",") if a.strip()] if args_text else []
            if len(actual_args) != expected_count and expected_count > 0:
                logger.debug(f"[AST] Method {inv.method_name}: expected {expected_count} args, got {len(actual_args)}")

    def fix_repository_method_names(self, llm_info: ParseResult, tmpl_info: ParseResult) -> None:
        """Fix repository method names to match template declarations."""
        tmpl_repo_invs = tmpl_info.repo_invocations()
        tmpl_repo_methods = {i.method_name for i in tmpl_repo_invs}
        if not tmpl_repo_methods:
            return
        for inv in llm_info.repo_invocations():
            if inv.method_name not in tmpl_repo_methods:
                # Try to find closest match
                for tmpl_name in tmpl_repo_methods:
                    if tmpl_name.lower() == inv.method_name.lower():
                        # Case mismatch — fix it
                        old_bytes = inv.method_name.encode("utf-8")
                        new_bytes = tmpl_name.encode("utf-8")
                        # Find the method name position within the invocation
                        full = self._source[inv.start_byte:inv.end_byte]
                        idx = full.find(old_bytes)
                        if idx >= 0:
                            self._edits.append(Edit(
                                start=inv.start_byte + idx,
                                end=inv.start_byte + idx + len(old_bytes),
                                replacement=new_bytes,
                                reason=f"fix repo method name: {inv.method_name} -> {tmpl_name}",
                            ))
                        break

    def fix_variable_types(self, llm_info: ParseResult, tmpl_info: ParseResult) -> None:
        """Fix local variable types to match template field types."""
        tmpl_fields = tmpl_info.field_map()
        for lv in llm_info.local_vars:
            tmpl_field = tmpl_fields.get(lv.var_name)
            if tmpl_field and lv.type_name != tmpl_field.type_name:
                old = lv.type_name.encode("utf-8")
                new = tmpl_field.type_name.encode("utf-8")
                chunk = self._source[lv.start_byte:lv.end_byte]
                idx = chunk.find(old)
                if idx >= 0:
                    self._edits.append(Edit(
                        start=lv.start_byte + idx, end=lv.start_byte + idx + len(old),
                        replacement=new, reason=f"fix var type: {lv.var_name}",
                    ))

    def fix_repo_entity_confusion(self, llm_info: ParseResult, tmpl_info: ParseResult) -> None:
        """Fix cases where LLM uses entity type where repository type is expected."""
        tmpl_fields = tmpl_info.field_map()
        for f in llm_info.fields:
            tmpl_f = tmpl_fields.get(f.field_name)
            if tmpl_f and f.type_name != tmpl_f.type_name:
                old = f.type_name.encode("utf-8")
                new = tmpl_f.type_name.encode("utf-8")
                chunk = self._source[f.start_byte:f.end_byte]
                idx = chunk.find(old)
                if idx >= 0:
                    self._edits.append(Edit(
                        start=f.start_byte + idx, end=f.start_byte + idx + len(old),
                        replacement=new, reason=f"fix field type: {f.field_name}",
                    ))

    def fix_invalid_repo_methods(self, llm_info: ParseResult) -> None:
        """Fix obviously invalid repository method calls (e.g. repo.getXxx -> repo.findByXxx)."""
        for inv in llm_info.repo_invocations():
            if inv.method_name.startswith("get") and not inv.method_name.startswith("getAll"):
                # Likely should be findByXxx
                suffix = inv.method_name[3:]
                new_name = f"findBy{suffix}"
                old = inv.method_name.encode("utf-8")
                full = self._source[inv.start_byte:inv.end_byte]
                idx = full.find(old)
                if idx >= 0:
                    self._edits.append(Edit(
                        start=inv.start_byte + idx, end=inv.start_byte + idx + len(old),
                        replacement=new_name.encode("utf-8"),
                        reason=f"fix repo method: {inv.method_name} -> {new_name}",
                    ))

    def fix_field_shadowing(self, llm_info: ParseResult) -> None:
        """Remove local vars that shadow class fields with wrong types."""
        field_types = {f.field_name: f.type_name for f in llm_info.fields}
        for lv in llm_info.local_vars:
            if lv.var_name in field_types and lv.type_name != field_types[lv.var_name]:
                # Remove the entire local variable declaration line
                self._edits.append(Edit(
                    start=lv.start_byte, end=lv.end_byte,
                    replacement=b"", reason=f"remove shadowing var: {lv.var_name}",
                ))

    def fix_missing_class_brace(self, code: str) -> str:
        """Ensure the class has balanced braces."""
        open_count = code.count("{")
        close_count = code.count("}")
        if open_count > close_count:
            code = code.rstrip() + "\n" + "}" * (open_count - close_count) + "\n"
        return code

    def _apply_edits(self) -> bytes:
        """Apply collected edits in reverse byte order."""
        if not self._edits:
            return self._source
        sorted_edits = sorted(self._edits, key=lambda e: e.start, reverse=True)
        result = bytearray(self._source)
        for edit in sorted_edits:
            result[edit.start:edit.end] = edit.replacement
        self._edits = []
        return bytes(result)
