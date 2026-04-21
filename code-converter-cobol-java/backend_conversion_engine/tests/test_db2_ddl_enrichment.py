"""Tests for DB2 DDL enrichment of SQL entities and classification_report wiring."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from generators.sql_analyzer import SQLAnalyzer


def _make_analyzer():
    return SQLAnalyzer()


# ── _db2_type_to_java ──

def test_db2_decimal_maps_to_bigdecimal():
    assert SQLAnalyzer._db2_type_to_java("DECIMAL(15,2)") == "java.math.BigDecimal"

def test_db2_integer_maps_to_integer():
    assert SQLAnalyzer._db2_type_to_java("INTEGER") == "Integer"

def test_db2_varchar_maps_to_string():
    assert SQLAnalyzer._db2_type_to_java("VARCHAR(50)") == "String"

def test_db2_date_maps_to_localdate():
    assert SQLAnalyzer._db2_type_to_java("DATE") == "java.time.LocalDate"

def test_db2_timestamp_maps_to_localdatetime():
    assert SQLAnalyzer._db2_type_to_java("TIMESTAMP") == "java.time.LocalDateTime"

def test_db2_bigint_maps_to_long():
    assert SQLAnalyzer._db2_type_to_java("BIGINT") == "Long"

def test_db2_blob_maps_to_byte_array():
    assert SQLAnalyzer._db2_type_to_java("BLOB") == "byte[]"

def test_db2_empty_defaults_to_string():
    assert SQLAnalyzer._db2_type_to_java("") == "String"

def test_db2_unknown_defaults_to_string():
    assert SQLAnalyzer._db2_type_to_java("XML") == "String"

def test_db2_smallint_maps_to_short():
    assert SQLAnalyzer._db2_type_to_java("SMALLINT") == "Short"


# ── enrich_entities_from_ddl ──

def test_enrich_overrides_inferred_type_with_ddl():
    """DDL type should override the heuristic-inferred type."""
    sa = _make_analyzer()
    entities = [{
        'table_name': 'CUSTOMER',
        'class_name': 'Customer',
        'columns': [
            {'name': 'ACCT_ID', 'java_name': 'acctId', 'type': 'String', 'nullable': True},
        ]
    }]
    ddl = {'tables': [{'name': 'CUSTOMER', 'columns': [
        {'name': 'ACCT_ID', 'type': 'INTEGER', 'nullable': False},
    ]}]}
    result = sa.enrich_entities_from_ddl(entities, ddl)
    col = result[0]['columns'][0]
    assert col['type'] == 'Integer'
    assert col['nullable'] is False


def test_enrich_adds_missing_columns_from_ddl():
    """Columns in DDL but not in IR extraction should be added."""
    sa = _make_analyzer()
    entities = [{
        'table_name': 'ORDERS',
        'class_name': 'Orders',
        'columns': [
            {'name': 'ORDER_ID', 'java_name': 'orderId', 'type': 'String', 'nullable': True},
        ]
    }]
    ddl = {'tables': [{'name': 'ORDERS', 'columns': [
        {'name': 'ORDER_ID', 'type': 'INTEGER', 'nullable': False},
        {'name': 'TOTAL_AMT', 'type': 'DECIMAL(15,2)', 'nullable': True},
    ]}]}
    result = sa.enrich_entities_from_ddl(entities, ddl)
    col_names = [c['name'] for c in result[0]['columns']]
    assert 'TOTAL_AMT' in col_names
    total = [c for c in result[0]['columns'] if c['name'] == 'TOTAL_AMT'][0]
    assert total['type'] == 'java.math.BigDecimal'


def test_enrich_adds_ddl_only_tables():
    """Tables in DDL with no IR-extracted entity should be added as new entities."""
    sa = _make_analyzer()
    entities = []
    ddl = {'tables': [{'name': 'AUDIT_LOG', 'columns': [
        {'name': 'LOG_ID', 'type': 'BIGINT', 'nullable': False},
        {'name': 'LOG_MSG', 'type': 'VARCHAR(200)', 'nullable': True},
    ]}]}
    result = sa.enrich_entities_from_ddl(entities, ddl)
    assert len(result) == 1
    assert result[0]['table_name'] == 'AUDIT_LOG'
    assert result[0]['class_name'] == 'AuditLog'
    assert len(result[0]['columns']) == 2
    assert result[0]['columns'][0]['type'] == 'Long'


def test_enrich_noop_when_no_ddl():
    """When db2_ddl is empty, entities should be returned unchanged."""
    sa = _make_analyzer()
    entities = [{'table_name': 'T', 'class_name': 'T', 'columns': [
        {'name': 'C', 'java_name': 'c', 'type': 'String', 'nullable': True}
    ]}]
    result = sa.enrich_entities_from_ddl(entities, {})
    assert result[0]['columns'][0]['type'] == 'String'


def test_enrich_case_insensitive_table_match():
    """Table name matching should be case-insensitive."""
    sa = _make_analyzer()
    entities = [{'table_name': 'customer_master', 'class_name': 'CustomerMaster', 'columns': [
        {'name': 'ID', 'java_name': 'id', 'type': 'String', 'nullable': True}
    ]}]
    ddl = {'tables': [{'name': 'CUSTOMER_MASTER', 'columns': [
        {'name': 'ID', 'type': 'INTEGER', 'nullable': False},
    ]}]}
    result = sa.enrich_entities_from_ddl(entities, ddl)
    assert result[0]['columns'][0]['type'] == 'Integer'


def test_enrich_case_insensitive_column_match():
    """Column name matching should be case-insensitive."""
    sa = _make_analyzer()
    entities = [{'table_name': 'T', 'class_name': 'T', 'columns': [
        {'name': 'acct_id', 'java_name': 'acctId', 'type': 'String', 'nullable': True}
    ]}]
    ddl = {'tables': [{'name': 'T', 'columns': [
        {'name': 'ACCT_ID', 'type': 'BIGINT', 'nullable': False},
    ]}]}
    result = sa.enrich_entities_from_ddl(entities, ddl)
    assert result[0]['columns'][0]['type'] == 'Long'
    assert result[0]['columns'][0]['nullable'] is False
