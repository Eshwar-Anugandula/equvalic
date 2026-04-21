"""Unit tests for PromptBuilder._render_assignment and helpers (Task 8.1, R4.3)."""

import sys
from pathlib import Path

# Ensure the backend_conversion_engine package is importable
sys.path.insert(
    0, str(Path(__file__).resolve().parent.parent)
)

from utils.prompt_builder import PromptBuilder, _PRIMITIVE_DEFAULTS, _PRIMITIVE_TYPES


def _make_field(name, column_name, java_type="Integer", nullable=True, is_primary_key=False):
    return {
        "name": name,
        "column_name": column_name,
        "type": java_type,
        "nullable": nullable,
        "is_primary_key": is_primary_key,
    }


class TestColumnToFieldName:
    def test_exact_match(self):
        catalog = [_make_field("availableQty", "AVAILABLE_QTY")]
        assert PromptBuilder._column_to_field_name("AVAILABLE_QTY", catalog) == "availableQty"

    def test_case_insensitive(self):
        catalog = [_make_field("orderId", "ORDER_ID")]
        assert PromptBuilder._column_to_field_name("order_id", catalog) == "orderId"

    def test_fallback_snake_to_camel(self):
        assert PromptBuilder._column_to_field_name("LAST_REVIEW_DT", []) == "lastReviewDt"

    def test_single_word_fallback(self):
        assert PromptBuilder._column_to_field_name("STATUS", []) == "status"


class TestHostVarToFieldName:
    def test_hyphenated_cobol_name(self):
        assert PromptBuilder._host_var_to_field_name("SQL-AVAILABLE-QTY") == "sqlAvailableQty"

    def test_single_word(self):
        assert PromptBuilder._host_var_to_field_name("SQLCODE") == "sqlcode"

    def test_already_camel(self):
        assert PromptBuilder._host_var_to_field_name("sqlAvailableQty") == "sqlavailableqty"


class TestPascal:
    def test_camel_to_pascal(self):
        assert PromptBuilder._pascal("availableQty") == "AvailableQty"

    def test_already_pascal(self):
        assert PromptBuilder._pascal("AvailableQty") == "AvailableQty"

    def test_empty(self):
        assert PromptBuilder._pascal("") == ""

    def test_single_char(self):
        assert PromptBuilder._pascal("a") == "A"


class TestPrimitiveDefaults:
    def test_all_expected_keys(self):
        expected = {'int', 'long', 'double', 'float', 'boolean', 'short', 'byte'}
        assert set(_PRIMITIVE_DEFAULTS.keys()) == expected

    def test_values(self):
        assert _PRIMITIVE_DEFAULTS['int'] == '0'
        assert _PRIMITIVE_DEFAULTS['long'] == '0L'
        assert _PRIMITIVE_DEFAULTS['double'] == '0.0'
        assert _PRIMITIVE_DEFAULTS['float'] == '0.0f'
        assert _PRIMITIVE_DEFAULTS['boolean'] == 'false'
        assert _PRIMITIVE_DEFAULTS['short'] == '(short) 0'
        assert _PRIMITIVE_DEFAULTS['byte'] == '(byte) 0'

    def test_primitive_types_matches_defaults(self):
        assert _PRIMITIVE_TYPES == set(_PRIMITIVE_DEFAULTS.keys())


