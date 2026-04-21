"""Tests for SQL column sanitization and repository method generation."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from generators.sql_analyzer import SQLAnalyzer


def test_sanitize_strips_into_host_var():
    sa = SQLAnalyzer()
    raw = "AVAILABLE_QTY INTO :SQL-AVAILABLE-QTY"
    assert sa._sanitize_db_column_name(raw) == "AVAILABLE_QTY"


def test_sanitize_empty_for_colon_only():
    assert SQLAnalyzer._sanitize_db_column_name(":HV") == ""


def test_generate_find_method_returns_none():
    """findAll is already on JpaRepository; do not emit raw List findAll."""
    sa = SQLAnalyzer()
    assert sa._generate_find_method({"columns": ["X"]}) is None


def test_dedupe_entity_columns_prefers_non_string_type():
    sa = SQLAnalyzer()
    entity = {
        "table_name": "T",
        "columns": [
            {"name": "AVAILABLE_QTY INTO :HV", "java_name": "x", "type": "String"},
            {"name": "AVAILABLE_QTY", "java_name": "availableQty", "type": "Integer"},
        ],
    }
    sa._dedupe_entity_columns(entity)
    assert len(entity["columns"]) == 1
    assert entity["columns"][0]["name"] == "AVAILABLE_QTY"
    assert entity["columns"][0]["type"] == "Integer"
