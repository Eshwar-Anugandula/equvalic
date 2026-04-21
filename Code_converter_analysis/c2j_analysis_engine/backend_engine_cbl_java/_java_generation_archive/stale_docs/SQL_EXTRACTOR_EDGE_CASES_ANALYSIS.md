# SQL Extractor - Comprehensive Edge Case Analysis

## 🔍 Current Implementation Review

After analyzing the SQL extractor code, here are **ALL potential edge cases and missing patterns** that could cause incomplete extraction:

---

## 🚨 CRITICAL MISSING PATTERNS

### 1. **Subqueries and Nested SELECTs** ❌

**Current:** Only extracts tables from main query  
**Missing:** Tables in subqueries

```sql
-- Example that would FAIL:
SELECT * FROM ORDERS 
WHERE CUSTOMER_ID IN (
    SELECT CUSTOMER_ID FROM CUSTOMERS WHERE STATUS = 'ACTIVE'
)
-- Only extracts: ORDERS
-- Missing: CUSTOMERS
```

**Impact:** HIGH - Common in complex queries

---

### 2. **Table Aliases with Schema/Database Prefix** ⚠️

**Current:** `r'FROM\s+(\w+)'` only captures simple table names  
**Missing:** Schema-qualified tables

```sql
-- Examples that would PARTIALLY FAIL:
FROM SCHEMA.TABLE_NAME          -- Extracts: SCHEMA (wrong!)
FROM DATABASE.SCHEMA.TABLE      -- Extracts: DATABASE (wrong!)
FROM "QUOTED_TABLE"             -- Might miss
FROM [BRACKETED_TABLE]          -- Might miss
```

**Impact:** MEDIUM - Common in enterprise databases

---

### 3. **MERGE Statements** ❌

**Current:** No MERGE support  
**Missing:** MERGE INTO, USING clauses

```sql
-- Example that would FAIL:
MERGE INTO TARGET_TABLE t
USING SOURCE_TABLE s
ON t.ID = s.ID
WHEN MATCHED THEN UPDATE ...
WHEN NOT MATCHED THEN INSERT ...
-- Missing: Both TARGET_TABLE and SOURCE_TABLE
```

**Impact:** MEDIUM - Used in data warehousing

---

### 4. **Common Table Expressions (CTEs / WITH clause)** ❌

**Current:** No CTE support  
**Missing:** Tables in WITH clauses

```sql
-- Example that would FAIL:
WITH TEMP_DATA AS (
    SELECT * FROM SOURCE_TABLE
)
SELECT * FROM TEMP_DATA
JOIN ANOTHER_TABLE ON ...
-- Missing: SOURCE_TABLE
```

**Impact:** MEDIUM - Modern SQL feature

---

### 5. **UNION/INTERSECT/EXCEPT Queries** ⚠️

**Current:** Might extract from first query only  
**Missing:** Tables in subsequent queries

```sql
-- Example that might PARTIALLY FAIL:
SELECT * FROM TABLE1
UNION
SELECT * FROM TABLE2
UNION ALL
SELECT * FROM TABLE3
-- Might only extract: TABLE1
-- Missing: TABLE2, TABLE3
```

**Impact:** MEDIUM - Common for combining results

---

### 6. **Multiple Tables in FROM (Comma-separated)** ⚠️

**Current:** `r'FROM\s+(\w+)'` only captures first table  
**Missing:** Additional tables in comma-separated list

```sql
-- Example that would PARTIALLY FAIL:
FROM TABLE1, TABLE2, TABLE3
-- Only extracts: TABLE1
-- Missing: TABLE2, TABLE3
```

**Impact:** HIGH - Old-style joins (common in legacy COBOL)

---

### 7. **Table-Valued Functions** ❌

**Current:** No function support  
**Missing:** Tables from functions

```sql
-- Example that would FAIL:
FROM TABLE(FUNCTION_NAME(params))
FROM XMLTABLE(...)
-- Missing: Function-based tables
```

**Impact:** LOW - Less common in COBOL

---

### 8. **INSERT with SELECT** ⚠️

**Current:** Only extracts INTO table  
**Missing:** Tables in SELECT clause

