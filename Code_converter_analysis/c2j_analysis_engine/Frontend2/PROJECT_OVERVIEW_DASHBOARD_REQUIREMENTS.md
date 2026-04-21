# Project Overview Dashboard - Requirements

## 🎯 Goal
Display comprehensive project-level information including:
- Classification breakdown (Execution Environment, Data Access, etc.)
- SQL statistics and analysis
- COBOL type/programming model
- Table usage patterns
- Recommendations

## 📊 Data to Display (From Terminal Output)

### 1. Project Statistics
```
Total Programs: 1
Programs with SQL: 1
Programs with DB2: 1
Programs with VSAM: 0
Programs with CICS: 0
```

### 2. SQL Statistics
```
Total SQL Statements: 13
Unique SQL Command Types: 13
Unique Tables Accessed: 3
```

### 3. Classification Breakdown
```
Execution Environment:
  • Batch: 1

Data Access:
  • DB2: 1

Functional Role:
  • Main Programs: 1

Programming Model:
  • Legacy/Unstructured COBOL: 1

Hybrid Types:
  • Batch-DB2: 1
```

### 4. SQL Command Breakdown
```
Data Manipulation (DML): DELETE, INSERT
Transaction Control: COMMIT, ROLLBACK
Cursor Operations: CLOSE, OPEN, FETCH, DECLARE
Connection Management: CONNECT, DISCONNECT
Other: END, BEGIN, INCLUDE
```

### 5. Table Usage
```
DAILY_SALES - Used by DISCOUNT-FINAL (INSERT, DELETE)
CUSTOMER_MASTER - Used by DISCOUNT-FINAL (INSERT, DELETE)
DAILY_DISCOUNTS - Used by DISCOUNT-FINAL (INSERT, DELETE)
```

### 6. Data Flow Insights
```
Write-Only Tables: 3
Transaction Management: COMMIT + ROLLBACK
Cursor Usage: Yes (4 operations)
```

### 7. Recommendations
```
✅ DB2 Database: 1 program(s) use DB2
✅ Moderate Complexity: 3 tables accessed
✅ Transaction Control: Explicit COMMIT/ROLLBACK found
🔍 Cursor Usage: 1 cursor(s) declared
⚠️  Legacy Code: 1 program(s) use GO TO
```

## 🎨 UI Design

See `PROJECT_OVERVIEW_DASHBOARD_DESIGN.md` for complete design.
