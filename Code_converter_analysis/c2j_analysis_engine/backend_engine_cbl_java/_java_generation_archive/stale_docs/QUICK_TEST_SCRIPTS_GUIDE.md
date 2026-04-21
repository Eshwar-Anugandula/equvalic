# Quick Test Scripts - Complete Guide

## 📋 Available Scripts

### 1. `quick_test_folder_enhanced.py` ⭐ **RECOMMENDED**

**The most comprehensive test script with all latest improvements**

```bash
cd backend_engine_cbl_java
python quick_test_folder_enhanced.py <folder> [project_name]
```

**Features:**
- ✅ Complete batch analysis
- ✅ Detailed classification results
- ✅ SQL extraction with JOIN table detection
- ✅ Table extraction improvements (comma-separated, schema-qualified, MERGE)
- ✅ Comprehensive statistics
- ✅ Classification breakdown
- ✅ Shows all improvements included

**Output includes:**
- Per-program classification details
- SQL statement analysis
- Table extraction (with all fixes)
- Project-level statistics
- Classification breakdown by type
- Hybrid type identification

---

### 2. `quick_test_classification.py`

**Focused on classification verification**

```bash
cd backend_engine_cbl_java
python quick_test_classification.py <folder> [project_name]
```

**Features:**
- ✅ Classification results
- ✅ SQL metadata
- ✅ DB2 detection verification
- ✅ Classification report
- ✅ Pass/fail status

**Best for:** Quick classification verification

---

### 3. `quick_test_folder.py`

**Original standard analysis script**

```bash
cd backend_engine_cbl_java
python quick_test_folder.py <folder> [project_name]
```

**Features:**
- ✅ Standard batch analysis
- ✅ File discovery
- ✅ Processing results
- ✅ Program relationships
- ⚠️ No detailed classification

**Best for:** Basic analysis without classification details

---

## 🎯 Which Script to Use?

| Use Case | Recommended Script |
|----------|-------------------|
| **Complete analysis with all improvements** | `quick_test_folder_enhanced.py` ⭐ |
| **Verify classification is working** | `quick_test_classification.py` |
| **Quick basic analysis** | `quick_test_folder.py` |
| **Test SQL extraction improvements** | `quick_test_folder_enhanced.py` |
| **See detailed statistics** | `quick_test_folder_enhanced.py` |

---

## 📖 Usage Examples

### Example 1: Test Discount Sample (Recommended)

```bash
cd backend_engine_cbl_java

# Enhanced test with all improvements
python quick_test_folder_enhanced.py ../samples_for_testing/Discount

# Expected output:
# - Classification: Batch, DB2, Main Programs, Legacy
# - SQL Statements: 13
# - Tables: DAILY_DISCOUNTS, CUSTOMER_MASTER, DAILY_SALES (3 tables!)
# - Hybrid: Batch-DB2
```

### Example 2: Test Bank Sample

```bash
cd backend_engine_cbl_java

# Enhanced test
python quick_test_folder_enhanced.py ../samples_for_testing/bank-main mybank

# Expected output:
# - Multiple programs analyzed
# - File I/O detection (VSAM/QSAM)
# - Classification breakdown
```

### Example 3: Test Multiple Programs

```bash
cd backend_engine_cbl_java

# Enhanced test
python quick_test_folder_enhanced.py ../samples_for_testing/Testing_multiple

# Expected output:
# - Multiple programs with dependencies
# - CALL relationships
# - Subprogram detection
```

### Example 4: Test Your Own COBOL

```bash
cd backend_engine_cbl_java

# Enhanced test with custom project name
python quick_test_folder_enhanced.py /path/to/your/cobol myproject

# Analyzes your COBOL with all improvements
```

---

## 📊 Sample Output

### Enhanced Script Output:

