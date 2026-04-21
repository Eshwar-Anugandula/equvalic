# Conversion Fix Strategy

**Status:** Draft  
**Date:** 2026-03-19  
**Related:** [CONVERSION_FAILURE_RCA.md](CONVERSION_FAILURE_RCA.md)

---

## 1. Strategy Overview

This document outlines a phased strategy to fix the COBOL-to-Java conversion failures identified in the RCA. Fixes are ordered by **impact vs effort**: first unblock builds, then address systemic gaps, then improve quality.

### Guiding principles

- **Fix compilation first** — no further validation or P1/P2 work is useful until builds succeed.
- **Prevent at source > heal at runtime** — prefer fixes in generation/Analysis Engine over Gate D fallbacks.
- **Validate incrementally** — confirm each phase on test1, test2, test3 before advancing.

---

## 2. Phase 0: Immediate Compilation Blockers (Already Addressed)

**Goal:** Ensure per-program builds pass so downstream phases can be tested.

| # | Issue | Location | Approach | Status |
|---|-------|----------|----------|--------|
| 0.1 | Unclosed constructor (ORDINV) | `gate_d_deep_agent.py` | Fallback: insert `}` before `execute()`/`mainProcess()` when constructor has no closing brace | ✓ Implemented |
| 0.2 | CobolFileStatusException `fileStatus` not initialized | `gate_d_deep_agent.py` | Fallback: replace `private final String fileStatus` with `private String fileStatus = ""`; add constructors if missing | ✓ Implemented |
| 0.3 | Service class not public (BALQUERYService) | `gate_d_deep_agent.py` | Fallback: find declaring file, change `class XService` → `public class XService` | ✓ Implemented |

**Verification:** Re-run conversion on test1, test2, test3; confirm no "illegal start of expression", "fileStatus not initialized", or "is not public" errors.

**Follow-up (preventive):** Move these fixes upstream where possible:
- **0.1:** Ensure service/constructor templates and LLM splicing never omit the constructor `}` (e.g., in `gate_d_deep_agent.py` regeneration or service template).
- **0.2:** Emit correct `CobolFileStatusException` (non-final field + constructors) from taxonomy generator; fix or add emission in `exception_mapping` / generator.
- **0.3:** Ensure all service classes are generated with `public` modifier; trace where `class BALQUERYService` is produced (template vs LLM) and fix.

---

## 3. Phase 1: Systemic P1 Fixes (High Impact)

**Goal:** Fix the most impactful bugs affecting correctness and wiring.

### 3.1 Bug 6 — Undeclared variables (`inventory`, `inventoryOpt`, etc.)

| Aspect | Detail |
|--------|--------|
| **Symptom** | OrdinvService references `inventory`, `inventoryOpt` that are not declared. |
| **Root cause** | LLM or template emits repository usage without proper variable declarations; variable registry / type context may not provide entity types. |
| **Strategy** | 1. Audit `ServiceGenerator` / Gate D prompts for repository-based code. 2. Ensure entity types (e.g. `Inventory`) are in blueprint / type context. 3. Add deterministic healer: detect "cannot find symbol" for known entity names and inject `Optional<Entity> var = repo.findById(...)` or equivalent. |
| **Owner** | Conversion engine (service generator, Gate D). |
| **Success** | OrdinvService compiles with no "cannot find symbol" for `inventory`/`inventoryOpt`. |

### 3.2 Bug 7 — `finalize` vs `3000-FINALIZE` mapping

| Aspect | Detail |
|--------|--------|
| **Symptom** | COBOL paragraph `3000-FINALIZE` mapped to Java `Object.finalize()`. |
| **Root cause** | Name collision: "finalize" interpreted as method override. |
| **Strategy** | 1. In paragraph→method mapping, treat `3000-FINALIZE` as `finalize_impl` or `doFinalize` (or similar). 2. Add reserved-name list: `finalize`, `clone`, `equals`, etc. → mapped to `doFinalize`, etc. 3. Gate D fallback: detect "finalize() overrides Object.finalize" and rename to `doFinalize`. |
| **Owner** | Conversion engine (method naming, blueprint). |
| **Success** | `3000-FINALIZE` produces `doFinalize()` or equivalent; no override of `Object.finalize()`. |

### 3.3 Bug 10 — IR `procedure_division.entry_point` incorrect

