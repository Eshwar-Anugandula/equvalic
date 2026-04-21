"""Tests for extract_repository_methods v1.3 (Task 5.4).

Validates:
  - Entity catalog resolution via _resolve_table_to_entity
  - R6.3: skip when catalog empty or entity not found
  - SELECT → findBy with correct return type
  - DELETE → deleteBy
  - UPDATE → findBy with classification (targeted/bulk)
  - R1.9: FOR UPDATE → is_locked=True
  - R7: deduplication by signature, alphabetical sort
"""

import sys
import os
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from generators.sql_analyzer import SQLAnalyzer


@pytest.fixture
def analyzer():
    return SQLAnalyzer()


@pytest.fixture
def inventory_catalog():
    return [
        {
            "table_name": "INVENTORY",
            "class_name": "Inventory",
            "primary_key_fields": ["inventoryId"],
            "primary_key_columns": ["INVENTORY_ID"],
            "columns": [
                {"name": "INVENTORY_ID", "java_name": "inventoryId", "type": "Long", "nullable": False},
                {"name": "AVAILABLE_QTY", "java_name": "availableQty", "type": "Integer", "nullable": True},
                {"name": "REORDER_LEVEL", "java_name": "reorderLevel", "type": "Integer", "nullable": True},
            ],
        }
    ]


@pytest.fixture
def composite_pk_catalog():
    return [
        {
            "table_name": "ORDER_LINE_ITEM",
            "class_name": "OrderLineItem",
            "primary_key_fields": ["orderId", "lineNumber"],
            "primary_key_columns": ["ORDER_ID", "LINE_NUMBER"],
            "columns": [
                {"name": "ORDER_ID", "java_name": "orderId", "type": "Long", "nullable": False},
                {"name": "LINE_NUMBER", "java_name": "lineNumber", "type": "Integer", "nullable": False},
                {"name": "STATUS", "java_name": "status", "type": "String", "nullable": True},
            ],
        }
    ]


def _make_ir(*sql_stmts):
    """Build a minimal IR dict from SQL statement tuples (sql_type, original_sql, tables)."""
    items = []
    for sql_type, original_sql, tables in sql_stmts:
        items.append({
            "stype": "SQL",
            "data": {
                "sql_type": sql_type,
                "original_sql": original_sql,
                "parsed_sql": {"tables": tables, "columns": []},
            },
        })
    return {"paragraphs": items}


# ── R6.3: Skip when catalog empty or entity not found ──────────────

class TestR6_3_SkipBehavior:
    def test_empty_catalog_returns_empty(self, analyzer):
        ir = _make_ir(("SELECT", "SELECT * FROM INVENTORY WHERE INVENTORY_ID = :ID", ["INVENTORY"]))
        result = analyzer.extract_repository_methods(ir, entity_catalog=[])
        assert result == []

    def test_none_catalog_uses_legacy_path(self, analyzer):
        ir = _make_ir(("SELECT", "SELECT * FROM INVENTORY WHERE INVENTORY_ID = :ID", ["INVENTORY"]))
        result = analyzer.extract_repository_methods(ir, "Inventory", entity_catalog=None)
        # Legacy path: _generate_find_method returns None, so empty
        assert result == []

    def test_unresolved_table_skipped(self, analyzer, inventory_catalog):
        ir = _make_ir(("SELECT", "SELECT COL1 FROM UNKNOWN_TABLE WHERE COL1 = :V", ["UNKNOWN_TABLE"]))
        result = analyzer.extract_repository_methods(ir, entity_catalog=inventory_catalog)
        assert result == []


# ── R1.1: SELECT → findBy ──────────────────────────────────────────

class TestSelectFindBy:
    def test_select_pk_where_returns_optional(self, analyzer, inventory_catalog):
        ir = _make_ir((
            "SELECT",
            "SELECT AVAILABLE_QTY INTO :SQL-QTY FROM INVENTORY WHERE INVENTORY_ID = :ID",
            ["INVENTORY"],
        ))
        result = analyzer.extract_repository_methods(ir, entity_catalog=inventory_catalog)
        assert len(result) == 1
        m = result[0]
        assert m["method_name"] == "findByInventoryId"
        assert "Optional" in m["return_type"]
        assert m["sql_type"] == "SELECT"
        assert m["is_locked"] is False
        assert m["update_classification"] is None

    def test_select_non_pk_where_returns_list(self, analyzer, inventory_catalog):
        ir = _make_ir((
            "SELECT",
            "SELECT INVENTORY_ID FROM INVENTORY WHERE REORDER_LEVEL > :THRESHOLD",
            ["INVENTORY"],
        ))
        result = analyzer.extract_repository_methods(ir, entity_catalog=inventory_catalog)
        assert len(result) == 1
        assert "List" in result[0]["return_type"]

    def test_select_composite_pk_superset_returns_optional(self, analyzer, composite_pk_catalog):
        ir = _make_ir((
            "SELECT",
            "SELECT STATUS INTO :S FROM ORDER_LINE_ITEM WHERE ORDER_ID = :OID AND LINE_NUMBER = :LN",
            ["ORDER_LINE_ITEM"],
        ))
        result = analyzer.extract_repository_methods(ir, entity_catalog=composite_pk_catalog)
        assert len(result) == 1
        assert "Optional" in result[0]["return_type"]
        assert result[0]["method_name"] == "findByOrderIdAndLineNumber"


# ── R1.2: DELETE → deleteBy ────────────────────────────────────────

