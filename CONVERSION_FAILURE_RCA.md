# Conversion Failure – Root Cause Analysis (RCA)

**Date:** 2026-03-19  
**Input:** Testing_multiple (MAINPROG.cbl, CALCUTIL.cbl, DATADEF.cpy)  
**Output:** `code-converter-cobol-java/backend_conversion_engine/output/batch/wave_3/MAINPROG/`  
**Status:** Compilation failed (58 errors), Java output structurally invalid  
**Validated projects:** test1 (DATEDAYS/DATECALC), test2 (MAINPROG/BALQUERY), test3 (ORDVAL/ORDINV) — root causes confirmed; test3 validates different pattern (no CALL)

---

## Executive Summary

The COBOL-to-Java conversion pipeline **generates correct logic**, but **Gate B/D healing** overwrites the service file with a truncated class. **Analysis Engine** artifacts also fail to propagate CALL relationships: IR has `called_programs` correctly, but enriched_manifest has `dependencies: []`, so no subprograms are injected. Validated on test1 (DATEDAYS→DATECALC) and test2 (MAINPROG→BALQUERY). The healing step replaces the class header with an LLM response that **closes the class early** (`}`), so all methods end up **outside** the class body. That leads to 58 compilation errors of the form: `class, interface, enum, or record expected` at the start of each method.

---

## Failure Mode

### 1. Compilation errors

```
[ERROR] MainprogService.java:[14,8] class, interface, enum, or record expected
[ERROR] MainprogService.java:[20,9] class, interface, enum, or record expected
... (58 total)
```

### 2. Actual file structure

**Generated file (MAINPROG/util-module/.../MainprogService.java):**

```java
@Service
@Slf4j
public class MainprogService {

    // TODO: Inject repositories when database entities are defined

}    // ← CLASS CLOSES HERE (line 12)

public MainprogProgramContext execute(...) { ... }   // ← ORPHANED
public void mainProcess(...) { ... }               // ← ORPHANED
public void initialize(...) { ... }                 // ← ORPHANED
// ... all other methods orphaned
```

Methods (`execute`, `mainProcess`, `initialize`, `processCalculations`, `getInput`, `callCalculator`, `displayResult`, `askContinue`, `terminate`) are defined at the **top level of the file**, outside the class, which is invalid in Java.

---

## Root Cause

### Primary cause: Healing logic corrupts the class structure

From `conversion_2026-03-19.log`:

1. Compilation validation fails on an earlier error (e.g. method signature or override).
2. The healing step prompts the LLM to fix the **“class header only”**, with instructions such as:
   - *"Return the corrected class header only (everything up to and including the field declarations, before the first method)."*
   - *"Do NOT include method bodies."*
3. The LLM returns a “header-only” snippet that **ends with `}`**, i.e. a full class closure:

   ```java
   public class MainprogService {
       // TODO: Inject repositories when database entities are defined
   }
   ```

4. The healing code **replaces** the relevant section of the file with this snippet.

5. Because the snippet includes a closing `}`, the replacement logic inserts a **premature class closure**.

6. The rest of the file (the `execute` method and all generated methods) remains **after** that `}` and thus ends up **outside** the class.

7. The Java compiler expects a class/interface/enum/record at the top level, so every method declaration that follows the premature `}` triggers: `class, interface, enum, or record expected`.

### Secondary factors

| Factor | Description |
|--------|-------------|
| **Gate B/D header fix scope** | The healer treats “class header” as including a closing `}`. It should either exclude `}` or merge the fix without introducing a new `}`. |
| **Missing subprogram wiring (Analysis Engine)** | `enriched_manifest` has `dependencies: []` for services that CALL other programs. IR has `called_programs` correctly, but the manifest generator does not propagate this to service `dependencies`. Conversion engine thus never receives `service_dependencies` → no `@Autowired` injection. See Appendix B. |
| **Missing CalcutilService dependency** | Same root cause: manifest does not populate dependencies from IR `called_programs`. |
| **WS-RETURN-CODE naming** | Context uses `setWsWsReturnCode` / `getWsWsReturnCode` (double “Ws”), likely from 01/05-level copybook mapping. |
| **Loop not preserved** | Original COBOL has `PERFORM 2000-PROCESS-CALCULATIONS UNTIL WS-STOP`. Generated code runs `processCalculations` once instead of looping until the user enters N. |

---

## Failure Location

| Stage | Component | What failed |
|-------|-----------|-------------|
| **Analysis Engine** | enriched_manifest generation | Service `dependencies` not populated from IR `called_programs`; subprogram wiring lost. |
| **Gate B** | Phase 5 – Services | Validation flagged errors; healing was invoked. |
| **Gate B/D** | Healing – class header fix | Header fix response included `}` and the merge/replace logic did not avoid premature class closure. |
| **Gate D** | Phase 9 – Compilation & Healing | 3 iterations, oscillation=True; stubbing and fallback healing did not fix structural errors. |

---

## Comparative Study: test1 vs test2 vs test3

Summary of source code, Analysis Engine output, and Conversion Engine output across the three validated repositories.

### Overview

| Repo | Source pattern | Programs | Inter-program flow | Conversion run? |
|------|----------------|----------|--------------------|----------------|
| **test1** | Main + subprogram via CALL | DATEDAYS, DATECALC | DATEDAYS → CALL 'DATECALC' | ✓ Yes |
| **test2** | Main + subprogram via CALL | MAINPROG, BALQUERY | MAINPROG → CALL 'BALQUERY' | No (predicted) |
| **test3** | Batch file pipeline + SQL | ORDVAL, ORDINV | ORDVAL → file → ORDINV | ✓ Yes |

### What went wrong — by stage

#### 1. Analysis Engine (upstream)

| Issue | test1 | test2 | test3 |
|-------|-------|-------|-------|
| **IR `called_programs`** | ✓ Correct `["DATECALC"]` | ✓ Correct `["BALQUERY"]` | ✓ Correct `[]` (no CALL) |
| **Manifest `dependencies`** | ✗ `[]` (should be `["DatecalcService"]`) | ✗ `[]` (should be `["BalqueryService"]`) | ✓ Correct `[]` |
| **Subprogram wiring lost** | ✗ Yes | ✗ Yes | N/A (no CALL) |
| **batch_schedule** | N/A | N/A | ✗ Empty sequence/steps |
| **File pipeline in wave plan** | N/A | N/A | ✗ ORDINV not dependent on ORDVAL |
| **Copybooks status** | N/A | N/A | ✗ BLOCKED (batch_* path expected) |
| **db2_ddl** | N/A | N/A | ✗ Empty `tables` |
| **IR entry_point (DATECALC)** | ✗ `"MAIN"` wrong; should be `"CALC-DAYS"` | N/A | N/A |

