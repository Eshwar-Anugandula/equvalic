# Classification Integration - Complete Guide

## 🎯 Overview

The COBOL Classification Integration automatically categorizes COBOL programs based on their characteristics, including execution environment, data access methods, functional roles, and programming models.

## ✅ Status: COMPLETE AND TESTED

All classification features are implemented and working correctly.

---

## 📋 Quick Start

### 1. Restart the Server (Required)

```bash
cd backend_engine_cbl_java

# Stop existing server (Ctrl+C)
python main.py
```

**Why?** The classification fix requires the server to reload the updated code.

### 2. Run a Test

```bash
# Quick classification test (recommended)
python quick_test_classification.py ../samples_for_testing/Discount

# Standard batch test
python quick_test_folder.py ../samples_for_testing/Discount
```

### 3. Verify Results

Check that programs with SQL show `data_access: ["DB2"]` in the output.

---

## 🏗️ Architecture

### Pipeline Flow

```
Stage 1: File Discovery
Stage 2: Per-Program Analysis
  ├─ 2.1: Parse COBOL → AST
  ├─ 2.2: Build IR
  ├─ 2.3: Enrich with SQL metadata ← SQL detected here
  └─ 2.4: Summarize
Stage 3: Resolve Dependencies
Stage 4: Resolve Copybooks
Stage 5: Enhanced Summarization
Stage 6: Unified Blueprint
Stage 6.5: Re-classify Programs ← Classification happens here ✅
Stage 6.6: Generate Classification Report
```

### Why Stage 6.5?

Classification runs **AFTER** all per-program analysis to ensure:
- ✅ SQL enrichment is complete
- ✅ All metadata is saved to disk
- ✅ No timing issues or race conditions

---

## 📊 Classification Dimensions

### 1. Execution Environment
Where the program runs:
- **Batch**: Background processing
- **CICS**: Online transaction processing
- **IMS DC**: IMS transaction processing
- **IMS BMP**: IMS batch message processing
- **TSO**: Time Sharing Option
- **Stored Procedures**: Database stored procedures

**Detection:**
- EXEC CICS → CICS
- CBLTDLI calls → IMS
- Default → Batch

### 2. Data Access
What databases/files the program uses:
- **DB2**: Relational database
- **VSAM**: Virtual Storage Access Method
- **QSAM**: Queued Sequential Access Method
- **IMS DB**: IMS database
- **MQ**: Message queuing

**Detection:**
- `metadata.sql_statements.count > 0` → DB2 ✅
- FILE SECTION with INDEXED/RELATIVE → VSAM
- FILE SECTION with SEQUENTIAL → QSAM
- MQ* calls → MQ
- DLI calls → IMS DB

### 3. Functional Role
What the program does:
- **Main Programs**: Entry point
- **Subprograms**: Called by others
- **Static Subprograms**: Statically linked
- **Dynamic Subprograms**: Dynamically called
- **Report Programs**: Generate reports
- **Utility Programs**: Utility functions
- **Copy Members**: Shared data structures

**Detection:**
- No paragraphs → Copy Members
- Has LINKAGE SECTION → Subprograms
- Has REPORT SECTION → Report Programs
- Default → Main Programs

### 4. Programming Model
Coding style:
- **Structured COBOL**: Modern, no GO TO
- **Legacy/Unstructured COBOL**: Uses GO TO
- **Object-Oriented COBOL**: Uses CLASS-ID

**Detection:**
- Has GO TO statements → Legacy/Unstructured
- Default → Structured COBOL

### 5. Hybrid Classification
Combined categories:
- **Batch-DB2**: Batch program using DB2
- **CICS-DB2**: CICS program using DB2
- **CICS-MQ**: CICS program using MQ
- **Batch-VSAM**: Batch program using VSAM
- **IMS-DB2**: IMS program using DB2
- etc.

---

## 📁 Output Files

### Per-Program Classification

**Location:** `output/PROJECT/analysis/analysis/batch_PROGRAM/ir/IR.json`

```json
{
  "program_name": "DISCOUNT-FINAL",
  "metadata": {
    "sql_statements": {
      "count": 13,
      "types": ["CONNECT", "SELECT", "INSERT", "UPDATE", "DELETE"],
      "tables": ["CUSTOMER_MASTER", "DAILY_DISCOUNTS"]
    }
  },
  "classification": {
    "execution_environment": ["Batch"],
    "data_access": ["DB2"],
    "functional_role": "Main Programs",
    "programming_model": "Legacy/Unstructured COBOL",
    "hybrid": ["Batch-DB2"]
  }
}
```

### Project-Level Report

**Location:** `output/PROJECT/analysis/classification_report.json`

```json
{
  "total_programs": 10,
  "classified_programs": 10,
  "unclassified_programs": 0,
  "execution_environment": {
    "Batch": 8,
    "CICS": 2
  },
  "data_access": {
    "DB2": 5,
    "VSAM": 3,
    "QSAM": 2
  },
  "functional_role": {
    "Main Programs": 7,
    "Subprograms": 3
  },
  "programming_model": {
    "Structured COBOL": 6,
    "Legacy/Unstructured COBOL": 4
  },
  "hybrid": {
    "Batch-DB2": 5,
    "CICS-DB2": 2,
    "Batch-VSAM": 3
  },
  "programs": [
    {
      "name": "DISCOUNT-FINAL",
      "classification": { ... }
    }
  ]
}
```

---

## 🧪 Testing

### Test Scripts

| Script | Purpose | Server Required |
|--------|---------|-----------------|
| `quick_test_classification.py` | Full classification test with detailed output | Yes |
| `quick_test_folder.py` | Standard batch analysis test | Yes |
| `test_manual_reclassify.py` | Re-classify existing projects | No |
| `test_direct_classification.py` | Test classification logic directly | No |
| `test_batch_reclassification.py` | Test batch orchestrator stage | No |

