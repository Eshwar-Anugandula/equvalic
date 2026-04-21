"""Unit tests for SQLAnalyzer._is_single_row_query (Task 5.2).

Validates: Requirements R1.6, R1a.3, R1a.4
"""
import pytest

from generators.sql_analyzer import SQLAnalyzer


@pytest.fixture
def analyzer():
    return SQLAnalyzer()


# ── Helper fixtures ──

@pytest.fixture
def single_pk_entity():
    """Entity with a single-field primary key."""
    return {
        "name": "CustomerMaster",
        "table_name": "CUSTOMER_MASTER",
        "primary_key_fields": ["customerId"],
        "primary_key_columns": ["CUSTOMER_ID"],
    }


@pytest.fixture
def composite_pk_entity():
    """Entity with a composite primary key (ORDER_ID + LINE_NUMBER)."""
    return {
        "name": "OrderLineItem",
        "table_name": "ORDER_LINE_ITEM",
        "primary_key_fields": ["orderId", "lineNumber"],
        "primary_key_columns": ["ORDER_ID", "LINE_NUMBER"],
    }


@pytest.fixture
def empty_pk_entity():
    """Entity with no detectable PK (empty lists)."""
    return {
        "name": "AuditLog",
        "table_name": "AUDIT_LOG",
        "primary_key_fields": [],
        "primary_key_columns": [],
    }


# ── Rule 1: SELECT INTO → True ──

class TestSelectIntoRule:
    def test_into_clause_in_original_sql(self, analyzer, single_pk_entity):
        parsed = {}
        sql = "SELECT CUSTOMER_NAME INTO :WS-CUST-NAME FROM CUSTOMER_MASTER WHERE STATUS = 'A'"
        assert analyzer._is_single_row_query(parsed, sql, single_pk_entity) is True

    def test_into_clause_via_parsed_sql_flag(self, analyzer, single_pk_entity):
        parsed = {"has_into": True}
        sql = "SELECT CUSTOMER_NAME FROM CUSTOMER_MASTER"
        assert analyzer._is_single_row_query(parsed, sql, single_pk_entity) is True

    def test_into_clause_with_composite_pk(self, analyzer, composite_pk_entity):
        parsed = {}
        sql = "SELECT ORDER_ID, LINE_NUMBER INTO :WS-ORD, :WS-LINE FROM ORDER_LINE_ITEM WHERE STATUS = 'A'"
        assert analyzer._is_single_row_query(parsed, sql, composite_pk_entity) is True

    def test_into_clause_takes_priority_over_non_pk_where(self, analyzer, single_pk_entity):
        """INTO clause should return True even when WHERE doesn't cover PK."""
        parsed = {}
        sql = "SELECT CUSTOMER_NAME INTO :WS-NAME FROM CUSTOMER_MASTER WHERE STATUS = 'A'"
        assert analyzer._is_single_row_query(parsed, sql, single_pk_entity) is True


# ── Rule 2: WHERE ⊇ PK → True (single PK) ──

class TestSinglePkSuperset:
    def test_where_matches_single_pk(self, analyzer, single_pk_entity):
        parsed = {"where_columns": ["CUSTOMER_ID"]}
        sql = "SELECT CUSTOMER_NAME FROM CUSTOMER_MASTER WHERE CUSTOMER_ID = :WS-ID"
        assert analyzer._is_single_row_query(parsed, sql, single_pk_entity) is True

    def test_where_superset_of_single_pk(self, analyzer, single_pk_entity):
        parsed = {"where_columns": ["CUSTOMER_ID", "STATUS"]}
        sql = "SELECT CUSTOMER_NAME FROM CUSTOMER_MASTER WHERE CUSTOMER_ID = :WS-ID AND STATUS = 'A'"
        assert analyzer._is_single_row_query(parsed, sql, single_pk_entity) is True

    def test_where_missing_pk(self, analyzer, single_pk_entity):
        parsed = {"where_columns": ["STATUS"]}
        sql = "SELECT CUSTOMER_NAME FROM CUSTOMER_MASTER WHERE STATUS = 'A'"
        assert analyzer._is_single_row_query(parsed, sql, single_pk_entity) is False


# ── Rule 2: WHERE ⊇ PK → True (composite PK) ──

