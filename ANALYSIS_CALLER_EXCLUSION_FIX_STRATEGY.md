# Analysis Pipeline Fix Strategy: Caller Program Exclusion

**Date:** 2026-03-19  
**Context:** Root Cause Analysis for test2 (MAINPROG missing from analysis)  
**Goal:** Ensure all COBOL programs—including callers—get full IR and appear in dependency graphs

---

## Executive Summary

| Phase | Focus | Impact | Effort |
|-------|-------|--------|--------|
| **Phase 1** | Diagnose & fix MAINPROG IR build failure | Unblocks test2 full analysis | 1–2 days |
| **Phase 2** | Fail-fast visibility & error surfacing | Rapid detection of analysis failures | 0.5 day |
| **Phase 3** | Include failed programs in downstream artifacts | Dependency graph reflects reality | 1 day |
| **Phase 4** | Regression tests for caller coverage | Prevent future regressions | 0.5 day |

**Target outcome:** test2 and test1 produce IR for both MAINPROG/DATEDAYS (callers) and BALQUERY/DATECALC (callees); dependency graph shows call edges; conversion order includes all programs.

---

## Phase 1: Diagnose & Fix MAINPROG IR Build Failure

### 1.1 Add diagnostic logging

**Files:** `modules/batch/services/batch_orchestrator.py`, `modules/analysis/` (analysis flow)

**Actions:**
1. **Log each program's analysis result**
   - Before/after `analysis_module.analyze_cobol()`: log `program_name`, `success`, `errors`, `output_files`
   - Ensure exceptions are logged with full traceback.

2. **Persist Stage 2 errors**
   - Write `analysis/analysis/stage2_errors.json` when any program fails:
     ```json
     {
       "failed_programs": ["MAINPROG"],
       "errors": [
         {"program": "MAINPROG", "message": "...", "traceback": "..."}
       ]
     }
     ```
   - Keeps failure details across runs even if console is cleared.

3. **Re-run test2 analysis**
   - Trigger analysis on test2
   - Inspect `stage2_errors.json` and logs to determine exact failure for MAINPROG.

### 1.2 Identify root cause for MAINPROG

**Hypotheses (in order of likelihood):**

| Hypothesis | Check | Fix |
|------------|-------|-----|
| COPY path resolution differs for MAINPROG | Compare preprocessed output for MAINPROG vs BALQUERY | Align working directory or copybook search path |
| Parser failure on EVALUATE/INSPECT | Run parser on MAINPROG in isolation | Extend ANTLR grammar or add fallback handling |
| IR builder exception on specific construct | Inspect traceback | Add defensive handling or fix extraction logic |
| Preprocessing strips/corrupts code | Compare `*_preprocessed.cbl` for MAINPROG | Fix preprocessor for edge cases |

**Actions:**
1. Run MAINPROG through pipeline step-by-step (preprocess → parse → IR) with logging.
2. Compare with BALQUERY at each step.
3. Apply fix for the failing step.

### 1.3 Validate fix

- Re-run analysis on test2
- Confirm `batch_MAINPROG/ir/IR.json` exists
- Confirm `analysis_cache.json` contains both MAINPROG and BALQUERY
- Confirm `project_dependency_graph.json` includes MAINPROG and MAINPROG→BALQUERY edge

---

## Phase 2: Fail-Fast Visibility & Error Surfacing

### 2.1 Surface analysis failures to user

**Files:** `modules/batch/services/batch_orchestrator.py`, `api/routers/analysis_jobs.py`

**Actions:**
1. **Fail pipeline when critical programs fail**
   - Option A: If any program fails IR build, set `result['success'] = False` and `result['partial'] = True` with `result['failed_programs'] = [...]`
   - Option B: Continue but add explicit `warnings` / `failed_programs` to result.

2. **Return failures in API response**
   - Analysis job result includes `failed_programs`, `errors`, `partial_success`
   - UI shows a clear warning when analysis is partial.

3. **Document in project metadata**
   - Add `analysis/failures.json` (or similar) when any program fails
   - Include program name, stage, error message, traceback

### 2.2 Improve Stage 2 error handling

**File:** `modules/batch/services/batch_orchestrator.py` (Stage 2)

**Current:** Errors appended to list; pipeline continues; failed programs simply absent from `irs`.

**Target:**
- Collect `failed_programs: List[str]` and `stage2_errors: List[Dict]`
- Include in `analysis_result` returned to caller
- Log: `"Analysis complete: X programs succeeded, Y failed: [names]"`

---

## Phase 3: Include Failed Programs in Downstream Artifacts

### 3.1 Dependency graph with failed programs as placeholders

**File:** `modules/batch/services/cross_file_dependency_resolver.py`