**Conclusion:** test1 and test2 share the same manifest bug (dependencies not populated). test3 has no subprogram wiring issue but has batch/file-pipeline and DDL gaps.

#### 2. Conversion Engine (downstream)

| Issue | test1 | test2 | test3 |
|-------|------|-------|-------|
| **Gate B/D class closure** | ✗ Methods orphaned | Predicted ✗ | ✗ Methods orphaned |
| **Compilation** | ✗ FAILED | Not run | ✗ FAILED (ORDVAL 41 err, ORDINV 79 err) |
| **@Autowired subprogram** | ✗ Missing DatecalcService | Predicted ✗ | N/A |
| **Business logic** | ✗ Stubbed | Predicted ✗ | Partial — logic present but broken by structure |
| **File I/O → repository** | N/A | N/A | ✗ READ/WRITE throw or TODO |
| **Undeclared variables** | N/A | N/A | ✗ OrdinvService: `inventory`, `inventoryOpt` |
| **finalize vs 3000-FINALIZE** | N/A | N/A | ✗ Wrong mapping (Object.finalize) |

**Conclusion:** All three show the same Gate B/D healing bug when conversion runs. test3 adds file-I/O mapping gaps and code-quality issues.

### Cross-cutting vs repo-specific

| Category | test1 | test2 | test3 |
|----------|-------|-------|-------|
| **Gate B/D healing (all)** | ✓ | ✓ predicted | ✓ |
| **Manifest dependencies empty** | ✓ | ✓ | N/A (correct for test3) |
| **Main vs subprogram distinction** | ✓ (both as CommandLineRunner) | Predicted | N/A |
| **Batch/file-pipeline ordering** | — | — | ✓ |
| **File → repository mapping** | — | — | ✓ |
| **db2_ddl for SQL tables** | — | — | ✓ |

### Summary table: failure chain by repo

```
test1:  Source (CALL) → Analysis (IR ✓, manifest ✗ dependencies) → Conversion (Gate B/D ✗, no wiring, stubbed)
test2:  Source (CALL) → Analysis (IR ✓, manifest ✗ dependencies) → Conversion (not run; predicted same as test1)
test3:  Source (file pipeline) → Analysis (IR ✓, manifest ✓, batch_schedule ✗, wave plan ✗) → Conversion (Gate B/D ✗, file I/O ✗)
```

### Recommended fixes (prioritized by impact)

1. **Gate B/D healing** — Fix class header replacement to avoid premature `}`. **Blocks all three repos.**
2. **Manifest dependencies** — Populate from IR `called_programs`. **Unblocks test1, test2.**
3. **batch_schedule from JCL** — Populate execution order for batch. **Unblocks test3 orchestration.**
4. **File pipeline in wave plan** — Add FILE_CONSUMES/PRODUCES edges. **Unblocks test3 ordering.**
5. **File I/O → repository mapping** — Map sequential files to repositories/readers. **Unblocks test3 file ops.**

---

## Fix Strategy: Bug → Root Cause → Remediation

For each bug identified in the RCA, a concrete fix strategy with ownership, steps, and verification.

### Conversion Engine bugs

---

#### Bug 1: Gate B/D — premature class closure (methods orphaned)

| Field | Value |
|-------|-------|
| **Affected repos** | test1, test2, test3 |
| **Root cause** | Healing replaces class header with LLM snippet that includes `}`; replacement logic does not strip or avoid inserting it. |
| **Failure location** | Gate B/D healing – class header fix; `service.java.j2` or post-healing merge. |

**Fix strategy**

1. **Locate healing code** – Search for "class header" / "Fix the error in the class header" prompt; identify the healer module (e.g. `gate_b.py`, `healing.py`, or equivalent).
2. **Adjust LLM prompt** – Add explicit instruction: *"Return only the class declaration and field block. Do NOT include a closing brace `}`. The existing code will provide the closing brace."*
3. **Post-process LLM output** – Strip trailing `}` from the healer response before merging. Regex: `r'\s*}\s*$'`; remove if present.
4. **Merge logic** – Replace only the region from `public class X {` up to (but excluding) the first method; never insert a new `}`.
5. **Validation** – After merge, assert that `execute` and all expected methods appear *before* the final class `}`. Add a structural check (e.g. count `public` methods vs. occurrences inside `{`…`}`).
6. **Fallback** – If header-only fix keeps failing, disable it for service classes and use method-level healing instead.

**Verification:** Re-run conversion for test1, test2, test3; confirm zero "class, interface, enum, or record expected" errors.

---

#### Bug 2: Manifest dependencies empty → no @Autowired subprogram

| Field | Value |
|-------|-------|
| **Affected repos** | test1, test2 |
| **Root cause** | Blueprint / enriched_manifest generator does not populate `service.dependencies` from IR `called_programs`. |
| **Failure location** | Analysis Engine – manifest / blueprint generation. |

**Fix strategy**

1. **Locate manifest builder** – Find where enriched_manifest or blueprint services are created (e.g. `BlueprintGenerator`, `manifest_enrichment`, `blueprint.json` writer).
2. **Add dependency propagation** – For each service, read the corresponding program’s IR (e.g. `ir_data.metadata.called_programs` or `ir_data.called_programs`).
3. **Map program → service name** – Convert COBOL program names to Java service names (e.g. `DATECALC` → `DatecalcService`, `BALQUERY` → `BalqueryService`). Use existing naming rules (PascalCase + "Service").
4. **Populate `dependencies`** – Set `service["dependencies"] = [mapped_service_names]`.
5. **Conversion fallback** – In conversion engine `generator.py` or equivalent, if `service_def.get('dependencies', [])` is empty, derive from IR `called_programs` and inject `@Autowired` for each called service.

**Verification:** Re-run analysis for test1, test2; confirm `DatedaysService.dependencies: ["DatecalcService"]`, `MainprogService.dependencies: ["BalqueryService"]`. Re-run conversion; confirm `@Autowired DatecalcService` and `@Autowired BalqueryService` in output.

---

#### Bug 3: Business logic stubbed by Gate B Deep Agent