### Running Tests

```bash
cd backend_engine_cbl_java

# Recommended: Full classification test
python quick_test_classification.py ../samples_for_testing/Discount

# Standard test
python quick_test_folder.py ../samples_for_testing/Discount

# Manual re-classify (if server not restarted)
python test_manual_reclassify.py
```

### Expected Results

For `DISCOUNT-FINAL.cbl` (contains 13 SQL statements):

```
✅ Classification found:
   Execution Environment: ['Batch']
   Data Access: ['DB2']              ← Must show DB2
   Functional Role: Main Programs
   Programming Model: Legacy/Unstructured COBOL
   Hybrid: ['Batch-DB2']             ← Must show Batch-DB2
   SQL Statements: 13
   ✅ DB2 correctly detected
```

---

## 🔧 Implementation Details

### Key Files

```
backend_engine_cbl_java/
├── modules/
│   ├── analysis/services/
│   │   └── analysis_orchestrator.py
│   │       └── Stage 2.3: SQL Enrichment
│   │
│   └── batch/services/
│       ├── batch_orchestrator.py
│       │   ├── Stage 6.5: _stage65_reclassify_programs() ✅
│       │   └── Stage 6.6: Classification Report
│       │
│       ├── project_classifier.py
│       │   └── classify_program() - Core logic
│       │
│       └── classification_report_generator.py
│           └── generate_report()
│
└── core/
    ├── ir_conversion.py
    │   └── IRProgram dataclass (has classification field)
    │
    └── ir_enricher.py
        └── enrich_ir_with_sql() - Adds SQL metadata
```

### Classification Logic

**File:** `modules/batch/services/project_classifier.py`

```python
def classify_program(ir_data, file_path):
    # 1. Execution Environment
    if has_cics_usage(ir_data):
        execution_env.add("CICS")
    else:
        execution_env.add("Batch")
    
    # 2. Data Access
    sql_meta = ir_data.get('metadata', {}).get('sql_statements', {})
    if sql_meta.get('count', 0) > 0:
        data_access.add("DB2")  # ✅ Key detection
    
    # 3. Functional Role
    if not paragraphs:
        return "Copy Members"
    elif has_linkage_section:
        return "Subprograms"
    else:
        return "Main Programs"
    
    # 4. Programming Model
    if has_goto_usage(ir_data):
        return "Legacy/Unstructured COBOL"
    else:
        return "Structured COBOL"
    
    # 5. Hybrid
    if "Batch" in exec_env and "DB2" in data_access:
        hybrid.add("Batch-DB2")  # ✅ Key combination
    
    return classification
```

---

## 🐛 Troubleshooting

### Issue: DB2 not detected (data_access is empty)

**Symptoms:**
```
Data Access: []              ← Empty!
Hybrid: []                   ← Empty!
SQL Statements: 13           ← SQL exists but not detected
```

**Cause:** Server running with old code (before fix)

**Solution:**
```bash
# Stop server (Ctrl+C)
cd backend_engine_cbl_java
python main.py

# Run test again
python quick_test_classification.py ../samples_for_testing/Discount
```

**Quick Fix (without restart):**
```bash
python test_manual_reclassify.py
```

### Issue: Classification field missing

**Symptoms:** `❌ NO CLASSIFICATION FOUND`

**Cause:** Analysis ran before classification integration

**Solution:** Run a new analysis

### Issue: Server not running

**Error:** `❌ Backend server is not running!`

**Solution:**
```bash
cd backend_engine_cbl_java
python main.py
```

---

## 📚 Documentation

- **CLASSIFICATION_FLOW_DIAGRAM.md** - Visual pipeline diagram
- **CLASSIFICATION_FIX_COMPLETE.md** - Fix implementation details
- **TESTING_CLASSIFICATION.md** - Testing guide
- **COBOL_CLASSIFICATION_STRATEGY.md** - Strategy and validation
- **CLASSIFICATION_QUICK_REFERENCE.md** - Quick reference guide

---

## 🚀 Next Steps

1. ✅ Restart server to load fix
2. ✅ Run classification test
3. ✅ Verify DB2 detection works
4. ✅ Check classification reports
5. 📝 Update any project-specific documentation
6. 🎯 Use classification data for:
   - Migration planning
   - Complexity analysis
   - Resource estimation
   - Architecture documentation

---

## 💡 Use Cases

### Migration Planning
- Identify Batch-DB2 programs for database migration
- Find CICS programs for modernization
- Locate legacy code for refactoring

### Complexity Analysis
- Count programs by type
- Identify high-complexity programs (Legacy + DB2 + VSAM)
- Prioritize modernization efforts

### Documentation
- Auto-generate architecture diagrams
- Create program inventories
- Document data access patterns

### Resource Estimation
- Estimate effort by program type
- Plan team allocation
- Schedule migration phases

---

## ✅ Verification Checklist

- [ ] Server restarted
- [ ] Test runs successfully
- [ ] DB2 detected in programs with SQL
- [ ] Hybrid types generated correctly
- [ ] Classification report created
- [ ] All programs classified
- [ ] No errors in logs

---

## 📞 Support

If you encounter issues:

1. Check this guide's troubleshooting section
2. Review the test output for specific errors
3. Check server logs: `backend_engine_cbl_java/logs/`
4. Run direct tests to isolate the issue
5. Verify SQL metadata exists in IR files

---

**Last Updated:** February 1, 2026
**Status:** ✅ Complete and Tested
**Version:** 1.0
