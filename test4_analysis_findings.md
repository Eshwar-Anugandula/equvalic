# test4 Analysis Findings Report

**Input COBOL Project:** `samples_for_testing/Test-repos-navneeth/test4`  
**Analysis Output:** `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/output/test4`  
**Report Date:** March 21, 2026

---

## 1. Executive Summary

This report compares the input COBOL project (test4) with the application's analysis output to verify alignment, identify mismatches, and evaluate the quality of the analysis process. The test4 project is a small COBOL application with 3 main programs, 1 copybook, 1 BMS map, and supporting files.

---

## 2. Input vs Output Artifact Alignment

### 2.1 Input Project Structure (test4)

| File | Type | Description |
|------|------|-------------|
| ACCTINQ.cbl | COBOL Program | CICS online program with BMS, VSAM file access |
| ACCTINQ-SCREEN.cbl | COBOL Program | GNU COBOL batch program with SCREEN SECTION, indexed file |
| create-test-data.cbl | COBOL Program | Batch utility, sequential indexed file write |
| ACCTFILE.cpy | Copybook | Documentation/reference copybook (no 01-level record) |
| ACCTMAP.bms | BMS Map | BMS map definition (ACCTMAP/ACCTSCR) |
| ACCOUNTS.DAT | Data File | Indexed file data |
| ACCTINQ-SCREEN | Binary | Compiled executable (GNU COBOL) |
| create-test-data | Binary | Compiled executable (GNU COBOL) |
| run-demo.sh | Script | Shell script |
| README.md | Doc | Documentation |
| README-GNUCOBOL.md | Doc | GNU COBOL notes |

### 2.2 Analysis Output - What Was Identified

| Artifact | Identified | Output Location | Status |
|----------|------------|-----------------|--------|
| ACCTINQ.cbl | ✅ Yes | batch_ACCTINQ/ | Analyzed |
| ACCTINQ-SCREEN.cbl | ✅ Yes | batch_ACCTINQ-SCREEN/ | Analyzed |
| create-test-data.cbl | ✅ Yes | batch_create-test-data/ | Analyzed |
| ACCTFILE.cpy | ⚠️ Partial | batch_ACCTFILE/ | Skipped (inconsistent reasons) |
| ACCTMAP.bms | ✅ Yes | unified/bms_maps.json, bms_program_linkage.json | Parsed |
| ACCOUNTS.DAT | ✅ Yes | sources/test4/ | Copied (not analyzed) |
| Binaries (.cbl executables) | N/A | Not applicable | Correctly ignored |

### 2.3 Alignment Verdict

**Overall alignment: GOOD** — All 3 COBOL programs and the BMS map were correctly identified and analyzed. The copybook was processed but skipped with inconsistent messaging.

---

## 3. Detailed Findings

### 3.1 ✅ Correctly Identified

1. **All 3 COBOL programs** — ACCTINQ, ACCTINQ-SCREEN, create-test-data are present in analysis_cache.json and have full analysis artifacts (AST, IR, dependency graphs, summaries).

2. **BMS map (ACCTMAP.bms)** — Correctly parsed; ACCTSCR map with fields ACCTNOI, ACCTNAMEO, ACCTTYPEO, BALANCEO, STATUSO identified.

3. **BMS–Program linkage** — ACCTMAP/ACCTSCR correctly linked to ACCTINQ (the only program that uses COPY ACCTMAP).

4. **ACCTINQ-SCREEN and create-test-data** — Correctly classified as Batch programs with file I/O; data structures and control flow accurately captured.

5. **create-test-data** — Correctly identified as Structured COBOL; file operations (WRITE, OPEN, CLOSE) captured.

### 3.2 ❌ Misclassifications & Errors

#### 3.2.1 ACCTINQ: CICS vs Batch (Critical)

- **Actual:** ACCTINQ is a **CICS online program** (EXEC CICS RETURN, SEND, RECEIVE, READ).
- **Classification Report:** Lists ACCTINQ under "Batch" and "Batch-DB2".
- **Project Dependency Graph:** All 3 programs classified as "Batch".
- **Project DNA:** Correctly shows `cics: 1` and ACCTINQ as `execution_env: "ONLINE_CICS"` in complexity_analysis.
- **Impact:** Inconsistent classification across outputs; downstream conversion may treat ACCTINQ as batch instead of CICS.

#### 3.2.2 ACCTINQ: DB2 vs VSAM (Critical)

- **Actual:** ACCTINQ uses `EXEC CICS READ FILE('ACCTFILE')` — **VSAM file access**, not DB2.
- **Classification Report:** ACCTINQ listed under `programs_by_data_access: DB2`.
- **Program Summary:** States "7 SQL statement(s)" and "Embedded SQL: CICS_READ, CICS_RETURN...".
- **Impact:** CICS commands are misclassified as SQL; data access type is wrong. Conversion would target DB2/JPA instead of file-based access.

#### 3.2.3 BMS Field Coverage

- **ACCTMAP.bms** defines field **ERRMSGO** (line 71).
- **bms_maps.json** lists only: ACCTNOI, ACCTNAMEO, ACCTTYPEO, BALANCEO, STATUSO.
- **Missing:** ERRMSGO is not in the map fields list.

#### 3.2.4 CICS Resources Empty

