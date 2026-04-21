"""
Java AST Service — Hybrid Java code analysis.

Primary:  JavaParser 3.25.9 (JAR-based, full Java grammar, requires JDK on PATH).
Fallback: tree-sitter-java (in-process, error-tolerant, pip-only dependency).

The service tries JavaParser first for higher accuracy (generics, annotations,
lambdas).  If JavaParser is unavailable (no JDK) or fails, it transparently
falls back to tree-sitter.  Callers see the same ParseResult regardless of
which backend was used.

Usage:
    ast_svc = JavaAstService()
    info = ast_svc.parse(java_source_code)
    # info.fields, info.methods, info.invocations, info.local_vars, ...
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import List, Optional, Dict

logger = logging.getLogger(__name__)

try:
    import tree_sitter_java as _tsjava
    from tree_sitter import Language as _Language, Parser as _Parser, Node as _Node
    _JAVA_LANGUAGE = _Language(_tsjava.language(), "java")
    _TS_AVAILABLE = True
except Exception:
    _TS_AVAILABLE = False
    _Node = None  # type: ignore


@dataclass
class FieldInfo:
    type_name: str
    field_name: str
    is_final: bool = False
    start_byte: int = 0
    end_byte: int = 0


@dataclass
class ParamInfo:
    type_name: str
    param_name: str


@dataclass
class MethodInfo:
    name: str
    return_type: str
    params: List[ParamInfo] = field(default_factory=list)
    start_byte: int = 0
    end_byte: int = 0
    body_start_byte: int = 0
    body_end_byte: int = 0
    params_start_byte: int = 0
    params_end_byte: int = 0


@dataclass
class InvocationInfo:
    object_name: str
    method_name: str
    arguments_text: str
    full_text: str
    start_byte: int = 0
    end_byte: int = 0


@dataclass
class LocalVarInfo:
    type_name: str
    var_name: str
    start_byte: int = 0
    end_byte: int = 0


@dataclass
class ObjectCreationInfo:
    type_name: str
    arguments_text: str
    full_text: str
    start_byte: int = 0
    end_byte: int = 0


@dataclass
class ParseResult:
    """Complete parse result for a Java source file."""
    fields: List[FieldInfo] = field(default_factory=list)
    methods: List[MethodInfo] = field(default_factory=list)
    invocations: List[InvocationInfo] = field(default_factory=list)
    local_vars: List[LocalVarInfo] = field(default_factory=list)
    object_creations: List[ObjectCreationInfo] = field(default_factory=list)
    has_errors: bool = False
    class_name: str = ""
    source: bytes = b""

    def field_map(self) -> Dict[str, FieldInfo]:
        return {f.field_name: f for f in self.fields}

    def method_map(self) -> Dict[str, MethodInfo]:
        return {m.name: m for m in self.methods}

    def repo_fields(self) -> List[FieldInfo]:
        return [f for f in self.fields if f.type_name.endswith("Repository")]

    def repo_invocations(self) -> List[InvocationInfo]:
        repo_names = {f.field_name for f in self.repo_fields()}
        return [i for i in self.invocations if i.object_name in repo_names]


def _find_nodes(node, type_name: str) -> list:
    results = []
    if node.type == type_name:
        results.append(node)
    for child in node.children:
        results.extend(_find_nodes(child, type_name))
    return results


def _node_text(node) -> str:
    if node is None:
        return ""
    return node.text.decode("utf-8", errors="replace")


def _has_modifier(node, modifier: str) -> bool:
    mods = node.child_by_field_name("modifiers")
    if mods is None:
        return False
    return any(c.text.decode() == modifier for c in mods.children)


class JavaAstService:
    """Hybrid Java AST parser: JavaParser (primary) + tree-sitter (fallback).

    JavaParser provides full Java grammar accuracy.  tree-sitter provides
    error-tolerant parsing for broken/incomplete code.  Both backends
    produce the same ParseResult dataclass.
    """

    def __init__(self):
        from . import javaparser_service
        self._jp_available = javaparser_service.is_available()
        if self._jp_available:
            logger.info("JavaAstService: JavaParser (JAR) available — using as primary parser")
        elif _TS_AVAILABLE:
            logger.info("JavaAstService: JavaParser unavailable, using tree-sitter fallback")
        else:
            logger.warning(
                "JavaAstService: Neither JavaParser nor tree-sitter available. "
                "Parse results will be empty."
            )

    @staticmethod
    def is_available() -> bool:
        """True if at least one backend (JavaParser or tree-sitter) is usable."""
        from . import javaparser_service
        return javaparser_service.is_available() or _TS_AVAILABLE

    def parse(self, source: str) -> ParseResult:
        """Parse Java source using JavaParser (primary) with tree-sitter fallback.

        Strategy:
          1. If JavaParser is available, use it for structure extraction.
          2. If JavaParser fails or is unavailable, fall back to tree-sitter.
          3. If neither is available, return an empty ParseResult with has_errors=True.

        For invocations, local_vars, and object_creations — which JavaParser's
        structure command doesn't extract — tree-sitter is always used as a
        supplement when available.
        """
        source_bytes = source.encode("utf-8") if isinstance(source, str) else source

        # Try JavaParser first
        if self._jp_available:
            jp_result = self._parse_via_javaparser(source, source_bytes)
            if jp_result is not None:
                # Supplement with tree-sitter for invocations/local_vars/object_creations
                if _TS_AVAILABLE:
                    self._supplement_with_treesitter(jp_result, source_bytes)
                return jp_result
            logger.debug("JavaParser parse failed, falling back to tree-sitter")

        # Fallback to tree-sitter
        return self._parse_via_treesitter(source_bytes)

    # ── JavaParser backend ────────────────────────────────────────────────

    def _parse_via_javaparser(self, source: str, source_bytes: bytes) -> Optional[ParseResult]:
        """Parse using JavaParser JAR and convert JSON output to ParseResult."""
        from . import javaparser_service

        structure = javaparser_service.get_structure_from_source(source)
        if structure is None:
            return None

        if not structure.get("success", False):
            # JavaParser couldn't parse — let tree-sitter try (it's error-tolerant)
            return None

        result = ParseResult(has_errors=False, source=source_bytes)

        # Extract class name
        classes = structure.get("classes", [])
        if classes:
            result.class_name = classes[0].get("name", "")

        # Extract fields from all classes
        for cls in classes:
            for f in cls.get("fields", []):
                result.fields.append(FieldInfo(
                    type_name=f.get("type", ""),
                    field_name=f.get("name", ""),
                    is_final=False,  # JavaParser CLI doesn't expose modifiers yet
                ))

        # Extract methods from all classes
        for cls in classes:
            for m in cls.get("methods", []):
                params = []
                for p_str in m.get("params", []):
                    # params come as "Type name" strings
                    parts = p_str.strip().rsplit(" ", 1)
                    if len(parts) == 2:
                        params.append(ParamInfo(type_name=parts[0], param_name=parts[1]))
                result.methods.append(MethodInfo(
                    name=m.get("name", ""),
                    return_type=m.get("return_type", "void"),
                    params=params,
                ))

        return result

    def _supplement_with_treesitter(self, result: ParseResult, source_bytes: bytes) -> None:
        """Add invocations, local_vars, and object_creations via tree-sitter.

        JavaParser's structure command extracts fields and methods but not
        invocations or local variables.  tree-sitter fills that gap.
        """
        try:
            parser = _Parser()
            parser.set_language(_JAVA_LANGUAGE)
            tree = parser.parse(source_bytes)
            root = tree.root_node
            result.invocations = self._extract_invocations(root)
            result.local_vars = self._extract_local_vars(root)
            result.object_creations = self._extract_object_creations(root)
        except Exception as exc:
            logger.debug("tree-sitter supplement failed: %s", exc)

    # ── tree-sitter backend ───────────────────────────────────────────────

    def _parse_via_treesitter(self, source_bytes: bytes) -> ParseResult:
        """Full parse using tree-sitter (fallback path)."""
        if not _TS_AVAILABLE:
            return ParseResult(has_errors=True)
        parser = _Parser()
        parser.set_language(_JAVA_LANGUAGE)
        tree = parser.parse(source_bytes)
        root = tree.root_node
        result = ParseResult(has_errors=root.has_error, source=source_bytes)
        for cd in _find_nodes(root, "class_declaration"):
            name_node = cd.child_by_field_name("name")
            if name_node:
                result.class_name = _node_text(name_node)
                break
        result.fields = self._extract_fields(root)
        result.methods = self._extract_methods(root)
        result.invocations = self._extract_invocations(root)
        result.local_vars = self._extract_local_vars(root)
        result.object_creations = self._extract_object_creations(root)
        return result

    def _extract_fields(self, root) -> List[FieldInfo]:
        fields = []
        for fd in _find_nodes(root, "field_declaration"):
            type_node = fd.child_by_field_name("type")
            decl = fd.child_by_field_name("declarator")
            if not type_node or not decl:
                continue
            name_node = decl.child_by_field_name("name")
            if not name_node:
                continue
            fields.append(FieldInfo(
                type_name=_node_text(type_node), field_name=_node_text(name_node),
                is_final=_has_modifier(fd, "final"), start_byte=fd.start_byte, end_byte=fd.end_byte,
            ))
        return fields

    def _extract_methods(self, root) -> List[MethodInfo]:
        methods = []
        for md in _find_nodes(root, "method_declaration"):
            name_node = md.child_by_field_name("name")
            ret_node = md.child_by_field_name("type")
            params_node = md.child_by_field_name("parameters")
            body_node = md.child_by_field_name("body")
            if not name_node:
                continue
            params = []
            if params_node:
                for fp in _find_nodes(params_node, "formal_parameter"):
                    pt = fp.child_by_field_name("type")
                    pn = fp.child_by_field_name("name")
                    if pt and pn:
                        params.append(ParamInfo(type_name=_node_text(pt), param_name=_node_text(pn)))
            methods.append(MethodInfo(
                name=_node_text(name_node), return_type=_node_text(ret_node) if ret_node else "void",
                params=params, start_byte=md.start_byte, end_byte=md.end_byte,
                body_start_byte=body_node.start_byte if body_node else 0,
                body_end_byte=body_node.end_byte if body_node else 0,
                params_start_byte=params_node.start_byte if params_node else 0,
                params_end_byte=params_node.end_byte if params_node else 0,
            ))
        return methods

    def _extract_invocations(self, root) -> List[InvocationInfo]:
        invocations = []
        for mi in _find_nodes(root, "method_invocation"):
            obj_node = mi.child_by_field_name("object")
            name_node = mi.child_by_field_name("name")
            args_node = mi.child_by_field_name("arguments")
            if not name_node:
                continue
            invocations.append(InvocationInfo(
                object_name=_node_text(obj_node), method_name=_node_text(name_node),
                arguments_text=_node_text(args_node), full_text=_node_text(mi),
                start_byte=mi.start_byte, end_byte=mi.end_byte,
            ))
        return invocations

    def _extract_local_vars(self, root) -> List[LocalVarInfo]:
        local_vars = []
        for lv in _find_nodes(root, "local_variable_declaration"):
            type_node = lv.child_by_field_name("type")
            decl = lv.child_by_field_name("declarator")
            if not type_node or not decl:
                continue
            name_node = decl.child_by_field_name("name")
            if not name_node:
                continue
            local_vars.append(LocalVarInfo(
                type_name=_node_text(type_node), var_name=_node_text(name_node),
                start_byte=lv.start_byte, end_byte=lv.end_byte,
            ))
        return local_vars

    def _extract_object_creations(self, root) -> List[ObjectCreationInfo]:
        creations = []
        for oc in _find_nodes(root, "object_creation_expression"):
            type_node = oc.child_by_field_name("type")
            args_node = oc.child_by_field_name("arguments")
            if not type_node:
                continue
            creations.append(ObjectCreationInfo(
                type_name=_node_text(type_node), arguments_text=_node_text(args_node),
                full_text=_node_text(oc), start_byte=oc.start_byte, end_byte=oc.end_byte,
            ))
        return creations
