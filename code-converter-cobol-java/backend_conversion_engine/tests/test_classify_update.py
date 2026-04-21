"""Unit tests for SQLAnalyzer._classify_update (Task 5.3).

Validates: Requirement R1.10
"""
import pytest

from generators.sql_analyzer import SQLAnalyzer


@pytest.fixture
def analyzer():
    return SQLAnalyzer()


@pytest.fixture
def single_pk_entity():
    return {
        "name": "CustomerMaster",
        "table_name": "CUSTOMER_MASTER",
        "primary_key_fields": ["customerId"],
        "primary_key_columns": ["CUSTOMER_ID"],
    }


@pytest.fixture
def composite_pk_entity():
    return {
        "name": "OrderLineItem",
        "table_name": "ORDER_LINE_ITEM",
        "primary_key_fields": ["orderId", "lineNumber"],
        "primary_key_columns": ["ORDER_ID", "LINE_NUMBER"],
    }


@pytest.fixture
def empty_pk_entity():
    return {
        "name": "AuditLog",
        "table_name": "AUDIT_LOG",
        "primary_key_fields": [],
        "primary_key_columns": [],
    }


# ── Targeted: WHERE ⊇ PK ──

class TestTargetedUpdate:
    def test_where_exact_match_single_pk(self, analyzer, single_pk_entity):
        parsed = {"where_columns": ["CUSTOMER_ID"]}
        sql = "UPDATE CUSTOMER_MASTER SET STATUS = 'X' WHERE CUSTOMER_ID = :ID"
        assert analyzer._classify_update(parsed, sql, single_pk_entity) == "targeted"

    def test_where_superset_of_single_pk(self, analyzer, single_pk_entity):
        parsed = {"where_columns": ["CUSTOMER_ID", "STATUS"]}
        sql = "UPDATE CUSTOMER_MASTER SET NAME = :N WHERE CUSTOMER_ID = :ID AND STATUS = 'A'"
        assert analyzer._classify_update(parsed, sql, single_pk_entity) == "targeted"

    def test_where_exact_match_composite_pk(self, analyzer, composite_pk_entity):
        parsed = {"where_columns": ["ORDER_ID", "LINE_NUMBER"]}
        sql = "UPDATE ORDER_LINE_ITEM SET QTY = :Q WHERE ORDER_ID = :O AND LINE_NUMBER = :L"
        assert analyzer._classify_update(parsed, sql, composite_pk_entity) == "targeted"

    def test_where_superset_of_composite_pk(self, analyzer, composite_pk_entity):
        parsed = {"where_columns": ["ORDER_ID", "LINE_NUMBER", "STATUS"]}
        sql = "UPDATE ORDER_LINE_ITEM SET QTY = :Q WHERE ORDER_ID = :O AND LINE_NUMBER = :L AND STATUS = 'A'"
        assert analyzer._classify_update(parsed, sql, composite_pk_entity) == "targeted"


# ── Bulk: WHERE ⊅ PK ──

class TestBulkUpdate:
    def test_where_missing_pk(self, analyzer, single_pk_entity):
        parsed = {"where_columns": ["STATUS"]}
        sql = "UPDATE CUSTOMER_MASTER SET NAME = :N WHERE STATUS = 'A'"
        assert analyzer._classify_update(parsed, sql, single_pk_entity) == "bulk"

    def test_partial_composite_pk(self, analyzer, composite_pk_entity):
        parsed = {"where_columns": ["ORDER_ID"]}
        sql = "UPDATE ORDER_LINE_ITEM SET QTY = :Q WHERE ORDER_ID = :O"
        assert analyzer._classify_update(parsed, sql, composite_pk_entity) == "bulk"

    def test_no_where_columns(self, analyzer, single_pk_entity):
        parsed = {}
        sql = "UPDATE CUSTOMER_MASTER SET STATUS = 'X'"
        assert analyzer._classify_update(parsed, sql, single_pk_entity) == "bulk"


# ── Edge cases: None / empty entity_def ──

class TestEdgeCases:
    def test_none_entity_def(self, analyzer):
        assert analyzer._classify_update({}, "UPDATE T SET X = 1", None) == "bulk"

    def test_empty_pk_columns(self, analyzer, empty_pk_entity):
        parsed = {"where_columns": ["SOME_COL"]}
        sql = "UPDATE AUDIT_LOG SET VAL = :V WHERE SOME_COL = :C"
        assert analyzer._classify_update(parsed, sql, empty_pk_entity) == "bulk"

    def test_entity_without_pk_columns_key(self, analyzer):
        entity = {"name": "NoPk"}
        assert analyzer._classify_update({}, "UPDATE T SET X = 1", entity) == "bulk"


# ── Case normalization ──

class TestCaseNormalization:
    def test_lowercase_where_columns(self, analyzer, single_pk_entity):
        parsed = {"where_columns": ["customer_id"]}
        sql = "UPDATE CUSTOMER_MASTER SET STATUS = 'X' WHERE customer_id = :ID"
        assert analyzer._classify_update(parsed, sql, single_pk_entity) == "targeted"

    def test_mixed_case_pk_columns(self, analyzer):
        entity = {
            "name": "Test",
            "primary_key_fields": ["orderId"],
            "primary_key_columns": ["order_id"],
        }
        parsed = {"where_columns": ["ORDER_ID"]}
        sql = "UPDATE TEST SET V = 1 WHERE ORDER_ID = :ID"
        assert analyzer._classify_update(parsed, sql, entity) == "targeted"


# ── Regex fallback (no sqlglot where_columns) ──

class TestRegexFallback:
    def test_regex_extracts_single_pk(self, analyzer, single_pk_entity):
        parsed = {}
        sql = "UPDATE CUSTOMER_MASTER SET STATUS = 'X' WHERE CUSTOMER_ID = :ID"
        assert analyzer._classify_update(parsed, sql, single_pk_entity) == "targeted"

    def test_regex_extracts_composite_pk(self, analyzer, composite_pk_entity):
        parsed = {}
        sql = "UPDATE ORDER_LINE_ITEM SET QTY = :Q WHERE ORDER_ID = :O AND LINE_NUMBER = :L"
        assert analyzer._classify_update(parsed, sql, composite_pk_entity) == "targeted"

    def test_regex_partial_composite_pk(self, analyzer, composite_pk_entity):
        parsed = {}
        sql = "UPDATE ORDER_LINE_ITEM SET QTY = :Q WHERE ORDER_ID = :O"
        assert analyzer._classify_update(parsed, sql, composite_pk_entity) == "bulk"
