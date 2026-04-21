# Conversion Fix Implementation Strategy

**Date:** 2026-03-19  
**Goal:** Raise conversion score from ~55/100 to ≥85/100 for test1 (DATEDAYS/DATECALC)  
**Reference:** CONVERSION_SCORE_RCA.md, CONVERSION_FAILURE_RCA.md

---

## Executive Summary

| Phase | Focus | Impact | Effort |
|-------|-------|--------|--------|
| **Phase 1** | Analysis Engine: CALL USING params + manifest dependencies | Unblocks CALL conversion | 2–3 days |
| **Phase 2** | Conversion Engine: Deterministic CALL emission | DATEDAYS calls DATECALC correctly | 1–2 days |
| **Phase 3** | Conversion Engine: ACCEPT/I/O + Runner context population | Interactive programs work | 2 days |
| **Phase 4** | Conversion Engine: IF/ELSE + Runner wiring fixes | Control flow fidelity | 1 day |
| **Phase 5** | Validation + Regression | Score verification, no regressions | 1 day |

**Target outcome:** test1 mvn compile succeeds; DATEDAYS mainLogic correctly calls DatecalcService with param mapping; ACCEPT/DISPLAY behave correctly.

---

## Phase 1: Analysis Engine Fixes

### 1.1 Fix IR `using_params` for CALL statements

**Owner:** Analysis Engine team  
**Files:** `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/core/ir_conversion.py` (or equivalent IR builder)

**Current state:**
```json
"data": { "program": "DATECALC", "using_params": [] }
```

**Target state:**
```json
"data": {
  "program": "DATECALC",
  "using_params": ["INPUT-DATE", "CURRENT-DATE-DATA", "DAYS-DIFFERENCE"],
  "using": ["INPUT-DATE", "CURRENT-DATE-DATA", "DAYS-DIFFERENCE"]
}
```

**Implementation steps:**

1. **Locate CALL statement parsing**
   - Search for `stype: "CALL"` or `callstatement` in IR builder
   - Identify AST node structure for `CALL ... USING arg1 arg2 arg3`

2. **Extract USING clause**
   - Find `using_clause` child (or equivalent)
   - Traverse for `data_name`, `qualified_data_name`, or `word` nodes
   - Collect identifiers in order (INPUT-DATE, CURRENT-DATE-DATA, DAYS-DIFFERENCE)

3. **Populate both `using` and `using_params`**
   - Emit `using_params` (used by dependency resolver, conversion engine)
   - Emit `using` for backward compatibility

4. **Propagate to enriched_manifest, blueprint, generation_manifest**
   - Ensure any artifact that copies IR statements also copies `using_params`

**Verification:**
```bash
# After re-running analysis on test1
jq '.procedure_division.paragraphs[].statements[] | select(.stype=="CALL") | .data.using_params' \
  analysis/analysis/batch_DATEDAYS/ir/IR.json
# Expected: ["INPUT-DATE", "CURRENT-DATE-DATA", "DAYS-DIFFERENCE"]
```

---

### 1.2 Populate manifest `service.dependencies` from IR `called_programs`

**Owner:** Analysis Engine team  
**Files:** Blueprint generator / manifest enrichment (e.g. `modules/generation/services/blueprint_generator.py`, `enriched_manifest` builder)

**Current state:**
```json
"name": "DatedaysService", "dependencies": []
```

**Target state:**
```json
"name": "DatedaysService", "dependencies": ["DatecalcService"]
```

**Implementation steps:**

1. **Locate manifest builder**
   - Find where `enriched_manifest.json` services are created
   - Identify where `dependencies` is set (or left empty)

2. **Read IR for each program**
   - For each service mapped from program P, load `batch_P/ir/IR.json`
   - Read `metadata.called_programs` or `called_programs` (top-level)

3. **Map program name → service name**
   - DATECALC → DatecalcService (PascalCase + "Service")
   - Use existing naming utility if available

