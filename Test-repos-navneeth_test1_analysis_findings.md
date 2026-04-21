# Analysis Artifact Validation Report: Test-repos-navneeth/test1

**Input:** `samples_for_testing/Test-repos-navneeth/test1/`  
**Output:** `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/output/test1/`  
**COBOL Files:** DATECALC.cbl, DATEDAYS.cbl  
**Date:** 2026-03-21  
**Post-fix validation:** Minor gaps (java_name, subroutine classification) addressed

---

## 1. Executive Summary

| Artifact | DATECALC.cbl | DATEDAYS.cbl | Overall |
|----------|:------------:|:------------:|:-------:|
| IR | 10/10 | 10/10 | 10/10 |
| Enriched Manifest | 9/10 | 9/10 | 9/10 |
| Blueprint | 9/10 | 9/10 | 9/10 |
| Variable Registry | 10/10 | 10/10 | 10/10 |
| Project Dependency Graph | — | — | 10/10 |
| Program Summaries | 9/10 | 9/10 | 9/10 |

**Overall alignment:** Excellent. All artifacts are generated and aligned with the COBOL source. Previous minor gaps (LS-DAYS-DIFF java_name, DATECALC classification) are resolved.

---

## 2. Per-File Artifact Ratings

### 2.1 DATECALC.cbl

| Artifact | Score | Notes |
|----------|:-----:|-------|
| **IR** | 10/10 | All 4 records captured. Linkage section tagged (`metadata.section: "LINKAGE"`). LS-DAYS-DIFF 01-level has `java_name: "lsDaysDiff"` ✓. Entry point CALC-DAYS. Procedure interface present. No null fields. |
| **Enriched Manifest** | 9/10 | Classes mapped from all records. LsDaysDiff with lsDaysDiff field. Procedure interface in call contracts. Traceability intact. |
| **Blueprint** | 9/10 | LsDaysDiff entity with field LS-DAYS-DIFF (mapped_from_ir_field). No null fields. DatecalcService with calcDays. |
| **Variable Registry** | 10/10 | All 9 fields present. LS-DAYS-DIFF: java_type int, cobol_type INTEGER. Correct. |
| **Program Summary** | 9/10 | Overview, data_structures, control_flow (entry_point: CALC-DAYS), dependencies accurate. 4 records, 9 fields, 4 statements. |

### 2.2 DATEDAYS.cbl

| Artifact | Score | Notes |
|----------|:-----:|-------|
| **IR** | 10/10 | All 3 records captured. DAYS-DIFFERENCE and DISPLAY-DAYS present. Entry point MAIN-LOGIC. DISPLAY-DAYS (PIC -(7)9) typed as STRING. CALL to DATECALC with USING params captured. |
| **Enriched Manifest** | 9/10 | WorkFields with daysDifference and displayDays. displayDays type String (edited PIC). MAIN-LOGIC paragraph mapping. |
| **Blueprint** | 9/10 | WorkFields with DAYS-DIFFERENCE (INTEGER) and DISPLAY-DAYS (STRING). mapped_from_paragraph: MAIN-LOGIC. No null fields. |
| **Variable Registry** | 10/10 | DISPLAY-DAYS: java_type String, cobol_type STRING, pic: - ( 7 ) 9. Correct for edited PIC. |
| **Program Summary** | 9/10 | Overview, 3 records, 8 fields, 11 statements. entry_point: MAIN-LOGIC. Calls DATECALC. DISPLAY-DAYS type STRING. |

---

## 3. Project-Level Artifacts

### 3.1 Project Dependency Graph

| Criterion | Status | Details |
|-----------|--------|---------|
| **conversion_order** | ✅ PASS | `["DATECALC", "DATEDAYS"]` — correct |
| **CALL edge** | ✅ PASS | DATEDAYS → DATECALC |
| **call_linkage_matching** | ✅ PASS | validation_passed: true, matched: true |
| **Parameter warnings** | ✅ PASS | Name mismatches as warnings; BY REFERENCE allows |
| **DATEDAYS classification** | ✅ PASS | functional_role: "Main Programs" |
| **DATECALC classification** | ✅ PASS | functional_role: "Subprograms" (fix applied) |
| **project_summary** | ✅ PASS | functional_role_types: ["Main Programs", "Subprograms"] |