| Field | Value |
|-------|-------|
| **Affected repos** | test1, test2 |
| **Root cause** | Healing path hits validation failures → fallback to stubbing before class structure is fixed. |
| **Failure location** | Gate B Deep Agent – stubbing logic. |

**Fix strategy**

1. **Fix Bug 1 first** – Stubbing is a symptom of healing failing; fixing class closure reduces stubbing.
2. **Defer stubbing** – Only stub a method when: (a) class compiles, and (b) method still has errors after N healing attempts.
3. **Improve prompts** – Ensure method-generation prompts include full paragraph logic, paragraph_dependencies, and IR statement sequence.
4. **Logging** – Log when stubbing is triggered (program, method, reason) for debugging.

**Verification:** After Bug 1 fix, re-run test1; confirm `calcDays` and `mainLogic` contain real logic, not `UnsupportedOperationException`.

---

#### Bug 4: Loop not preserved (PERFORM UNTIL runs once)

| Field | Value |
|-------|-------|
| **Affected repos** | test1, test2 (MAINPROG) |
| **Root cause** | Conversion generates single call instead of `while (!condition) { perform_paragraph(); }`. |
| **Failure location** | Conversion Engine – procedure-to-Java loop translation. |

**Fix strategy**

1. **Locate PERFORM UNTIL handling** – Find where `stype: "PERFORM_UNTIL"` or `PERFORM ... UNTIL` is translated.
2. **Emit Java `while`** – Map to `while (!condition) { performTarget(); }`. Condition = negation of COBOL UNTIL condition.
3. **IR check** – Ensure IR has `perform_until` or loop metadata (target paragraph, exit condition).
4. **Tests** – Add unit test: COBOL `PERFORM 2000-PROCESS UNTIL WS-STOP` → Java `while (!"Y".equals(ctx.getWsStop())) { process(ctx); }`.

**Verification:** Re-run test1/test2; confirm loop structure matches COBOL semantics.

---

#### Bug 5: Main vs subprogram — both as CommandLineRunner

| Field | Value |
|-------|-------|
| **Affected repos** | test1, test2 |
| **Root cause** | Conversion treats every program as a standalone main; no distinction for subprogram-only. |
| **Failure location** | Conversion Engine – runner generation. |

**Fix strategy**

1. **Use unified_architecture / program type** – Read `MAIN_PROGRAM` vs `SUBPROGRAM` from unified_architecture or IR.
2. **Generate Runner only for main** – Create `XxxRunner` (CommandLineRunner) only for `MAIN_PROGRAM`. Skip for `SUBPROGRAM`.
3. **Subprogram as service** – Subprograms remain as `@Service`; invoked via `@Autowired` from caller. No `CommandLineRunner`.

**Verification:** test1 output has `DatedaysRunner` only; no `DatecalcRunner`.

---

#### Bug 6: Undeclared variables (inventory, inventoryOpt)

| Field | Value |
|-------|-------|
| **Affected repos** | test3 |
| **Root cause** | Code generator emits repository-call logic but leaves the declaration in a TODO comment; variable used without declaration. |
| **Failure location** | Conversion Engine – SQL/repository code generation. |

**Fix strategy**

1. **Locate generation** – Find where `inventoryRepository.findById(...)` and similar calls are emitted.
2. **Emit full statement** – Generate `Optional<Inventory> inventoryOpt = inventoryRepository.findById(productId);` and `Inventory inventory = inventoryOpt.orElse(null);` (or `.get()` with null check) — never comment out the declaration while using the variable.
3. **Validation** – Before writing Java, ensure every used variable is declared. Lint or simple AST check.

**Verification:** OrdinvService `checkInventory` and `updateInventory` compile without undeclared variable errors.

---

#### Bug 7: finalize vs 3000-FINALIZE wrong mapping

| Field | Value |
|-------|-------|
| **Affected repos** | test3 |
| **Root cause** | COBOL paragraph `3000-FINALIZE` is mapped to `protected void finalize() throws Throwable` (Object.finalize), which is wrong. |
| **Failure location** | Conversion Engine – paragraph-to-method name mapping. |

**Fix strategy**

1. **Reserved name check** – Treat `finalize` as reserved in Java (Object.finalize). Map COBOL `3000-FINALIZE` to `completeProcessing(ctx)` or `finalizeProcessing(ctx)`.
2. **Naming rules** – For paragraphs ending in `-FINALIZE`, `-INIT`, `-MAIN`, map to `completeProcessing`, `initialize`, `mainProcess` etc. to avoid Java reserved names.
3. **Config table** – Maintain mapping: `FINALIZE` → `completeProcessing`; `INIT` → `initialize` (if not reserved).

**Verification:** Generated method is `void completeProcessing(OrdinvProgramContext ctx)` (or similar), not `finalize()`.

---

#### Bug 8: EXECUTE module missing imports

| Field | Value |
|-------|-------|
| **Affected repos** | test3 |
| **Root cause** | EXECUTE (batch orchestrator) uses `OrdvalProgramContext`, `DataAccessResourceFailureException` but util-module has no dependency on ORDVAL/ORDINV shared modules where these live. |
| **Failure location** | Conversion Engine – EXECUTE module structure; pom / module dependencies. |

**Fix strategy**

1. **Module dependencies** – EXECUTE util-module must depend on ORDVAL and ORDINV shared modules (or a shared batch module) that export `OrdvalProgramContext`, `OrdinvProgramContext`, and related exceptions.
2. **Import generation** – Ensure generated EXECUTE code has correct `import com.company.cobolconversion.shared.dto.OrdvalProgramContext;` and `import org.springframework.dao.DataAccessResourceFailureException;` (or project-specific package).
3. **Consolidated batch jar** – Option: build EXECUTE as a batch runner that depends on a consolidated jar containing all program DTOs and exceptions.

**Verification:** EXECUTE module compiles; no "cannot find symbol" for OrdvalProgramContext or DataAccessResourceFailureException.

---

#### Bug 9: File I/O (READ/WRITE) not mapped to repository

| Field | Value |
|-------|-------|
| **Affected repos** | test3 |
| **Root cause** | Sequential file READ/WRITE have no repository mapping; conversion emits `throw IllegalStateException` or TODO. |
| **Failure location** | Analysis Engine (file→entity mapping) + Conversion Engine (file-to-repository codegen). |

**Fix strategy**