4. **Set `service["dependencies"] = [mapped_names]`**

**Verification:**
```bash
jq '.services[] | select(.mapped_from=="DATEDAYS") | .dependencies' enriched_manifest.json
# Expected: ["DatecalcService"]
```

---

### 1.3 Ensure dependency graph consumes `using_params`

**Owner:** Analysis Engine team  
**Files:** `cross_file_dependency_resolver.py`, project_dependency_graph builder

**Goal:** `call_linkage_matching` should PASS when `using_params` matches callee's PROCEDURE DIVISION USING.

**Implementation steps:**

1. When validating CALL, compare `using_params` length with callee's `procedure_interface.using` (or LINKAGE count)
2. Populate `call_contract_bindings` when params match (for downstream use)
3. Update `conversion_order` to be topological (callees before callers)

**Verification:** `project_dependency_graph.json` → `semantic_validation.call_linkage_matching.status: "PASS"`

---

## Phase 2: Conversion Engine – Deterministic CALL Emission

### 2.1 Add rule-based CALL statement handler

**Owner:** Conversion Engine team  
**Files:** `code-converter-cobol-java/backend_conversion_engine/generators/service_generator.py`

**Strategy:** When IR has `stype: "CALL"` with non-empty `using_params`, emit Java CALL logic deterministically before/instead of relying solely on LLM.

**Implementation steps:**

1. **Add `_emit_call_statement_java()`**
   ```python
   def _emit_call_statement_java(
       self,
       stmt: dict,
       caller_context_type: str,
       callee_program: str,
       using_params: List[str],
       callee_context_type: str,
       caller_to_callee_field_map: Dict[str, str]
   ) -> str:
       """
       Generate Java code for CALL with parameter mapping.
       caller_to_callee_field_map: e.g. {"INPUT-YEAR": "LS-INPUT-YEAR", ...}
       """
   ```

2. **Field mapping logic**
   - If `using_params` and callee's PROCEDURE DIVISION USING are both known:
     - Build map: caller record → callee record (by position or by structural similarity)
   - For DATEDAYS→DATECALC: INPUT-DATE fields → LS-INPUT-DATE fields; CURRENT-DATE-DATA → LS-CURRENT-DATE; DAYS-DIFFERENCE → LS-DAYS-DIFF

3. **Emit pattern**
   ```java
   DatecalcProgramContext calcCtx = new DatecalcProgramContext();
   calcCtx.setLsInputYear(ctx.getInputYear());
   calcCtx.setLsInputMonth(ctx.getInputMonth());
   calcCtx.setLsInputDay(ctx.getInputDay());
   calcCtx.setLsCurrYear(ctx.getCurrYear());
   calcCtx.setLsCurrMonth(ctx.getCurrMonth());
   calcCtx.setLsCurrDay(ctx.getCurrDay());
   calcCtx.setLsDaysDiff(ctx.getDaysDifference());
   calcCtx = datecalcService.execute(calcCtx);
   ctx.setDaysDifference(calcCtx.getLsDaysDiff());
   ```

4. **Integration**
   - In `_generate_method_from_paragraph`, scan statements for `stype == "CALL"`
   - If `using_params` present, call `_emit_call_statement_java()` and inject result into method body
   - Otherwise fall back to LLM (with enhanced prompt)

**Verification:** DatedaysService.mainLogic contains the above CALL block; mvn compile succeeds for DATEDAYS-module.

---

### 2.2 Enhance prompt with `using_params` when present

**Owner:** Conversion Engine team  
**Files:** `utils/prompt_builder.py`

**Implementation steps:**

1. When building IR statement context for CALL, include:
   ```
   CALL 'DATECALC' USING INPUT-DATE, CURRENT-DATE-DATA, DAYS-DIFFERENCE
   Parameter mapping (caller → callee):
   - INPUT-DATE (INPUT-YEAR, INPUT-MONTH, INPUT-DAY) → LS-INPUT-DATE (LS-INPUT-YEAR, LS-INPUT-MONTH, LS-INPUT-DAY)
   - CURRENT-DATE-DATA → LS-CURRENT-DATE
   - DAYS-DIFFERENCE (output) → LS-DAYS-DIFF
   ```