class TestRenderAssignment:
    def setup_method(self):
        self.pb = PromptBuilder()
        self.catalog = [
            _make_field("availableQty", "AVAILABLE_QTY", "Integer", nullable=True),
            _make_field("orderId", "ORDER_ID", "Long", nullable=False),
            _make_field("status", "STATUS", "String", nullable=True),
            _make_field("noteText", "NOTE_TEXT", "String", nullable=True),
        ]

    def test_nullable_field_primitive_setter_produces_null_guard(self):
        registry = {"SQL-AVAILABLE-QTY": {"java_type": "int"}}
        result = self.pb._render_assignment(
            "AVAILABLE_QTY", "SQL-AVAILABLE-QTY",
            "Inventory", self.catalog, registry,
        )
        assert "!= null" in result
        assert "? entity.getAvailableQty() : 0" in result
        assert result.startswith("ctx.setSqlAvailableQty(")
        assert result.endswith(");")

    def test_non_nullable_field_primitive_setter_direct(self):
        registry = {"SQL-ORDER-ID": {"java_type": "long"}}
        result = self.pb._render_assignment(
            "ORDER_ID", "SQL-ORDER-ID",
            "Inventory", self.catalog, registry,
        )
        assert "!= null" not in result
        assert result == "ctx.setSqlOrderId(entity.getOrderId());"

    def test_nullable_field_wrapper_setter_direct(self):
        registry = {"SQL-STATUS": {"java_type": "String"}}
        result = self.pb._render_assignment(
            "STATUS", "SQL-STATUS",
            "Inventory", self.catalog, registry,
        )
        assert "!= null" not in result
        assert result == "ctx.setSqlStatus(entity.getStatus());"

    def test_nullable_field_long_primitive_guard(self):
        catalog = [_make_field("bigVal", "BIG_VAL", "Long", nullable=True)]
        registry = {"SQL-BIG-VAL": {"java_type": "long"}}
        result = self.pb._render_assignment(
            "BIG_VAL", "SQL-BIG-VAL", "Entity", catalog, registry,
        )
        assert "? entity.getBigVal() : 0L" in result

    def test_nullable_field_double_primitive_guard(self):
        catalog = [_make_field("rate", "RATE", "Double", nullable=True)]
        registry = {"SQL-RATE": {"java_type": "double"}}
        result = self.pb._render_assignment(
            "RATE", "SQL-RATE", "Entity", catalog, registry,
        )
        assert "? entity.getRate() : 0.0" in result

    def test_nullable_field_boolean_primitive_guard(self):
        catalog = [_make_field("active", "ACTIVE", "Boolean", nullable=True)]
        registry = {"SQL-ACTIVE": {"java_type": "boolean"}}
        result = self.pb._render_assignment(
            "ACTIVE", "SQL-ACTIVE", "Entity", catalog, registry,
        )
        assert "? entity.getActive() : false" in result

    def test_nullable_field_float_primitive_guard(self):
        catalog = [_make_field("score", "SCORE", "Float", nullable=True)]
        registry = {"SQL-SCORE": {"java_type": "float"}}
        result = self.pb._render_assignment(
            "SCORE", "SQL-SCORE", "Entity", catalog, registry,
        )
        assert "? entity.getScore() : 0.0f" in result

    def test_nullable_field_short_primitive_guard(self):
        catalog = [_make_field("code", "CODE", "Short", nullable=True)]
        registry = {"SQL-CODE": {"java_type": "short"}}
        result = self.pb._render_assignment(
            "CODE", "SQL-CODE", "Entity", catalog, registry,
        )
        assert "? entity.getCode() : (short) 0" in result

    def test_nullable_field_byte_primitive_guard(self):
        catalog = [_make_field("flag", "FLAG", "Byte", nullable=True)]
        registry = {"SQL-FLAG": {"java_type": "byte"}}
        result = self.pb._render_assignment(
            "FLAG", "SQL-FLAG", "Entity", catalog, registry,
        )
        assert "? entity.getFlag() : (byte) 0" in result

    def test_missing_field_defaults_nullable_true(self):
        """When field not found in catalog, nullable defaults to True."""
        registry = {"SQL-UNKNOWN": {"java_type": "int"}}
        result = self.pb._render_assignment(
            "UNKNOWN_COL", "SQL-UNKNOWN",
            "Entity", [], registry,
        )
        assert "!= null" in result
        assert ": 0);" in result

    def test_missing_registry_defaults_to_object_direct(self):
        """When host var not in registry, setter_type defaults to Object → direct form."""
        result = self.pb._render_assignment(
            "AVAILABLE_QTY", "SQL-AVAILABLE-QTY",
            "Inventory", self.catalog, {},
        )
        assert "!= null" not in result
        assert result == "ctx.setSqlAvailableQty(entity.getAvailableQty());"

    def test_registry_lookup_by_field_name(self):
        """Registry can be keyed by Java field name instead of COBOL name."""
        registry = {"sqlAvailableQty": {"java_type": "int"}}
        result = self.pb._render_assignment(
            "AVAILABLE_QTY", "SQL-AVAILABLE-QTY",
            "Inventory", self.catalog, registry,
        )
        assert "!= null" in result