1. **File-to-entity mapping in IR** – Extend IR or manifest with `file_mappings`: `{ "ORDER-FILE": { "entity": "OrderRecord", "repository": "OrderFileRepository", "access": "sequential" } }`. Populate from FD and record definitions.
2. **Repository interface generation** – For each file, generate a repository or reader interface (e.g. `OrderFileRepository extends CrudRepository<OrderRecord, Key>` or custom `SequentialFileReader<OrderRecord>`).
3. **READ translation** – `READ ORDER-FILE` → `Optional<OrderRecord> rec = orderFileRepository.findNext(ctx);` (or iterator). Inject repository.
4. **WRITE translation** – `WRITE VALID-ORDER-RECORD` → `validOrderRepository.save(ctx.getValidOrderRecord());`
5. **Fallback** – If mapping unavailable, emit a clear TODO and a custom exception (not a generic `IllegalStateException`) with a message like "ORDER-FILE mapping not in manifest".

**Verification:** ORDVAL/ORDINV READ and WRITE generate repository calls (or well-defined stubs) instead of throwing.

---

### Analysis Engine bugs

---

#### Bug 10: IR procedure_division.entry_point incorrect

| Field | Value |
|-------|-------|
| **Affected repos** | test1 (DATECALC) |
| **Root cause** | Default `"MAIN"` used when COBOL has no MAIN paragraph; first paragraph not used. |
| **Failure location** | Analysis Engine – IR generation (procedure_division). |

**Fix strategy**

1. **Locate entry point logic** – Find where `procedure_division.entry_point` is set.
2. **Use first paragraph** – For `PROCEDURE DIVISION USING ... PARAGRAPH-NAME.`, set `entry_point = first_paragraph_name`. For `PROCEDURE DIVISION.` with no USING, use first paragraph in PROCEDURE DIVISION.
3. **Avoid hardcode** – Never default to "MAIN" without checking COBOL structure.

**Verification:** DATECALC IR has `entry_point: "CALC-DAYS"` (or first paragraph name).

---

#### Bug 11: IR orphaned_variables over-flagged

| Field | Value |
|-------|-------|
| **Affected repos** | test1 |
| **Root cause** | Linkage section variables marked orphaned; they are passed by caller. |
| **Failure location** | Analysis Engine – variable usage / orphan analysis. |

**Fix strategy**

1. **Exclude linkage** – Variables in LINKAGE SECTION are never orphaned (they are parameters).
2. **Exclude USING params** – Variables listed in `PROCEDURE DIVISION USING` are parameters.
3. **Refine heuristic** – Orphan = variable declared but never read/written in procedure body and not in USING/LINKAGE.

**Verification:** DATECALC linkage params not in `orphaned_variables`.

---

#### Bug 12: batch_schedule.json empty

| Field | Value |
|-------|-------|
| **Affected repos** | test3 |
| **Root cause** | JCL step order not propagated to batch_schedule. |
| **Failure location** | Analysis Engine – JCL → batch_schedule pipeline. |

**Fix strategy**

1. **Parse JCL steps** – Extract STEP010, STEP020, etc. with `RUN PROGRAM(X)` and `COND=`.
2. **Build sequence** – `batch_schedule.sequence = ["ORDVAL", "ORDINV"]` from JCL order.
3. **Build steps** – `batch_schedule.steps = [{ "name": "STEP010", "program": "ORDVAL" }, { "name": "STEP020", "program": "ORDINV", "cond": "4,LT,STEP010" }]`
4. **Wire to conversion** – Conversion engine reads batch_schedule to generate batch runner invocation order.

**Verification:** test3 batch_schedule has non-empty sequence and steps reflecting JCL.

---

#### Bug 13: File pipeline not in wave plan

| Field | Value |
|-------|-------|
| **Affected repos** | test3 |
| **Root cause** | Wave plan has no FILE_CONSUMES / FILE_PRODUCES edges; ORDINV does not depend on ORDVAL. |
| **Failure location** | Analysis Engine – wave planner / dependency graph. |

**Fix strategy**

1. **Add file edges** – From IR `file_dependencies` and `file_access_patterns`, create edges: ORDVAL produces VALID-ORDER-FILE; ORDINV consumes VALID-ORDER-FILE.
2. **Wave ordering** – Programs that consume a file must be in a later wave than programs that produce it. ORDVAL wave_1, ORDINV wave_2 (or equivalent).
3. **Schema** – Extend wave_plan with `file_edges: [{ "producer": "ORDVAL", "file": "VALID-ORDER-FILE", "consumer": "ORDINV" }]`.

**Verification:** Wave plan shows ORDINV depends on ORDVAL (or VALID-ORDER-FILE).

---

#### Bug 14: Copybooks BLOCKED in wave plan

| Field | Value |
|-------|-------|
| **Affected repos** | test3 |
| **Root cause** | Wave planner expects `batch_ORDSTRUC` folder; copybooks are not programs, no batch_* path exists. |
| **Failure location** | Analysis Engine – wave planner; PathResolver for copybooks. |

**Fix strategy**

1. **Classify copybooks** – Copybooks (.cpy) are not programs; do not expect `batch_COPYBOOK` folders.
2. **Path resolution** – For copybooks, resolve to copybook file path or a dedicated copybook directory, not `batch_*`.
3. **Wave plan** – Copybooks in wave_0 or wave_1 as "data" or "schema" nodes; status READY, not BLOCKED.
4. **Config** – Add `is_copybook: true` or type `COPYBOOK` so wave planner skips program-style path resolution.

**Verification:** ORDSTRUC, INVSTRUC, SQLCODES show READY (or equivalent), not BLOCKED.

---

#### Bug 15: db2_ddl.json empty

| Field | Value |
|-------|-------|
| **Affected repos** | test3 |
| **Root cause** | No DDL extraction from embedded SQL; tables inferred but schema empty. |
| **Failure location** | Analysis Engine – SQL / DDL extraction. |

**Fix strategy**

1. **Parse SQL** – From IR `sql_statements`, extract table names from SELECT, INSERT, UPDATE (e.g. CUSTOMER, INVENTORY, ORDER_STATUS).
2. **Infer columns** – From `original_sql` host variables and SELECT/INSERT column lists, infer column names and types.
3. **Populate db2_ddl** – `db2_ddl.tables = [{ "name": "CUSTOMER", "columns": [...] }, ...]`. Allow partial schema.
4. **Optional: external DDL** – If project provides DDL files, merge with inferred schema.

**Verification:** db2_ddl.tables has CUSTOMER, INVENTORY, ORDER_STATUS with at least key columns.

---

