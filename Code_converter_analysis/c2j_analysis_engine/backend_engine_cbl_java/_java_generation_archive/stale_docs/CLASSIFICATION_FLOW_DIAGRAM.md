# Classification Flow Diagram

## Complete Pipeline with Classification Integration

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         COBOL ANALYSIS PIPELINE                              │
│                    (batch_orchestrator.py - analyze_repository)              │
└─────────────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────────────┐
│ STAGE 1: File Discovery & Classification                                    │
│ ├─ Scan source directory                                                    │
│ ├─ Identify COBOL programs (.cbl, .cob, .cobol)                            │
│ └─ Identify copybooks (.cpy, .copy)                                        │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ STAGE 2: Parallel AST/IR Generation (Per-Program Analysis)                  │
│ ┌─────────────────────────────────────────────────────────────────────────┐ │
│ │ FOR EACH COBOL PROGRAM (analysis_orchestrator.py - analyze_cobol)      │ │
│ │                                                                         │ │
│ │  ┌──────────────────────────────────────────────────────────────────┐  │ │
│ │  │ Stage 2.1: Parse COBOL → AST                                     │  │ │
│ │  │ ├─ Preprocess COBOL (handle COPY statements)                     │  │ │
│ │  │ ├─ Parse with ANTLR ProLeap parser                               │  │ │
│ │  │ └─ Generate AST JSON                                             │  │ │
│ │  └──────────────────────────────────────────────────────────────────┘  │ │
│ │                              │                                          │ │
│ │                              ▼                                          │ │
│ │  ┌──────────────────────────────────────────────────────────────────┐  │ │
│ │  │ Stage 2.2: Build IR from AST                                     │  │ │
│ │  │ ├─ Extract data model (records, fields)                          │  │ │
│ │  │ ├─ Extract control flow (paragraphs, statements)                 │  │ │
│ │  │ ├─ Extract I/O operations                                        │  │ │
│ │  │ └─ Generate IR.json + dependency_graph.json                      │  │ │
│ │  └──────────────────────────────────────────────────────────────────┘  │ │
│ │                              │                                          │ │
│ │                              ▼                                          │ │
│ │  ┌──────────────────────────────────────────────────────────────────┐  │ │
│ │  │ Stage 2.3: Enrich IR with SQL Metadata                           │  │ │
│ │  │ (ir_enricher.py - enrich_ir_with_sql)                            │  │ │
│ │  │ ├─ Extract SQL statements from preprocessed COBOL                │  │ │
│ │  │ ├─ Parse SQL (SELECT, INSERT, UPDATE, DELETE, etc.)              │  │ │
│ │  │ ├─ Extract tables, columns, host variables                       │  │ │
│ │  │ ├─ Add SQL metadata to IR.json                                   │  │ │
│ │  │ └─ Save enriched IR.json to disk                                 │  │ │
│ │  │                                                                   │  │ │
│ │  │ OUTPUT: IR.json with metadata.sql_statements:                    │  │ │
│ │  │   {                                                               │  │ │
│ │  │     "count": 13,                                                  │  │ │
│ │  │     "types": ["SELECT", "INSERT", "UPDATE", ...],                │  │ │
│ │  │     "tables": ["CUSTOMER_MASTER", "DAILY_DISCOUNTS"]             │  │ │
│ │  │   }                                                               │  │ │
│ │  └──────────────────────────────────────────────────────────────────┘  │ │
│ │                              │                                          │ │
│ │                              ▼                                          │ │
│ │  ┌──────────────────────────────────────────────────────────────────┐  │ │
│ │  │ Stage 2.4: Summarize Program                                     │  │ │
│ │  │ ├─ Generate program summary                                      │  │ │
│ │  │ └─ Create documentation                                          │  │ │
│ │  └──────────────────────────────────────────────────────────────────┘  │ │
│ │                                                                         │ │
│ │  ⚠️  Stage 2.6: Classification (DISABLED - moved to Stage 6.5)         │ │
│ │     Previously ran here but had timing issues with SQL metadata        │ │
│ └─────────────────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ STAGE 3: Resolve Dependencies                                               │
│ ├─ Build cross-program dependency graph                                    │
│ ├─ Identify CALL relationships                                             │
│ └─ Generate project_dependency_graph.json                                  │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ STAGE 4: Resolve Copybooks                                                  │
│ ├─ Map copybook usage                                                      │
│ └─ Track shared data structures                                            │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ STAGE 5: Enhanced Summarization                                             │
│ ├─ Generate enhanced program summaries                                     │
│ └─ Create blueprints for each program                                      │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ STAGE 6: Unified Blueprint Generation                                       │
│ ├─ Merge all program blueprints                                            │
│ ├─ Generate unified architecture                                           │
│ └─ Create generation manifest                                              │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ ✅ STAGE 6.5: Re-classify Programs (NEW - FIX LOCATION)                     │
│ (batch_orchestrator.py - _stage65_reclassify_programs)                     │
│                                                                              │
│ ┌──────────────────────────────────────────────────────────────────────┐   │
│ │ FOR EACH PROGRAM:                                                    │   │
│ │                                                                       │   │
│ │  1. Load IR.json from disk (SQL enrichment is COMPLETE by now)      │   │
│ │     ├─ IR contains metadata.sql_statements with full SQL info       │   │
│ │     └─ All analysis stages finished                                 │   │
│ │                                                                       │   │
│ │  2. Run ProjectClassifier.classify_program(ir_data)                 │   │
│ │     (project_classifier.py)                                          │   │
│ │                                                                       │   │
│ │     ┌────────────────────────────────────────────────────────────┐  │   │
│ │     │ Classification Logic:                                       │  │   │
│ │     │                                                             │  │   │
│ │     │ A. Execution Environment Detection:                        │  │   │
│ │     │    ├─ Check for EXEC CICS → CICS                           │  │   │
│ │     │    ├─ Check for CBLTDLI calls → IMS                        │  │   │
│ │     │    └─ Default → Batch                                      │  │   │
│ │     │                                                             │  │   │
│ │     │ B. Data Access Detection:                                  │  │   │
│ │     │    ├─ Check metadata.sql_statements.count > 0 → DB2 ✅     │  │   │
│ │     │    ├─ Check for MQ calls → MQ                              │  │   │
│ │     │    ├─ Check FILE SECTION organization:                     │  │   │
│ │     │    │  ├─ INDEXED/RELATIVE → VSAM                           │  │   │
│ │     │    │  └─ SEQUENTIAL → QSAM                                 │  │   │
│ │     │    └─ Check for DLI calls → IMS DB                         │  │   │
│ │     │                                                             │  │   │
│ │     │ C. Functional Role Detection:                              │  │   │
│ │     │    ├─ No paragraphs → Copy Members                         │  │   │
│ │     │    ├─ Has LINKAGE SECTION → Subprograms                    │  │   │
│ │     │    ├─ Has REPORT SECTION → Report Programs                 │  │   │
│ │     │    └─ Default → Main Programs                              │  │   │
│ │     │                                                             │  │   │
│ │     │ D. Programming Model Detection:                            │  │   │
│ │     │    ├─ Has GO TO statements → Legacy/Unstructured           │  │   │
│ │     │    └─ No GO TO → Structured COBOL                          │  │   │
│ │     │                                                             │  │   │
│ │     │ E. Hybrid Classification:                                  │  │   │
│ │     │    ├─ Batch + DB2 → Batch-DB2 ✅                           │  │   │
│ │     │    ├─ CICS + DB2 → CICS-DB2                                │  │   │
│ │     │    ├─ CICS + MQ → CICS-MQ                                  │  │   │
│ │     │    └─ etc.                                                 │  │   │
│ │     └────────────────────────────────────────────────────────────┘  │   │
│ │                                                                       │   │
│ │  3. Update IR.json with classification:                              │   │
│ │     {                                                                 │   │
│ │       "classification": {                                             │   │
│ │         "execution_environment": ["Batch"],                           │   │
│ │         "data_access": ["DB2"],              ← Now populated! ✅      │   │
│ │         "functional_role": "Main Programs",                           │   │
│ │         "programming_model": "Legacy/Unstructured COBOL",             │   │
│ │         "hybrid": ["Batch-DB2"]              ← Now populated! ✅      │   │
│ │       }                                                               │   │
│ │     }                                                                 │   │
│ │                                                                       │   │
│ │  4. Save updated IR.json to disk (with fsync)                        │   │
│ └──────────────────────────────────────────────────────────────────────┘   │
│                                                                              │
│ OUTPUT:                                                                      │
│   ├─ Programs updated: X/X                                                  │
│   ├─ Programs with SQL: X                                                   │
│   └─ Programs with DB2: X                                                   │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ STAGE 6.6: Generate Classification Report                                   │
│ (classification_report_generator.py)                                        │
│                                                                              │
│ ├─ Read all IR.json files                                                  │
│ ├─ Aggregate classification data                                           │
│ ├─ Generate classification_report.json:                                    │
│ │  {                                                                        │
│ │    "total_programs": 10,                                                 │
│ │    "classified_programs": 10,                                            │
│ │    "execution_environment": {                                            │
│ │      "Batch": 8,                                                         │
│ │      "CICS": 2                                                           │
│ │    },                                                                    │
│ │    "data_access": {                                                      │
│ │      "DB2": 5,                                                           │
│ │      "VSAM": 3,                                                          │
│ │      "QSAM": 2                                                           │
│ │    },                                                                    │
│ │    "hybrid": {                                                           │
│ │      "Batch-DB2": 5,                                                     │
│ │      "CICS-DB2": 2,                                                      │
│ │      "Batch-VSAM": 3                                                     │
│ │    }                                                                     │
│ │  }                                                                        │
│ └─ Save to output/PROJECT/analysis/classification_report.json              │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
                          ✅ ANALYSIS COMPLETE