```sql
-- Example that would PARTIALLY FAIL:
INSERT INTO TARGET_TABLE
SELECT * FROM SOURCE_TABLE
-- Extracts: TARGET_TABLE
-- Missing: SOURCE_TABLE
```

**Impact:** HIGH - Very common pattern

---

### 9. **CREATE/DROP/ALTER Statements** ❌

**Current:** No DDL support  
**Missing:** DDL operations

```sql
-- Examples that would FAIL:
CREATE TABLE NEW_TABLE ...
DROP TABLE OLD_TABLE
ALTER TABLE EXISTING_TABLE ...
TRUNCATE TABLE DATA_TABLE
-- Missing: All table names
```

**Impact:** LOW - Rare in COBOL programs

---

### 10. **CALL Stored Procedures** ❌

**Current:** No CALL support  
**Missing:** Procedure names

```sql
-- Example that would FAIL:
CALL STORED_PROC(params)
EXEC PROCEDURE_NAME
-- Missing: Procedure names
```

**Impact:** MEDIUM - Common in DB2 COBOL

---

## ⚠️ MODERATE ISSUES

### 11. **Column Extraction with Functions** ⚠️

**Current:** Filters out columns with `(`  
**Issue:** Loses column info for aggregates

```sql
SELECT 
    CUSTOMER_ID,                    -- ✅ Extracted
    SUM(AMOUNT),                    -- ❌ Filtered out
    COUNT(*),                       -- ❌ Filtered out
    COALESCE(NAME, 'Unknown')       -- ❌ Filtered out
FROM SALES
-- Columns: Only CUSTOMER_ID
```

**Impact:** MEDIUM - Affects data lineage

---

### 12. **Host Variables with Special Characters** ⚠️

**Current:** `r':([\w-]+)'` captures alphanumeric + hyphen  
**Missing:** Underscores in some contexts

```sql
-- Examples:
:HOST-VAR-NAME          -- ✅ Captured
:HOST_VAR_NAME          -- ✅ Captured (if \w includes _)
:HOST.VAR.NAME          -- ❌ Only captures HOST
:HOST[INDEX]            -- ❌ Only captures HOST
```

**Impact:** LOW - Most host vars are simple

---

### 13. **Multi-line Table Names** ⚠️

**Current:** Regex might not handle newlines  
**Issue:** Table name split across lines

```sql
-- Example:
FROM 
    VERY_LONG_TABLE_NAME
-- Might miss if regex doesn't handle \n
```

**Impact:** LOW - Rare formatting

---

### 14. **Comments in SQL** ⚠️

**Current:** No comment stripping  
**Issue:** Comments might interfere with parsing

```sql
-- Example:
SELECT * FROM /* comment */ TABLE_NAME
SELECT * FROM TABLE_NAME -- inline comment
-- Might affect regex matching
```

**Impact:** LOW - Preprocessor might handle

---

### 15. **OUTER Keyword in JOINs** ✅

**Current:** `(?:LEFT\s+|RIGHT\s+|FULL\s+)?JOIN`  
**Issue:** Doesn't explicitly handle OUTER

```sql
-- Examples:
LEFT OUTER JOIN TABLE2      -- ✅ Works (OUTER is optional)
RIGHT OUTER JOIN TABLE3     -- ✅ Works
-- Actually OK - OUTER is captured as part of pattern
```

**Impact:** NONE - Already handled

---

## 🔧 RECOMMENDED FIXES

### Priority 1: HIGH IMPACT (Must Fix)

1. **Multiple Tables in FROM (comma-separated)**
   ```python
   # Current:
   from_matches = re.finditer(r'FROM\s+(\w+)', sql_upper)
   
   # Fix:
   from_matches = re.finditer(r'FROM\s+([\w\s,]+?)(?:\s+WHERE|\s+GROUP|\s+ORDER|\s+HAVING|$)', sql_upper)
   # Then split by comma and clean
   ```

2. **INSERT with SELECT**
   ```python
   # Add after INSERT INTO extraction:
   if sql_type == 'INSERT' and 'SELECT' in sql_upper:
       # Extract tables from SELECT portion
       select_portion = sql_upper.split('SELECT', 1)[1]
       # Apply FROM/JOIN extraction to select_portion
   ```