```
================================================================================
  ENHANCED COBOL ANALYSIS - QUICK TEST
================================================================================

📁 Source folder: ../samples_for_testing/Discount
📄 COBOL files found: 1

🔍 Checking server...
✅ Server is running

================================================================================
  LATEST IMPROVEMENTS INCLUDED
================================================================================
✅ Classification Integration:
   • Execution environment detection (Batch, CICS, IMS)
   • Data access detection (DB2, VSAM, QSAM, MQ)
   • Functional role classification
   • Hybrid type identification (Batch-DB2, CICS-DB2, etc.)

✅ SQL Extraction Enhancements:
   • JOIN table extraction (INNER, LEFT, RIGHT, FULL, CROSS)
   • Comma-separated table detection (FROM T1, T2, T3)
   • INSERT with SELECT support
   • Schema-qualified table names (SCHEMA.TABLE)
   • MERGE statement support
   • Table alias filtering

✅ Comprehensive Reporting:
   • Per-program classification details
   • SQL statement analysis
   • Table extraction with improvements
   • Project-level statistics
   • Classification breakdown

--------------------------------------------------------------------------------
STEP 1: PROJECT SETUP
--------------------------------------------------------------------------------
📝 Creating project: enhanced_1769922000
✅ Project created: abc123...

📤 Uploading 1 COBOL files...
  ✓ DISCOUNT-FINAL.cbl
✅ Files uploaded

--------------------------------------------------------------------------------
STEP 2: BATCH ANALYSIS
--------------------------------------------------------------------------------
🔄 Starting batch analysis...
⏳ Processing: Discovery → Parse → IR → SQL → Classification...
✅ Analysis complete
   Files processed: 1
   Processing time: 85.2s

================================================================================
  ANALYSIS RESULTS
================================================================================
Found 1 program(s)

--------------------------------------------------------------------------------
📋 DISCOUNT-FINAL
--------------------------------------------------------------------------------
Classification:
  • Execution Environment: Batch
  • Data Access: DB2
  • Functional Role: Main Programs
  • Programming Model: Legacy/Unstructured COBOL
  • Hybrid: Batch-DB2

SQL Analysis:
  • SQL Statements: 13
  • SQL Types: INSERT, DISCONNECT, INCLUDE, CONNECT, COMMIT
  • Tables Accessed: DAILY_DISCOUNTS, CUSTOMER_MASTER, DAILY_SALES
  ✅ DB2 correctly detected

================================================================================
  PROJECT STATISTICS
================================================================================
Programs:
  • Total Programs: 1
  • Programs with SQL: 1
  • Programs with DB2: 1
  • Programs with VSAM: 0
  • Programs with CICS: 0

SQL Statistics:
  • Total SQL Statements: 13
  • Unique SQL Types: 10
    Types: BEGIN, CLOSE, COMMIT, CONNECT, DECLARE, DELETE, ...
  • Unique Tables: 3
    Tables: CUSTOMER_MASTER, DAILY_DISCOUNTS, DAILY_SALES

Classification Breakdown:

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

📊 Classification Report: output/enhanced_1769922000/analysis/classification_report.json
📁 Full Output: output/enhanced_1769922000

================================================================================
  SUMMARY
================================================================================
Project: enhanced_1769922000
Files Processed: 1
Total Time: 90.5s

✅ ANALYSIS COMPLETE!

All latest improvements applied:
  ✓ Classification integration
  ✓ Enhanced SQL extraction
  ✓ JOIN table detection
  ✓ Comprehensive reporting
```

---

## 🔧 Prerequisites

### 1. Start the Server

**IMPORTANT:** Server must be running and restarted to load latest fixes

```bash
cd backend_engine_cbl_java

# Stop existing server (Ctrl+C)
python main.py
```

### 2. Verify Server

```bash
curl http://localhost:8000/
# Should return: {"message":"COBOL to Java Conversion API"}
```

---

## 🐛 Troubleshooting

### Issue: Server not running

**Error:** `❌ Backend server is not running!`

**Solution:**
```bash
cd backend_engine_cbl_java
python main.py
```

### Issue: No COBOL files found

**Error:** `❌ No COBOL files found`

**Solution:** Check folder path contains `.cbl`, `.cob`, or `.cobol` files

### Issue: Old results (missing improvements)

**Problem:** Not seeing 3 tables or DB2 detection

**Solution:** Restart server to load latest fixes:
```bash
# Stop server (Ctrl+C)
python main.py
# Run test again
```

---

## 📈 What's New in Enhanced Script

### vs `quick_test_folder.py`:
- ✅ Detailed classification results
- ✅ SQL extraction details
- ✅ Table extraction improvements
- ✅ Comprehensive statistics
- ✅ Classification breakdown

### vs `quick_test_classification.py`:
- ✅ More detailed statistics
- ✅ Project-level aggregation
- ✅ Shows all improvements included
- ✅ Better formatting
- ✅ Classification breakdown by type

---

## 🎓 Tips

1. **Use enhanced script for complete analysis**
   ```bash
   python quick_test_folder_enhanced.py <folder>
   ```

2. **Check specific classification**
   ```bash
   python quick_test_classification.py <folder>
   ```

3. **Quick basic test**
   ```bash
   python quick_test_folder.py <folder>
   ```

4. **Always restart server after code changes**
   ```bash
   # Stop (Ctrl+C), then:
   python main.py
   ```

5. **Use descriptive project names**
   ```bash
   python quick_test_folder_enhanced.py <folder> my_descriptive_name
   ```

---

## 📝 Output Files

All scripts create output in: `backend_engine_cbl_java/output/PROJECT_NAME/`

```
output/PROJECT_NAME/
├── sources/                          # Uploaded COBOL files
└── analysis/
    ├── classification_report.json    # Project-level summary
    ├── project_dependency_graph.json # Program relationships
    ├── unified/
    │   ├── unified_architecture.json
    │   └── generation_manifest.json
    └── analysis/
        └── batch_PROGRAM_NAME/
            ├── ast/
            │   └── PROGRAM_ast.json
            ├── ir/
            │   └── IR.json           # Contains classification + SQL metadata
            ├── preprocessed/
            │   └── PROGRAM_preprocessed.cbl
            └── summary/
                └── program_summary.json
```

---

**Last Updated:** February 1, 2026  
**Recommended:** `quick_test_folder_enhanced.py` ⭐  
**Status:** All improvements included
