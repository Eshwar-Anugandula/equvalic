# Conversion Analysis — test1, test2, test3

**Date:** 2026-03-19  
**Input:** `samples_for_testing/Test-repos-navneeth/test1`, `test2`, `test3`  
**Output:** `code-converter-cobol-java/backend_conversion_engine/output/test{N}/20260319_*`  
**Purpose:** Verify Phase 1 fixes (Bug 6, 7, 10) and compile status after re-conversion

---

## Executive Summary

| Fix / Check | Status | Notes |
|-------------|--------|-------|
| **Bug 7: finalize → doFinalize** | ✅ **WORKING** | All test3 service files use `doFinalize()`; no `finalize` override |
| **Bug 10: IR entry_point** | ⚠️ Partial | DATECALC execute() correctly calls `calcDays()`; IR still has `entry_point: "MAIN"` |
| **Bug 6: Undeclared vars** | ❌ **NOT FIXED** | OrdinvService `checkInventory` uses `inventory` without declaration; malformed TODO |
| **Standalone program builds** | ✅ DATECALC, BALQUERY | Single-program projects compile |
| **Cross-module builds** | ❌ All fail | DATEDAYS, MAINPROG, EXECUTE fail due to missing inter-program dependencies |
| **ORDINV build** | ❌ Fails | "illegal start of expression" at line 122 — orphaned `.filter()` from TODO |

---

## 1. Bug 7 (finalize → doFinalize) — ✅ VERIFIED WORKING

### Evidence

- **Grep for `finalize(`** in output: 0 matches (no override)
- **Grep for `doFinalize`**: 4 matches in test3

| File | Method / Call |
|------|----------------|
| ORDVAL/util-module/.../OrdvalService.java | `doFinalize(ctx)` call, `public void doFinalize(...)` |
| ORDINV/main-module/.../OrdinvService.java | `doFinalize(ctx)` call, `public void doFinalize(...)` |
| EXECUTE/util-module/.../OrdvalService.java | `doFinalize(ctx)` call, `public void doFinalize(...)` |
| EXECUTE/main-module/.../OrdinvService.java | `doFinalize(ctx)` call, `public void doFinalize(...)` |

### Conclusion

All `3000-FINALIZE` paragraphs are now mapped to `doFinalize()`. No `Object.finalize()` override. **Bug 7 fix is fully effective.**

---

## 2. Bug 10 (IR entry_point) — ⚠️ Partial

### DATECALC

- **IR:** `entry_point: "MAIN"` (unchanged)
- **COBOL:** PROCEDURE DIVISION starts at CALC-DAYS
- **Generated execute():** Calls `calcDays(ctx)` directly ✅

The conversion engine correctly invokes the first/actual paragraph (`calcDays`) in the service `execute()` method, even though IR `entry_point` is still "MAIN". The Java output is correct. IR fix would improve consistency but is not blocking.

---

## 3. Bug 6 (Undeclared variables) — ❌ NOT FIXED

### OrdinvService.checkInventory (lines 111–145)

**Problem:** Uses `inventory` and `inventoryOpt` without declaring them.

**Current code (simplified):**

```java
// TODO: Repository not available — Inventory inventory = inventoryRepository.findAll().stream()
        .filter(inv -> productId != null && productId.equals(inv.getProductId()))
        .findFirst()
        .orElse(null);

if (inventory == null) {   // ERROR: inventory not declared
    ...
} else {
    ctx.setSqlAvailableQty(inventory.getAvailableQty());
}
```

**Issues:**

1. The declaration is inside a TODO comment, so `inventory` is never declared.
2. Lines 122–124 (`.filter(...).findFirst().orElse(null)`) are **not** commented — they are orphaned expressions and trigger `illegal start of expression` at line 122.

**Required fix (Bug 6 Gate D fallback):**

- Either uncomment and complete the declaration and chain, or
- Add a Gate D fallback that detects `cannot find symbol` for `inventory` (and similar) and injects `Inventory inventory = inventoryRepository.findById(...).orElse(null)` (or equivalent).

---

## 4. Compilation Results

### Per-project status

| Project | Path | Result | Error |
|---------|------|--------|------|
| **test1 DATECALC** | `test1/.../wave_1/DATECALC` | ✅ SUCCESS | — |
| **test1 DATEDAYS** | `test1/.../wave_2/DATEDAYS` | ❌ FAIL | `cannot find symbol: class DatecalcService` |
| **test2 BALQUERY** | `test2/.../wave_2/BALQUERY` | ✅ SUCCESS | — |
| **test2 MAINPROG** | `test2/.../wave_3/MAINPROG` | ❌ FAIL | `cannot find symbol: BalqueryService`, `BalqueryProgramContext` |
| **test3 ORDVAL** | `test3/.../wave_2/ORDVAL` | ❌ FAIL | `cannot find symbol: OrdvalProgramContext`, `DataAccessResourceFailureException` (layout/module) |
| **test3 ORDINV** | `test3/.../wave_2/ORDINV` | ❌ FAIL | `illegal start of expression` at line 122 |
| **test3 EXECUTE** | `test3/.../wave_2/EXECUTE` | ❌ FAIL | Same module/class resolution issues |

### Root causes

1. **Cross-module dependencies (test1, test2):**
   - DATEDAYS needs DatecalcService; MAINPROG needs BalqueryService/BalqueryProgramContext.
   - No Maven dependencies or shared JARs for these across programs → structural / POM issue (Phase 4).

2. **ORDINV (Bug 6):**
   - Malformed TODO: declaration in comment, continuation as code → syntax error.
   - `inventory` used without declaration → semantic error once syntax is fixed.

3. **ORDVAL / EXECUTE:**
   - `OrdvalProgramContext`, `DataAccessResourceFailureException` unresolved (package/layout/module).

---

## 5. Other Observations

### Subprogram wiring (test2)

- MainprogService has `@Autowired BalqueryService` and uses it.
- Manifest dependencies appear to be wired for subprogram injection.

### DATECALC entry flow

- Executes `calcDays(ctx)` directly.
- Entry flow for DATECALC is correct despite IR `entry_point` still being "MAIN".

---

## 6. Recommendations

### Immediate (Bug 6)

1. **OrdinvService.checkInventory**
   - Either emit proper repository lookup code (when repository is available), or
   - Emit a stub that declares `inventory` (e.g. `Inventory inventory = null;`) so the code compiles and uses a clear TODO.

2. **Avoid orphaned chain code**
   - Ensure continuation lines (`.filter(...)`, etc.) are either fully part of a comment or fully part of executable code, not mixed.

### Short-term (Gate D fallback)

- Implement Gate D fallback for `cannot find symbol` when the symbol is a known entity (e.g. `inventory`): inject `Optional<Entity> var = repo.findById(...)` (or equivalent).

### Medium-term (structural)

- Add proper Maven module dependencies for:
  - DATEDAYS → DatecalcService (test1)
  - MAINPROG → BalqueryService, BalqueryProgramContext (test2)
- Resolve OrdvalProgramContext and DataAccessResourceFailureException in test3 layout/modules.

---

## 7. Appendix: File Locations

| Artifact | Path |
|----------|------|
| test1 output | `output/test1/20260319_172753/batch/` |
| test2 output | `output/test2/20260319_173015/batch/` |
| test3 output | `output/test3/20260319_173317/batch/` |
| OrdinvService | `.../ORDINV/main-module/.../OrdinvService.java` |
| OrdvalService | `.../ORDVAL/util-module/.../OrdvalService.java` |