#### Bug 16: data_access_patterns misclassification

| Field | Value |
|-------|-------|
| **Affected repos** | test3 |
| **Root cause** | Programs with SQL + file I/O classified as "none" instead of "mixed". |
| **Failure location** | Analysis Engine – classification_report. |

**Fix strategy**

1. **Classification rules** – `sql_heavy` if sql_statements non-empty; `file_heavy` if file_dependencies non-empty; `mixed` if both.
2. **Re-run classifier** – Ensure classification runs after IR is complete and uses IR file/sql metadata.
3. **Defaults** – If uncertain, prefer "mixed" over "none" when either SQL or file access exists.

**Verification:** ORDVAL and ORDINV show `mixed` (or appropriate subtype) in classification_report.

---

#### Bug 17: WS-RETURN-CODE double "Ws" naming

| Field | Value |
|-------|-------|
| **Affected repos** | test1, test2 (possibly) |
| **Root cause** | 01/05-level copybook mapping produces `WsWsReturnCode` instead of `WsReturnCode`. |
| **Failure location** | Conversion Engine – variable/field naming; copybook level handling. |

**Fix strategy**

1. **Level handling** – For 01-level under a group, do not prefix child with parent’s prefix again (e.g. 01 WS-XXX, 05 RETURN-CODE → `wsReturnCode`, not `wsWsReturnCode`).
2. **Deduplicate prefix** – When building Java field name, collapse repeated prefix (e.g. WS-WS- → WS-).
3. **Naming rules** – Document: 01 name becomes prefix; 05+ use suffix only once.

**Verification:** Context has `getWsReturnCode`/`setWsReturnCode`, not `getWsWsReturnCode`.

---

### Fix implementation order

| Priority | Bug | Blocks | Effort (est.) |
|----------|-----|--------|---------------|
| P0 | 1. Gate B/D class closure | All repos | Medium |
| P0 | 2. Manifest dependencies | test1, test2 | Low |
| P1 | 3. Business logic stubbed | test1, test2 | Low (follows P0) |
| P1 | 6. Undeclared variables | test3 | Low |
| P1 | 7. finalize mapping | test3 | Low |
| P1 | 10. IR entry_point | test1 | Low |
| P2 | 4. Loop not preserved | test1, test2 | Medium |
| P2 | 5. Main vs subprogram | test1, test2 | Low |
| P2 | 8. EXECUTE imports | test3 | Medium |
| P2 | 12. batch_schedule | test3 | Medium |
| P2 | 13. File pipeline wave plan | test3 | Medium |
| P3 | 9. File I/O mapping | test3 | High |
| P3 | 11. Orphaned variables | test1 | Low |
| P3 | 14. Copybooks BLOCKED | test3 | Medium |
| P3 | 15. db2_ddl | test3 | Medium |
| P3 | 16. data_access_patterns | test3 | Low |
| P3 | 17. WS-RETURN-CODE naming | test1, test2 | Low |

---

## Appendix B: Analysis Engine Artifacts (Upstream Root Cause)

**Pipeline:** Input COBOL → **Analysis Engine** → IR, blueprint, enriched_manifest, wave_plan → **Conversion Engine** → Java output

If analysis artifacts are wrong or incomplete, the conversion engine has no correct input to work with. The following was validated for test1 (`samples_for_testing/Test-repos-navneeth/test1/`) and test2 (`samples_for_testing/Test-repos-navneeth/test2/`).

### What Analysis Artifacts Get Right ✓

| Artifact | Field | Value | Matches Input? |
|----------|-------|-------|----------------|
| IR (DATEDAYS) | `called_programs` | `["DATECALC"]` | ✓ Yes |
| IR (MAINPROG) | `called_programs` | `["BALQUERY"]` | ✓ Yes (test2) |
| IR (DATEDAYS) | CALL statements | `stype: "CALL"`, `program: "DATECALC"` | ✓ Yes |
| IR (DATECALC) | `called_programs` | `[]` | ✓ Yes |
| IR (BALQUERY) | `called_programs` | `[]` | ✓ Yes (test2) |
| program_summary (DATEDAYS) | `dependencies.called_programs` | `["DATECALC"]` | ✓ Yes |
| program_summary (MAINPROG) | `dependencies.called_programs` | `["BALQUERY"]` | ✓ Yes (test2) |
| wave_plan | DATEDAYS depends on DATECALC | wave_2 depends on wave_1 | ✓ Yes |
| project_dna | Call graph | DATEDAYS → DATECALC | ✓ Yes |
| unified_architecture | DATEDAYS type | MAIN_PROGRAM | ✓ Yes |
| unified_architecture | DATECALC type | SUBPROGRAM | ✓ Yes |
| Data model (IR) | Records, fields, PIC | WORK-FIELDS, LS-INPUT-DATE, etc. | ✓ Yes |
| IR (MAINPROG, test2) | `called_programs` | `["BALQUERY"]` | ✓ Yes |
| IR (BALQUERY, test2) | `called_programs` | `[]` | ✓ Yes |
| program_summary (MAINPROG, test2) | `dependencies.called_programs` | `["BALQUERY"]` | ✓ Yes |
| wave_plan (test2) | MAINPROG depends on BALQUERY | wave_3 depends on wave_2 | ✓ Yes |
| IR (MAINPROG, test2) | `called_programs` | `["BALQUERY"]` | ✓ Yes |
| IR (BALQUERY, test2) | `called_programs` | `[]` | ✓ Yes |
| program_summary (MAINPROG, test2) | `dependencies.called_programs` | `["BALQUERY"]` | ✓ Yes |
| wave_plan (test2) | MAINPROG depends on BALQUERY | wave_3 depends on wave_2 | ✓ Yes |
| unified_architecture (test2) | MainprogService, BalqueryService | 2 services, 2 entities (Account, Response) | ✓ Yes |

### What Analysis Artifacts Get Wrong ✗

#### 1. **enriched_manifest: service dependencies not populated (critical)**

The conversion engine reads `service_def.get('dependencies', [])` from the enriched manifest to inject `@Autowired` for CALL targets.

**test1 (DATEDAYS):**
```json
"name": "DatedaysService",
"mapped_from": "DATEDAYS",
"dependencies": []   // ← WRONG: should be ["DatecalcService"]
```

**test2 (MAINPROG):**
```json
"name": "MainprogService",
"mapped_from": "MAINPROG",
"dependencies": []   // ← WRONG: should be ["BalqueryService"]
```

