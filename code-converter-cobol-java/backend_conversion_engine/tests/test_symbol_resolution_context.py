"""Unit tests for ResolutionContext and helpers — Task 2.1.

Validates: Requirements 1.1, 1.2, 1.3, 1.4, 1.5, 5.4
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from types import MappingProxyType
from unittest.mock import MagicMock, patch

import pytest

# Ensure the backend_conversion_engine package is importable
sys.path.insert(
    0, str(Path(__file__).resolve().parent.parent)
)

from core.symbol_resolution_checker import (
    ResolutionContext,
    _autowired_fields_from_blueprint,
    _class_name_from_import,
    _derive_entity_methods,
    _discover_repository_methods,
    _load_framework_contract,
    _load_stdlib_contract,
    _pascal_case,
)


# ---------------------------------------------------------------------------
# Helper function tests
# ---------------------------------------------------------------------------


class TestPascalCase:
    def test_cobol_name(self):
        assert _pascal_case("ORDINV") == "Ordinv"

    def test_hyphenated(self):
        result = _pascal_case("customer-record")
        assert result[0].isupper()
        assert "-" not in result

    def test_already_pascal(self):
        # NamingUtils preserves already-PascalCase names
        result = _pascal_case("CalcutilService")
        assert result == "CalcutilService"

    def test_empty(self):
        assert _pascal_case("") == ""


class TestClassNameFromImport:
    def test_full_import(self):
        assert _class_name_from_import("import java.util.List;") == "List"

    def test_fqn(self):
        assert _class_name_from_import("java.math.BigDecimal") == "BigDecimal"

    def test_simple_name(self):
        assert _class_name_from_import("BigDecimal") == "BigDecimal"

    def test_static_import(self):
        assert _class_name_from_import("import static java.util.Collections.emptyList;") == "emptyList"

    def test_wildcard(self):
        assert _class_name_from_import("import java.util.*;") == "*"


class TestAutowiredFieldsFromBlueprint:
    def test_none_blueprint(self):
        assert _autowired_fields_from_blueprint(None) == []

    def test_empty_blueprint(self):
        assert _autowired_fields_from_blueprint({}) == []

    def test_repositories(self):
        bp = {
            "repositories": [
                {"field_name": "orderRepo", "class_name": "OrderRepository"},
            ]
        }
        pairs = _autowired_fields_from_blueprint(bp)
        assert ("orderRepo", "OrderRepository") in pairs

    def test_injected_services(self):
        bp = {
            "injected_services": [
                {"field_name": "calcService", "class_name": "CalcService"},
            ]
        }
        pairs = _autowired_fields_from_blueprint(bp)
        assert ("calcService", "CalcService") in pairs

    def test_fallback_keys(self):
        """Blueprint entries may use 'name'/'type' instead of 'field_name'/'class_name'."""
        bp = {
            "repositories": [
                {"name": "fooRepo", "type": "FooRepository"},
            ]
        }
        pairs = _autowired_fields_from_blueprint(bp)
        assert ("fooRepo", "FooRepository") in pairs


# ---------------------------------------------------------------------------
# Config loader tests
# ---------------------------------------------------------------------------


class TestLoadFrameworkContract:
    def test_loads_from_yaml(self):
        methods = _load_framework_contract()
        assert isinstance(methods, list)
        assert "getSqlCode" in methods
        assert "setReturnCode" in methods

    def test_fallback_on_missing_file(self):
        with patch("builtins.open", side_effect=FileNotFoundError("no file")):
            methods = _load_framework_contract()
        assert isinstance(methods, list)
        assert "getSqlCode" in methods  # hardcoded default


class TestLoadStdlibContract:
    def test_loads_from_yaml(self):
        stdlib = _load_stdlib_contract()
        assert isinstance(stdlib, dict)
        assert "Optional" in stdlib
        assert "get" in stdlib["Optional"]
        assert isinstance(stdlib["Optional"], frozenset)

    def test_fallback_on_missing_file(self):
        with patch("builtins.open", side_effect=FileNotFoundError("no file")):
            stdlib = _load_stdlib_contract()
        assert stdlib == {}


# ---------------------------------------------------------------------------
# _derive_entity_methods tests
# ---------------------------------------------------------------------------


class TestDeriveEntityMethods:
    def test_empty_catalog(self):
        assert _derive_entity_methods(None) == {}
        assert _derive_entity_methods([]) == {}

    def test_blueprint_shape(self):
        catalog = [
            {
                "name": "Inventory",
                "fields": [
                    {"name": "productId", "type": "Long"},
                    {"name": "quantity", "type": "int"},
                ],
            }
        ]
        result = _derive_entity_methods(catalog)
        assert "Inventory" in result
        methods = result["Inventory"]
        assert "getProductId" in methods
        assert "setProductId" in methods
        assert "getQuantity" in methods
        assert "setQuantity" in methods
        # Object methods
        assert "equals" in methods
        assert "hashCode" in methods
        assert "toString" in methods

    def test_prompt_enrichment_shape(self):
        catalog = [
            {
                "entity_class": "Order",
                "fields": [
                    {"name": "ORDER_ID", "java_name": "orderId", "java_type": "Long"},
                ],
            }
        ]
        result = _derive_entity_methods(catalog)
        assert "Order" in result
        assert "getOrderId" in result["Order"]
        assert "setOrderId" in result["Order"]

    def test_boolean_field_generates_is_method(self):
        catalog = [
            {
                "name": "Account",
                "fields": [
                    {"name": "active", "type": "boolean"},
                ],
            }
        ]
        result = _derive_entity_methods(catalog)
        assert "isActive" in result["Account"]
        assert "getActive" in result["Account"]
        assert "setActive" in result["Account"]

    def test_boolean_methods_from_blueprint(self):
        catalog = [
            {
                "name": "Status",
                "fields": [],
                "boolean_methods": [{"name": "isValid"}],
            }
        ]
        result = _derive_entity_methods(catalog)
        assert "isValid" in result["Status"]

    def test_explicit_methods(self):
        catalog = [
            {
                "name": "Foo",
                "fields": [],
                "methods": [{"name": "customMethod"}, "anotherMethod"],
            }
        ]
        result = _derive_entity_methods(catalog)
        assert "customMethod" in result["Foo"]
        assert "anotherMethod" in result["Foo"]

    def test_lombok_info_logging(self, caplog):
        catalog = [
            {
                "name": "Bar",
                "fields": [{"name": "x", "type": "int"}],
            }
        ]
        with caplog.at_level(logging.INFO):
            _derive_entity_methods(catalog)
        assert any("Lombok assumption" in r.message for r in caplog.records)

    def test_result_is_frozenset(self):
        catalog = [{"name": "E", "fields": [{"name": "a", "type": "String"}]}]
        result = _derive_entity_methods(catalog)
        assert isinstance(result["E"], frozenset)


# ---------------------------------------------------------------------------
# _discover_repository_methods tests
# ---------------------------------------------------------------------------


class TestDiscoverRepositoryMethods:
    def test_returns_jpa_standard_methods(self):
        # With no project path that exists, should still return JPA standard
        methods = _discover_repository_methods("/nonexistent/path", "FooRepository")
        assert "findById" in methods
        assert "save" in methods
        assert "deleteById" in methods
        assert "count" in methods

    def test_returns_set(self):
        methods = _discover_repository_methods("/nonexistent", "BarRepository")
        assert isinstance(methods, set)


# ---------------------------------------------------------------------------
# ResolutionContext tests
# ---------------------------------------------------------------------------


class TestResolutionContext:
    def _make_minimal_context(self, **overrides):
        """Build a minimal ResolutionContext for testing."""
        defaults = dict(
            blueprint=None,
            registry=None,
            available_repos=set(),
            callee_services=None,
            entity_catalog=None,
            imports=None,
            program_name="ORDINV",
        )
        defaults.update(overrides)
        return ResolutionContext.from_service_config(**defaults)

    def test_basic_construction(self):
        ctx = self._make_minimal_context()
        assert ctx.program_name == "ORDINV"
        assert isinstance(ctx.available_fields, MappingProxyType)
        assert isinstance(ctx.ctx_methods, frozenset)
        assert isinstance(ctx.known_types, frozenset)

    def test_ctx_type_derived_from_program_name(self):
        ctx = self._make_minimal_context(program_name="ORDINV")
        assert "ProgramContext" in ctx.ctx_type
        assert ctx.ctx_type[0].isupper()

    def test_log_field_always_present(self):
        ctx = self._make_minimal_context()
        assert "log" in ctx.available_fields
        assert ctx.available_fields["log"] == "Logger"

    def test_available_repos_added_to_fields(self):
        ctx = self._make_minimal_context(
            available_repos={"inventoryRepository"}
        )
        assert "inventoryRepository" in ctx.available_fields

    def test_framework_methods_in_ctx_methods(self):
        ctx = self._make_minimal_context()
        assert "getSqlCode" in ctx.ctx_methods
        assert "setReturnCode" in ctx.ctx_methods

    def test_registry_methods_added(self):
        mock_registry = MagicMock()
        mock_registry.valid_methods = {"getCustomerId", "setCustomerId"}
        ctx = self._make_minimal_context(registry=mock_registry)
        assert "getCustomerId" in ctx.ctx_methods
        assert "setCustomerId" in ctx.ctx_methods

    def test_degraded_mode_no_registry(self, caplog):
        with caplog.at_level(logging.WARNING):
            ctx = self._make_minimal_context(registry=None)
        # Should still have framework methods
        assert "getSqlCode" in ctx.ctx_methods
        # Should log warning
        assert any("Ground_Truth_Registry unavailable" in r.message for r in caplog.records)

    def test_entity_catalog_populates_known_types(self):
        catalog = [{"name": "Inventory"}, {"entity_class": "Order"}]
        ctx = self._make_minimal_context(entity_catalog=catalog)
        assert "Inventory" in ctx.known_types
        assert "Order" in ctx.known_types

    def test_imports_populate_known_types(self):
        ctx = self._make_minimal_context(
            imports={"import java.util.List;", "java.math.BigDecimal"}
        )
        assert "List" in ctx.known_types
        assert "BigDecimal" in ctx.known_types

    def test_cobolmath_always_in_known_types(self):
        ctx = self._make_minimal_context()
        assert "CobolMath" in ctx.known_types

    def test_static_members_populated(self):
        ctx = self._make_minimal_context()
        assert "BigDecimal" in ctx.static_members
        assert "valueOf" in ctx.static_members["BigDecimal"]

    def test_callee_services_populated(self):
        callees = [{"variable": "calcService", "name": "CalcService"}]
        ctx = self._make_minimal_context(callee_services=callees)
        assert "calcService" in ctx.callee_services
        assert ctx.callee_services["calcService"] == "CalcService"

    def test_callee_services_fallback_keys(self):
        callees = [{"field_name": "fooSvc", "type_name": "FooService"}]
        ctx = self._make_minimal_context(callee_services=callees)
        assert "fooSvc" in ctx.callee_services

    def test_entity_methods_populated(self):
        catalog = [
            {
                "name": "Inventory",
                "fields": [{"name": "productId", "type": "Long"}],
            }
        ]
        ctx = self._make_minimal_context(entity_catalog=catalog)
        assert "Inventory" in ctx.entity_methods
        assert "getProductId" in ctx.entity_methods["Inventory"]

    def test_stdlib_methods_populated(self):
        ctx = self._make_minimal_context()
        assert "Optional" in ctx.stdlib_methods
        assert "get" in ctx.stdlib_methods["Optional"]

    def test_method_params_has_ctx(self):
        ctx = self._make_minimal_context()
        assert "ctx" in ctx.method_params

    # --- Deep immutability (R1.3) ---

    def test_frozen_dataclass_rejects_assignment(self):
        ctx = self._make_minimal_context()
        with pytest.raises(AttributeError):
            ctx.program_name = "OTHER"

    def test_mapping_proxy_rejects_mutation(self):
        ctx = self._make_minimal_context()
        with pytest.raises(TypeError):
            ctx.available_fields["new_field"] = "SomeType"

    def test_frozenset_rejects_add(self):
        ctx = self._make_minimal_context()
        with pytest.raises(AttributeError):
            ctx.ctx_methods.add("newMethod")

    def test_static_members_inner_frozenset(self):
        ctx = self._make_minimal_context()
        bd_members = ctx.static_members["BigDecimal"]
        assert isinstance(bd_members, frozenset)

    # --- Blueprint integration ---

    def test_blueprint_repositories_in_fields(self):
        bp = {
            "repositories": [
                {"field_name": "orderRepo", "class_name": "OrderRepository"},
            ]
        }
        ctx = self._make_minimal_context(blueprint=bp)
        assert "orderRepo" in ctx.available_fields
        assert ctx.available_fields["orderRepo"] == "OrderRepository"

    def test_blueprint_services_in_fields(self):
        bp = {
            "injected_services": [
                {"field_name": "calcSvc", "class_name": "CalcService"},
            ]
        }
        ctx = self._make_minimal_context(blueprint=bp)
        assert "calcSvc" in ctx.available_fields
