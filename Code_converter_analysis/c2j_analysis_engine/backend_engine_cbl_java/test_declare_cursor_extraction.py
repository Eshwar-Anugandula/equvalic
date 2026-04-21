#!/usr/bin/env python3
"""
Test SQL extraction for DECLARE CURSOR with LEFT JOIN
"""

from core.sql_extractor import SQLExtractor
from pathlib import Path

# Create a test preprocessed file
test_content = """       PROCEDURE DIVISION.
       2200-DECLARE-CURSOR.
           *> [SQL] EXEC SQL
           *> [SQL] DECLARE C1 CURSOR FOR
           *> [SQL] SELECT c.CUSTOMER_ID, c.CUSTOMER_NAME,
           *> [SQL] COALESCE(SUM(s.SALE_AMOUNT), 0)
           *> [SQL] FROM CUSTOMER_MASTER c
           *> [SQL] LEFT JOIN DAILY_SALES s
           *> [SQL] ON c.CUSTOMER_ID = s.CUSTOMER_ID
           *> [SQL] AND s.SALE_DATE = CURRENT_DATE
           *> [SQL] GROUP BY c.CUSTOMER_ID, c.CUSTOMER_NAME
           *> [SQL] HAVING COALESCE(SUM(s.SALE_AMOUNT), 0) > 0
           *> [SQL] END-EXEC.
           DISPLAY "[SQL-PLACEHOLDER]".
"""

# Write test file
test_file = Path("test_declare_preprocessed.cbl")
test_file.write_text(test_content)

# Extract SQL
extractor = SQLExtractor()
statements = extractor.extract_from_preprocessed(test_file)

# Check results
print("=" * 70)
print("DECLARE CURSOR LEFT JOIN EXTRACTION TEST")
print("=" * 70)

if statements:
    for line_num, stmt in statements.items():
        print(f"\nLine {line_num}:")
        print(f"  SQL Type: {stmt.sql_type}")
        print(f"  Tables: {stmt.tables}")
        print(f"  Table Count: {len(stmt.tables)}")
        print(f"  Original SQL: {stmt.original_sql[:100]}...")
        
        expected_tables = ['CUSTOMER_MASTER', 'DAILY_SALES']
        missing = set(expected_tables) - set(stmt.tables)
        extra = set(stmt.tables) - set(expected_tables)
        
        print("\n" + "=" * 70)
        print("VERIFICATION:")
        print(f"  Expected tables: {expected_tables}")
        print(f"  Found tables: {stmt.tables}")
        
        if missing:
            print(f"  ❌ MISSING: {missing}")
        if extra:
            print(f"  ⚠️  EXTRA: {extra}")
        if not missing and not extra:
            print(f"  ✅ ALL TABLES FOUND!")
else:
    print("❌ No SQL statements extracted!")

# Cleanup
test_file.unlink()