═══════════════════════════════════════════════════════════════════════════════
                              KEY POINTS
═══════════════════════════════════════════════════════════════════════════════

1. ⏱️  TIMING: Classification runs in Stage 6.5 AFTER all per-program analysis
   - SQL enrichment (Stage 2.3) completes for ALL programs first
   - IR files are saved to disk with complete SQL metadata
   - Classification loads fresh IR data from disk

2. 📍 LOCATION: batch_orchestrator.py (lines 164-186, 449-535)
   - Method: _stage65_reclassify_programs()
   - Called after Stage 6 (Unified Blueprint Generation)
   - Before Stage 6.6 (Classification Report)

3. 🔄 DATA FLOW:
   Stage 2.3 (SQL Enrichment) → Disk → Stage 6.5 (Classification) → Disk
   
   This ensures no timing issues or race conditions

4. ✅ WHAT GETS CLASSIFIED:
   - Execution Environment (CICS, Batch, IMS, etc.)
   - Data Access (DB2, VSAM, QSAM, IMS DB, MQ)
   - Functional Role (Main, Subprogram, Report, etc.)
   - Programming Model (Structured vs Legacy)
   - Hybrid Types (Batch-DB2, CICS-DB2, etc.)

5. 📊 OUTPUT LOCATIONS:
   - Per-program: output/PROJECT/analysis/analysis/batch_PROGRAM/ir/IR.json
     └─ Contains "classification" field
   - Project-level: output/PROJECT/analysis/classification_report.json
     └─ Aggregated statistics

