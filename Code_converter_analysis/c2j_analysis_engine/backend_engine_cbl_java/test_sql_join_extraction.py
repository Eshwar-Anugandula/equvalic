#!/usr/bin/env python3
"""
Test SQL JOIN table extraction
"""
import sys
sys.path.insert(0, '.')

from core.sql_extractor import SQLExtractor

# Test SQL with JOIN
test_sql = """
EXEC SQL
    DECLARE C1 CURSOR FOR
    SELECT c.CUSTOMER_ID, c.CUSTOMER_NAME,
           COALESCE(SUM(s.SALE_AMOUNT), 0)
    FROM CUSTOMER_MASTER c
    LEFT JOIN DAILY_SALES s
        ON c.CUSTOMER_ID = s.CUSTOMER_ID
        AND s.SALE_DATE = CURRENT_DATE
    GROUP BY c.CUSTOMER_ID, c.CUSTOMER_NAME
    HAVING COALESCE(SUM(s.SALE_AMOUNT), 0) > 0
END-EXEC
"""

print("Testing SQL JOIN table extraction")
print("=" * 60)
print("\nSQL Statement:")
print(test_sql)
print("\n" + "=" * 60)

extractor = SQLExtractor()

# Parse the SQL
stmt = extractor._parse_sql_statement(test_sql, 1, 'SQL')

if stmt:
    print(f"\nSQL Type: {stmt.sql_type}")
    print(f"Tables Found: {stmt.tables}")
    print(f"Table Count: {len(stmt.tables)}")
    
    expected_tables = ['CUSTOMER_MASTER', 'DAILY_SALES']
    missing = set(expected_tables) - set(stmt.tables)
    extra = set(stmt.tables) - set(expected_tables)
    
    print("\n" + "=" * 60)
    print("VERIFICATION:")
    print(f"Expected tables: {expected_tables}")
    print(f"Found tables: {stmt.tables}")
    
    if missing:
        print(f"❌ Missing tables: {missing}")
    if extra:
        print(f"⚠️  Extra tables: {extra}")
    
    if not missing and not extra:
        print("✅ ALL TABLES EXTRACTED CORRECTLY!")
    else:
        print("❌ TABLE EXTRACTION INCOMPLETE")
else:
    print("❌ Failed to parse SQL statement")
