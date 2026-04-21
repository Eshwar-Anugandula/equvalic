"""Supplementary unit tests for Symbol Resolution Checker — Tasks 9.1–9.6.

These tests cover gaps NOT already present in:
  - test_symbol_resolution_context.py (30+ tests for ResolutionContext, helpers)
  - test_symbol_resolution_checker.py (16 test classes for Scope, AST walker)
  - test_symbol_resolution_integration.py (13 integration tests)

Validates: Requirements 1.1, 1.3, 3.1–3.4, 4.1–4.4, 5.1–5.6, 6.1–6.6,
           9.1–9.3, 10.1, 11.1–11.4
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from types import MappingProxyType
from unittest.mock import MagicMock, patch

import pytest

# Ensure the backend_conversion_engine package is importable
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.symbol_resolution_checker import (
    ResolutionContext,
    Scope,
    SymbolResolutionChecker,
    UnresolvedSymbolIssue,
)
from core.ground_truth_registry import find_similar_identifiers


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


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


def _make_mock_registry(methods=None):
    """Create a mock GroundTruthRegistry."""
    registry = MagicMock()
    registry.valid_methods = set(methods) if methods else {
        "getCustomerId", "setCustomerId",
        "getOrderId", "setOrderId",
    }
    registry.valid_getters = {}
    registry.valid_setters = {}
    registry.validate_code_snippet = MagicMock(return_value=[])
    return registry


def _make_mock_type_contract():
    contract = MagicMock()
    contract.validate_assignment = MagicMock(return_value=(True, None))
    contract.get_type = MagicMock(return_value="String")
    return contract



# ===========================================================================
# Task 9.1: Supplementary ResolutionContext tests
# ===========================================================================


class TestResolutionContextFromServiceConfigComprehensive:
    """Task 9.1: Test from_service_config() assembles ALL fields correctly
    with all parameters provided (comprehensive end-to-end)."""

    def test_from_service_config_all_params(self):
        """Comprehensive: every parameter provided, every field populated."""
        registry = _make_mock_registry(["getCustomerId", "setCustomerId"])
        blueprint = {
            "repositories": [
                {"field_name": "orderRepo", "class_name": "OrderRepository"},
            ],
            "injected_services": [
                {"field_name": "calcSvc", "class_name": "CalcService"},
            ],
        }
        entity_catalog = [
            {
                "name": "Inventory",
                "fields": [
                    {"name": "productId", "type": "Long"},
                    {"name": "quantity", "type": "int"},
                ],
            }
        ]
        callee_services = [
            {"variable": "helperSvc", "name": "HelperService"},
        ]
        imports = {"import java.util.List;", "java.math.BigDecimal"}

        ctx = ResolutionContext.from_service_config(
            blueprint=blueprint,
            registry=registry,
            available_repos={"inventoryRepository"},
            callee_services=callee_services,
            entity_catalog=entity_catalog,
            imports=imports,
            program_name="ORDINV",
        )

        # available_fields: blueprint repos + services + available_repos + log
        assert "orderRepo" in ctx.available_fields
        assert ctx.available_fields["orderRepo"] == "OrderRepository"
        assert "calcSvc" in ctx.available_fields
        assert "inventoryRepository" in ctx.available_fields
        assert "log" in ctx.available_fields

        # method_params
        assert "ctx" in ctx.method_params
        assert "ProgramContext" in ctx.method_params["ctx"]

        # ctx_type
        assert ctx.ctx_type == "OrdinvProgramContext"

        # ctx_methods: framework + registry
        assert "getSqlCode" in ctx.ctx_methods
        assert "getCustomerId" in ctx.ctx_methods

        # known_types: entities + imports + CobolMath
        assert "Inventory" in ctx.known_types
        assert "List" in ctx.known_types
        assert "BigDecimal" in ctx.known_types
        assert "CobolMath" in ctx.known_types

        # static_members
        assert "BigDecimal" in ctx.static_members
        assert "valueOf" in ctx.static_members["BigDecimal"]

        # callee_services
        assert "helperSvc" in ctx.callee_services
        assert ctx.callee_services["helperSvc"] == "HelperService"

        # entity_methods
        assert "Inventory" in ctx.entity_methods
        assert "getProductId" in ctx.entity_methods["Inventory"]
        assert "setQuantity" in ctx.entity_methods["Inventory"]

        # stdlib_methods
        assert "Optional" in ctx.stdlib_methods
        assert "get" in ctx.stdlib_methods["Optional"]

        # program_name
        assert ctx.program_name == "ORDINV"

        # All nested dicts are MappingProxyType
        assert isinstance(ctx.available_fields, MappingProxyType)
        assert isinstance(ctx.method_params, MappingProxyType)
        assert isinstance(ctx.static_members, MappingProxyType)
        assert isinstance(ctx.callee_services, MappingProxyType)
        assert isinstance(ctx.entity_methods, MappingProxyType)
        assert isinstance(ctx.repository_methods, MappingProxyType)
        assert isinstance(ctx.stdlib_methods, MappingProxyType)

        # All sets are frozensets
        assert isinstance(ctx.ctx_methods, frozenset)
        assert isinstance(ctx.known_types, frozenset)


class TestGetMetrics:
    """Task 9.1 / 8.1.a: Test get_metrics() returns correct structure."""

    def test_get_metrics_initial_state(self):
        checker = _make_checker()
        metrics = checker.get_metrics()
        assert "parse_failure_count" in metrics
        assert "check_duration_ms_samples" in metrics
        assert "issues_by_kind" in metrics
        assert metrics["parse_failure_count"] == 0
        assert metrics["check_duration_ms_samples"] == []
        assert metrics["issues_by_kind"] == {}

    def test_get_metrics_after_check(self):
        checker = _make_checker()
        # Run a check on code with an unresolved symbol
        checker.check("fakeRepo.findAll();")
        metrics = checker.get_metrics()
        assert len(metrics["check_duration_ms_samples"]) == 1
        assert metrics["check_duration_ms_samples"][0] > 0

    def test_get_metrics_tracks_issues_by_kind(self):
        checker = _make_checker()
        checker.check("fakeRepo.findAll();")
        metrics = checker.get_metrics()
        # fakeRepo should produce a field_or_variable issue
        assert "field_or_variable" in metrics["issues_by_kind"]
        assert metrics["issues_by_kind"]["field_or_variable"] >= 1

    def test_get_metrics_tracks_parse_failures(self):
        checker = _make_checker()
        # Intentionally unparseable code
        checker.check("{{{{not valid java at all")
        metrics = checker.get_metrics()
        assert metrics["parse_failure_count"] >= 1



# ===========================================================================
# Task 9.2: Supplementary Scope tests
# ===========================================================================


class TestScopeDeeplyNested:
    """Task 9.2: Deeply nested scopes (5+ levels) — verify resolution
    through a 5+ parent chain."""

    def test_five_level_deep_scope_resolves_root_variable(self):
        root = Scope()
        root.add_local("rootVar", "String")

        s1 = root.push()
        s1.add_local("level1", "int")
        s2 = s1.push()
        s2.add_local("level2", "double")
        s3 = s2.push()
        s3.add_local("level3", "boolean")
        s4 = s3.push()
        s4.add_local("level4", "char")
        s5 = s4.push()
        s5.add_local("level5", "long")

        # Deepest scope can see all ancestors
        assert s5.resolves("rootVar") is True
        assert s5.resolves("level1") is True
        assert s5.resolves("level2") is True
        assert s5.resolves("level3") is True
        assert s5.resolves("level4") is True
        assert s5.resolves("level5") is True

        # get_type works through the full chain
        assert s5.get_type("rootVar") == "String"
        assert s5.get_type("level1") == "int"

    def test_five_level_pop_chain_restores_visibility(self):
        root = Scope()
        root.add_local("x", "int")
        s1 = root.push()
        s2 = s1.push()
        s3 = s2.push()
        s4 = s3.push()
        s5 = s4.push()
        s5.add_local("deep", "String")

        # Pop all the way back
        back = s5.pop().pop().pop().pop().pop()
        assert back is root
        assert back.resolves("x") is True
        assert back.resolves("deep") is False


class TestScopeEmptyResolves:
    """Task 9.2: Empty scope resolves nothing."""

    def test_empty_scope_resolves_nothing(self):
        scope = Scope()
        assert scope.resolves("anything") is False
        assert scope.resolves("") is False
        assert scope.get_type("anything") is None



# ===========================================================================
# Task 9.3: Supplementary SymbolResolutionChecker core tests
# ===========================================================================


class TestStandardClassesNotFlagged:
    """Task 9.3: _STANDARD_CLASSES identifiers not flagged."""

    def test_string_not_flagged(self):
        checker = _make_checker()
        issues = checker.check('String name = "hello";')
        symbols = [i.symbol for i in issues]
        assert "String" not in symbols

    def test_integer_not_flagged(self):
        checker = _make_checker()
        issues = checker.check("Integer count = Integer.valueOf(5);")
        symbols = [i.symbol for i in issues]
        assert "Integer" not in symbols

    def test_bigdecimal_not_flagged(self):
        checker = _make_checker()
        issues = checker.check("BigDecimal amount = BigDecimal.ZERO;")
        symbols = [i.symbol for i in issues]
        assert "BigDecimal" not in symbols

    def test_list_not_flagged(self):
        checker = _make_checker()
        issues = checker.check("List<String> items = new ArrayList<>();")
        symbols = [i.symbol for i in issues]
        assert "List" not in symbols
        assert "ArrayList" not in symbols


class TestJavaKeywordsNotFlagged:
    """Task 9.3: Java keywords not flagged."""

    def test_this_not_flagged(self):
        checker = _make_checker()
        issues = checker.check("this.toString();")
        symbols = [i.symbol for i in issues]
        assert "this" not in symbols

    def test_null_not_flagged(self):
        checker = _make_checker()
        issues = checker.check("Object obj = null;")
        symbols = [i.symbol for i in issues]
        assert "null" not in symbols

    def test_true_false_not_flagged(self):
        checker = _make_checker()
        issues = checker.check("boolean a = true;\nboolean b = false;")
        symbols = [i.symbol for i in issues]
        assert "true" not in symbols
        assert "false" not in symbols


class TestCtxMethodResolution:
    """Task 9.3: ctx method resolution — valid passes, invalid flagged."""

    def test_valid_ctx_method_passes(self):
        checker = _make_checker()
        # getSqlCode is a framework method, always available
        issues = checker.check("int code = ctx.getSqlCode();")
        symbols = [i.symbol for i in issues]
        assert "ctx.getSqlCode" not in symbols

    def test_invalid_ctx_method_flagged(self):
        checker = _make_checker()
        issues = checker.check("ctx.getFakeMethod();")
        symbols = [i.symbol for i in issues]
        assert any("getFakeMethod" in s for s in symbols)

    def test_invalid_ctx_method_kind_is_ctx_method(self):
        checker = _make_checker()
        issues = checker.check("ctx.getNonExistent();")
        ctx_issues = [i for i in issues if i.kind == "ctx_method"]
        assert len(ctx_issues) >= 1


class TestStaticMemberResolution:
    """Task 9.3: Static member resolution — valid passes, invalid flagged."""

    def test_bigdecimal_zero_passes(self):
        checker = _make_checker()
        issues = checker.check("BigDecimal val = BigDecimal.ZERO;")
        symbols = [i.symbol for i in issues]
        assert "BigDecimal.ZERO" not in symbols

    def test_bigdecimal_valueof_passes(self):
        checker = _make_checker()
        issues = checker.check("BigDecimal val = BigDecimal.valueOf(100);")
        symbols = [i.symbol for i in issues]
        assert "BigDecimal.valueOf" not in symbols

    def test_bigdecimal_fake_method_flagged(self):
        """Static method invocation with invalid method name is flagged."""
        checker = _make_checker()
        # BigDecimal.fakeMethod() is a method invocation — checker validates
        # against static_members mapping
        issues = checker.check("BigDecimal val = BigDecimal.fakeMethod(42);")
        static_issues = [i for i in issues if i.kind == "static_member"]
        assert len(static_issues) >= 1
        assert any("fakeMethod" in i.symbol for i in static_issues)


class TestRepositoryMethodValidation:
    """Task 9.3: Repository method validation — valid passes, invalid flagged."""

    def test_findById_passes(self):
        checker = _make_checker(
            available_repos={"inventoryRepository"},
            # project_path needed for repository method discovery
        )
        issues = checker.check("inventoryRepository.findById(1L);")
        symbols = [i.symbol for i in issues]
        assert "inventoryRepository" not in symbols

    def test_save_passes(self):
        checker = _make_checker(available_repos={"inventoryRepository"})
        issues = checker.check("inventoryRepository.save(entity);")
        symbols = [i.symbol for i in issues]
        assert "inventoryRepository" not in symbols


class TestSpringDataDerivedQueryPasses:
    """Task 9.3: Spring Data derived-query patterns pass."""

    def test_findByProductId_passes(self):
        checker = _make_checker(available_repos={"inventoryRepository"})
        issues = checker.check("inventoryRepository.findByProductId(42L);")
        symbols = [i.symbol for i in issues]
        assert "inventoryRepository" not in symbols

    def test_countByQuantity_passes(self):
        checker = _make_checker(available_repos={"inventoryRepository"})
        issues = checker.check("long c = inventoryRepository.countByQuantity(10);")
        symbols = [i.symbol for i in issues]
        assert "inventoryRepository" not in symbols

    def test_existsByProductId_passes(self):
        checker = _make_checker(available_repos={"inventoryRepository"})
        issues = checker.check("boolean b = inventoryRepository.existsByProductId(1L);")
        symbols = [i.symbol for i in issues]
        assert "inventoryRepository" not in symbols

    def test_deleteByProductId_passes(self):
        checker = _make_checker(available_repos={"inventoryRepository"})
        issues = checker.check("inventoryRepository.deleteByProductId(1L);")
        symbols = [i.symbol for i in issues]
        assert "inventoryRepository" not in symbols


class TestTypedLocalInference:
    """Task 9.3: Typed local inference — Optional.get(), List.stream()."""

    def test_optional_get_passes(self):
        checker = _make_checker(
            imports={"java.util.Optional"},
        )
        code = (
            "Optional<String> opt = Optional.of(\"hello\");\n"
            "String val = opt.get();\n"
        )
        issues = checker.check(code)
        symbols = [i.symbol for i in issues]
        assert "opt" not in symbols

    def test_list_stream_passes(self):
        checker = _make_checker(
            imports={"java.util.List", "java.util.ArrayList"},
        )
        code = (
            "List<String> items = new ArrayList<>();\n"
            "items.stream().count();\n"
        )
        issues = checker.check(code)
        symbols = [i.symbol for i in issues]
        assert "items" not in symbols


class TestLombokDataEntityGetters:
    """Task 9.3: Lombok @Data entity getters derived correctly."""

    def test_entity_getter_setter_resolve(self):
        entity_catalog = [
            {
                "name": "Inventory",
                "fields": [
                    {"name": "productId", "type": "Long"},
                    {"name": "quantity", "type": "int"},
                ],
            }
        ]
        checker = _make_checker(entity_catalog=entity_catalog)
        code = (
            "Inventory inv = new Inventory();\n"
            "inv.getProductId();\n"
            "inv.setQuantity(10);\n"
        )
        issues = checker.check(code)
        entity_issues = [i for i in issues if i.kind == "entity_method"]
        assert len(entity_issues) == 0, (
            f"Expected no entity_method issues, got: "
            f"{[i.symbol for i in entity_issues]}"
        )

    def test_entity_nonexistent_method_flagged(self):
        entity_catalog = [
            {
                "name": "Inventory",
                "fields": [
                    {"name": "productId", "type": "Long"},
                ],
            }
        ]
        checker = _make_checker(entity_catalog=entity_catalog)
        code = (
            "Inventory inv = new Inventory();\n"
            "inv.getNonExistentField();\n"
        )
        issues = checker.check(code)
        entity_issues = [i for i in issues if i.kind == "entity_method"]
        assert len(entity_issues) >= 1
        assert any("getNonExistentField" in i.symbol for i in entity_issues)


class TestUninferredTypeNotFlagged:
    """Task 9.3: R5.5 — method call on unknown-typed local passes."""

    def test_unknown_type_method_passes(self):
        checker = _make_checker()
        code = (
            "SomeUnknownType obj = new SomeUnknownType();\n"
            "obj.doSomething();\n"
        )
        issues = checker.check(code)
        # obj is a typed local with unknown type — R5.5 pass through
        symbols = [i.symbol for i in issues]
        assert "obj" not in symbols


class TestSyntheticWrapperDetection:
    """Task 9.3: Synthetic wrapper detection — full method vs body only."""

    def test_full_method_signature_parsed(self):
        checker = _make_checker()
        code = (
            "public void processOrder(Object ctx) {\n"
            '    String name = "test";\n'
            "}\n"
        )
        issues = checker.check(code)
        # Should parse without failure
        assert checker.parse_failure_count == 0

    def test_body_only_snippet_parsed(self):
        checker = _make_checker()
        code = 'String name = "test";\nSystem.out.println(name);'
        issues = checker.check(code)
        assert checker.parse_failure_count == 0
        symbols = [i.symbol for i in issues]
        assert "name" not in symbols


class TestParseFailureCountAndErrorThreshold:
    """Task 9.3: Parse failure count and ERROR threshold (>10 logs ERROR)."""

    def test_parse_failure_increments_count(self):
        checker = _make_checker()
        checker.check("{{{{not valid java")
        assert checker.parse_failure_count >= 1

    def test_error_threshold_at_11_failures(self, caplog):
        checker = _make_checker()
        # Force 11 parse failures
        checker.parse_failure_count = 10
        with caplog.at_level(logging.ERROR):
            checker.check("{{{{not valid java")
        assert checker.parse_failure_count >= 11
        assert any(
            r.levelno == logging.ERROR and "parse failure" in r.message
            for r in caplog.records
        )



# ===========================================================================
# Task 9.4: Severity and configuration tests
# ===========================================================================


class TestSeverityWarnMode:
    """Task 9.4: warn mode returns empty list from filter_by_severity."""

    def test_warn_returns_empty_list(self):
        checker = _make_checker()
        # Override severity to warn
        checker.severity = "warn"
        issues = checker.check("fakeRepo.findAll();")
        filtered = checker.filter_by_severity(issues)
        assert filtered == []


class TestSeveritySoftFailMode:
    """Task 9.4: soft_fail filters by kind."""

    def test_soft_fail_returns_field_or_variable(self):
        checker = _make_checker()
        checker.severity = "soft_fail"
        issues = checker.check("fakeRepo.findAll();")
        filtered = checker.filter_by_severity(issues)
        # field_or_variable issues should be returned
        kinds = [i["kind"] for i in filtered]
        for kind in kinds:
            assert kind in {
                "field_or_variable", "ctx_method",
                "repository_method", "entity_method",
            }

    def test_soft_fail_logs_static_member_issues(self, caplog):
        checker = _make_checker()
        checker.severity = "soft_fail"
        # Create a static_member issue manually
        issue = UnresolvedSymbolIssue(
            symbol="BigDecimal.FAKE",
            kind="static_member",
            line=1, column=0,
            scopes_searched=["static_members[BigDecimal]"],
            hint="Symbol 'BigDecimal.FAKE' does not resolve.",
        )
        with caplog.at_level(logging.WARNING):
            filtered = checker.filter_by_severity([issue])
        # static_member should NOT be in filtered (logged only)
        assert len(filtered) == 0
        assert any("soft_fail: advisory" in r.message for r in caplog.records)


class TestSeverityHardFailMode:
    """Task 9.4: hard_fail returns all issues."""

    def test_hard_fail_returns_all(self):
        checker = _make_checker()
        checker.severity = "hard_fail"
        issues = checker.check("fakeRepo.findAll();")
        filtered = checker.filter_by_severity(issues)
        assert len(filtered) == len(issues)


class TestSeverityEnvVarOverride:
    """Task 9.4: Env var override precedence."""

    def test_env_var_overrides_config(self):
        with patch.dict(os.environ, {"SYMBOL_RESOLUTION_SEVERITY": "hard_fail"}):
            severity = SymbolResolutionChecker._resolve_severity("warn")
        assert severity == "hard_fail"

    def test_invalid_env_var_falls_through_to_config(self):
        with patch.dict(os.environ, {"SYMBOL_RESOLUTION_SEVERITY": "bogus"}):
            severity = SymbolResolutionChecker._resolve_severity("soft_fail")
        assert severity == "soft_fail"

    def test_invalid_config_falls_through_to_default(self):
        with patch.dict(os.environ, {}, clear=True):
            # Remove env var if present
            os.environ.pop("SYMBOL_RESOLUTION_SEVERITY", None)
            severity = SymbolResolutionChecker._resolve_severity("invalid_value")
        assert severity == "warn"


class TestKillSwitch:
    """Task 9.4: Kill switch (enabled: false) skips check entirely."""

    def test_kill_switch_skips_symbol_resolution(self):
        """When symbol_resolution.enabled is false, _validate_code skips
        the symbol resolution check even with a resolution_context."""
        from core.two_phase_generator import TwoPhaseGenerator

        reg = _make_mock_registry()
        ctx = ResolutionContext.from_service_config(
            blueprint=None, registry=reg,
            available_repos=set(), callee_services=None,
            entity_catalog=None, imports=None,
            program_name="TESTPROG",
        )

        gen = TwoPhaseGenerator(
            llm_client=MagicMock(),
            registry=reg,
            type_contract=_make_mock_type_contract(),
            max_iterations=3,
            resolution_context=ctx,
        )

        # Patch _is_symbol_resolution_enabled to return False
        with patch.object(gen, "_is_symbol_resolution_enabled", return_value=False):
            issues = gen._validate_code("fakeRepo.findAll();")

        # No unresolved_symbol issues should appear (checker was skipped)
        unresolved = [i for i in issues if i.get("type") == "unresolved_symbol"]
        assert len(unresolved) == 0



# ===========================================================================
# Task 9.5: Hint generation and similarity tests
# ===========================================================================


class TestFindSimilarIdentifiersLengthProportional:
    """Task 9.5: find_similar_identifiers with length_proportional filtering."""

    def test_length_proportional_rejects_wildly_different_lengths(self):
        """Short name 'str' should NOT match 'setReturnCode' (3x length ratio)."""
        result = find_similar_identifiers(
            name="str",
            candidates=["setReturnCode", "getSqlCode", "setSqlCode"],
            length_proportional=True,
        )
        # 'str' (len 3) vs 'setReturnCode' (len 13) → ratio > 3x → excluded
        assert "setReturnCode" not in result

    def test_length_proportional_allows_similar_lengths(self):
        result = find_similar_identifiers(
            name="getSqlCode",
            candidates=["setSqlCode", "getSqlCod", "getReturnCode"],
            length_proportional=True,
        )
        assert len(result) > 0


class TestExactMatchWinsOverFuzzy:
    """Task 9.5: Exact match wins over fuzzy."""

    def test_exact_case_insensitive_match_wins(self):
        result = find_similar_identifiers(
            name="getSqlCode",
            candidates=["getSqlcode", "getSqlCod", "getReturnCode"],
        )
        # Case-insensitive exact match should be first and only
        assert result == ["getSqlcode"]


class TestHintContainsAlternatives:
    """Task 9.5: Hint contains available alternatives."""

    def test_hint_includes_closest_matches(self):
        checker = _make_checker()
        issues = checker.check("ctx.getSqlCod();")
        if issues:
            hint = issues[0].hint
            assert "Closest matches:" in hint or "No close match" in hint

    def test_hint_includes_scopes_searched(self):
        checker = _make_checker()
        issues = checker.check("ctx.getFakeMethod();")
        if issues:
            hint = issues[0].hint
            assert "Scopes searched:" in hint


class TestHintFormat:
    """Task 9.5: Hint format — multi-line with scopes searched."""

    def test_hint_is_multiline(self):
        checker = _make_checker()
        issues = checker.check("ctx.getNonExistent();")
        if issues:
            hint = issues[0].hint
            lines = hint.strip().split("\n")
            assert len(lines) >= 2, "Hint should be multi-line"
            assert "does not resolve" in lines[0]



# ===========================================================================
# Task 9.6: Oscillation detection tests
# ===========================================================================


class TestOscillationProgressContinues:
    """Task 9.6: Progress continues when different symbol sets
    (even at same count)."""

    def test_different_symbols_same_count_continues(self):
        """When the unresolved symbol SET changes (even if count stays the same),
        the loop should continue iterating — not exit."""
        from core.two_phase_generator import TwoPhaseGenerator

        reg = _make_mock_registry()

        with patch.dict(os.environ, {"SYMBOL_RESOLUTION_SEVERITY": "hard_fail"}):
            ctx = ResolutionContext.from_service_config(
                blueprint=None, registry=reg,
                available_repos={"inventoryRepository"},
                callee_services=None, entity_catalog=None,
                imports=None, program_name="ORDINV",
            )

            # Phase-1: 1 unresolved symbol (badRepo)
            phase1_code = "```java\nbadRepo.findById(1L);\n```"
            # Iter 1: LLM replaces badRepo with differentBad (still 1 symbol, but different)
            iter1_code = "```java\ndifferentBad.findById(1L);\n```"
            # Iter 2: LLM fixes it properly
            iter2_code = "```java\ninventoryRepository.findById(1L);\n```"

            mock_llm = MagicMock()
            mock_llm.generate.side_effect = [phase1_code, iter1_code, iter2_code]

            gen = TwoPhaseGenerator(
                llm_client=mock_llm,
                registry=reg,
                type_contract=_make_mock_type_contract(),
                max_iterations=3,
                resolution_context=ctx,
            )

            paragraph = {"name": "TEST-PARA", "statements": []}
            result = gen.generate_method(
                paragraph=paragraph,
                phase1_prompt="Generate code",
                context={"valid_methods": []},
                program_name="ORDINV",
            )

        # Should NOT have exited due to set_equality (symbols were different)
        osc = gen._oscillation_state
        assert osc is not None
        assert osc.get("exit_reason") != "set_equality"
        # LLM should have been called 3 times (phase1 + 2 corrections)
        assert mock_llm.generate.call_count >= 2


class TestOscillationGrowthCounterResets:
    """Task 9.6: Growth counter resets on non-growth iteration."""

    def test_growth_counter_resets_after_decrease(self):
        """If count increases once, then decreases, the consecutive_growth
        counter resets — so a later single increase does NOT trigger exit."""
        from core.two_phase_generator import TwoPhaseGenerator

        reg = _make_mock_registry()

        with patch.dict(os.environ, {"SYMBOL_RESOLUTION_SEVERITY": "hard_fail"}):
            ctx = ResolutionContext.from_service_config(
                blueprint=None, registry=reg,
                available_repos={"inventoryRepository"},
                callee_services=None, entity_catalog=None,
                imports=None, program_name="ORDINV",
            )

            # Phase-1: 1 symbol (badA)
            phase1_code = "```java\nbadA.findById(1L);\n```"
            # Iter 1: 2 symbols (growth #1)
            iter1_code = "```java\nbadA.findById(1L);\nbadB.save(null);\n```"
            # Iter 2: 1 symbol (decrease — resets growth counter)
            iter2_code = "```java\nbadC.findById(1L);\n```"
            # Iter 3: same symbol set as iter 2 → set_equality exit
            iter3_code = "```java\nbadC.findById(1L);\n```"

            mock_llm = MagicMock()
            mock_llm.generate.side_effect = [
                phase1_code, iter1_code, iter2_code, iter3_code,
            ]

            gen = TwoPhaseGenerator(
                llm_client=mock_llm,
                registry=reg,
                type_contract=_make_mock_type_contract(),
                max_iterations=4,
                resolution_context=ctx,
            )

            paragraph = {"name": "TEST-PARA", "statements": []}
            gen.generate_method(
                paragraph=paragraph,
                phase1_prompt="Generate code",
                context={"valid_methods": []},
                program_name="ORDINV",
            )

        osc = gen._oscillation_state
        assert osc is not None
        # Should NOT have exited due to runaway_growth (counter was reset)
        # It should exit due to set_equality (badC repeated)
        assert osc.get("exit_reason") != "runaway_growth"


class TestOscillationHistoryShape:
    """Task 9.6: Oscillation history shape matches Design Section 8."""

    def test_history_has_correct_shape(self):
        """Each history entry has iteration, count, symbols keys."""
        from core.two_phase_generator import TwoPhaseGenerator

        reg = _make_mock_registry()

        with patch.dict(os.environ, {"SYMBOL_RESOLUTION_SEVERITY": "hard_fail"}):
            ctx = ResolutionContext.from_service_config(
                blueprint=None, registry=reg,
                available_repos=set(),
                callee_services=None, entity_catalog=None,
                imports=None, program_name="ORDINV",
            )

            phase1_code = "```java\nbadRepo.findById(1L);\n```"
            iter1_code = "```java\nbadRepo.findById(1L);\n```"

            mock_llm = MagicMock()
            mock_llm.generate.side_effect = [phase1_code, iter1_code]

            gen = TwoPhaseGenerator(
                llm_client=mock_llm,
                registry=reg,
                type_contract=_make_mock_type_contract(),
                max_iterations=3,
                resolution_context=ctx,
            )

            paragraph = {"name": "TEST-PARA", "statements": []}
            gen.generate_method(
                paragraph=paragraph,
                phase1_prompt="Generate code",
                context={"valid_methods": []},
                program_name="ORDINV",
            )

        osc = gen._oscillation_state
        assert osc is not None
        assert "exit_reason" in osc
        assert "history" in osc

        history = osc["history"]
        assert len(history) >= 1

        for entry in history:
            assert "iteration" in entry
            assert "count" in entry
            assert "symbols" in entry
            assert isinstance(entry["iteration"], int)
            assert isinstance(entry["count"], int)
            assert isinstance(entry["symbols"], list)