class TestDeleteBy:
    def test_delete_generates_delete_method(self, analyzer, inventory_catalog):
        ir = _make_ir((
            "DELETE",
            "DELETE FROM INVENTORY WHERE INVENTORY_ID = :ID",
            ["INVENTORY"],
        ))
        result = analyzer.extract_repository_methods(ir, entity_catalog=inventory_catalog)
        assert len(result) == 1
        m = result[0]
        assert m["method_name"] == "deleteByInventoryId"
        assert m["return_type"] == "long"
        assert m["sql_type"] == "DELETE"


# ── R1.3 / R1.10: UPDATE → findBy + classification ────────────────

class TestUpdateClassification:
    def test_targeted_update(self, analyzer, inventory_catalog):
        ir = _make_ir((
            "UPDATE",
            "UPDATE INVENTORY SET AVAILABLE_QTY = :QTY WHERE INVENTORY_ID = :ID",
            ["INVENTORY"],
        ))
        result = analyzer.extract_repository_methods(ir, entity_catalog=inventory_catalog)
        assert len(result) == 1
        m = result[0]
        assert m["method_name"] == "findByInventoryId"
        assert m["update_classification"] == "targeted"
        assert m["sql_type"] == "UPDATE"

    def test_bulk_update(self, analyzer, inventory_catalog):
        ir = _make_ir((
            "UPDATE",
            "UPDATE INVENTORY SET REORDER_LEVEL = :LVL WHERE AVAILABLE_QTY < :THRESHOLD",
            ["INVENTORY"],
        ))
        result = analyzer.extract_repository_methods(ir, entity_catalog=inventory_catalog)
        assert len(result) == 1
        assert result[0]["update_classification"] == "bulk"


# ── R1.9: FOR UPDATE → is_locked ──────────────────────────────────

class TestForUpdateLocking:
    def test_for_update_sets_is_locked(self, analyzer, inventory_catalog):
        ir = _make_ir((
            "SELECT",
            "SELECT AVAILABLE_QTY INTO :QTY FROM INVENTORY WHERE INVENTORY_ID = :ID FOR UPDATE",
            ["INVENTORY"],
        ))
        result = analyzer.extract_repository_methods(ir, entity_catalog=inventory_catalog)
        assert len(result) == 1
        assert result[0]["is_locked"] is True

    def test_no_for_update_not_locked(self, analyzer, inventory_catalog):
        ir = _make_ir((
            "SELECT",
            "SELECT AVAILABLE_QTY INTO :QTY FROM INVENTORY WHERE INVENTORY_ID = :ID",
            ["INVENTORY"],
        ))
        result = analyzer.extract_repository_methods(ir, entity_catalog=inventory_catalog)
        assert len(result) == 1
        assert result[0]["is_locked"] is False


# ── R7: Deduplication and alphabetical sort ────────────────────────

class TestDeduplicationAndSort:
    def test_duplicate_methods_deduplicated(self, analyzer, inventory_catalog):
        """Two identical SELECTs should produce only one method."""
        ir = _make_ir(
            ("SELECT", "SELECT AVAILABLE_QTY INTO :Q1 FROM INVENTORY WHERE INVENTORY_ID = :ID1", ["INVENTORY"]),
            ("SELECT", "SELECT REORDER_LEVEL INTO :Q2 FROM INVENTORY WHERE INVENTORY_ID = :ID2", ["INVENTORY"]),
        )
        result = analyzer.extract_repository_methods(ir, entity_catalog=inventory_catalog)
        names = [m["method_name"] for m in result]
        assert names.count("findByInventoryId") == 1

    def test_methods_sorted_alphabetically(self, analyzer, inventory_catalog):
        """Methods should be sorted by method_name."""
        ir = _make_ir(
            ("DELETE", "DELETE FROM INVENTORY WHERE INVENTORY_ID = :ID", ["INVENTORY"]),
            ("SELECT", "SELECT AVAILABLE_QTY FROM INVENTORY WHERE AVAILABLE_QTY > :THRESHOLD", ["INVENTORY"]),
        )
        result = analyzer.extract_repository_methods(ir, entity_catalog=inventory_catalog)
        names = [m["method_name"] for m in result]
        assert names == sorted(names)


# ── R1.4: Multi-column WHERE → And composition ────────────────────

class TestMultiColumnWhere:
    def test_multi_column_where_and_composition(self, analyzer, composite_pk_catalog):
        ir = _make_ir((
            "SELECT",
            "SELECT STATUS FROM ORDER_LINE_ITEM WHERE ORDER_ID = :OID AND LINE_NUMBER = :LN AND STATUS = :S",
            ["ORDER_LINE_ITEM"],
        ))
        result = analyzer.extract_repository_methods(ir, entity_catalog=composite_pk_catalog)
        assert len(result) == 1
        m = result[0]
        # Should have all three params
        param_names = [p["name"] for p in m["parameters"]]
        assert "orderId" in param_names
        assert "lineNumber" in param_names
        assert "status" in param_names


# ── Method dict structure ──────────────────────────────────────────

class TestMethodDictStructure:
    def test_method_dict_has_all_required_keys(self, analyzer, inventory_catalog):
        ir = _make_ir((
            "SELECT",
            "SELECT AVAILABLE_QTY INTO :QTY FROM INVENTORY WHERE INVENTORY_ID = :ID",
            ["INVENTORY"],
        ))
        result = analyzer.extract_repository_methods(ir, entity_catalog=inventory_catalog)
        assert len(result) == 1
        m = result[0]
        required_keys = {
            "method_name", "return_type", "parameters",
            "entity_name", "is_locked", "update_classification",
            "sql_type", "original_sql",
        }
        assert required_keys.issubset(set(m.keys())), (
            f"Missing keys: {required_keys - set(m.keys())}"
        )
        assert m["entity_name"] == "Inventory"
        assert isinstance(m["parameters"], list)
        assert len(m["parameters"]) >= 1
        assert "name" in m["parameters"][0]
        assert "type" in m["parameters"][0]