2. Add explicit instruction: "If CALL has using_params, you MUST emit the service invocation with the above mapping."

**Verification:** LLM-generated code (when rule-based path not taken) includes correct CALL.

---

## Phase 3: ACCEPT/I/O and Runner Context Population

### 3.1 Detect deployment mode (interactive vs batch)

**Owner:** Conversion Engine team  
**Files:** `config_generator.py`, `generator.py`

**Strategy:** For programs that are main entry points (CommandLineRunner) and have ACCEPT, populate context in the Runner.

**Implementation steps:**

1. **Add `_has_accept_display(ir_data)`**
   - Scan procedure_division for stype ACCEPT, DISPLAY
   - Return true if ACCEPT present

2. **Add `_get_accept_info(ir_data)`**
   - For each ACCEPT: target field(s), FROM DATE / FROM TIME / plain

3. **Runner template variant**
   - `batch_runner.java.j2` (current): empty context
   - `batch_runner_interactive.java.j2` (new): Scanner for ACCEPT, LocalDate.now() for FROM DATE

4. **Select template**
   - If program is main (BATCH, not in JCL) and `_has_accept_display` → use interactive runner template

**Verification:** DatedaysRunner reads from Scanner for INPUT-DATE and sets current date for CURRENT-DATE-DATA before execute().

---

### 3.2 Fix ACCEPT FROM DATE in service generation

**Owner:** Conversion Engine team  
**Files:** `prompt_builder.py`, service generator

**Implementation steps:**

1. Add rule: `ACCEPT X FROM DATE YYYYMMDD` → `LocalDate.now()` and map to context fields (CURR-YEAR, CURR-MONTH, CURR-DAY)
2. If ACCEPT is in service (not Runner), emit:
   ```java
   LocalDate now = LocalDate.now();
   ctx.setCurrYear(now.getYear());
   ctx.setCurrMonth(now.getMonthValue());
   ctx.setCurrDay(now.getDayOfMonth());
   ```
3. Remove/invalid reference to `ctx.getCurrentTime()` — add validation to reject generated code that references non-existent context methods

**Verification:** No getCurrentTime(); CURRENT-DATE-DATA populated correctly.

---

## Phase 4: IF/ELSE and Runner Wiring Fixes

### 4.1 Fix IF/ELSE generation

**Owner:** Conversion Engine team  
**Files:** `prompt_builder.py`, service generator

**Implementation steps:**

1. Add explicit IF/ELSE rule:
   - COBOL: `IF A > 0 DISPLAY "past" ELSE IF A < 0 DISPLAY "future" ELSE DISPLAY "same"`
   - Java: emit all three branches with DISPLAY (System.out.println), not `return`

