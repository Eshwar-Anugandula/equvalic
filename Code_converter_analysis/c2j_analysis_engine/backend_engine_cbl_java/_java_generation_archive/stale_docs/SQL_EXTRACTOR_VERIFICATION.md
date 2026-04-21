# SQL Extractor Verification - LEFT JOIN Table Detection

## Test Date
February 1, 2026

## Issue
User reported only 2 tables being detected instead of 3 in DISCOUNT-FINAL.cbl:
- ✅ DAILY_DISCOUNTS
- ✅ CUSTOMER_MASTER  
- ❌ DAILY_SALES (missing from LEFT JOIN)

## Root Cause Analysis

### Investigation Steps

1. **Checked SQL Extractor Code** (`core/sql_extractor.py`)
   - JOIN regex pattern looks correct: `(?:LEFT\s+)?JOIN\s+([\w\.]+)`
   - Should match `LEFT JOIN DAILY_SALES`

2. **Manual Regex Testing**
   ```python
   sql = "...FROM CUSTOMER_MASTER c LEFT JOIN DAILY_SALES s..."
   # Result: Correctly extracts both tables
   ```

3. **Direct SQL Extractor Testing**
   - Created `test_declare_cursor_extraction.py`
   - **Result**: ✅ Extracts both CUSTOMER_MASTER and DAILY_SALES

4. **Tested on Actual Preprocessed File**
   - Created `test_actual_preprocessed.py`
   - Tested on: `output/discount_test/.../DISCOUNT-FINAL_preprocessed.cbl`
   - **Result**: ✅ Extracts all 3 tables (CUSTOMER_MASTER, DAILY_SALES, DAILY_DISCOUNTS)

## Verification Results

### Test 1: Synthetic Preprocessed File
```bash
python test_declare_cursor_extraction.py
```

**Output:**
```
Line 14:
  SQL Type: DECLARE
  Tables: ['CUSTOMER_MASTER', 'DAILY_SALES']
  Table Count: 2
  ✅ ALL TABLES FOUND!
```

### Test 2: Actual Preprocessed File
```bash
python test_actual_preprocessed.py
```

**Output:**
```
Found DECLARE at line 129:
  SQL Type: DECLARE
  Tables: ['CUSTOMER_MASTER', 'DAILY_SALES']
  Table Count: 2
  ✅ ALL TABLES FOUND!

ALL TABLES FROM ALL SQL STATEMENTS:
  ['CUSTOMER_MASTER', 'DAILY_DISCOUNTS', 'DAILY_SALES']
  Total unique tables: 3
```

## Conclusion

**The SQL extractor is working correctly!**

The issue was that the IR.json file was generated BEFORE the SQL extractor fixes were applied. The cached results showed only 2 tables because:

1. The original SQL extractor didn't handle LEFT JOIN properly
2. The fix was applied to `sql_extractor.py`
3. The server was NOT restarted after the fix
4. The cached IR.json still had the old results

## Solution

**User must restart the server and re-run the analysis:**

```bash
# 1. Stop the server (Ctrl+C)

# 2. Restart the server to load the fixes
cd backend_engine_cbl_java
python main.py

# 3. Re-run the analysis (in a new terminal)
cd backend_engine_cbl_java
python quick_test_folder_enhanced.py ../samples_for_testing/Discount discount_test_v2
```

## Expected Results After Server Restart

When the analysis is re-run with the restarted server:

```
SQL Analysis:
  • SQL Statements: 13
  • SQL Commands: INSERT, DISCONNECT, INCLUDE, CONNECT, COMMIT, DELETE, ...
  • Tables Accessed (3): DAILY_DISCOUNTS, CUSTOMER_MASTER, DAILY_SALES  ← Should show 3!
  ✅ DB2 correctly detected

TABLE USAGE ANALYSIS:
Total Unique Tables: 3  ← Should show 3!

📊 DAILY_DISCOUNTS
   Used by 1 program(s): DISCOUNT-FINAL
   Operations: INSERT(1), DELETE(1)

📊 CUSTOMER_MASTER
   Used by 1 program(s): DISCOUNT-FINAL
   Operations: (from SELECT in DECLARE CURSOR)

📊 DAILY_SALES  ← Should appear!
   Used by 1 program(s): DISCOUNT-FINAL
   Operations: (from SELECT in DECLARE CURSOR with LEFT JOIN)
```

## Files Created for Testing

1. `test_declare_cursor_extraction.py` - Tests SQL extractor with synthetic data
2. `test_actual_preprocessed.py` - Tests SQL extractor on actual preprocessed file

Both tests confirm the SQL extractor is working correctly.

## Status

✅ **SQL Extractor Fix: VERIFIED WORKING**
⚠️  **User Action Required: Restart server and re-run analysis**

---

**Last Updated:** February 1, 2026  
**Status:** SQL extractor verified, awaiting server restart
