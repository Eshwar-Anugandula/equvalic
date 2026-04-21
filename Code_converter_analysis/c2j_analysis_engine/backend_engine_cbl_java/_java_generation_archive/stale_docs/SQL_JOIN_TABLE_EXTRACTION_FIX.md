# SQL JOIN Table Extraction Fix

## Issue Identified

During classification testing of `DISCOUNT-FINAL.cbl`, we discovered that the SQL extractor was missing tables from JOIN clauses.

### Problem

**Expected:** 3 tables (CUSTOMER_MASTER, DAILY_SALES, DAILY_DISCOUNTS)  
**Detected:** 2 tables (CUSTOMER_MASTER, DAILY_DISCOUNTS)  
**Missing:** DAILY_SALES (from LEFT JOIN clause)

### SQL Statement

```sql
SELECT c.CUSTOMER_ID, c.CUSTOMER_NAME,
       COALESCE(SUM(s.SALE_AMOUNT), 0)
FROM CUSTOMER_MASTER c
LEFT JOIN DAILY_SALES s          ← This table was not extracted
    ON c.CUSTOMER_ID = s.CUSTOMER_ID
    AND s.SALE_DATE = CURRENT_DATE
```

## Root Cause

The SQL extractor (`core/sql_extractor.py`) only extracted tables from:
- Main `FROM` clause
- `INTO` clause (INSERT, FETCH)
- `UPDATE` clause
- `DELETE FROM` clause

But **did NOT extract tables from JOIN clauses** (INNER JOIN, LEFT JOIN, RIGHT JOIN, etc.)

## Fix Applied

### File: `backend_engine_cbl_java/core/sql_extractor.py`

**Before (lines 216-222):**
```python
# FROM clause
from_matches = re.finditer(r'FROM\s+(\w+)', sql_upper)
for match in from_matches:
    tables.append(match.group(1))

# INTO clause (INSERT, FETCH)
```

**After (lines 216-227):**
```python
# FROM clause
from_matches = re.finditer(r'FROM\s+(\w+)', sql_upper)
for match in from_matches:
    tables.append(match.group(1))

# JOIN clauses (INNER JOIN, LEFT JOIN, RIGHT JOIN, FULL JOIN, etc.)
join_matches = re.finditer(r'(?:INNER\s+|LEFT\s+|RIGHT\s+|FULL\s+|CROSS\s+)?JOIN\s+(\w+)', sql_upper)
for match in join_matches:
    tables.append(match.group(1))

# INTO clause (INSERT, FETCH)
```

### What Changed

Added regex pattern to extract tables from all JOIN types:
- `INNER JOIN`
- `LEFT JOIN` / `LEFT OUTER JOIN`
- `RIGHT JOIN` / `RIGHT OUTER JOIN`
- `FULL JOIN` / `FULL OUTER JOIN`
- `CROSS JOIN`
- Plain `JOIN` (defaults to INNER JOIN)

## Testing

### Test Script: `test_sql_join_extraction.py`

```bash
cd backend_engine_cbl_java
python test_sql_join_extraction.py
```

**Result:**
```
✅ ALL TABLES EXTRACTED CORRECTLY!
Expected tables: ['CUSTOMER_MASTER', 'DAILY_SALES']
Found tables: ['CUSTOMER_MASTER', 'DAILY_SALES']
```

## Impact on Classification

### Before Fix
```
Tables: DAILY_DISCOUNTS, CUSTOMER_MASTER
```

### After Fix
```
Tables: DAILY_DISCOUNTS, CUSTOMER_MASTER, DAILY_SALES
```

### Classification Still Correct

**Important:** The classification was already correct even before this fix because:
- Classification detects DB2 by checking `sql_statements.count > 0`
- It doesn't depend on the exact table count
- The presence of SQL statements is what matters

However, this fix improves:
- ✅ **Accuracy** of table metadata
- ✅ **Completeness** of data lineage analysis
- ✅ **Quality** of documentation generation
- ✅ **Precision** of impact analysis

## Verification

To verify the fix works in a full analysis:

```bash
cd backend_engine_cbl_java

# Restart server to load the fix
python main.py

# In another terminal, run test
python quick_test_classification.py ../samples_for_testing/Discount
```

**Expected output:**
```
Tables: DAILY_DISCOUNTS, CUSTOMER_MASTER, DAILY_SALES
```

## Additional JOIN Patterns Supported

The regex pattern now handles:

1. **Standard JOINs:**
   ```sql
   FROM table1 JOIN table2 ON ...
   FROM table1 INNER JOIN table2 ON ...
   ```

2. **Outer JOINs:**
   ```sql
   FROM table1 LEFT JOIN table2 ON ...
   FROM table1 LEFT OUTER JOIN table2 ON ...
   FROM table1 RIGHT JOIN table2 ON ...
   FROM table1 FULL JOIN table2 ON ...
   ```

3. **Cross JOINs:**
   ```sql
   FROM table1 CROSS JOIN table2
   ```

4. **Multiple JOINs:**
   ```sql
   FROM table1
   JOIN table2 ON ...
   LEFT JOIN table3 ON ...
   INNER JOIN table4 ON ...
   ```

## Files Modified

- `backend_engine_cbl_java/core/sql_extractor.py` (lines 216-227)

## Files Created

- `backend_engine_cbl_java/test_sql_join_extraction.py` (test script)
- `backend_engine_cbl_java/SQL_JOIN_TABLE_EXTRACTION_FIX.md` (this document)

## Status

✅ **FIXED AND TESTED**

The SQL extractor now correctly extracts tables from all JOIN clauses.

---

**Date:** February 1, 2026  
**Issue:** Missing tables from JOIN clauses  
**Fix:** Added JOIN clause regex pattern  
**Impact:** Improved metadata accuracy (classification still correct)
