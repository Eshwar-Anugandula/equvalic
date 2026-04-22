"""Unit tests for Scope and UnresolvedSymbolIssue — Tasks 2.2.t, 2.3.

Validates: Requirements 3.1, 3.2, 3.3, 3.4, 4.2, 6.6
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Ensure the backend_conversion_engine package is importable
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.symbol_resolution_checker import Scope, UnresolvedSymbolIssue


# ---------------------------------------------------------------------------
# Scope tests — R3.1, R3.2, R3.3, R3.4
# ---------------------------------------------------------------------------


class TestScopeAddLocalAndResolves:
    """R3.1: add_local registers variables; resolves checks parent chain."""

    def test_add_and_resolve_single_variable(self):
        scope = Scope()
        scope.add_local("x", "int")
        assert scope.resolves("x") is True

    def test_unresolved_name_returns_false(self):
        scope = Scope()
        assert scope.resolves("missing") is False

    def test_parent_chain_lookup(self):
        parent = Scope()
        parent.add_local("parentVar", "String")
        child = Scope(parent=parent)
        assert child.resolves("parentVar") is True

    def test_child_variable_not_visible_in_parent(self):
        parent = Scope()
        child = Scope(parent=parent)
        child.add_local("childOnly", "int")
        assert parent.resolves("childOnly") is False

    def test_multiple_variables(self):
        scope = Scope()
        scope.add_local("a", "int")
        scope.add_local("b", "String")
        scope.add_local("c", "List")
        assert scope.resolves("a") is True
        assert scope.resolves("b") is True
        assert scope.resolves("c") is True
        assert scope.resolves("d") is False


class TestScopePushPop:
    """R3.2, R3.3: push/pop block scoping isolation."""

    def test_push_creates_child_scope(self):
        root = Scope()
        root.add_local("x", "int")
        child = root.push()
        # Child can see parent's variables
        assert child.resolves("x") is True
        # Child is a distinct scope
        assert child is not root
        assert child.parent is root

    def test_pop_returns_parent(self):
        root = Scope()
        child = root.push()
        popped = child.pop()
        assert popped is root

    def test_pop_on_root_returns_self(self):
        root = Scope()
        assert root.pop() is root

    def test_inner_locals_invisible_after_pop(self):
        root = Scope()
        child = root.push()
        child.add_local("blockVar", "int")
        assert child.resolves("blockVar") is True
        popped = child.pop()
        assert popped.resolves("blockVar") is False

    def test_nested_push_pop_isolation(self):
        """Simulate nested blocks: outer { inner { } }."""
        root = Scope()
        root.add_local("rootVar", "String")

        outer = root.push()
        outer.add_local("outerVar", "int")

        inner = outer.push()
        inner.add_local("innerVar", "boolean")

        # Inner sees everything
        assert inner.resolves("rootVar") is True
        assert inner.resolves("outerVar") is True
        assert inner.resolves("innerVar") is True

        # Pop inner — outerVar still visible, innerVar gone
        back_to_outer = inner.pop()
        assert back_to_outer.resolves("rootVar") is True
        assert back_to_outer.resolves("outerVar") is True
        assert back_to_outer.resolves("innerVar") is False

        # Pop outer — only rootVar visible
        back_to_root = back_to_outer.pop()
        assert back_to_root.resolves("rootVar") is True
        assert back_to_root.resolves("outerVar") is False
        assert back_to_root.resolves("innerVar") is False


class TestScopeFirstDeclarationWins:
    """R3.4: Reassignment keeps the originally declared type."""

    def test_reassignment_does_not_change_type(self):
        scope = Scope()
        scope.add_local("x", "int")
        scope.add_local("x", "String")  # reassignment attempt
        assert scope.get_type("x") == "int"

    def test_same_name_in_child_shadows_parent(self):
        parent = Scope()
        parent.add_local("x", "String")
        child = parent.push()
        child.add_local("x", "int")
        # Child's declaration wins in child scope
        assert child.get_type("x") == "int"
        # Parent retains original type
        assert parent.get_type("x") == "String"


class TestScopeGetType:
    """R5.4 type inference support via get_type."""

    def test_get_type_local(self):
        scope = Scope()
        scope.add_local("result", "Optional")
        assert scope.get_type("result") == "Optional"

    def test_get_type_through_parent_chain(self):
        root = Scope()
        root.add_local("ctx", "OrdinvProgramContext")
        child = root.push()
        grandchild = child.push()
        assert grandchild.get_type("ctx") == "OrdinvProgramContext"

    def test_get_type_returns_none_for_unknown(self):
        scope = Scope()
        assert scope.get_type("nonexistent") is None

    def test_get_type_empty_scope(self):
        scope = Scope()
        assert scope.get_type("anything") is None

    def test_get_type_child_shadows_parent_type(self):
        parent = Scope()
        parent.add_local("val", "String")
        child = parent.push()
        child.add_local("val", "Integer")
        assert child.get_type("val") == "Integer"
        assert parent.get_type("val") == "String"


# ---------------------------------------------------------------------------
# UnresolvedSymbolIssue tests — R4.2, R6.6
# ---------------------------------------------------------------------------


class TestUnresolvedSymbolIssue:
    def test_basic_construction(self):
        issue = UnresolvedSymbolIssue(
            symbol="inventoryRepository",
            kind="field_or_variable",
            line=42,
            column=8,
            scopes_searched=["class_fields", "params", "locals"],
            hint="Symbol 'inventoryRepository' does not resolve.",
        )
        assert issue.symbol == "inventoryRepository"
        assert issue.kind == "field_or_variable"
        assert issue.line == 42
        assert issue.column == 8
        assert len(issue.scopes_searched) == 3

    def test_none_line_and_column(self):
        issue = UnresolvedSymbolIssue(
            symbol="foo",
            kind="ctx_method",
            line=None,
            column=None,
            scopes_searched=["ctx_methods"],
            hint="hint text",
        )
        assert issue.line is None
        assert issue.column is None

    def test_to_validation_issue_format(self):
        issue = UnresolvedSymbolIssue(
            symbol="ctx.getNonExistent",
            kind="ctx_method",
            line=10,
            column=4,
            scopes_searched=["ctx_methods"],
            hint="Symbol 'ctx.getNonExistent' does not resolve.\n  Closest matches: getCustomerId",
        )
        result = issue.to_validation_issue()
        assert result["type"] == "unresolved_symbol"
        assert result["symbol"] == "ctx.getNonExistent"
        assert result["kind"] == "ctx_method"
        assert result["message"] == issue.hint
        assert result["line"] == 10

    def test_to_validation_issue_returns_dict(self):
        issue = UnresolvedSymbolIssue(
            symbol="x", kind="static_member",
            line=1, column=0,
            scopes_searched=[], hint="no match",
        )
        result = issue.to_validation_issue()
        assert isinstance(result, dict)

    def test_all_kind_values(self):
        """Verify all documented kind values can be used."""
        kinds = [
            "field_or_variable", "ctx_method", "static_member",
            "callee_service", "entity_method", "repository_method",
        ]
        for kind in kinds:
            issue = UnresolvedSymbolIssue(
                symbol="test", kind=kind,
                line=1, column=0,
                scopes_searched=[], hint="test hint",
            )
            result = issue.to_validation_issue()
            assert result["kind"] == kind


# ---------------------------------------------------------------------------
# AST walker tests — Task 3.4.t
# Validates: Requirements 3.1, 3.2, 3.3, 4.1, 5.1–5.6
# ---------------------------------------------------------------------------

from types import MappingProxyType
from core.symbol_resolution_checker import ResolutionContext, SymbolResolutionChecker


def _make_checker(**ctx_overrides) -> SymbolResolutionChecker:
    """Build a SymbolResolutionChecker with a minimal ResolutionContext."""
    defaults = dict(
        blueprint=None,
        registry=None,
        available_repos=set(),
        callee_services=None,
        entity_catalog=None,
        imports=None,
        program_name="TESTPROG",
    )
    defaults.update(ctx_overrides)
    ctx = ResolutionContext.from_service_config(**defaults)
    return SymbolResolutionChecker(ctx, severity="hard_fail")


class TestAstWalkerLocalVariableDeclarations:
    """R3.1: Local variable declarations add to scope — used names not flagged."""

    def test_local_var_not_flagged_when_used(self):
        checker = _make_checker()
        code = 'String foo = "bar";\nSystem.out.println(foo);'
        issues = checker.check(code)
        symbols = [i.symbol for i in issues]
        assert "foo" not in symbols


class TestAstWalkerLambdaScope:
    """R3.2, R3.3: Lambda parameters create nested scope, invisible after exit."""

    def test_lambda_param_not_flagged_inside_body(self):
        checker = _make_checker(
            imports={"java.util.List", "java.util.ArrayList"},
        )
        code = (
            "List<String> list = new ArrayList<>();\n"
            "list.stream().map(x -> x.toString());\n"
        )
        issues = checker.check(code)
        symbols = [i.symbol for i in issues]
        assert "x" not in symbols


class TestAstWalkerCatchClauseScope:
    """R3.2, R3.3: Catch clause variables scoped to catch block."""

    def test_catch_variable_not_flagged_inside_block(self):
        checker = _make_checker()
        code = (
            "try {\n"
            "    int a = 1;\n"
            "} catch (Exception e) {\n"
            "    e.getMessage();\n"
            "}\n"
        )
        issues = checker.check(code)
        symbols = [i.symbol for i in issues]
        assert "e" not in symbols


class TestAstWalkerEnhancedForScope:
    """R3.2, R3.3: Enhanced-for variables scoped to loop body."""

    def test_enhanced_for_variable_not_flagged(self):
        checker = _make_checker(
            imports={"java.util.List", "java.util.ArrayList"},
        )
        code = (
            "List<String> list = new ArrayList<>();\n"
            "for (String item : list) {\n"
            "    item.length();\n"
            "}\n"
        )
        issues = checker.check(code)
        symbols = [i.symbol for i in issues]
        assert "item" not in symbols


class TestAstWalkerTryWithResourcesScope:
    """R3.2, R3.3: Try-with-resources variables scoped to try block."""

    def test_try_with_resources_variable_not_flagged(self):
        checker = _make_checker()
        code = (
            'try (BufferedReader br = new BufferedReader(new FileReader("f"))) {\n'
            "    br.readLine();\n"
            "}\n"
        )
        issues = checker.check(code)
        symbols = [i.symbol for i in issues]
        assert "br" not in symbols


class TestAstWalkerDeclarationVsReference:
    """R4.1: Identifier in declaration not flagged as unresolved reference."""

    def test_declaration_identifier_not_flagged(self):
        checker = _make_checker()
        code = 'String foo = "bar";'
        issues = checker.check(code)
        symbols = [i.symbol for i in issues]
        assert "foo" not in symbols


class TestAstWalkerQualifiedName:
    """R4.1: Qualified name a.b.c only resolves the leftmost identifier a."""

    def test_qualified_name_resolves_leftmost_only(self):
        checker = _make_checker(
            available_repos={"orderRepository"},
        )
        # orderRepository is a known field; .findById.get should not flag
        code = "orderRepository.findById(1L).get();\n"
        issues = checker.check(code)
        symbols = [i.symbol for i in issues]
        assert "orderRepository" not in symbols


class TestAstWalkerUnqualifiedMethodCall:
    """R5: Unqualified method call foo() treated as resolved (pass)."""

    def test_unqualified_method_call_not_flagged(self):
        checker = _make_checker()
        code = "foo();\nbar(1, 2);\n"
        issues = checker.check(code)
        symbols = [i.symbol for i in issues]
        assert "foo" not in symbols
        assert "bar" not in symbols


class TestAstWalkerMethodReference:
    """R5: Method reference List::of — type resolution only."""

    def test_method_reference_known_type_not_flagged(self):
        checker = _make_checker()
        # List is in _STANDARD_CLASSES, so List::of should not flag
        code = (
            "List<String> items = List.of();\n"
            "items.stream().map(String::valueOf);\n"
        )
        issues = checker.check(code)
        symbols = [i.symbol for i in issues]
        assert "List" not in symbols
        assert "String" not in symbols


class TestAstWalkerLiteralMethodQualifier:
    """Method calls on literal receivers should not surface as symbols."""

    def test_string_literal_equals_not_flagged(self):
        checker = _make_checker()
        issues = checker.check('if ("N".equals(ctx.getWsRequestType())) { return; }\n')
        symbols = [i.symbol for i in issues]
        assert '"N"' not in symbols

    def test_multiple_string_literals_not_flagged(self):
        checker = _make_checker()
        code = (
            'if ("DISCONTINUED".equals(status) || "AVAILABLE".equals(status)) {\n'
            "    return;\n"
            "}\n"
        )
        issues = checker.check(code)
        symbols = [i.symbol for i in issues]
        assert '"DISCONTINUED"' not in symbols
        assert '"AVAILABLE"' not in symbols

    def test_numeric_literal_method_qualifier_not_flagged(self):
        checker = _make_checker()
        issues = checker.check("boolean zero = Integer.valueOf(0).equals(0);\n")
        symbols = [i.symbol for i in issues]
        assert "0" not in symbols


class TestAstWalkerCastInstanceof:
    """R4.1: Cast and instanceof type resolution — known types not flagged."""

    def test_cast_known_type_not_flagged(self):
        checker = _make_checker()
        code = (
            "Object obj = null;\n"
            "String s = (String) obj;\n"
        )
        issues = checker.check(code)
        symbols = [i.symbol for i in issues]
        assert "String" not in symbols

    def test_instanceof_known_type_not_flagged(self):
        checker = _make_checker()
        code = (
            "Object obj = null;\n"
            "if (obj instanceof String) {\n"
            '    System.out.println("yes");\n'
            "}\n"
        )
        issues = checker.check(code)
        symbols = [i.symbol for i in issues]
        assert "String" not in symbols


class TestAstWalkerUnhandledNodeType:
    """3.4.e: Unhandled node types pass through without error."""

    def test_unhandled_node_type_no_error(self):
        checker = _make_checker()
        # synchronized block is not in the explicit handler list but should
        # pass through via the default child-walking path without crashing
        code = (
            "Object lock = new Object();\n"
            "synchronized (lock) {\n"
            '    String msg = "hello";\n'
            "}\n"
        )
        # Should not raise any exception
        issues = checker.check(code)
        # msg and lock should not be flagged
        symbols = [i.symbol for i in issues]
        assert "lock" not in symbols
        assert "msg" not in symbols