═══════════════════════════════════════════════════════════════════════════════
```

## File Locations

### Classification Implementation Files:

```
backend_engine_cbl_java/
├── modules/
│   ├── analysis/
│   │   └── services/
│   │       └── analysis_orchestrator.py
│   │           └── Stage 2.3: SQL Enrichment (enrich_ir_with_sql)
│   │           └── Stage 2.6: DISABLED (moved to batch orchestrator)
│   │
│   └── batch/
│       └── services/
│           ├── batch_orchestrator.py
│           │   ├── analyze_repository() - Main pipeline
│           │   ├── Stage 6.5: _stage65_reclassify_programs() ✅ NEW
│           │   └── Stage 6.6: Classification Report Generation
│           │
│           ├── project_classifier.py
│           │   └── ProjectClassifier.classify_program() - Core logic
│           │
│           └── classification_report_generator.py
│               └── ClassificationReportGenerator.generate_report()
│
└── core/
    └── ir_enricher.py
        └── IREnricher.enrich_ir_with_sql() - Adds SQL metadata
```

## Example: DISCOUNT-FINAL.cbl Classification Flow

```
Input: DISCOUNT-FINAL.cbl (contains 13 SQL statements)

Stage 2.3 (SQL Enrichment):
  ├─ Extracts: CONNECT, SELECT, INSERT, UPDATE, DELETE, COMMIT, etc.
  ├─ Identifies tables: CUSTOMER_MASTER, DAILY_DISCOUNTS
  └─ Saves to IR.json: metadata.sql_statements.count = 13

Stage 6.5 (Re-classification):
  ├─ Loads IR.json from disk
  ├─ Detects: metadata.sql_statements.count = 13 > 0
  ├─ Classifies: data_access = ["DB2"]
  ├─ Combines: Batch + DB2 = hybrid = ["Batch-DB2"]
  └─ Saves updated IR.json

Output IR.json:
  {
    "program_name": "DISCOUNT-FINAL",
    "metadata": {
      "sql_statements": {
        "count": 13,
        "types": ["CONNECT", "SELECT", "INSERT", ...],
        "tables": ["CUSTOMER_MASTER", "DAILY_DISCOUNTS"]
      }
    },
    "classification": {
      "execution_environment": ["Batch"],
      "data_access": ["DB2"],                    ✅
      "functional_role": "Main Programs",
      "programming_model": "Legacy/Unstructured COBOL",
      "hybrid": ["Batch-DB2"]                    ✅
    }
  }
```

## Why Stage 6.5 Works (vs Stage 2.6)

| Aspect | Stage 2.6 (OLD - BROKEN) | Stage 6.5 (NEW - FIXED) |
|--------|--------------------------|-------------------------|
| **When** | During per-program analysis | After ALL programs analyzed |
| **SQL Data** | May not be saved yet | Guaranteed to be saved |
| **Data Source** | In-memory (unreliable) | Disk (reliable) |
| **Timing** | Race condition | No race condition |
| **Result** | data_access = [] ❌ | data_access = ["DB2"] ✅ |

