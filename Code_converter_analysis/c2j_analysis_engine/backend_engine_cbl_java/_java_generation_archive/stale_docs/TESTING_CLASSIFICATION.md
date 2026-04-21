# Testing Classification Integration

## Quick Test Scripts

### 1. Quick Classification Test (Recommended)

Tests classification integration with detailed output:

```bash
cd backend_engine_cbl_java

# Test with Discount sample (has SQL/DB2)
python quick_test_classification.py ../samples_for_testing/Discount

# Test with bank sample
python quick_test_classification.py ../samples_for_testing/bank-main mybank

# Test with your own COBOL folder
python quick_test_classification.py /path/to/cobol/folder myproject
```

**What it checks:**
- ✅ Classification field exists in IR
- ✅ SQL metadata detected
- ✅ DB2 correctly identified in data_access
- ✅ Hybrid types (Batch-DB2, CICS-DB2, etc.)
- ✅ Classification report generated

**Expected output for DISCOUNT-FINAL.cbl:**
```
📋 DISCOUNT-FINAL
   Execution Environment: ['Batch']
   Data Access: ['DB2']                    ← Should show DB2
   Functional Role: Main Programs
   Programming Model: Legacy/Unstructured COBOL
   Hybrid: ['Batch-DB2']                   ← Should show Batch-DB2
   SQL Statements: 13
   SQL Types: CONNECT, SELECT, INSERT, UPDATE, DELETE
   Tables: CUSTOMER_MASTER, DAILY_DISCOUNTS
   ✅ DB2 correctly detected
```

---

### 2. Standard Quick Test

Standard batch analysis test (less detailed):

```bash
cd backend_engine_cbl_java

# Test with any COBOL folder
python quick_test_folder.py ../samples_for_testing/Discount
python quick_test_folder.py ../samples_for_testing/Testing_multiple
```

---

### 3. Manual Re-classification (If Server Not Restarted)

If you ran analysis before restarting the server, manually re-classify:

```bash
cd backend_engine_cbl_java

# Re-classify the latest test project
python test_manual_reclassify.py

# Or re-classify specific project
python -c "
import json
import sys
from pathlib import Path

sys.path.insert(0, '.')
from modules.batch.services.project_classifier import ProjectClassifier

# Update this to your project
project_dir = Path('output/YOUR_PROJECT/analysis/analysis')

classifier = ProjectClassifier()

for ir_path in project_dir.glob('*/ir/IR.json'):
    with open(ir_path, 'r') as f:
        ir_data = json.load(f)
    
    classification = classifier.classify_program(ir_data, None)
    ir_data['classification'] = classification
    
    with open(ir_path, 'w') as f:
        json.dump(ir_data, f, indent=2)
    
    print(f'✅ Updated {ir_path.parent.parent.name}')
"
```

---

### 4. Direct Test (No Server Required)

Test classification logic directly without server:

```bash
cd backend_engine_cbl_java

# Test with existing analysis output
python test_direct_classification.py

# Test batch orchestrator stage directly
python test_batch_reclassification.py
```

---

## Prerequisites

### 1. Start the Server

**IMPORTANT:** Restart the server to load the classification fix:

```bash
cd backend_engine_cbl_java

# Stop existing server (Ctrl+C if running)

# Start server
python main.py
```

The server must be restarted to load the updated code with the classification fix.

### 2. Verify Server is Running

```bash
curl http://localhost:8000/
```

Should return: `{"message":"COBOL to Java Conversion API"}`

---

## Sample Test Data

### Discount Sample (Recommended for Testing)
- **Location:** `samples_for_testing/Discount/DISCOUNT-FINAL.cbl`
- **Contains:** 13 SQL statements (CONNECT, SELECT, INSERT, UPDATE, DELETE)
- **Expected Classification:**
  - Execution Environment: Batch
  - Data Access: DB2
  - Hybrid: Batch-DB2

### Bank Sample
- **Location:** `samples_for_testing/bank-main/`
- **Contains:** Multiple COBOL programs with file I/O

### Testing Multiple
- **Location:** `samples_for_testing/Testing_multiple/`
- **Contains:** Multiple programs with dependencies

---

## Troubleshooting

### Issue: DB2 not detected (data_access is empty)

**Cause:** Server running with old code (before classification fix)

**Solution:**
1. Stop the server (Ctrl+C)
2. Restart: `python main.py`
3. Run test again

**Quick Fix (without restart):**
```bash
python test_manual_reclassify.py
```

### Issue: Classification field missing

**Cause:** Analysis ran before classification integration

**Solution:** Run a new analysis with the updated code

### Issue: Server not running

**Error:** `❌ Backend server is not running!`

**Solution:**
```bash
cd backend_engine_cbl_java
python main.py
```

### Issue: No COBOL files found

**Error:** `❌ No COBOL files found`

**Solution:** Check folder path and ensure it contains `.cbl`, `.cob`, or `.cobol` files

---

## Understanding the Output

### Classification Fields

```json
{
  "classification": {
    "execution_environment": ["Batch"],      // Where it runs
    "data_access": ["DB2"],                  // What databases/files it uses
    "functional_role": "Main Programs",      // What type of program
    "programming_model": "Structured COBOL", // Coding style
    "hybrid": ["Batch-DB2"]                  // Combined classification
  }
}
```

### Execution Environments
- **Batch**: Background processing
- **CICS**: Online transaction processing
- **IMS DC**: IMS transaction processing
- **IMS BMP**: IMS batch message processing

### Data Access Methods
- **DB2**: Relational database (detected via SQL statements)
- **VSAM**: Virtual Storage Access Method (indexed files)
- **QSAM**: Queued Sequential Access Method (sequential files)
- **IMS DB**: IMS database
- **MQ**: Message queuing

### Functional Roles
- **Main Programs**: Entry point programs
- **Subprograms**: Called by other programs
- **Report Programs**: Generate reports
- **Copy Members**: Shared data structures

### Hybrid Types
- **Batch-DB2**: Batch program using DB2
- **CICS-DB2**: CICS program using DB2
- **CICS-VSAM**: CICS program using VSAM
- etc.

---

## Files Created During Test

```
output/
└── YOUR_PROJECT/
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
                │   └── IR.json           # Contains classification
                ├── preprocessed/
                │   └── PROGRAM_preprocessed.cbl
                └── summary/
                    └── program_summary.json
```

---

## Next Steps After Testing

1. ✅ Verify classification works correctly
2. ✅ Check classification report
3. ✅ Review per-program classifications
4. 📝 Update documentation if needed
5. 🚀 Deploy to production

---

## Quick Reference

```bash
# Full classification test
python quick_test_classification.py ../samples_for_testing/Discount

# Standard batch test
python quick_test_folder.py ../samples_for_testing/Discount

# Manual re-classify
python test_manual_reclassify.py

# Direct test (no server)
python test_direct_classification.py
```