**IR has:** test1 `called_programs: ["DATECALC"]`, test2 `called_programs: ["BALQUERY"]`  
**Manifest has:** `dependencies: []` for both  
**Cause:** The manifest generator (BlueprintGenerator / enrichment step) does not populate service `dependencies` from IR `called_programs`. The CALL relationship is lost in the handoff.

**Impact:** Conversion engine receives no `service_dependencies` → no `@Autowired` for called services → CALL targets cannot be invoked.

#### 2. **IR: procedure_division.entry_point incorrect for DATECALC**

```json
"procedure_division": {
  "entry_point": "MAIN",   // ← WRONG: DATECALC has no MAIN paragraph
  "paragraphs": [{ "name": "CALC-DAYS", ... }]
}
```

**COBOL:** `PROCEDURE DIVISION USING ... CALC-DAYS.` — first paragraph is CALC-DAYS.  
**IR:** `entry_point: "MAIN"` — assumed default.  
**Impact:** Conversion may look for a non-existent MAIN method; main_method_name resolution could be wrong.

#### 3. **IR: orphaned_variables over-flagged**

DATECALC IR lists all variables (including linkage section) as `orphaned_variables`. Linkage params are passed by the caller, not orphaned. This may affect variable usage analysis.

### Root Cause Chain (test1 subprogram wiring)

```
Analysis Engine (enriched_manifest)
  → DatedaysService.dependencies = []  (never populated from IR called_programs)
    → Conversion Engine (generator.py)
      → service_dependencies = service_def.get('dependencies', [])  → []
        → ServiceGenerator receives service_dependencies=[]
          → Template: {% if service_dependencies %} is false
            → No @Autowired DatecalcService generated
              → DATEDAYS cannot call DATECALC
```

### Recommended Fix (Analysis Engine)

When building the enriched manifest for a service (e.g. DatedaysService), populate `dependencies` from the corresponding IR:

- Read `ir_data.metadata.called_programs` (or `ir_data.called_programs`)
- For each called program name (e.g. "DATECALC"), add the corresponding service name (e.g. "DatecalcService") to the service's `dependencies` array
- Ensure the conversion engine receives `["DatecalcService"]` for DATEDAYS

---

## Evidence

1. **compilation.log**  
   All 58 errors point to methods at top level, not inside a class.

2. **MainprogService.java**  
   Class ends at line 12; all methods start after that.

3. **conversion_2026-03-19.log (lines 14656–14690)**  
   Shows the “Fix the error in the class header” prompt and the LLM response that ends with `}`.

4. **Service template (service.java.j2)**  
   Template expects `execute` and all methods **inside** the class. Final output does not match this structure.

---

## Recommended Fixes

### 1. Healing – class header replacement

- **Option A:** Instruct the LLM to return a class header **without** the closing `}` and let the existing code handle class closure.
- **Option B:** Implement a merge that replaces only the region **between** `public class X {` and the first method, without inserting any extra `}`.
- **Option C:** Disable header-only healing for service classes and fix errors at method level instead.

### 2. Validation and fallback

- Validate that the class body contains the `execute` method (and expected methods) before considering a file “fixed.”
- Add a post-healing structural check (e.g. simple parser) that verifies all methods are inside the class body.

### 3. Service dependencies (Analysis Engine + Conversion Engine)

- **Analysis Engine:** When building `enriched_manifest`, populate each service's `dependencies` array from the corresponding IR `called_programs` (or `metadata.called_programs`). Map program name (e.g. DATECALC) to service name (e.g. DatecalcService).
- **Conversion Engine:** As fallback, if manifest `dependencies` is empty, derive from IR `called_programs` and inject the corresponding services when generating the service class.

---

## Quick Manual Fix (for current output)

To make the current `MainprogService.java` compile:

1. Remove the `}` at line 12.
2. Move the closing `}` to the very end of the file (after `terminate`).
3. Add before `callCalculator`:

   ```java
   @Autowired
   private CalcutilService calcutilService;
   ```

4. Add:

   ```java
   import com.company.cobolconversion.shared.dto.CalcutilProgramContext;
   ```

---

## Appendix A: test1 Validation (2026-03-19)

### Scope

**Input:** `/Users/raghav/Downloads/code_converter/samples_for_testing/Test-repos-navneeth/test1/`  
**Programs:** DATECALC (subprogram), DATEDAYS (main, calls DATECALC)  
**Output:** `output/test1_d63ab55f/20260319_132914/batch/`

### Project behavior

| Program | Role | COBOL Logic |
|---------|------|-------------|
| **DATECALC** | Subprogram | `PROCEDURE DIVISION USING` 3 params; `INTEGER-OF-DATE` to convert dates; computes `CURRENT-DATE-INT - INPUT-DATE-INT`; `GOBACK` |
| **DATEDAYS** | Main | DISPLAY prompt; ACCEPT input; `ACCEPT ... FROM DATE YYYYMMDD`; `CALL 'DATECALC' USING ...`; displays result; IF/ELSE for past/future/same |

### Findings

#### 1. Same Gate B/D healing bug (confirmed)

Both `DatecalcService.java` and `DatedaysService.java` have methods outside the class:

```java
public class DatecalcService {
    // Stateless service: no fields required.
}   // ← premature closure

public DatecalcProgramContext execute(...) { ... }   // orphaned
public void calcDays(...) { ... }                    // orphaned
```

**compilation.log:** `class, interface, enum, or record expected` at lines 13, 19, 21, 23, 24, 30, 32 (Datecalc); similar for Datedays.

**Conclusion:** Same root cause as MAINPROG; not isolated to one project.

#### 2. Business logic stubbed

| COBOL | Java output |
|-------|-------------|
| DATECALC: INTEGER-OF-DATE, compute days diff | `throw new UnsupportedOperationException("Method calcDays stubbed by Gate B Deep Agent")` |
| DATEDAYS: mainLogic with DISPLAY, ACCEPT, CALL, IF/ELSE | `throw new UnsupportedOperationException("Method mainLogic stubbed by Gate B Deep Agent")` |

**Cause:** Gate B Deep Agent / healing path falls back to stubbing when it cannot generate valid code; combined with the class-structure bug, the generated code never reaches a compilable state before stubbing.

#### 3. Subprogram call not wired

- **COBOL:** `CALL 'DATECALC' USING INPUT-DATE CURRENT-DATE-DATA DAYS-DIFFERENCE`
- **Java:** `DatedaysService` has no `@Autowired DatecalcService` and does not invoke it.

