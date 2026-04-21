# Analysis Engine Accuracy Report

**Date:** 2026-03-19  
**Scope:** What the Analysis Engine captures vs. what the Conversion Engine needs  
**Test Repos:** test1 (DATEDAYS/DATECALC), test2 (MAINPROG/BALQUERY), test3 (ORDVAL/ORDINV)

---

## 1. Executive Summary

The Analysis Engine **captures most relationships correctly in the IR**, but several **downstream consumers** (manifest enrichment, batch schedule, wave plan, Conversion Engine loaders) **do not use or propagate** that data. Some artifacts are never populated (JCL→batch_schedule), and the Conversion Engine does not load others (db2_ddl, batch_schedule, cics_resources).

| Category | Captured in IR? | Propagated to manifest/blueprint? | Used by conversion? |
|----------|-----------------|-----------------------------------|---------------------|
| **CALL relationships** | ✅ Yes | ✅ Yes (after Bug 2 fix) | ✅ Yes |
| **File dependencies** | ✅ Yes | ❌ No | ❌ No |
| **File access patterns** | ✅ Yes | ❌ No | ❌ No |
| **JCL / batch order** | ⚠️ JCL parsed | ❌ Not fed to batch_schedule | ❌ No |
| **Entry point** | ⚠️ Always "MAIN" | ✅ Yes | ✅ Yes |
| **DB2/SQL metadata** | ✅ Yes | ⚠️ db2_ddl empty | ❌ Not loaded |
| **Copybook dependencies** | ✅ Yes | ⚠️ Path resolution issues | ⚠️ Partially |

---

## 2. What Is Captured Accurately

### 2.1 IR (Per Program)

| Field | test1 | test2 | test3 | Notes |
|-------|-------|-------|-------|-------|
| `called_programs` | ✅ DATEDAYS→DATECALC | ✅ MAINPROG→BALQUERY | ✅ [] (no CALL) | Extracted from CALL statements |
| `file_dependencies` | ✅ [] | ✅ [] | ✅ ORDER-FILE, VALID-ORDER-FILE, etc. | File names from OPEN/READ/WRITE |
| `file_access_patterns` | N/A | N/A | ✅ OPEN-INPUT, READ, OPEN-OUTPUT, WRITE | Per-file I/O modes |
| `paragraph_dependencies` | ✅ | ✅ | ✅ | PERFORM targets |
| `control_flow.paragraphs` | ✅ | ✅ | ✅ | Statement sequences |
| `metadata.dialects.db2` | N/A | N/A | ✅ SQL, cursors, host vars | When EXEC SQL present |
| `copybook_dependencies` | ✅ | ✅ | ✅ | COPY statements |

### 2.2 Service Dependencies (Manifest)

- **FieldEnrichmentService** (`_enrich_service_dependencies`) populates `class.dependencies` from IR `called_programs`.
- Requires: `source_type == "program"` and `mapped_from` on manifest classes.
- **Working** when blueprint/merger sets these correctly (logs show `DatedaysService dependencies: ['DatecalcService']`).

### 2.3 Project Dependency Graph

- `project_dependency_graph.json`: nodes (programs, copybooks), edges (CALL, USES_COPYBOOK, ORCHESTRATES).
- **Conversion Engine**: loads it but does not use it in main flow (`ANALYSIS_ENGINE_OUTPUT_MAPPING.md`).

---

## 3. Gaps — Not Captured or Not Propagated

### 3.1 batch_schedule Empty (Bug 12)

| Aspect | Status |
|--------|--------|
| **Source** | `batch_schedule_extractor.py` |
| **Uses** | User `batch_schedule.json` or PRCSEQ-style copybooks only |
| **Does NOT use** | JCL files |
| **test3** | Has `EXECUTE.jcl` with STEP010 (ORDVAL), STEP020 (ORDINV) — never parsed |
| **Result** | `sequence: []`, `steps: []` |

**Fix:** Add JCL parser that extracts STEP/PROGRAM from JCL and populates `batch_schedule.sequence` and `batch_schedule.steps`.

---

### 3.2 File Pipeline Not in Wave Plan (Bug 13)

| Aspect | Status |
|--------|--------|
| **IR has** | ORDVAL: `file_access_patterns` → VALID-ORDER-FILE (OPEN-OUTPUT, WRITE) |
| **IR has** | ORDINV: VALID-ORDER-FILE (OPEN-INPUT, READ) |
| **Wave plan** | Uses only `called_programs` |
| **Result** | ORDVAL and ORDINV both in wave_2 with no dependency; correct order is ORDVAL→ORDINV |

**Fix:** Wave planner should add FILE_CONSUMES/FILE_PRODUCES edges from IR `file_dependencies` and `file_access_patterns`; ORDINV depends on ORDVAL.