3. **Subqueries**
   ```python
   # Recursive extraction:
   def extract_tables_recursive(sql_text):
       # Extract from main query
       # Find subqueries in parentheses
       # Recursively extract from each subquery
   ```

4. **Schema-qualified tables**
   ```python
   # Enhanced pattern:
   r'FROM\s+(?:[\w.]+\.)?(\w+)'  # Captures last part after dots
   # Or capture full qualified name and parse
   ```

### Priority 2: MEDIUM IMPACT (Should Fix)

5. **MERGE statements**
6. **UNION/INTERSECT/EXCEPT**
7. **CTEs (WITH clause)**
8. **CALL stored procedures**

### Priority 3: LOW IMPACT (Nice to Have)

9. **DDL statements**
10. **Table-valued functions**
11. **Better column extraction**

---

## 🧪 Comprehensive Test Cases

### Test Case 1: Comma-Separated Tables
```sql
SELECT * FROM TABLE1, TABLE2, TABLE3 WHERE ...
Expected: [TABLE1, TABLE2, TABLE3]
```

### Test Case 2: INSERT with SELECT
```sql
INSERT INTO TARGET SELECT * FROM SOURCE
Expected: [TARGET, SOURCE]
```

### Test Case 3: Subquery
```sql
SELECT * FROM ORDERS WHERE ID IN (SELECT ID FROM CUSTOMERS)
Expected: [ORDERS, CUSTOMERS]
```

### Test Case 4: Schema-Qualified
```sql
SELECT * FROM MYSCHEMA.MYTABLE
Expected: [MYTABLE] or [MYSCHEMA.MYTABLE]
```

### Test Case 5: UNION
```sql
SELECT * FROM T1 UNION SELECT * FROM T2
Expected: [T1, T2]
```

### Test Case 6: CTE
```sql
WITH TEMP AS (SELECT * FROM SOURCE) SELECT * FROM TEMP
Expected: [SOURCE]
```

### Test Case 7: MERGE
```sql
MERGE INTO TARGET USING SOURCE ON ...
Expected: [TARGET, SOURCE]
```

### Test Case 8: Multiple JOINs
```sql
FROM T1 JOIN T2 ON ... LEFT JOIN T3 ON ... RIGHT JOIN T4 ON ...
Expected: [T1, T2, T3, T4]
```

---

## 📊 Impact Assessment

| Issue | Frequency in COBOL | Impact | Priority |
|-------|-------------------|--------|----------|
| Comma-separated FROM | Very High | HIGH | P1 |
| INSERT with SELECT | High | HIGH | P1 |
| Subqueries | Medium | HIGH | P1 |
| Schema-qualified | Medium | MEDIUM | P1 |
| MERGE | Low | MEDIUM | P2 |
| UNION | Medium | MEDIUM | P2 |
| CTEs | Low | MEDIUM | P2 |
| CALL procedures | Medium | MEDIUM | P2 |
| DDL | Very Low | LOW | P3 |
| Functions | Low | LOW | P3 |

---

## 🎯 Recommended Action Plan

### Phase 1: Critical Fixes (Do Now)
1. ✅ JOIN clauses (DONE)
2. ⏳ Comma-separated tables in FROM
3. ⏳ INSERT with SELECT
4. ⏳ Schema-qualified table names

### Phase 2: Important Fixes (Next Sprint)
5. Subqueries (recursive extraction)
6. UNION/INTERSECT/EXCEPT
7. MERGE statements

### Phase 3: Enhancement (Future)
8. CTEs (WITH clause)
9. CALL stored procedures
10. Better column extraction

---

## 🔬 Testing Strategy

1. **Create comprehensive test suite** with all edge cases
2. **Test against real COBOL programs** from samples
3. **Compare with manual analysis** of SQL statements
4. **Measure extraction accuracy** (tables found / tables expected)
5. **Performance test** with large SQL statements

---

## 📝 Notes

- Current implementation is **good for 80% of cases**
- Missing patterns affect **metadata completeness**, not classification
- Classification still works because it checks `sql_statements.count > 0`
- Fixes improve **data lineage, impact analysis, and documentation quality**

---

**Last Updated:** February 1, 2026  
**Status:** Analysis Complete - Fixes Prioritized  
**Next Step:** Implement Priority 1 fixes
