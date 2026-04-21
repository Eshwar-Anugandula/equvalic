"""Unit tests for PromptBuilder._render_pk_basis (Task 8.2, R4.11)."""

import sys
from pathlib import Path

# Ensure the backend_conversion_engine package is importable
sys.path.insert(
    0, str(Path(__file__).resolve().parent.parent)
)

from utils.prompt_builder import PromptBuilder


def _entity_def(pk_fields=None):
    """Build a minimal entity_def dict with the given primary_key_fields."""
    return {"primary_key_fields": pk_fields or []}


class TestRenderPkBasisIntoClause:
    """Case 1: INTO clause detected → COBOL single-row convention."""

    def setup_method(self):
        self.pb = PromptBuilder()

    def test_has_into_in_parsed_sql(self):
        result = self.pb._render_pk_basis(
            _entity_def(["orderId"]),
            {"has_into": True},
            "SELECT COL1 FROM T1 WHERE ID = :ID",
            "Optional<Order>",
        )
        assert "SELECT ... INTO :host-var" in result
        assert "Return type is Optional" in result

    def test_into_detected_via_regex_in_original_sql(self):
        result = self.pb._render_pk_basis(
            _entity_def(["orderId"]),
            {},
            "SELECT COL1 INTO :WS-COL1 FROM T1 WHERE ID = :ID",
            "Optional<Order>",
        )
        assert "SELECT ... INTO :host-var" in result
        assert "Return type is Optional" in result

    def test_into_takes_priority_over_list_return_type(self):
        """INTO clause should win even if return_type says List."""
        result = self.pb._render_pk_basis(
            _entity_def([]),
            {"has_into": True},
            "",
            "List<Order>",
        )
        assert "SELECT ... INTO :host-var" in result

    def test_into_takes_priority_over_composite_pk(self):
        result = self.pb._render_pk_basis(
            _entity_def(["orderId", "lineNumber"]),
            {"has_into": True},
            "",
            "Optional<OrderLineItem>",
        )
        assert "SELECT ... INTO :host-var" in result


class TestRenderPkBasisSingleFieldPk:
    """Case 2: Single-field PK → Optional."""

    def setup_method(self):
        self.pb = PromptBuilder()

    def test_single_field_pk(self):
        result = self.pb._render_pk_basis(
            _entity_def(["orderId"]),
            {},
            "SELECT * FROM ORDERS WHERE ORDER_ID = :ID",
            "Optional<Order>",
        )
        assert "Single-field primary key (orderId)" in result
        assert "Return type is Optional" in result

    def test_single_field_pk_different_name(self):
        result = self.pb._render_pk_basis(
            _entity_def(["customerId"]),
            {},
            "SELECT * FROM CUSTOMERS WHERE CUST_ID = :ID",
            "Optional<Customer>",
        )
        assert "Single-field primary key (customerId)" in result


class TestRenderPkBasisCompositePk:
    """Case 3: Composite PK + superset WHERE → Optional."""

    def setup_method(self):
        self.pb = PromptBuilder()

    def test_composite_pk_two_fields(self):
        result = self.pb._render_pk_basis(
            _entity_def(["orderId", "lineNumber"]),
            {},
            "SELECT * FROM ORDER_LINES WHERE ORDER_ID = :OID AND LINE_NUMBER = :LN",
            "Optional<OrderLineItem>",
        )
        assert "Composite primary key (orderId, lineNumber)" in result
        assert "WHERE clause is a superset" in result
        assert "return type is Optional" in result

    def test_composite_pk_three_fields(self):
        result = self.pb._render_pk_basis(
            _entity_def(["a", "b", "c"]),
            {},
            "SELECT * FROM T WHERE A = :A AND B = :B AND C = :C",
            "Optional<Entity>",
        )
        assert "Composite primary key (a, b, c)" in result


class TestRenderPkBasisNonPkWhere:
    """Case 4: Non-PK WHERE → List."""

    def setup_method(self):
        self.pb = PromptBuilder()

    def test_list_return_type(self):
        result = self.pb._render_pk_basis(
            _entity_def(["orderId"]),
            {},
            "SELECT * FROM ORDERS WHERE STATUS = :S",
            "List<Order>",
        )
        assert "WHERE clause does not match primary key" in result
        assert "Return type is List" in result

    def test_list_with_empty_pk_fields(self):
        result = self.pb._render_pk_basis(
            _entity_def([]),
            {},
            "SELECT * FROM ORDERS WHERE STATUS = :S",
            "List<Order>",
        )
        assert "Return type is List" in result

    def test_list_with_composite_pk(self):
        """When return_type is List, non-PK WHERE wins over composite PK."""
        result = self.pb._render_pk_basis(
            _entity_def(["orderId", "lineNumber"]),
            {},
            "SELECT * FROM ORDER_LINES WHERE STATUS = :S",
            "List<OrderLineItem>",
        )
        assert "Return type is List" in result


class TestRenderPkBasisEdgeCases:
    """Edge cases and boundary conditions."""

    def setup_method(self):
        self.pb = PromptBuilder()

    def test_empty_pk_fields_optional_returns_composite_format(self):
        """Empty PK list with Optional return → composite branch (empty field_list)."""
        result = self.pb._render_pk_basis(
            _entity_def([]),
            {},
            "SELECT * FROM T WHERE ID = :ID",
            "Optional<Entity>",
        )
        # With 0 pk_fields and Optional return, falls through to composite branch
        assert "Composite primary key ()" in result

    def test_no_original_sql_no_into(self):
        result = self.pb._render_pk_basis(
            _entity_def(["orderId"]),
            {},
            "",
            "Optional<Order>",
        )
        assert "Single-field primary key (orderId)" in result

    def test_none_original_sql_no_crash(self):
        result = self.pb._render_pk_basis(
            _entity_def(["orderId"]),
            {},
            None,
            "Optional<Order>",
        )
        assert "Single-field primary key (orderId)" in result

    def test_missing_primary_key_fields_key(self):
        """entity_def without primary_key_fields key → treated as empty list."""
        result = self.pb._render_pk_basis(
            {},
            {},
            "SELECT * FROM T WHERE STATUS = :S",
            "List<Entity>",
        )
        assert "Return type is List" in result

    def test_result_starts_with_pk_basis_marker(self):
        """All cases should start with the **PK basis**: marker."""
        cases = [
            ({"has_into": True}, "Optional<E>"),
            ({}, "List<E>"),
            ({}, "Optional<E>"),
        ]
        for parsed_sql, ret_type in cases:
            result = self.pb._render_pk_basis(
                _entity_def(["id"]), parsed_sql, "", ret_type,
            )
            assert result.startswith("**PK basis**:"), f"Failed for {parsed_sql}, {ret_type}"
