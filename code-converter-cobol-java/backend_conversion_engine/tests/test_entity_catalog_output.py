"""
Unit tests for EntityGenerator entity catalog output:
  - primary_key_fields and primary_key_columns in context dict
  - nullable flag per field in _process_fields

Validates: Requirements R1a.1, R4.3
"""
import logging
from unittest.mock import MagicMock, patch, call

import pytest


@pytest.fixture
def entity_generator():
    """Create an EntityGenerator with a mocked config_loader."""
    with patch("generators.entity_generator.get_config") as mock_get_config:
        mock_config_loader = MagicMock()
        mock_config_loader.entity_package = "com.example.entity"
        mock_config_loader.is_primary_key_field.return_value = False
        # escape_sql_reserved returns the input unchanged by default
        mock_config_loader.escape_sql_reserved.side_effect = lambda x: x
        mock_get_config.return_value = mock_config_loader

        from generators.entity_generator import EntityGenerator

        gen = EntityGenerator(
            template_renderer=MagicMock(),
            config={"generation": {"use_lombok": True}},
        )
        gen._mock_config_loader = mock_config_loader
        yield gen


# ── primary_key_fields and primary_key_columns in generate_entity ──────


class TestPrimaryKeyFieldsAndColumns:
    """Verify generate_entity emits primary_key_fields and primary_key_columns."""

    def test_single_explicit_pk(self, entity_generator):
        entity_def = {
            "name": "Inventory",
            "fields": [
                {"name": "inventoryId", "type": "Long", "is_primary_key": True,
                 "mapped_from_field": "INVENTORY-ID"},
                {"name": "quantity", "type": "Integer",
                 "mapped_from_field": "QUANTITY"},
            ],
        }
        entity_generator.generate_entity(entity_def)
        ctx = entity_generator.template.render.call_args
        context = ctx[0][1]  # positional arg: (template_name, context)

        assert context["primary_key_fields"] == ["inventoryId"]
        assert context["primary_key_columns"] == ["INVENTORY-ID"]

    def test_composite_pk_explicit(self, entity_generator):
        entity_def = {
            "name": "OrderLineItem",
            "fields": [
                {"name": "orderId", "type": "Long", "is_primary_key": True,
                 "mapped_from_field": "ORDER-ID"},
                {"name": "lineNumber", "type": "Integer", "is_primary_key": True,
                 "mapped_from_field": "LINE-NUMBER"},
                {"name": "status", "type": "String",
                 "mapped_from_field": "STATUS"},
            ],
        }
        entity_generator.generate_entity(entity_def)
        ctx = entity_generator.template.render.call_args
        context = ctx[0][1]

        assert context["primary_key_fields"] == ["orderId", "lineNumber"]
        assert context["primary_key_columns"] == ["ORDER-ID", "LINE-NUMBER"]

    def test_pattern_matched_pk(self, entity_generator):
        entity_generator._mock_config_loader.is_primary_key_field.side_effect = (
            lambda name: name == "custCode"
        )
        entity_def = {
            "name": "Customer",
            "fields": [
                {"name": "custCode", "type": "String",
                 "mapped_from_field": "CUST-CODE"},
                {"name": "custName", "type": "String",
                 "mapped_from_field": "CUST-NAME"},
            ],
        }
        entity_generator.generate_entity(entity_def)
        ctx = entity_generator.template.render.call_args
        context = ctx[0][1]

        assert context["primary_key_fields"] == ["custCode"]
        assert context["primary_key_columns"] == ["CUST-CODE"]

    def test_fallback_pk_first_field(self, entity_generator):
        entity_def = {
            "name": "Record",
            "fields": [
                {"name": "alpha", "type": "String",
                 "mapped_from_field": "ALPHA"},
                {"name": "beta", "type": "Integer",
                 "mapped_from_field": "BETA"},
            ],
        }
        entity_generator.generate_entity(entity_def)
        ctx = entity_generator.template.render.call_args
        context = ctx[0][1]

        # Fallback to first field
        assert context["primary_key_fields"] == ["alpha"]
        assert context["primary_key_columns"] == ["ALPHA"]

    def test_empty_fields_raises(self, entity_generator):
        entity_def = {"name": "Empty", "fields": []}
        with pytest.raises(ValueError, match="no persistent fields"):
            entity_generator.generate_entity(entity_def)

    def test_primary_key_still_set(self, entity_generator):
        """Backward compat: primary_key (scalar) is still present."""
        entity_def = {
            "name": "Foo",
            "fields": [
                {"name": "fooId", "type": "Long", "is_primary_key": True,
                 "mapped_from_field": "FOO-ID"},
            ],
        }
        entity_generator.generate_entity(entity_def)
        ctx = entity_generator.template.render.call_args
        context = ctx[0][1]

        assert context["primary_key"] is not None
        assert context["primary_key"]["name"] == "fooId"

    def test_column_name_uses_escape(self, entity_generator):
        """Column names go through escape_sql_reserved."""
        entity_generator._mock_config_loader.escape_sql_reserved.side_effect = (
            lambda x: f'"{x}"' if x == "ORDER" else x
        )
        entity_def = {
            "name": "Rec",
            "fields": [
                {"name": "orderId", "type": "Long", "is_primary_key": True,
                 "mapped_from_field": "ORDER"},
            ],
        }
        entity_generator.generate_entity(entity_def)
        ctx = entity_generator.template.render.call_args
        context = ctx[0][1]

        assert context["primary_key_columns"] == ['"ORDER"']


# ── nullable flag per field ────────────────────────────────────────────


class TestNullableFlag:
    """Verify _process_fields includes nullable flag (R4.3)."""

    def test_nullable_defaults_to_true(self, entity_generator):
        fields = [{"name": "amount", "type": "Integer"}]
        processed = entity_generator._process_fields(fields)
        assert processed[0]["nullable"] is True

    def test_nullable_from_ddl_false(self, entity_generator):
        fields = [{"name": "orderId", "type": "Long", "nullable": False}]
        processed = entity_generator._process_fields(fields)
        assert processed[0]["nullable"] is False

    def test_nullable_from_ddl_true(self, entity_generator):
        fields = [{"name": "note", "type": "String", "nullable": True}]
        processed = entity_generator._process_fields(fields)
        assert processed[0]["nullable"] is True

    def test_nullable_preserved_across_multiple_fields(self, entity_generator):
        fields = [
            {"name": "pk", "type": "Long", "nullable": False},
            {"name": "desc", "type": "String", "nullable": True},
            {"name": "qty", "type": "Integer"},  # no DDL → default True
        ]
        processed = entity_generator._process_fields(fields)
        by_name = {f["name"]: f for f in processed}
        assert by_name["pk"]["nullable"] is False
        assert by_name["desc"]["nullable"] is True
        assert by_name["qty"]["nullable"] is True

    def test_nullable_flows_into_generate_entity_context(self, entity_generator):
        entity_def = {
            "name": "Inv",
            "fields": [
                {"name": "invId", "type": "Long", "nullable": False,
                 "is_primary_key": True, "mapped_from_field": "INV-ID"},
                {"name": "qty", "type": "Integer",
                 "mapped_from_field": "QTY"},
            ],
        }
        entity_generator.generate_entity(entity_def)
        ctx = entity_generator.template.render.call_args
        context = ctx[0][1]

        fields_by_name = {f["name"]: f for f in context["fields"]}
        assert fields_by_name["invId"]["nullable"] is False
        assert fields_by_name["qty"]["nullable"] is True  # default
