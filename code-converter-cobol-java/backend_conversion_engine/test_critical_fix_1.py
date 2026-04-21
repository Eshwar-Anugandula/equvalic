#!/usr/bin/env python3
"""
Test Critical Fix #1: SQL Column Extraction Enhancement
Tests that WHERE, JOIN, ORDER BY, and GROUP BY columns are extracted
"""

import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent))

from generators.sql_analyzer import SQLAnalyzer


def test_extract_where_columns():
    """Test extraction of columns from WHERE clause"""
    analyzer = SQLAnalyzer()
    
    # Test 1: Simple WHERE with date comparison
    sql = "SELECT * FROM DAILY_SALES WHERE SALE_DATE = CURRENT_DATE"
    cols = analyzer._extract_where_columns(sql)
    assert 'SALE_DATE' in cols, f"Expected SALE_DATE in {cols}"
    print("✅ Test 1 passed: WHERE with date comparison")
    
    # Test 2: WHERE with multiple conditions
    sql = "SELECT * FROM CUSTOMER WHERE CUSTOMER_ID = :id AND STATUS = 'A'"
    cols = analyzer._extract_where_columns(sql)
    assert 'CUSTOMER_ID' in cols, f"Expected CUSTOMER_ID in {cols}"
    assert 'STATUS' in cols, f"Expected STATUS in {cols}"
    print("✅ Test 2 passed: WHERE with multiple conditions")
    
    # Test 3: WHERE with comparison operators
    sql = "SELECT * FROM SALES WHERE AMOUNT > 1000 AND QTY < 100"
    cols = analyzer._extract_where_columns(sql)
    assert 'AMOUNT' in cols, f"Expected AMOUNT in {cols}"
    assert 'QTY' in cols, f"Expected QTY in {cols}"
    print("✅ Test 3 passed: WHERE with comparison operators")
    
    # Test 4: WHERE with table alias
    sql = "SELECT * FROM SALES s WHERE s.SALE_DATE = CURRENT_DATE"
    cols = analyzer._extract_where_columns(sql)
    assert 'SALE_DATE' in cols, f"Expected SALE_DATE in {cols}"
    print("✅ Test 4 passed: WHERE with table alias")


def test_extract_join_columns():
    """Test extraction of columns from JOIN conditions"""
    analyzer = SQLAnalyzer()
    
    # Test 1: Simple INNER JOIN
    sql = """
    SELECT * FROM CUSTOMER_MASTER c
    INNER JOIN DAILY_SALES s ON c.CUSTOMER_ID = s.CUSTOMER_ID
    """
    cols = analyzer._extract_join_columns(sql)
    print(f"DEBUG: Extracted JOIN columns: {cols}")
    assert 'CUSTOMER_ID' in cols, f"Expected CUSTOMER_ID in {cols}"
    print("✅ Test 1 passed: Simple INNER JOIN")
    
    # Test 2: LEFT JOIN with multiple conditions
    sql = """
    SELECT * FROM ORDERS o
    LEFT JOIN ORDER_ITEMS i ON o.ORDER_ID = i.ORDER_ID AND o.STATUS = i.STATUS
    """
    cols = analyzer._extract_join_columns(sql)
    assert 'ORDER_ID' in cols, f"Expected ORDER_ID in {cols}"
    assert 'STATUS' in cols, f"Expected STATUS in {cols}"
    print("✅ Test 2 passed: LEFT JOIN with multiple conditions")


def test_extract_orderby_columns():
    """Test extraction of columns from ORDER BY clause"""
    analyzer = SQLAnalyzer()
    
    # Test 1: Simple ORDER BY
    sql = "SELECT * FROM CUSTOMER ORDER BY CUSTOMER_ID"
    cols = analyzer._extract_orderby_columns(sql)
    assert 'CUSTOMER_ID' in cols, f"Expected CUSTOMER_ID in {cols}"
    print("✅ Test 1 passed: Simple ORDER BY")
    
    # Test 2: ORDER BY with multiple columns and direction
    sql = "SELECT * FROM SALES ORDER BY SALE_DATE DESC, AMOUNT ASC"
    cols = analyzer._extract_orderby_columns(sql)
    assert 'SALE_DATE' in cols, f"Expected SALE_DATE in {cols}"
    assert 'AMOUNT' in cols, f"Expected AMOUNT in {cols}"
    print("✅ Test 2 passed: ORDER BY with multiple columns")
    
    # Test 3: ORDER BY with table alias
    sql = "SELECT * FROM SALES s ORDER BY s.SALE_DATE"
    cols = analyzer._extract_orderby_columns(sql)
    assert 'SALE_DATE' in cols, f"Expected SALE_DATE in {cols}"
    print("✅ Test 3 passed: ORDER BY with table alias")