**Cause:** Same as MAINPROG → CalcutilService: `service_dependencies` or wiring logic does not inject the called subprogram’s service into the caller.

#### 4. Program structure

- **COBOL:** DATEDAYS is the main entry; DATECALC is a subprogram invoked only via CALL.
- **Java:** Both `DatecalcRunner` and `DatedaysRunner` are `CommandLineRunner`s; both would run on startup.

**Cause:** Conversion treats each program as a standalone main; no distinction between main entry vs. subprogram-only.

### RCA summary (test1)

| Issue | Root cause | Same as MAINPROG? |
|-------|------------|-------------------|
| Compilation failures | Gate B/D healing closes class early; methods orphaned | ✓ Yes |
| Stubbed business logic | Healing fallback to stubbing | ✓ Yes (same path) |
| Missing DatecalcService | Subprogram not injected into caller | ✓ Yes (CalcutilService) |
| Both as CommandLineRunner | No main vs subprogram distinction | New pattern |

---

## Appendix C: test2 Validation (2026-03-19)

### Scope

**Input:** `/Users/raghav/Downloads/code_converter/samples_for_testing/Test-repos-navneeth/test2/`  
**Programs:** MAINPROG (main), BALQUERY (subprogram); copybooks ACCOUNT.cpy, RESPONSE.cpy  
**Analysis output:** `Code_converter_analysis/.../output/test2/analysis/`  
**Conversion output:** Not yet run (wave_plan shows NOT_STARTED for all programs)

### Project behavior

| Program | Role | COBOL Logic |
|---------|------|-------------|
| **MAINPROG** | Main | Bank account inquiry; DISPLAY prompts; ACCEPT account number; **CALL 'BALQUERY' USING WS-INPUT-ACCOUNT INQUIRY-RESPONSE**; EVALUATE for RESP-SUCCESS/NOT-FOUND/OTHER; PERFORM UNTIL WS-CONTINUE = 'N' |
| **BALQUERY** | Subprogram | `PROCEDURE DIVISION USING LS-ACCOUNT-NUMBER LS-RESPONSE`; simulates account lookup (1234567890, 9876543210); PREPARE-RESPONSE; GOBACK |
| **ACCOUNT.cpy** | Copybook | ACCOUNT-RECORD (ACCT-NUMBER, ACCT-HOLDER-NAME, ACCT-TYPE, ACCT-BALANCE, ACCT-STATUS) |
| **RESPONSE.cpy** | Copybook | INQUIRY-RESPONSE (RESP-CODE, RESP-MESSAGE, RESP-BALANCE) |

**Flow:** MAINPROG → CALL 'BALQUERY' → BALQUERY returns balance via linkage.

### Analysis Engine artifacts validation

#### Correct

- **IR MAINPROG:** `called_programs: ["BALQUERY"]`, `call_frequency: {"BALQUERY": 1}`
- **IR BALQUERY:** `called_programs: []` (correct — no calls)
- **program_summary MAINPROG:** `dependencies.called_programs: ["BALQUERY"]`
- **program_summary BALQUERY:** `dependencies.called_programs: []`
- **wave_plan:** MAINPROG depends on BALQUERY; wave ordering wave_2=BALQUERY, wave_3=MAINPROG
- **unified_architecture:** 2 services (MainprogService, BalqueryService), 2 shared entities (Account, Response)
- **Data model:** Records and fields correctly represent copybooks and working storage

#### Incorrect (same as test1)

| Artifact | Issue | Evidence |
|----------|-------|----------|
| **enriched_manifest** | `MainprogService.dependencies: []` | Should be `["BalqueryService"]` based on IR `called_programs` |
| **blueprint** | Same empty `dependencies` | MainprogService has no service dependencies |
| **generation_manifest** | Same empty `dependencies` | Propagated from blueprint |

**Root cause:** Analysis Engine manifest generator does not populate service `dependencies` from IR `metadata.called_programs`. Same systemic bug as test1 (Appendix B).

### Wave plan note

Wave plan includes ACCOUNT and RESPONSE as wave_1 "programs" (copybooks). Conversion engine typically converts COBOL programs (MAINPROG, BALQUERY) to services; copybooks produce shared entities (Account, Response). No issue for this RCA.

### Predicted conversion outcomes (when run)

If conversion is run for test2, we expect:

1. **Gate B/D healing bug:** MainprogService and BalqueryService will likely exhibit the same class-closure corruption (methods outside class).
2. **Missing BalqueryService:** MainprogService will have no `@Autowired BalqueryService` because manifest `dependencies` is empty.
3. **Stubbed business logic:** `callBalanceQuery` and other methods may be stubbed if healing path activates.

### RCA summary (test2)

| Issue | Root cause | Same as test1? |
|-------|------------|----------------|
| Empty MainprogService.dependencies | Analysis Engine manifest not populated from IR `called_programs` | ✓ Yes |
| Predicted: no @Autowired BalqueryService | Conversion reads empty dependencies from manifest | ✓ Yes |
| Predicted: Gate B/D class closure | If healing invoked on conversion | ✓ Yes |

### Conclusion

test2 validates that the **Analysis Engine artifact bug (empty service dependencies) is systemic** across projects. The IR correctly captures MAINPROG → BALQUERY, but the manifest does not propagate it. Conversion has not run; predicted failures align with test1 pattern.

---

## Appendix D: test3 Validation (2026-03-19)

### Scope

**Input:** `/Users/raghav/Downloads/code_converter/samples_for_testing/Test-repos-navneeth/test3/`  
**Programs:** ORDVAL, ORDINV (batch DB2); copybooks ORDSTRUC.cpy, INVSTRUC.cpy, SQLCODES.cpy; JCL EXECUTE.jcl  
**Analysis output:** `Code_converter_analysis/.../output/test3/analysis/`  
**Conversion output:** `output/test3/20260319_140012/batch/wave_2/` — **run, FAILED** (ORDVAL 41 errors, ORDINV 79 errors, EXECUTE 11 errors)

### Project behavior

