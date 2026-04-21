# Critical Analysis: Wave Planning & One-Repo-Per-File Model

**Date:** 2026-03-19  
**Scope:** Is file-by-file conversion in waves valid? Is one Maven project per COBOL file correct?

---

## Executive Summary

**The current model is fundamentally broken for repositories with inter-program dependencies.** Wave planning gets the *order* right (callees before callers), but the *output structure* creates isolated Maven projects with no cross-dependency wiring. Programs that call other programs cannot compile because the callee's classes are in a different project and are never added to the caller's classpath.

---

## 1. Current Model: What Actually Happens

### 1.1 Output Structure

```
output/{project}/{run_id}/batch/
├── wave_1/
│   ├── DATECALC/          ← Full Maven project (pom, shared, util, main)
│   └── (other leaf programs)
├── wave_2/
│   └── DATEDAYS/          ← Full Maven project (calls DATECALC)
└── wave_3/
    └── MAINPROG/          ← Full Maven project (calls BALQUERY)
```

**Each COBOL program → one Maven multi-module project.** No shared parent. No cross-project references.

### 1.2 Dependency Flow

| Caller | Callee | Generated Code | Compilation |
|--------|--------|-----------------|-------------|
| DATEDAYS | DATECALC | `datecalcService.calcDays(ctx)` | ❌ **FAILS** — DatecalcService not on classpath |
| MAINPROG | BALQUERY | `balqueryService.execute(ctx)` | ❌ **FAILS** — BalqueryService not on classpath |
| EXECUTE | ORDVAL, ORDINV | Uses OrdvalService, OrdinvService, OrdvalProgramContext | ❌ **FAILS** — OrdvalProgramContext in ORDVAL project |

---

## 2. Can We Convert File-by-File in Waves?

### 2.1 Generation (Code Output)

**Yes.** Each program can be *generated* independently. The Conversion Engine has:
- Blueprint with service interfaces (from enriched manifest)
- IR with control flow, data model
- Dependencies from `called_programs` → we generate `@Autowired BalqueryService`

We don't need BALQUERY's *compiled* output to generate MAINPROG's code. We only need to know BalqueryService's interface (method signatures). That comes from the Analysis Engine (blueprint, manifest).

### 2.2 Compilation (Maven Build)

**No.** MAINPROG's Maven project runs `mvn compile` in isolation. Its classpath includes:
- shared-module (MAINPROG's own)
- util-module (MAINPROG's own)
- Spring, Lombok, etc.

It does **not** include BALQUERY's jar. So `BalqueryService` and `BalqueryProgramContext` cannot be resolved. **Compilation fails.**

### 2.3 Conclusion

| Phase | File-by-file in waves? | Why |
|-------|------------------------|-----|
| **Generation** | ✅ Works | Each program's Java is generated from IR + manifest; no need for callee's compiled output |
| **Compilation** | ❌ Fails | Each project is isolated; caller references callee's classes that don't exist in caller's classpath |
| **Testing / Run** | ❌ Fails | Same — cannot run MAINPROG if it can't compile |

---

## 3. Is One Repo Per File Correct?

### 3.1 The Design Intent

One project per program allows:
- **Parallel conversion** — Convert DATECALC and BALQUERY simultaneously (same wave)
- **Incremental delivery** — Ship wave 1 programs first
- **Isolated rollback** — Fix one program without touching others

### 3.2 The Fatal Flaw

**CALL relationships create compile-time dependencies.** In Java:
- MAINPROG's `MainprogService` has `private final BalqueryService balqueryService`
- The compiler must resolve `BalqueryService` and `BalqueryProgramContext`
- These types are defined in BALQUERY's project
- MAINPROG's project does not depend on BALQUERY's project

So **one project per program is only valid if**:
1. We add Maven dependencies: MAINPROG's pom.xml declares BALQUERY as a dependency, and BALQUERY is installed (e.g. `mvn install`) before MAINPROG builds, **or**
2. We use a consolidated structure: one parent Maven project with modules for each program, and mainprog-module depends on balquery-module.

**We do neither.** The current output has no cross-project or cross-module wiring.

---

## 4. What the Wave Plan Actually Guarantees

The wave plan ensures:
- **Order:** Convert DATECALC before DATEDAYS (correct — DATEDAYS calls DATECALC)
- **Parallelism within a wave:** DATECALC and BALQUERY can convert in parallel (neither calls the other)

It does **not** ensure:
- Caller projects can *compile* (they reference callee types not on classpath)
- Caller projects can *run* (same)

---

## 5. Structural Alternatives

### Option A: Consolidated Monorepo (Single Maven Project)

```
cobol-conversion/
├── pom.xml                 (parent)
├── shared-module/          (common: exceptions, DTOs, copybook types)
├── datecalc-module/        (DatecalcService, DatecalcProgramContext)
├── datedays-module/        (depends on datecalc-module)
├── balquery-module/
├── mainprog-module/        (depends on balquery-module)
└── ...
```

- **Pros:** One `mvn compile` builds everything; dependencies are Maven module deps.
- **Cons:** All programs in one repo; no per-program isolation for parallel conversion.

**Wave planning role:** Determines *generation order* (which modules to create first). Output is one project; waves drive generation sequence, not separate output folders.

---

### Option B: Multi-Project with Generated POM Dependencies

Keep `wave_1/BALQUERY/`, `wave_3/MAINPROG/` as separate projects. When generating MAINPROG:

1. Add to MAINPROG's `util-module/pom.xml`:
   ```xml
   <dependency>
     <groupId>com.company.cobolconversion</groupId>
     <artifactId>BALQUERY</artifactId>
     <version>1.0.0-SNAPSHOT</version>
   </dependency>
   ```
2. Before building MAINPROG: `mvn install -f ../wave_2/BALQUERY/pom.xml` (or equivalent path).
3. MAINPROG build then resolves BalqueryService from local repo.

**Pros:** Keeps one project per program; supports incremental delivery.  
**Cons:** Requires install ordering; path resolution (where is BALQUERY's output?); version alignment.

---

### Option C: Copy/Embed Callee Code (Not Recommended)

When converting MAINPROG, copy BALQUERY's generated Java into MAINPROG's project. Duplication, version skew, maintenance nightmare. **Avoid.**

---

## 6. Recommendations

1. **Acknowledge the gap:** The "one repo per file" model is incompatible with CALL-based compile-time dependencies unless we add POM dependency generation and install ordering.

2. **Short-term fix:** Implement Option B — generate cross-project POM dependencies when `service.dependencies` is non-empty, and run `mvn install` on callee projects before building callers (or document a manual build order).

3. **Long-term design:** Evaluate Option A (consolidated monorepo) for simplicity. Waves then define *generation order* within a single output project, not *separate output folders*.

4. **File pipeline (ORDVAL → ORDINV):** These do not CALL each other; they share a file at runtime. No compile-time dependency. So ORDVAL and ORDINV can remain separate projects and still compile. The wave plan for them is about *execution order* (run ORDVAL before ORDINV), not compilation order. That's a different concern (batch_schedule, Spring Batch job steps).

---

## 7. Summary Table

| Question | Answer |
|----------|--------|
| Can we convert file-by-file in waves? | **Generation: yes. Compilation: no** (when CALL deps exist). |
| Is one repo per file correct? | **No** — not without POM dependency wiring. Callers cannot compile. |
| Does wave planning help? | **Yes for order** (callees before callers). **No for output structure** (projects stay isolated). |
| What's broken? | Output model: isolated projects with no cross-dependency resolution. |