def test_extract_groupby_columns():
    """Test extraction of columns from GROUP BY clause"""
    analyzer = SQLAnalyzer()
    
    # Test 1: Simple GROUP BY
    sql = "SELECT CUSTOMER_ID, SUM(AMOUNT) FROM SALES GROUP BY CUSTOMER_ID"
    cols = analyzer._extract_groupby_columns(sql)
    assert 'CUSTOMER_ID' in cols, f"Expected CUSTOMER_ID in {cols}"
    print("✅ Test 1 passed: Simple GROUP BY")
    
    # Test 2: GROUP BY with multiple columns
    sql = "SELECT CUSTOMER_ID, SALE_DATE, SUM(AMOUNT) FROM SALES GROUP BY CUSTOMER_ID, SALE_DATE"
    cols = analyzer._extract_groupby_columns(sql)
    assert 'CUSTOMER_ID' in cols, f"Expected CUSTOMER_ID in {cols}"
    assert 'SALE_DATE' in cols, f"Expected SALE_DATE in {cols}"
    print("✅ Test 2 passed: GROUP BY with multiple columns")


def test_full_integration():
    """Test full integration with extract_columns_for_table"""
    analyzer = SQLAnalyzer()
    
    # Create mock SQL statements
    sql_statements = [
        {
            'stype': 'SQL',
            'data': {
                'sql_type': 'SELECT',
                'original_sql': '''
                    SELECT c.CUSTOMER_ID, c.CUSTOMER_NAME, s.SALE_AMOUNT, s.SALE_DATE
                    FROM CUSTOMER_MASTER c
                    INNER JOIN DAILY_SALES s ON c.CUSTOMER_ID = s.CUSTOMER_ID
                    WHERE s.SALE_DATE = CURRENT_DATE
                    ORDER BY s.SALE_AMOUNT DESC
                ''',
                'parsed_sql': {
                    'tables': ['CUSTOMER_MASTER', 'DAILY_SALES'],
                    'columns': ['CUSTOMER_ID', 'CUSTOMER_NAME', 'SALE_AMOUNT']
                }
            }
        }
    ]
    
    # Extract columns for DAILY_SALES table
    columns = analyzer._extract_columns_for_table('DAILY_SALES', sql_statements, {})
    
    # Verify all columns are extracted
    column_names = [col['name'] for col in columns]
    
    print(f"\nExtracted columns for DAILY_SALES: {column_names}")
    
    # Check SELECT columns
    assert 'SALE_AMOUNT' in column_names, f"Expected SALE_AMOUNT in {column_names}"
    
    # Check WHERE columns (CRITICAL FIX #1)
    assert 'SALE_DATE' in column_names, f"Expected SALE_DATE (from WHERE) in {column_names}"
    
    # Check JOIN columns (CRITICAL FIX #1)
    assert 'CUSTOMER_ID' in column_names, f"Expected CUSTOMER_ID (from JOIN) in {column_names}"
    
    print("✅ Full integration test passed: All columns extracted including WHERE, JOIN, ORDER BY")


def main():
    print("="*70)
    print("Testing Critical Fix #1: SQL Column Extraction Enhancement")
    print("="*70)
    print()
    
    try:
        print("Test Suite 1: WHERE Clause Extraction")
        print("-" * 70)
        test_extract_where_columns()
        print()
        
        print("Test Suite 2: JOIN Clause Extraction")
        print("-" * 70)
        test_extract_join_columns()
        print()
        
        print("Test Suite 3: ORDER BY Clause Extraction")
        print("-" * 70)
        test_extract_orderby_columns()
        print()
        
        print("Test Suite 4: GROUP BY Clause Extraction")
        print("-" * 70)
        test_extract_groupby_columns()
        print()
        
        print("Test Suite 5: Full Integration")
        print("-" * 70)
        test_full_integration()
        print()
        
        print("="*70)
        print("✅ ALL TESTS PASSED!")
        print("="*70)
        print()
        print("Critical Fix #1 is working correctly.")
        print("The SQL analyzer now extracts columns from:")
        print("  ✓ SELECT clauses")
        print("  ✓ WHERE clauses")
        print("  ✓ JOIN conditions")
        print("  ✓ ORDER BY clauses")
        print("  ✓ GROUP BY clauses")
        
        return 0
        
    except AssertionError as e:
        print()
        print("="*70)
        print("❌ TEST FAILED!")
        print("="*70)
        print(f"Error: {e}")
        return 1
    except Exception as e:
        print()
        print("="*70)
        print("❌ UNEXPECTED ERROR!")
        print("="*70)
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == '__main__':
    sys.exit(main())