---

### 3.3 Entry Point Always "MAIN" (Bug 10)

| Aspect | Status |
|--------|--------|
| **DATECALC** | PROCEDURE DIVISION starts with CALC-DAYS; IR has `entry_point: "MAIN"` |
| **Logic** | IR builder uses first paragraph or "MAIN" — COBOL section/paragraph naming varies |
| **Impact** | Conversion engine uses first paragraph for `execute()` anyway; output often correct |

**Fix:** Use first executable paragraph from PROCEDURE DIVISION as entry_point when no explicit ENTRY.

---

### 3.4 Copybooks BLOCKED (Bug 14)

| Aspect | Status |
|--------|--------|
| **Cause** | PathResolver expects `batch_ORDSTRUC`-style paths for programs; copybooks are not programs |
| **Result** | Copybooks (ORDSTRUC, INVSTRUC, SQLCODES) marked BLOCKED |

**Fix:** Distinguish copybooks from programs; resolve copybooks to source path (e.g. `ORDSTRUC.cpy`), not batch_*.

---

### 3.5 db2_ddl Empty

| Aspect | Status |
|--------|--------|
| **IR has** | SQL statements, tables, host variables in metadata.dialects.db2 |
| **db2_ddl.json** | `tables: []` — not populated from EXEC SQL |
| **Conversion Engine** | Does not load db2_ddl today |

**Fix:** SQL extractor or new component to infer table/column DDL from EXEC SQL; populate db2_ddl. Conversion engine to load and use for JPA entities.

---

### 3.6 Conversion Engine — Artifacts Not Loaded

From `ANALYSIS_ENGINE_OUTPUT_MAPPING.md`:

| Artifact | Loaded? | Used for |
|----------|---------|----------|
| `batch_schedule.json` | ❌ No | Would drive batch runner order |
| `db2_ddl.json` | ❌ No | Would drive entity/table mapping |
| `cics_resources.json` | ❌ No | CICS stubs |
| `bms_maps.json` | ❌ No | BMS map DTOs |
| `classification_report.json` | ❌ No | Strategy, ordering |
| `project_dependency_graph.json` | ⚠️ Loaded | Not used in main flow |

---

## 4. Data Flow Summary

```
COBOL Source
    ↓
[IR Conversion] ✅ called_programs, file_dependencies, file_access_patterns, paragraphs
    ↓
[Manifest Generation] classes from blueprints
    ↓
[FieldEnrichmentService] ✅ dependencies from called_programs → enriched_manifest
    ↓
[Batch Schedule Extractor] ❌ Only user file / PRCSEQ — JCL ignored
    ↓
[Wave Planner] ❌ Uses called_programs only — no file edges
    ↓
Conversion Engine
    ├─ Loads: enriched_manifest, IR, summaries, wave_plan ✅
    ├─ Does not load: batch_schedule, db2_ddl, cics_resources ❌
    └─ Cross-module: Each program = separate Maven project, no POM deps
```

---

## 5. Recommendations (Priority Order)

### P1 — Unblock conversion

1. **Verify manifest classes** have `source_type: "program"` and `mapped_from` so `_enrich_service_dependencies` runs (already fixed for test1/test2 when pipeline includes field enrichment).
2. **File pipeline in wave plan** — Use IR `file_dependencies` and `file_access_patterns` to add ORDVAL→ORDINV ordering.
3. **Copybook path resolution** — Treat copybooks differently from programs; avoid batch_* path for copybook-only items.

### P2 — Enable batch orchestration

4. **JCL → batch_schedule** — Parse JCL steps, populate `batch_schedule.sequence` and `steps`.
5. **Conversion Engine** — Load and use `batch_schedule` for batch runner generation.

### P3 — Improve quality

6. **Entry point** — Use first executable paragraph when "MAIN" is generic.
7. **db2_ddl** — Populate from EXEC SQL; load in conversion for entity generation.
8. **Cross-module POM** — When program A calls B, add B’s artifact as dependency to A’s POM.

---

## 6. Verification Checklist

| Check | How to verify |
|-------|---------------|
| CALL in IR | `jq '.metadata.called_programs' batch_DATEDAYS/ir/IR.json` → `["DATECALC"]` |
| File deps in IR | `jq '.metadata.file_dependencies' batch_ORDVAL/ir/IR.json` → non-empty |
| Service deps in enriched_manifest | `jq '.classes[] | select(.name=="DatedaysService") | .dependencies' enriched_manifest.json` → `["DatecalcService"]` |
| batch_schedule | `jq '.' batch_schedule.json` → sequence/steps non-empty for test3 |
| Wave plan file edges | Inspect wave_plan for ORDVAL→ORDINV dependency |
