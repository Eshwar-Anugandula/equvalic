"""Unit tests for SQLAnalyzer._resolve_table_to_entity (Task 5.1).

Validates: Requirements R1.5, R1a.5, R6
"""
import logging

import pytest

from generators.sql_analyzer import SQLAnalyzer


@pytest.fixture
def analyzer():
    return SQLAnalyzer()


@pytest.fixture
def entity_catalog():
    """Sample entity catalog with table_name, mapped_from, cobol_record_name."""
    return [
        {
            "name": "CustomerMaster",
            "table_name": "CUSTOMER_MASTER",
            "mapped_from": "CUST-MASTER-REC",
            "cobol_record_name": "CUST-MASTER",
            "primary_key_fields": ["customerId"],
            "primary_key_columns": ["CUSTOMER_ID"],
            "fields": [],
        },
        {
            "name": "DailySales",
            "table_name": "DAILY_SALES",
            "mapped_from": "DAILY-SALES-REC",
            "cobol_record_name": "DAILY-SALES",
            "primary_key_fields": ["saleId"],
            "primary_key_columns": ["SALE_ID"],
            "fields": [],
        },
        {
            "name": "Inventory",
            "table_name": "INVENTORY",
            "mapped_from": None,
            "cobol_record_name": None,
            "primary_key_fields": ["inventoryId"],
            "primary_key_columns": ["INVENTORY_ID"],
            "fields": [],
        },
    ]


# ── Pass 1: match on table_name ──

class TestMatchByTableName:
    def test_exact_match(self, analyzer, entity_catalog):
        result = analyzer._resolve_table_to_entity("CUSTOMER_MASTER", entity_catalog)
        assert result is not None
        assert result["name"] == "CustomerMaster"

    def test_case_insensitive(self, analyzer, entity_catalog):
        result = analyzer._resolve_table_to_entity("customer_master", entity_catalog)
        assert result is not None
        assert result["name"] == "CustomerMaster"

    def test_mixed_case(self, analyzer, entity_catalog):
        result = analyzer._resolve_table_to_entity("Daily_Sales", entity_catalog)
        assert result is not None
        assert result["name"] == "DailySales"

    def test_with_whitespace(self, analyzer, entity_catalog):
        result = analyzer._resolve_table_to_entity("  INVENTORY  ", entity_catalog)
        assert result is not None
        assert result["name"] == "Inventory"


# ── Pass 2: match on mapped_from ──

class TestMatchByMappedFrom:
    def test_mapped_from_match(self, analyzer, entity_catalog):
        result = analyzer._resolve_table_to_entity("CUST-MASTER-REC", entity_catalog)
        assert result is not None
        assert result["name"] == "CustomerMaster"

    def test_mapped_from_case_insensitive(self, analyzer, entity_catalog):
        result = analyzer._resolve_table_to_entity("daily-sales-rec", entity_catalog)
        assert result is not None
        assert result["name"] == "DailySales"


# ── Pass 3: match on cobol_record_name ──

class TestMatchByCobolRecordName:
    def test_cobol_record_name_match(self, analyzer, entity_catalog):
        result = analyzer._resolve_table_to_entity("CUST-MASTER", entity_catalog)
        assert result is not None
        assert result["name"] == "CustomerMaster"

    def test_cobol_record_name_case_insensitive(self, analyzer, entity_catalog):
        result = analyzer._resolve_table_to_entity("daily-sales", entity_catalog)
        assert result is not None
        assert result["name"] == "DailySales"


# ── Priority: table_name wins over mapped_from / cobol_record_name ──

class TestMatchPriority:
    def test_table_name_takes_priority(self, analyzer):
        """If one entity's mapped_from matches and another's table_name matches,
        table_name should win."""
        catalog = [
            {
                "name": "EntityA",
                "table_name": "SOME_OTHER_TABLE",
                "mapped_from": "TARGET",
                "cobol_record_name": None,
            },
            {
                "name": "EntityB",
                "table_name": "TARGET",
                "mapped_from": None,
                "cobol_record_name": None,
            },
        ]
        result = analyzer._resolve_table_to_entity("TARGET", catalog)
        assert result["name"] == "EntityB"


# ── No match → None + WARNING ──

class TestNoMatch:
    def test_no_match_returns_none(self, analyzer, entity_catalog):
        result = analyzer._resolve_table_to_entity("NONEXISTENT_TABLE", entity_catalog)
        assert result is None

    def test_no_match_logs_warning(self, analyzer, entity_catalog, caplog):
        with caplog.at_level(logging.WARNING):
            analyzer._resolve_table_to_entity("NONEXISTENT_TABLE", entity_catalog)
        assert any("No entity definition found" in r.message for r in caplog.records)
        assert any("NONEXISTENT_TABLE" in r.message for r in caplog.records)


# ── Edge cases ──

class TestEdgeCases:
    def test_empty_catalog(self, analyzer, caplog):
        with caplog.at_level(logging.WARNING):
            result = analyzer._resolve_table_to_entity("SOME_TABLE", [])
        assert result is None
        assert any("entity catalog is empty" in r.message for r in caplog.records)

    def test_none_catalog(self, analyzer):
        result = analyzer._resolve_table_to_entity("SOME_TABLE", None)
        assert result is None

    def test_empty_table_name(self, analyzer, entity_catalog):
        result = analyzer._resolve_table_to_entity("", entity_catalog)
        assert result is None

    def test_none_table_name(self, analyzer, entity_catalog):
        result = analyzer._resolve_table_to_entity(None, entity_catalog)
        assert result is None

    def test_entity_with_none_fields(self, analyzer):
        """Entity defs with None for table_name/mapped_from/cobol_record_name
        should not cause errors."""
        catalog = [
            {
                "name": "Bare",
                "table_name": None,
                "mapped_from": None,
                "cobol_record_name": None,
            },
        ]
        result = analyzer._resolve_table_to_entity("ANYTHING", catalog)
        assert result is None

    def test_entity_missing_optional_keys(self, analyzer):
        """Entity defs missing mapped_from/cobol_record_name keys entirely."""
        catalog = [
            {"name": "Minimal", "table_name": "ORDERS"},
        ]
        result = analyzer._resolve_table_to_entity("ORDERS", catalog)
        assert result is not None
        assert result["name"] == "Minimal"
