#!/usr/bin/env python3
"""
Comprehensive SQL Extractor Test Suite
Tests all edge cases and patterns
"""
import sys
sys.path.insert(0, '.')

from core.sql_extractor import SQLExtractor

def test_case(name, sql, expected_tables, description=""):
    """Run a single test case"""
    print(f"\n{'='*70}")
    print(f"TEST: {name}")
    if description:
        print(f"Description: {description}")
    print(f"{'='*70}")
    print(f"SQL: {sql[:100]}..." if len(sql) > 100 else f"SQL: {sql}")
    
    extractor = SQLExtractor()
    stmt = extractor._parse_sql_statement(sql, 1, 'SQL')
    
    if stmt:
        found_tables = stmt.tables
        print(f"\nExpected: {expected_tables}")
        print(f"Found:    {found_tables}")
        
        missing = set(expected_tables) - set(found_tables)
        extra = set(found_tables) - set(expected_tables)
        
        if not missing and not extra:
            print("✅ PASS - All tables extracted correctly")
            return True
        else:
            if missing:
                print(f"❌ FAIL - Missing tables: {missing}")
            if extra:
                print(f"⚠️  WARNING - Extra tables: {extra}")
            return False
    else:
        print("❌ FAIL - Failed to parse SQL")
        return False

def main():
    """Run all test cases"""
    print("="*70)
    print("SQL EXTRACTOR - COMPREHENSIVE TEST SUITE")
    print("="*70)
    
    tests_passed = 0
    tests_failed = 0
    
    # Test 1: Simple JOIN (baseline)
    if test_case(
        "Simple LEFT JOIN",
        "SELECT * FROM CUSTOMER_MASTER c LEFT JOIN DAILY_SALES s ON c.ID = s.ID",
        ['CUSTOMER_MASTER', 'DAILY_SALES'],
        "Baseline test - already working"
    ):
        tests_passed += 1
    else:
        tests_failed += 1
    
    # Test 2: Comma-separated tables (old-style join)
    if test_case(
        "Comma-Separated Tables",
        "SELECT * FROM TABLE1, TABLE2, TABLE3 WHERE TABLE1.ID = TABLE2.ID",
        ['TABLE1', 'TABLE2', 'TABLE3'],
        "Old-style join syntax - common in legacy COBOL"
    ):
        tests_passed += 1
    else:
        tests_failed += 1
    
    # Test 3: INSERT with SELECT
    if test_case(
        "INSERT with SELECT",
        "INSERT INTO TARGET_TABLE SELECT * FROM SOURCE_TABLE WHERE ID > 100",
        ['TARGET_TABLE', 'SOURCE_TABLE'],
        "INSERT...SELECT pattern - very common"
    ):
        tests_passed += 1
    else:
        tests_failed += 1
    
    # Test 4: Schema-qualified table names
    if test_case(
        "Schema-Qualified Tables",
        "SELECT * FROM MYSCHEMA.MYTABLE JOIN OTHERSCHEMA.OTHERTABLE ON ...",
        ['MYTABLE', 'OTHERTABLE'],
        "Schema.Table notation - enterprise databases"
    ):
        tests_passed += 1
    else:
        tests_failed += 1
    
    # Test 5: Multiple JOINs
    if test_case(
        "Multiple JOINs",
        "SELECT * FROM T1 INNER JOIN T2 ON ... LEFT JOIN T3 ON ... RIGHT JOIN T4 ON ...",
        ['T1', 'T2', 'T3', 'T4'],
        "Multiple different JOIN types"
    ):
        tests_passed += 1
    else:
        tests_failed += 1
    
    # Test 6: MERGE statement
    if test_case(
        "MERGE Statement",
        "MERGE INTO TARGET_TABLE USING SOURCE_TABLE ON TARGET_TABLE.ID = SOURCE_TABLE.ID WHEN MATCHED THEN UPDATE ...",
        ['TARGET_TABLE', 'SOURCE_TABLE'],
        "MERGE INTO...USING pattern"
    ):
        tests_passed += 1
    else:
        tests_failed += 1
    
    # Test 7: Table with alias
    if test_case(
        "Table with Alias",
        "SELECT * FROM CUSTOMER_MASTER CM WHERE CM.STATUS = 'ACTIVE'",
        ['CUSTOMER_MASTER'],
        "Table alias should not be extracted as separate table"
    ):
        tests_passed += 1
    else:
        tests_failed += 1
    
    # Test 8: Complex FROM with multiple tables and aliases
    if test_case(
        "Complex FROM Clause",
        "SELECT * FROM TABLE1 T1, TABLE2 T2, TABLE3 AS T3 WHERE T1.ID = T2.ID",
        ['TABLE1', 'TABLE2', 'TABLE3'],
        "Multiple tables with various alias styles"
    ):
        tests_passed += 1
    else:
        tests_failed += 1
    
    # Test 9: LEFT OUTER JOIN (with OUTER keyword)
    if test_case(
        "LEFT OUTER JOIN",
        "SELECT * FROM ORDERS LEFT OUTER JOIN CUSTOMERS ON ORDERS.CUST_ID = CUSTOMERS.ID",
        ['ORDERS', 'CUSTOMERS'],
        "JOIN with explicit OUTER keyword"
    ):
        tests_passed += 1
    else:
        tests_failed += 1
    
    # Test 10: INSERT INTO with schema
    if test_case(
        "INSERT with Schema",
        "INSERT INTO MYSCHEMA.TARGET_TABLE (COL1, COL2) VALUES (:VAR1, :VAR2)",
        ['TARGET_TABLE'],
        "INSERT with schema-qualified table"
    ):
        tests_passed += 1
    else:
        tests_failed += 1
    
    # Test 11: UPDATE with schema
    if test_case(
        "UPDATE with Schema",
        "UPDATE MYSCHEMA.CUSTOMER_TABLE SET STATUS = 'ACTIVE' WHERE ID = :CUSTID",
        ['CUSTOMER_TABLE'],
        "UPDATE with schema-qualified table"
    ):
        tests_passed += 1
    else:
        tests_failed += 1
    
    # Test 12: DELETE with schema
    if test_case(
        "DELETE with Schema",
        "DELETE FROM MYSCHEMA.OLD_RECORDS WHERE DATE < CURRENT_DATE",
        ['OLD_RECORDS'],
        "DELETE with schema-qualified table"
    ):
        tests_passed += 1
    else:
        tests_failed += 1
    
    # Test 13: Mixed comma and JOIN
    if test_case(
        "Mixed Comma and JOIN",
        "SELECT * FROM TABLE1, TABLE2 LEFT JOIN TABLE3 ON TABLE2.ID = TABLE3.ID",
        ['TABLE1', 'TABLE2', 'TABLE3'],
        "Combination of old and new join syntax"
    ):
        tests_passed += 1
    else:
        tests_failed += 1
    
    # Test 14: CROSS JOIN
    if test_case(
        "CROSS JOIN",
        "SELECT * FROM PRODUCTS CROSS JOIN CATEGORIES",
        ['PRODUCTS', 'CATEGORIES'],
        "Cartesian product join"
    ):
        tests_passed += 1
    else:
        tests_failed += 1
    
    # Test 15: FULL OUTER JOIN
    if test_case(
        "FULL OUTER JOIN",
        "SELECT * FROM ORDERS FULL OUTER JOIN SHIPMENTS ON ORDERS.ID = SHIPMENTS.ORDER_ID",
        ['ORDERS', 'SHIPMENTS'],
        "Full outer join"
    ):
        tests_passed += 1
    else:
        tests_failed += 1
    
    # Summary
    print("\n" + "="*70)
    print("TEST SUMMARY")
    print("="*70)
    print(f"Tests Passed: {tests_passed}")
    print(f"Tests Failed: {tests_failed}")
    print(f"Total Tests:  {tests_passed + tests_failed}")
    print(f"Success Rate: {tests_passed / (tests_passed + tests_failed) * 100:.1f}%")
    print("="*70)
    
    if tests_failed == 0:
        print("\n🎉 ALL TESTS PASSED!")
        return 0
    else:
        print(f"\n⚠️  {tests_failed} TEST(S) FAILED")
        return 1

if __name__ == "__main__":
    sys.exit(main())