| Program | Role | COBOL Logic |
|---------|------|-------------|
| **ORDVAL** | Batch | Reads ORDER-FILE; validates customers via EXEC SQL SELECT FROM CUSTOMER; writes VALID-ORDER-FILE or ERROR-ORDER-FILE. No CALL to other programs. |
| **ORDINV** | Batch | Reads VALID-ORDER-FILE (output of ORDVAL); EXEC SQL SELECT/UPDATE INVENTORY, INSERT ORDER_STATUS; writes UPDATED-FILE. No CALL to other programs. |
| **Copybooks** | ORDSTRUC, INVSTRUC, SQLCODES | Shared data structures |
| **JCL** | EXECUTE.jcl | STEP010: RUN PROGRAM(ORDVAL); STEP020: RUN PROGRAM(ORDINV) with COND=(4,LT,STEP010). File pipeline. |

**Flow:** ORDVAL → VALID-ORDER-FILE → ORDINV. **File-based pipeline, no inter-program CALL.**

### Analysis Engine artifacts — thorough validation

#### Correct ✓

| Artifact | Field / Content | Verdict |
|----------|-----------------|---------|
| **IR ORDVAL** | `called_programs: []`, `file_dependencies: ["ORDER-FILE","VALID-ORDER-FILE","ERROR-ORDER-FILE"]` | ✓ |
| **IR ORDVAL** | `file_access_patterns`: ORDER-FILE (OPEN-INPUT, READ, CLOSE), VALID-ORDER-FILE (OPEN-OUTPUT, WRITE, CLOSE) | ✓ |
| **IR ORDINV** | `file_dependencies: ["VALID-ORDER-FILE","UPDATED-FILE"]` — shared VALID-ORDER-FILE correctly captured | ✓ |
| **IR ORDINV** | `sql_statements`: SELECT (INVENTORY), UPDATE (INVENTORY), INSERT (ORDER_STATUS ×2); `original_sql` preserved | ✓ |
| **IR ORDVAL** | `sql_statements`: SELECT FROM CUSTOMER; `original_sql` preserved | ✓ |
| **project_dna** | Edges: ORDVAL→CUSTOMER (DB2_TABLE), ORDINV→INVENTORY, ORDER_STATUS (DB2_TABLE) | ✓ |
| **JCL metadata** | `inline_dd` SYSTSIN: "RUN PROGRAM(ORDVAL) PLAN(ORDVAL)", "RUN PROGRAM(ORDINV) PLAN(ORDINV)" | ✓ |
| **Enriched manifest** | SQL propagated with `sql_type`, `original_sql` in method snippets | ✓ |
| **Copybook mapping** | ORDVAL→ORDSTRUC, INVSTRUC; ORDINV→SQLCODES; unified_architecture entities | ✓ |
| **Procedure division** | Paragraphs (0000-MAIN-PROCESS, 1000-INITIALIZE, 2100-VALIDATE-CUSTOMER, etc.); paragraph_dependencies | ✓ |
| **Manifest dependencies** | `OrdvalService.dependencies: []`, `OrdinvService.dependencies: []` — correct (no CALL) | ✓ |

#### Gaps / issues ✗

| Issue | Details | Impact |
|-------|---------|--------|
| **batch_schedule.json** | `"sequence": [], "steps": []` — empty | Conversion engine may not know execution order (ORDVAL before ORDINV). Batch runner generation could use wrong order. |
| **File pipeline not in wave plan** | ORDVAL and ORDINV both in wave_2 with `dependents: []`. No edge ORDINV→ORDVAL via VALID-ORDER-FILE. | Wave plan does not encode file-data dependency. For batch execution, ORDVAL must run before ORDINV. |
| **Copybooks BLOCKED in wave_1** | ORDSTRUC, INVSTRUC, SQLCODES status=BLOCKED: "PathResolver resolved to non-existent directory: .../batch_ORDSTRUC". | Wave planner treats copybooks as programs and expects `batch_ORDSTRUC` etc. Copybooks are not programs; no batch_* folder exists. |
| **db2_ddl.json** | `"tables": []` — no DDL extracted from embedded SQL | CUSTOMER, INVENTORY, ORDER_STATUS tables inferred from SQL but no schema. Conversion may need DDL for entity/repository generation. |
| **data_access_patterns** | `classification_report`: sql_heavy=0, file_heavy=0, mixed=0, none=2 | Both programs have SQL + file I/O; should be "mixed". Misclassification. |

#### Not applicable

- **Subprogram wiring bug:** test3 has no CALL. Empty `dependencies` is correct.

### Comparison to test1/test2

| Aspect | test1 / test2 | test3 |
|--------|----------------|-------|
| Inter-program relationship | CALL (DATEDAYS→DATECALC, MAINPROG→BALQUERY) | File pipeline (ORDVAL→file→ORDINV) |
| IR `called_programs` | Non-empty | Empty (correct) |
| Manifest `dependencies: []` | **Wrong** | **Correct** |
| Subprogram wiring issue | Yes | No |
| **New for test3** | — | batch_schedule empty; file pipeline ordering not in wave plan; copybooks BLOCKED |

### Actual conversion outcomes (confirmed)

1. **Gate B/D healing bug:** ✓ Confirmed — OrdvalService and OrdinvService both have methods orphaned; ORDVAL 41 errors, ORDINV 79 errors.
2. **No subprogram wiring issue:** N/A — no CALLs.
3. **Batch execution order:** batch_schedule empty; EXECUTE module also fails (11 errors: missing OrdvalProgramContext, DataAccessResourceFailureException imports).
4. **SQL/File conversion:** READ/WRITE throw `IllegalStateException` or TODO; file I/O not mapped to repository. Additional: OrdinvService has undeclared `inventory`, `inventoryOpt`; `finalize` wrongly mapped to `Object.finalize`.

### RCA summary (test3)

| Issue | Root cause | Same as test1/test2? |
|-------|------------|----------------------|
| Empty service dependencies | Correct for test3 | N/A |
| batch_schedule empty | JCL→batch_schedule pipeline not populated | New — test3 |
| File pipeline not in wave plan | No FILE_CONSUMES/PRODUCES edge between ORDVAL/ORDINV | New — test3 |
| Copybooks BLOCKED | Wave planner expects batch_* path for copybooks | New — test3 |
| db2_ddl empty | No DDL extraction from SQL | New — test3 |
| Gate B/D class closure | Healing invoked; methods orphaned | ✓ Yes |

### Conclusion

test3 validates a **different pattern**: file-based batch pipeline with embedded SQL. **Thorough analysis** shows: IR (file deps, SQL, procedure division), JCL inline programs, and manifest are largely correct. **New gaps**: empty batch_schedule, file-pipeline ordering not in wave plan, copybooks incorrectly BLOCKED, db2_ddl empty. Subprogram wiring bug does not apply.