class TestCompositePkSuperset:
    def test_where_exact_match_composite_pk(self, analyzer, composite_pk_entity):
        parsed = {"where_columns": ["ORDER_ID", "LINE_NUMBER"]}
        sql = "SELECT * FROM ORDER_LINE_ITEM WHERE ORDER_ID = :O AND LINE_NUMBER = :L"
        assert analyzer._is_single_row_query(parsed, sql, composite_pk_entity) is True

    def test_where_superset_of_composite_pk(self, analyzer, composite_pk_entity):
        parsed = {"where_columns": ["ORDER_ID", "LINE_NUMBER", "STATUS"]}
        sql = "SELECT * FROM ORDER_LINE_ITEM WHERE ORDER_ID = :O AND LINE_NUMBER = :L AND STATUS = 'A'"
        assert analyzer._is_single_row_query(parsed, sql, composite_pk_entity) is True

    def test_where_partial_composite_pk(self, analyzer, composite_pk_entity):
        """Only one of two PK columns present → multi-row."""
        parsed = {"where_columns": ["ORDER_ID"]}
        sql = "SELECT * FROM ORDER_LINE_ITEM WHERE ORDER_ID = :O"
        assert analyzer._is_single_row_query(parsed, sql, composite_pk_entity) is False

    def test_where_no_pk_columns(self, analyzer, composite_pk_entity):
        parsed = {"where_columns": ["STATUS"]}
        sql = "SELECT * FROM ORDER_LINE_ITEM WHERE STATUS = 'A'"
        assert analyzer._is_single_row_query(parsed, sql, composite_pk_entity) is False


# ── Case-insensitive normalization ──

class TestCaseNormalization:
    def test_lowercase_where_columns(self, analyzer, single_pk_entity):
        parsed = {"where_columns": ["customer_id"]}
        sql = "SELECT * FROM CUSTOMER_MASTER WHERE customer_id = :ID"
        assert analyzer._is_single_row_query(parsed, sql, single_pk_entity) is True

    def test_mixed_case_pk_columns(self, analyzer):
        entity = {
            "name": "Test",
            "primary_key_fields": ["orderId"],
            "primary_key_columns": ["order_id"],  # lowercase in catalog
        }
        parsed = {"where_columns": ["ORDER_ID"]}
        sql = "SELECT * FROM TEST WHERE ORDER_ID = :ID"
        assert analyzer._is_single_row_query(parsed, sql, entity) is True


# ── Empty PK → False ──

class TestEmptyPk:
    def test_empty_pk_columns_returns_false(self, analyzer, empty_pk_entity):
        parsed = {"where_columns": ["SOME_COL"]}
        sql = "SELECT * FROM AUDIT_LOG WHERE SOME_COL = :V"
        assert analyzer._is_single_row_query(parsed, sql, empty_pk_entity) is False


# ── ValueError on missing entity_def / primary_key_fields (R1a.4) ──

class TestValueErrorOnMissingEntityDef:
    def test_none_entity_def_raises(self, analyzer):
        with pytest.raises(ValueError, match="requires entity_def"):
            analyzer._is_single_row_query({}, "SELECT 1", None)

    def test_missing_primary_key_fields_key_raises(self, analyzer):
        entity = {"name": "Broken", "primary_key_columns": ["ID"]}
        with pytest.raises(ValueError, match="requires entity_def"):
            analyzer._is_single_row_query({}, "SELECT 1", entity)

    def test_entity_with_primary_key_fields_does_not_raise(self, analyzer):
        entity = {
            "name": "Valid",
            "primary_key_fields": ["id"],
            "primary_key_columns": ["ID"],
        }
        # Should not raise — just returns based on rules
        result = analyzer._is_single_row_query(
            {"where_columns": ["ID"]}, "SELECT * FROM T WHERE ID = 1", entity
        )
        assert result is True


# ── Regex fallback (no sqlglot where_columns) ──

class TestRegexFallback:
    def test_regex_extracts_single_pk(self, analyzer, single_pk_entity):
        parsed = {}  # no where_columns from sqlglot
        sql = "SELECT CUSTOMER_NAME FROM CUSTOMER_MASTER WHERE CUSTOMER_ID = :WS-ID"
        assert analyzer._is_single_row_query(parsed, sql, single_pk_entity) is True

    def test_regex_extracts_composite_pk(self, analyzer, composite_pk_entity):
        parsed = {}
        sql = "SELECT * FROM ORDER_LINE_ITEM WHERE ORDER_ID = :O AND LINE_NUMBER = :L"
        assert analyzer._is_single_row_query(parsed, sql, composite_pk_entity) is True

    def test_regex_partial_composite_pk(self, analyzer, composite_pk_entity):
        parsed = {}
        sql = "SELECT * FROM ORDER_LINE_ITEM WHERE ORDER_ID = :O"
        assert analyzer._is_single_row_query(parsed, sql, composite_pk_entity) is False

    def test_no_where_clause_returns_false(self, analyzer, single_pk_entity):
        parsed = {}
        sql = "SELECT * FROM CUSTOMER_MASTER"
        assert analyzer._is_single_row_query(parsed, sql, single_pk_entity) is False