**Score:** 10/10

---

## 4. Alignment Checks

### 4.1 IR ↔ COBOL Source

| COBOL Construct | DATECALC | DATEDAYS |
|-----------------|----------|----------|
| WORKING-STORAGE records | ✅ WORK-FIELDS | ✅ INPUT-DATE, CURRENT-DATE-DATA, WORK-FIELDS |
| LINKAGE records | ✅ LS-INPUT-DATE, LS-CURRENT-DATE, LS-DAYS-DIFF | N/A |
| 01-level elementary (LS-DAYS-DIFF PIC S9(8)) | ✅ Record + field with name + java_name | N/A |
| Edited PIC (DISPLAY-DAYS PIC -(7)9) | N/A | ✅ STRING type |
| Entry paragraph | ✅ CALC-DAYS | ✅ MAIN-LOGIC |
| PROCEDURE DIVISION USING | ✅ 3 params captured | N/A |
| CALL USING | N/A | ✅ INPUT-DATE, CURRENT-DATE-DATA, DAYS-DIFFERENCE |

### 4.2 IR ↔ Blueprint / Variable Registry

| Field | IR | Blueprint | Variable Registry |
|-------|----|-----------|-------------------|
| LS-DAYS-DIFF | name, java_name: lsDaysDiff, type: INTEGER | LsDaysDiff.lsDaysDiff | java_type: int |
| DISPLAY-DAYS | type: STRING, PIC -(7)9 | displayDays, type: String | java_type: String |

### 4.3 Cross-Program Consistency

- **Call linkage:** DATEDAYS CALL USING ↔ DATECALC PROCEDURE DIVISION USING — structure aligned; BY REFERENCE allows different names.
- **Shared data structures:** INPUT-DATE ↔ LS-INPUT-DATE, CURRENT-DATE-DATA ↔ LS-CURRENT-DATE, DAYS-DIFFERENCE ↔ LS-DAYS-DIFF — layouts aligned.

---

## 5. Findings Summary

### 5.1 Strengths

1. **Conversion order** — DATECALC before DATEDAYS ✓
2. **Entry points** — CALC-DAYS (DATECALC), MAIN-LOGIC (DATEDAYS) ✓
3. **Edited PIC** — DISPLAY-DAYS (PIC -(7)9) → String ✓
4. **01-level elementary** — LS-DAYS-DIFF has field name and java_name in IR ✓
5. **Subroutine classification** — DATECALC has functional_role: "Subprograms" in graph ✓
6. **Call linkage** — Validation PASS; name mismatches as warnings only ✓
7. **Traceability** — mapped_from, mapped_from_field, mapped_from_paragraph present ✓

### 5.2 Minor Observations (Non-blocking)

1. **Blueprint/Enriched Manifest** — Some entities use BigDecimal for numeric fields where IR/variable_registry use int; acceptable for generation flexibility.
2. **Program summaries** — Purpose field ("Interactive/utility") is generic; could be refined with LLM or rule enhancements.

---

## 6. Artifact Generation Summary

| Artifact | Location | Generated | Notes |
|----------|----------|------------|-------|
| IR | `analysis/batch_*/ir/IR.json` | ✅ | Per-program; java_name populated for all fields |
| Enriched Manifest | `unified/enriched_manifest.json` | ✅ | Merged |
| Blueprint | `unified/blueprint.json`, `batch_*/summary/blueprint.json` | ✅ | Per-program + unified |
| Variable Registry | `unified/variable_registry.json` | ✅ | Per-program + flat |
| Project Dependency Graph | `analysis/project_dependency_graph.json` | ✅ | All nodes classified |
| Program Summaries | `batch_*/summary/*_program_summary.json` | ✅ | Per-program |

---

## 7. Conclusion

The analysis engine produces well-aligned artifacts for the test1 COBOL codebase. All six artifact types are generated and consistent with the source. The minor gaps identified in the prior validation (LS-DAYS-DIFF java_name, DATECALC classification) have been resolved.

**Overall rating: 9.5/10** — Production-ready. Artifacts are complete, aligned, and suitable for downstream conversion.