2. Add rule: STOP RUN in last paragraph → `throw new CobolStopRunException(...)` (already in prompt; ensure it's not confused with early return)

3. Optional: rule-based IF emission when condition is simple numeric comparison and body is DISPLAY

**Verification:** mainLogic has three branches, each with correct System.out.println.

---

### 4.2 Fix DatecalcRunner Object fallback

**Owner:** Conversion Engine team  
**Files:** `config_generator.py`, `generator.py`, post-compilation healing (if any)

**Root cause:** Service package mismatch or healing substituting Object when import fails.

**Implementation steps:**

1. **Ensure service_package matches actual service location**
   - In consolidated mode, DatecalcService is in `com.company.util.service` (or config's base)
   - When generating DatecalcRunner, pass the same package where DatecalcService was written
   - Trace `_find_service_definition` and default package logic

2. **Skip runner for pure subprograms (optional)**
   - DATECALC is a subprogram (PROCEDURE DIVISION USING); it is called by DATEDAYS, not run standalone
   - Consider: do not generate DatecalcRunner when program has no DISPLAY/ACCEPT and is only a callee
   - Or: generate it for testing but ensure correct type (DatecalcService)

3. **Remove Object fallback in healing**
   - If healing replaces unresolved types with Object, add exclusion for known service types
   - Or: fix the import/package so resolution succeeds

**Verification:** DatecalcRunner has `private DatecalcService datecalcService` and imports correctly; mvn compile succeeds.

---

## Phase 5: Validation and Regression

### 5.1 Score regression test

**Owner:** QA / Dev  
**Files:** New test `tests/test_conversion_score_regression.py`

**Implementation steps:**

1. Run full pipeline: analysis → conversion for test1
2. Parse output: DatedaysService.mainLogic, DatecalcService.calcDays, Runners
3. Assert:
   - mainLogic contains `datecalcService.execute`
   - mainLogic has parameter mapping (setLsInput*, setLsCurr*, setLsDaysDiff)
   - mainLogic has ACCEPT-equivalent or Runner populates context
   - mainLogic has three IF branches with DISPLAY
   - DatecalcRunner uses DatecalcService, not Object
4. Run `mvn compile` in repo; assert success
5. Optional: run `mvn test`; assert tests pass

**Verification:** CI runs this test; failure blocks merge if score drops.

---

### 5.2 Manual verification checklist

| Check | Expected |
|-------|----------|
| IR `using_params` | `["INPUT-DATE", "CURRENT-DATE-DATA", "DAYS-DIFFERENCE"]` |
| Manifest dependencies | DatedaysService.dependencies includes DatecalcService |
| DatedaysService.mainLogic | CALL to datecalcService.execute with param mapping |
| DatedaysService.mainLogic | ACCEPT FROM DATE → LocalDate.now() or Runner sets it |
| DatedaysService.mainLogic | IF >0, <0, else branches with DISPLAY |
| DatecalcRunner | `DatecalcService datecalcService` (not Object) |
| mvn compile | SUCCESS |
| test1 score | ≥85/100 |

---

## Dependency Diagram

```
Phase 1.1 (IR using_params)
    │
    ├──► Phase 1.2 (manifest dependencies)  [independent]
    │
    └──► Phase 1.3 (dependency graph)       [depends on 1.1]
              │
              ▼
Phase 2.1 (rule-based CALL)  ◄─── Phase 2.2 (prompt enhancement)
              │
              ▼
Phase 3.1 (Runner context)   ◄─── Phase 3.2 (ACCEPT FROM DATE)
              │
              ▼
Phase 4.1 (IF/ELSE)          ◄─── Phase 4.2 (Runner Object fix)
              │
              ▼
Phase 5 (Validation)
```

---

## Effort and Risk

| Phase | Effort | Risk |
|-------|--------|------|
| Phase 1 | 2–3 days | Low – isolated to Analysis Engine |
| Phase 2 | 1–2 days | Low – additive logic, fallback to LLM |
| Phase 3 | 2 days | Medium – template changes, deployment mode logic |
| Phase 4 | 1 day | Low – prompt/config fixes |
| Phase 5 | 1 day | Low – test automation |

**Total estimate:** 7–9 days for one developer.

---

## Rollout Plan

1. **Branch:** Create `fix/conversion-score-rca` from main
2. **Phase 1:** Merge Analysis Engine changes; re-run analysis on test1; verify IR and manifest
3. **Phase 2:** Merge Conversion Engine CALL logic; run conversion; verify mainLogic
4. **Phase 3–4:** Merge remaining fixes; full pipeline test
5. **Phase 5:** Add regression test; run on test2, test3 for sanity
6. **Merge to main** after all phases pass

---

## Success Criteria

- **Primary:** test1 full pipeline (analysis + conversion) → `mvn compile` SUCCESS
- **Secondary:** test1 conversion score ≥85/100 (manual audit)
- **Tertiary:** test2, test3 no regressions (compile status unchanged or improved)