| Aspect | Detail |
|--------|--------|
| **Symptom** | DATECALC IR has `entry_point: "MAIN"` but actual entry is `CALC-DAYS`. |
| **Root cause** | Analysis engine (IR generator) infers entry point from wrong source (e.g., first paragraph vs. PROCEDURE DIVISION entry). |
| **Strategy** | 1. Inspect IR generation (control_flow / procedure_division) for entry point logic. 2. Use COBOL PROCEDURE DIVISION entry semantics (first executed paragraph) or explicit ENTRY if present. 3. Add validation: compare IR entry_point to COBOL AST. |
| **Owner** | Analysis Engine. |
| **Success** | DATECALC IR shows correct `entry_point`; blueprint main method matches COBOL entry. |

---

## 4. Phase 2: Structural P2 Fixes (Medium Impact)

**Goal:** Correct batch orchestration and manifest so pipelines and copybooks work.

### 4.1 Bug 12 — `batch_schedule` empty

| Aspect | Detail |
|--------|--------|
| **Symptom** | `batch_schedule.json` has `sequence: []`, `steps: []`. |
| **Root cause** | JCL→batch_schedule pipeline not populated; JCL steps not converted to schedule. |
| **Strategy** | 1. Add JCL parser/emitter that maps JCL steps to batch_schedule steps. 2. Extract STEP names, PROGRAM names, COND, etc. from JCL. 3. Ensure conversion engine reads batch_schedule for execution order. |
| **Owner** | Analysis Engine (JCL processing), Conversion Engine (batch runner). |
| **Success** | batch_schedule has steps for ORDVAL, ORDINV with correct order. |

### 4.2 Bug 13 — File pipeline not in wave plan

| Aspect | Detail |
|--------|--------|
| **Symptom** | ORDVAL and ORDINV both in wave_2 with no dependency; ORDINV consumes VALID-ORDER-FILE produced by ORDVAL. |
| **Root cause** | Wave plan uses only `called_programs`; no FILE_CONSUMES/PRODUCES or file-dependency edges. |
| **Strategy** | 1. Extend wave plan model: add file-dependency edges (e.g. ORDINV consumes VALID-ORDER-FILE produced by ORDVAL). 2. Derive ordering from IR `file_dependencies` and `file_access_patterns`. 3. Ensure ORDVAL precedes ORDINV in wave/step order. |
| **Owner** | Analysis Engine (wave planner). |
| **Success** | Wave plan reflects ORDVAL→ORDINV file pipeline; conversion runs ORDVAL before ORDINV. |

### 4.3 Bug 14 — Copybooks BLOCKED

| Aspect | Detail |
|--------|--------|
| **Symptom** | Copybooks (ORDSTRUC, INVSTRUC, SQLCODES) status=BLOCKED due to PathResolver expecting `batch_ORDSTRUC` etc. |
| **Root cause** | Copybooks treated as programs; wave planner expects batch_* folder. |
| **Strategy** | 1. Distinguish copybooks from programs in wave planner. 2. Copybooks: resolve to source path (e.g. `ORDSTRUC.cpy`), no batch_* expectation. 3. Option: separate wave_0 "copybooks" that produce shared types only, not runnable programs. |
| **Owner** | Analysis Engine (PathResolver, wave planner). |
| **Success** | Copybooks resolved; no BLOCKED for copybook-only items. |

---

## 5. Phase 3: Quality P3 Fixes (Lower Priority)

**Goal:** Improve correctness and maintainability.

### 5.1 Bug 9 — File I/O → repository mapping

| Aspect | Detail |
|--------|--------|
| **Symptom** | READ/WRITE throw or TODO; no repository.save/findById for file-backed records. |
| **Strategy** | Map COBOL files to entities/repositories; emit repository calls for READ/WRITE. Requires db2_ddl or equivalent schema. |
| **Owner** | Conversion engine. |

### 5.2 Bug 11 — Orphaned variables over-flagged

| Aspect | Detail |
|--------|--------|
| **Symptom** | Variable registry or validation flags variables as orphaned when they are used. |
| **Strategy** | Audit orphan detection logic; align with IR and blueprint usage. |
| **Owner** | Analysis / Conversion engine. |

### 5.3 Bug 15 — `db2_ddl` empty

| Aspect | Detail |
|--------|--------|
| **Symptom** | No DDL extracted from embedded SQL; `tables: []`. |
| **Strategy** | Add SQL parser that infers table/column structure from `EXEC SQL` statements; emit minimal DDL or schema for entity generation. |
| **Owner** | Analysis Engine. |