**Problem:** Nodes built only from `irs`. Failed programs never appear.

**Approach:**
1. **Accept optional `discovered_programs`**
   - From Stage 1 discovery: list of all programs that were *intended* to be analyzed
   - `discovered_programs = [p.stem for p in files['programs']]`

2. **Add placeholder nodes for programs not in `irs`**
   - For each `p in discovered_programs` where `p not in irs`:
     - Add node: `{id: p, type: "program", ir_path: null, analysis_failed: true}`
   - Enables graph to show MAINPROG even when IR failed

3. **Add best-effort call edges**
   - If MAINPROG has AST but no IR: parse AST for CALL statements
   - Add edge MAINPROG → BALQUERY from AST (optional; improves graph even when IR fails)

### 3.2 Classification report with failed programs

**File:** Classification report builder (wherever `classification_report.json` is written)

**Actions:**
1. Include `failed_programs: ["MAINPROG"]` when applicable
2. Set `unclassified_programs: len(failed_programs)` 
3. Add `programs_by_environment` entries for failed programs with `status: "analysis_failed"`

### 3.3 Conversion order and wave plan

**Files:** `CrossFileDependencyResolver`, `WavePlannerService`, `ProjectDnaService`

**Actions:**
1. **Conversion order:** Include failed programs at end with a marker
   - e.g. `conversion_order: ["ACCOUNT","RESPONSE","BALQUERY","MAINPROG?"]` or `blocked_programs: ["MAINPROG"]`

2. **Wave plan:** Do not put failed programs in convertible waves
   - Add `blocked_programs` / `analysis_failed` section
   - Explain: "MAINPROG could not be analyzed; fix IR build before conversion"

3. **Project DNA:** `total_programs` = discovered count; `programs_with_ir` = successful count
   - e.g. `"total_programs": 2, "programs_with_ir": 1, "failed_programs": ["MAINPROG"]`

---

## Phase 4: Regression Tests

### 4.1 Property test: caller programs get IR

**File:** `tests/test_property_caller_ir_coverage.py` (new)

**Logic:**
- For projects with known caller→callee structure (test1, test2):
  - Run analysis
  - Assert: every program in `files['programs']` has `batch_{name}/ir/IR.json`
- If assertion fails, test reports which programs are missing IR.

### 4.2 Integration test: test2 full analysis

**File:** `tests/integration/test_test2_analysis.py` (new)

**Logic:**
1. Run batch analysis on test2 sources
2. Assert: MAINPROG and BALQUERY both have IR
3. Assert: `project_dependency_graph` contains MAINPROG
4. Assert: conversion_order includes MAINPROG (or documents it as blocked)
5. Assert: CALL from MAINPROG to BALQUERY appears in MAINPROG IR with `using_params` populated

### 4.3 CI gate

- Add analysis regression step to CI
- Fail build if test2 analysis produces fewer than 2 program IRs (when both MAINPROG.cbl and BALQUERY.cbl are present)

---

## Implementation Order

| Step | Task | Blocker |
|------|------|---------|
| 1 | Add Stage 2 diagnostic logging + `stage2_errors.json` | None |
| 2 | Re-run test2, capture MAINPROG failure reason | Step 1 |
| 3 | Fix MAINPROG IR build (preprocess/parse/IR) | Step 2 |
| 4 | Validate test2 produces 2 IRs | Step 3 |
| 5 | Add `failed_programs` to analysis result, API, metadata | None |
| 6 | Extend dependency resolver for discovered-but-failed programs | None |
| 7 | Extend classification, conversion order, project DNA | Step 6 |
| 8 | Add regression tests | Steps 3–7 |
| 9 | Run on test1, ensure no regression | Step 8 |

---

## Success Criteria

- [ ] test2: MAINPROG and BALQUERY both have IR
- [ ] test2: `project_dependency_graph` includes MAINPROG and MAINPROG→BALQUERY edge
- [ ] test2: `conversion_order` includes MAINPROG (or explicitly documents as blocked)
- [ ] test2: MAINPROG IR contains `CALL 'BALQUERY'` with `using_params: ["WS-INPUT-ACCOUNT","INQUIRY-RESPONSE"]`
- [ ] test1: DATEDAYS and DATECALC both have IR (no regression)
- [ ] Any analysis failure is visible in logs, API, and persisted metadata
- [ ] Regression tests pass in CI

---

## Out of Scope (Reference)

- Phase 1.1 fix from CONVERSION_FIX_IMPLEMENTATION_STRATEGY.md (IR `using_params` extraction) — still applies; this strategy fixes *why* MAINPROG has no IR at all
- Conversion engine fixes (Phase 2–5 of conversion strategy) — separate track
