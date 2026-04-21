#!/usr/bin/env python3
"""
Test SQL extraction on actual preprocessed file
"""

from core.sql_extractor import SQLExtractor
from pathlib import Path

# Use actual preprocessed file
preprocessed_file = Path("output/discount_test/analysis/analysis/batch_DISCOUNT-FINAL/preprocessed/DISCOUNT-FINAL_preprocessed.cbl")

if not preprocessed_file.exists():
    print(f"❌ File not found: {preprocessed_file}")
    exit(1)

# Extract SQL
extractor = SQLExtractor()
statements = extractor.extract_from_preprocessed(preprocessed_file)

# Check results
print("=" * 70)
print("ACTUAL PREPROCESSED FILE SQL EXTRACTION TEST")
print("=" * 70)
print(f"File: {preprocessed_file}")
print(f"Total SQL statements: {len(statements)}\n")

# Find DECLARE statement
declare_stmt = None
for line_num, stmt in statements.items():
    if stmt.sql_type == 'DECLARE':
        declare_stmt = stmt
        print(f"Found DECLARE at line {line_num}:")
        print(f"  SQL Type: {stmt.sql_type}")
        print(f"  Tables: {stmt.tables}")
        print(f"  Table Count: {len(stmt.tables)}")
        print(f"  Original SQL (first 150 chars):")
        print(f"    {stmt.original_sql[:150]}...")
        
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
        break

if not declare_stmt:
    print("❌ No DECLARE statement found!")

# Show all tables from all statements
all_tables = set()
for stmt in statements.values():
    all_tables.update(stmt.tables)

print("\n" + "=" * 70)
print("ALL TABLES FROM ALL SQL STATEMENTS:")
print(f"  {sorted(all_tables)}")
print(f"  Total unique tables: {len(all_tables)}")