- **cics_resources.json** is empty: `{"transactions": [], "programs": [], "mapsets": [], "files": [], "db2_entries": []}`.
- **Expected:** Transaction `ACCT`, file `ACCTFILE`, mapset `ACCTMAP`, program `ACCTINQ` should be extracted from EXEC CICS statements.

### 3.3 ⚠️ Inconsistencies

#### 3.3.1 ACCTFILE.cpy Skip Reasons

- **classification_report.json:** `"reason": "not_mainframe_source"`, `"message": "ACCTFILE.cpy has a .cpy extension but does not contain valid copybook source code"`.
- **test4_program_summary.json (batch_ACCTFILE):** `"skip_reason": "empty_file"`, `"message": "ACCTFILE.cpy is an empty or placeholder copybook file containing no source code."`
- **Reality:** ACCTFILE.cpy contains documentation and record layout comments but no 01-level data definition. It is a reference copybook; neither classification is fully accurate.

#### 3.3.2 Entry Point Naming

- **ACCTINQ_program_summary.json:** `"entry_point": "MAIN"` — ACCTINQ has no paragraph named MAIN; entry is `0000-MAIN-PROCESS`.
- **ACCTINQ-SCREEN_program_summary.json:** Same issue — entry is `0000-MAIN-PROCESS`, not MAIN.

#### 3.3.3 CREATE-TEST-DATA Purpose

- **Program summary:** "Interactive/utility" — create-test-data is a **batch data loader**, not interactive.

### 3.4 Minor Observations

1. **project_dna.json** — `data_access_patterns: {"sql_heavy": 0, "file_heavy": 0, "mixed": 0, "none": 3}` — ACCTINQ has CICS file access; "none" is incorrect for at least one program.

2. **Dependency graph edges** — `"edges": []` — No call/linkage edges; acceptable if there are no CALL/LINK statements.

3. **copybook_registry** — Empty in project_dependency_graph; ACCTMAP is used via COPY but may be handled separately as BMS.

---

## 4. Analysis Quality Rating

### Scale: **6.5 / 10**

| Criterion | Score | Notes |
|-----------|-------|-------|
| **Artifact Discovery** | 8/10 | All programs and BMS found; copybook handling inconsistent |
| **Classification Accuracy** | 4/10 | CICS vs Batch and DB2 vs VSAM misclassified for ACCTINQ |
| **Data Structure Extraction** | 8/10 | Records and fields generally correct |
| **Control Flow Analysis** | 7/10 | Paragraphs captured; entry point naming wrong |
| **BMS Parsing** | 7/10 | Map and linkage good; ERRMSGO missing |
| **CICS Resource Extraction** | 2/10 | cics_resources.json empty |
| **Output Consistency** | 5/10 | Conflicting skip reasons and classifications |
| **Documentation Quality** | 7/10 | Summaries useful but contain errors |

---

## 5. Recommended Improvements

### 5.1 High Priority

1. **CICS vs Batch Detection**
   - Detect `EXEC CICS` and classify as CICS, not Batch.
   - Ensure classification_report, project_dependency_graph, and project_dna use the same CICS/Batch classification.

2. **Data Access Classification**
   - Distinguish `EXEC CICS READ FILE()` (VSAM) from `EXEC SQL` (DB2).
   - Do not treat CICS commands as SQL.

3. **CICS Resource Extraction**
   - Populate cics_resources.json from EXEC CICS:
     - Transactions (e.g., TRANSID)
     - Files (e.g., FILE)
     - Maps/Mapsets (e.g., MAP, MAPSET)
     - Programs

4. **BMS Field Completeness**
   - Include all DFHMDF fields (e.g., ERRMSGO) in bms_maps.json.

### 5.2 Medium Priority

5. **Copybook Handling**
   - Support documentation/reference copybooks (comments, layout descriptions).
   - Use a single, consistent skip reason and message across outputs.

6. **Entry Point Resolution**
   - Use PROCEDURE DIVISION entry paragraph (e.g., first paragraph or PROGRAM-ID) instead of assuming "MAIN".

7. **Purpose Classification**
   - Differentiate batch data loaders from interactive/utility programs.

### 5.3 Low Priority

8. **Data Access Patterns**
   - Correctly set file_heavy/sql_heavy/mixed for programs with CICS file or SQL access.

9. **Cross-Output Validation**
   - Add checks so classification_report, project_dna, and project_dependency_graph stay consistent.

---

## 6. Summary Table

| Aspect | Status | Action |
|--------|--------|--------|
| Program discovery | ✅ Complete | None |
| BMS discovery | ✅ Complete | Add ERRMSGO |
| Copybook handling | ⚠️ Inconsistent | Unify skip logic |
| CICS classification | ❌ Wrong | Fix detection |
| DB2 vs VSAM | ❌ Wrong | Fix data access logic |
| CICS resources | ❌ Empty | Implement extraction |
| Entry point | ⚠️ Wrong | Fix resolution |
| Output consistency | ⚠️ Mixed | Add validation |

---

## 7. Conclusion

The analysis pipeline correctly discovers and processes the main COBOL programs and BMS map, and produces useful AST, IR, and summaries. The main gaps are:

- **ACCTINQ** is misclassified as Batch and DB2 when it is CICS with VSAM.
- **CICS resources** are not extracted.
- **CICS commands** are incorrectly treated as SQL.
- **Outputs** are inconsistent (skip reasons, classification).

Addressing the high-priority items (CICS detection, data access classification, CICS resource extraction) would significantly improve accuracy and downstream conversion quality.