### 5.4 Bug 16 — `data_access_patterns` misclassification

| Aspect | Detail |
|--------|--------|
| **Symptom** | ORDVAL/ORDINV classified as "none" instead of "mixed" (SQL + file I/O). |
| **Strategy** | Fix classification logic using IR file_access_patterns and sql_statements. |
| **Owner** | Analysis Engine. |

### 5.5 Bug 17 — WS-RETURN-CODE double "Ws" naming

| Aspect | Detail |
|--------|--------|
| **Symptom** | `setWsWsReturnCode` / `getWsWsReturnCode` (double prefix). |
| **Strategy** | Fix 01/05-level copybook mapping; deduplicate working-storage prefix in getters/setters. |
| **Owner** | Conversion engine (context generator, naming). |

---

## 6. Cross-Module Dependencies (Structural)

**Symptom:** MAINPROG in main-module cannot import BalqueryProgramContext, BalqueryService from BALQUERY's shared/util modules (separate Maven modules).

| Aspect | Detail |
|--------|--------|
| **Root cause** | Each program gets its own Maven project; no inter-program module dependencies. |
| **Strategy options** | A) **Consolidated project:** Single multi-module build with shared, util-mainprog, util-balquery, etc., and cross-module deps. B) **POM generation:** When program A calls B, add B's jar as dependency to A's POM. C) **Shared artifact:** Publish BALQUERY's shared-module as artifact; MAINPROG depends on it. |
| **Effort** | High — touches project structure, POM generation, batch output layout. |
| **Success** | MAINPROG compiles with BalqueryService and BalqueryProgramContext resolved. |

**Recommendation:** Defer until P1/P2 are done; then design based on whether batch output is single-project or multi-project.

---

## 7. Implementation Order

```
Phase 0 (Done)     → Compilation blockers (fallback fixes)
       ↓
Phase 1            → Bug 6, 7, 10 (undeclared vars, finalize, entry_point)
       ↓
Phase 2            → Bug 12, 13, 14 (batch_schedule, file pipeline, copybooks)
       ↓
Phase 3            → Bug 9, 11, 15, 16, 17 (file I/O, orphans, DDL, patterns, naming)
       ↓
Structural         → Cross-module dependencies (POM / project layout)
```

### Phase 1 sequence (recommended)

1. **Bug 10** (entry_point) — Analysis Engine; unblocks correct main method.
2. **Bug 7** (finalize) — Conversion engine; quick rename/mapping fix.
3. **Bug 6** (undeclared vars) — Conversion engine; requires type context / healer.

### Phase 2 sequence (recommended)

1. **Bug 14** (copybooks BLOCKED) — Unblocks wave plan.
2. **Bug 13** (file pipeline) — Unblocks correct batch ordering.
3. **Bug 12** (batch_schedule) — Enables batch runner generation.

---

## 8. Success Criteria by Phase

| Phase | Criteria |
|-------|----------|
| **0** | test1, test2, test3: all per-program Maven builds succeed; no healer fallback errors. |
| **1** | test1: DATECALC main method correct; test3: OrdinvService compiles, no finalize override. |
| **2** | test3: batch_schedule populated; wave plan shows ORDVAL→ORDINV; copybooks not BLOCKED. |
| **3** | test3: READ/WRITE mapped where possible; no orphan false positives; db2_ddl or schema present; WS-RETURN-CODE naming correct. |
| **Structural** | test2: MAINPROG builds and runs with BALQUERY as dependency. |

---

## 9. Testing Strategy

- **Per-phase:** Re-run full pipeline (Analysis → Conversion) on test1, test2, test3.
- **Regression:** Keep existing test fixtures; add assertions for new behaviors (e.g. batch_schedule non-empty).
- **Integration:** End-to-end run: COBOL in → Java out → `mvn compile` succeeds for each program.

---

## 10. Risk and Mitigation

| Risk | Mitigation |
|------|------------|
| Phase 1 changes break test3 | Run all three repos after each fix; roll back if regressions. |
| Analysis Engine changes affect downstream | Version IR schema if needed; conversion engine checks version. |
| Cross-module deps require large refactor | Phase as optional; document workaround (manual POM edit) until implemented. |

---

## 11. Document History

| Date | Change |
|------|--------|
| 2026-03-19 | Initial strategy; Phase 0 marked done; P1–P3 and structural phases defined. |
