# Root Cause Analysis: Why Conversion Score is Low (55/100)

**Date:** 2026-03-19  
**Scope:** test1 (DATEDAYS, DATECALC) converted output  
**Purpose:** Detailed root cause analysis for each low-scoring category

---

## Summary: Failure Chain

```
COBOL Source → Analysis Engine → IR/Manifest → Conversion Engine → Java Output
                    ↓                    ↓                    ↓
            [Gap 1: using_params]  [Gap 2: dependencies]   [Gap 3: LLM/Healing]
                    ↓                    ↓                    ↓
            Call params lost      Service wiring lost    Incomplete generation
```

---

## Category 1: Inter-Program Call (DATEDAYS → DATECALC) — Score 30/100

### Symptoms
- DATEDAYSService **never calls** `datecalcService.execute()`
- No parameter mapping: INPUT-DATE → LS-INPUT-DATE, CURRENT-DATE-DATA → LS-CURRENT-DATE, DAYS-DIFFERENCE → LS-DAYS-DIFF
- DATEDAYS has `@Autowired DatecalcService` (injection present) but **no invocation**

### Root Cause 1A: IR `using_params` is Empty

**Location:** Analysis Engine → IR generation (COBOL AST to IR)

**COBOL:**
```cobol
CALL 'DATECALC' USING INPUT-DATE
                      CURRENT-DATE-DATA
                      DAYS-DIFFERENCE.
```

**IR output:**
```json
{
  "stype": "CALL",
  "data": {
    "program": "DATECALC",
    "using_params": [],   // ← EMPTY
    "returning": null
  }
}
```

**Why:** The Analysis Engine's IR builder (CobolIrBuilder / AntlrIrBuilder) has two code paths:
1. **PROCEDURE DIVISION USING** — `_extract_using_parameters()` parses and populates `using_parameters` from linkage section
2. **CALL USING** — Uses a different schema (`using_params`) and the CALL-statement parser does **not** extract the USING clause arguments

The `ir_conversion.py` CobolIrBuilder uses `using_clause` and `word` children:
```python
using_clause = self._find_child_by_type(node, "using_clause")
for w in self._find_children_by_type(using_clause, "word"):
    using_args.append(self._safe_get_text(w))
```
But the emitted IR uses `"using"` while downstream consumers expect `"using_params"`. Schema mismatch and/or AST structure (e.g. `data_name` vs `word`) causes the list to remain empty.

**Impact:** Conversion Engine receives CALL with no parameters → cannot generate:
```java
CalcutilProgramContext calcutilCtx = new CalcutilProgramContext();
calcutilCtx.setLsInputYear(ctx.getInputYear());
// ... mapping ...
calcutilCtx = datecalcService.execute(calcutilCtx);
ctx.setDaysDifference(calcutilCtx.getLsDaysDiff());
```

### Root Cause 1B: Prompt/LLM Does Not Emit CALL Logic

**Location:** Conversion Engine → ServiceGenerator → `_generate_method_from_paragraph` → LLM prompt

**Evidence:** The PromptBuilder includes explicit CALL conversion rules:
```
COBOL: CALL 'CALCUTIL' USING WS-CALC-RECORD.
Java: CalcutilProgramContext calcutilCtx = new CalcutilProgramContext();
      calcutilCtx.setWsOperation(ctx.getWsOperation());
      ...
      calcutilCtx = calcutilService.execute(calcutilCtx);
```

**But:** When IR has `using_params: []`, the prompt may not include the parameter list. The LLM receives:
- "CALL DATECALC" (program name)
- No USING parameters to map

Without parameter bindings in the prompt, the LLM cannot generate correct context mapping. It may omit the CALL entirely or produce a stub.

### Root Cause 1C: service_dependencies May Be Empty (Upstream)

**Location:** Analysis Engine → enriched_manifest → service.dependencies

**RCA (CONVERSION_FAILURE_RCA.md):** Manifest has `dependencies: []` for DATEDAYSService instead of `["DatecalcService"]`. The conversion engine falls back to IR `called_programs` for *injection* (hence DATEDAYS has `@Autowired DatecalcService`), but the **method generation** still lacks:
1. Using-parameter bindings from IR
2. Explicit instruction to emit the CALL with param mapping

**Fix chain:** Populate `using_params` in IR → conversion receives param list → prompt includes bindings → LLM emits CALL with mapping.

---

## Category 2: I/O (ACCEPT, DISPLAY) — Score 20/100

### Symptoms
- `ACCEPT INPUT-DATE` — not implemented (no Scanner / BufferedReader / context population)
- `ACCEPT CURRENT-DATE-DATA FROM DATE YYYYMMDD` — not implemented
- DISPLAY for conditional messages — missing
- DatedaysService references `ctx.getCurrentTime()` — **method does not exist** on DatedaysProgramContext

### Root Cause 2A: ACCEPT Treated as "Pre-populated Context"

**Location:** Conversion Engine → PromptBuilder

**Prompt text:**
```
COBOL ACCEPT gets input from console. COBOL DISPLAY writes to console.
In a Spring Boot REST/batch deployment, ACCEPT is typically a no-op because
there is no interactive console. The value should already be pre-populated
on the ProgramContext by the caller (controller or batch runner).
Java (CORRECT — read from pre-populated context field):
    String operation = ctx.getWsOperation();
    if (operation == null || operation.isBlank()) {
        log.warn("WS-OPERATION not pre-populated on context");
    }
```

**Why this fails for DATEDAYS:**
- DATEDAYS is a **batch CommandLineRunner** — it IS the entry point
- There is no "caller" to pre-populate context
- The Runner creates empty context and calls `execute(ctx)` — no ACCEPT equivalent
- The prompt tells the LLM to *read from context* and warn if empty, but does **not** tell it to:
  1. Use `Scanner` / `System.console()` for interactive ACCEPT
  2. Use `LocalDate.now()` for `ACCEPT FROM DATE YYYYMMDD`
  3. Wire this in the **Runner** when the program is the main entry point

### Root Cause 2B: Runner Never Populates Context

**Location:** Conversion Engine → ConfigGenerator → batch_runner.java.j2

**Template:**
```java
{{ context_class }} ctx = new {{ context_class }}();
{{ service_variable }}.execute(ctx);
```

**Gap:** The template assumes context is pre-populated. For a main program with ACCEPT:
- Runner should read from `System.in` or args
- Runner should call `LocalDate.now()` for current date
- Runner should `ctx.setInputYear(...)` etc. before `execute`

**Current design:** Runner is generic — no program-specific input logic. The conversion engine does not generate Runner logic from ACCEPT statements.

### Root Cause 2C: getCurrentTime() Does Not Exist

**Location:** Conversion Engine → LLM-generated code

**DatedaysService.mainLogic:**
```java
Object currentTime = ctx.getCurrentTime();
```

**DatedaysProgramContext** has no `currentTime` field. The LLM hallucinated this method, likely from:
- A generic "get current date" intent
- Missing ACCEPT FROM DATE handling in the prompt
- No validation that generated code only uses context fields that exist

---

## Category 3: Control Flow & Conditionals — Score 15/100

### Symptoms
- COBOL: `IF >0 DISPLAY past; ELSE IF <0 DISPLAY future; ELSE DISPLAY same`
- Java: `if (daysDifference > 0) return;` — single wrong branch, early exit

### Root Cause 3A: IF Statement Not Fully Translated

**Location:** Conversion Engine → ServiceGenerator / LLM

**COBOL:**
```cobol
IF DAYS-DIFFERENCE > 0
    DISPLAY "(Input date is in the past)"
ELSE IF DAYS-DIFFERENCE < 0
    DISPLAY "(Input date is in the future)"
ELSE
    DISPLAY "(Dates are the same)"
END-IF.
STOP RUN.
```

**Expected Java:**
```java
if (daysDifference != null && daysDifference > 0) {
    System.out.println("(Input date is in the past)");
} else if (daysDifference != null && daysDifference < 0) {
    System.out.println("(Input date is in the future)");
} else {
    System.out.println("(Dates are the same)");
}
throw new CobolStopRunException("STOP RUN in MAIN-LOGIC");
```

**Actual:** Only one branch, wrong condition, `return` instead of STOP RUN.

**Why:** 
1. IR may not fully capture nested IF/ELSE structure
2. LLM may truncate or simplify
3. STOP RUN handling (CobolStopRunException) may not be in context
4. Post-compilation healing may have replaced logic with stub

### Root Cause 3B: Statement Order / Coverage

The IR lists 11 statements. The LLM may not process all of them in order. Validation (SemanticEquivalenceValidator) exists but may not block generation when coverage is incomplete.

---

## Category 4: Entry Points & Wiring (DatecalcRunner Object) — Score 35/100

### Symptoms
- `DatecalcRunner`: `private Object datecalcService` with `@Autowired(required = false)`
- No import for `DatecalcService`
- Compilation error: `cannot find symbol: method execute(...)` on `Object`

### Root Cause 4A: Import/Resolution Failure → Fallback to Object

**Hypothesis:** The Runner template produces:
```java
import com.company.util.service.DatecalcService;
@Autowired
private DatecalcService datecalcService;
```

**But:** In consolidated single-repo mode:
- DatecalcService is in `DATECALC-module`
- Runner is in `DATECALC-module`
- Package: `com.company.util.service`

The `service_package` passed to `generate_batch_runner` may come from `_find_service_definition()`. If the unified_architecture or manifest has a different package (e.g. `com.company.cobolconversion.util.service`), the import would point to a non-existent class.

**Compilation fails** → Healing/post-processing detects "cannot find symbol" for DatecalcService → **Fallback:** Replace type with `Object`, add `required = false` to prevent startup failure. This is a known pattern in dependency-injection failure handling.

### Root Cause 4B: DATECALC as Subprogram Should Not Have Standalone Runner

**Design issue:** DATECALC is a **subprogram** (PROCEDURE DIVISION USING). It is only invoked by DATEDAYS. Generating a CommandLineRunner for DATECALC that runs on startup is questionable:
- DATECALC has no ACCEPT for its linkage params — the runner would pass an empty context
- The "main" program for the batch is DATEDAYS, not DATECALC

**Current behavior:** Both programs get runners. DATECALC's runner cannot wire DatecalcService (cross-module or package resolution), so it falls back to Object.

**Fix options:**
1. Do not generate a runner for subprograms (only for main/root programs)
2. Or: Ensure package resolution is correct so DatecalcService imports resolve within the module

---

## Category 5: DATEDAYS Business Logic — Score 25/100

### Root Causes (Aggregate)

| Gap | Cause |
|-----|-------|
| No CALL | See Category 1 — using_params empty, no param mapping in prompt |
| No ACCEPT | See Category 2 — ACCEPT treated as pre-populated |
| No ACCEPT FROM DATE | Same — no `LocalDate.now()` equivalent |
| Wrong conditionals | See Category 3 — IF/ELSE not fully translated |
| getCurrentTime() | Hallucinated method — no validation against context schema |
| MOVE DAYS-DIFFERENCE TO DISPLAY-DAYS | May be in IR but not in generated code — LLM omission |

---

## Category 6: DATECALC Business Logic — Score 90/100 (Higher)

### What Works
- Data structures (ProgramContext) — correct
- COMPUTE with INTEGER-OF-DATE equivalent (LocalDate.toEpochDay) — correct
- LS-DAYS-DIFF = CURRENT-DATE-INT - INPUT-DATE-INT — correct
- Paragraph → method mapping (calcDays ↔ CALC-DAYS) — correct

### Minor Gaps
- INTEGER-OF-DATE vs epoch-day semantics — COBOL uses different epoch; for *difference* the result is equivalent ✓
- Null-safety — Java adds null checks; acceptable enhancement

---

## Fix Priority Matrix

| Priority | Root Cause | Component | Fix |
|----------|------------|-----------|-----|
| P0 | using_params empty | Analysis Engine | Parse CALL USING in IR builder; emit using_params: ["INPUT-DATE","CURRENT-DATE-DATA","DAYS-DIFFERENCE"] |
| P0 | Runner Object fallback | Conversion Engine | Fix service_package for consolidated mode; or skip runner for subprograms |
| P1 | Manifest dependencies | Analysis Engine | Populate service.dependencies from IR called_programs (per RCA) |
| P1 | ACCEPT in main program | Conversion Engine | Add Runner logic for ACCEPT: Scanner for input, LocalDate.now() for FROM DATE |
| P1 | CALL param mapping in prompt | Conversion Engine | When using_params present, add explicit mapping to prompt |
| P2 | IF/ELSE branches | Conversion Engine | Ensure IR captures full IF structure; improve LLM prompt for nested conditionals |
| P2 | getCurrentTime hallucination | Conversion Engine | Validate generated code against context schema; reject unknown getters |
| P2 | STOP RUN | Conversion Engine | Ensure CobolStopRunException is used; add to prompt |

---

## Appendix: IR Schema Mismatch (CALL)

**CobolIrBuilder (ir_conversion.py):**
```python
data = {
    "target": target or "UNKNOWN",
    "using": using_args,   # ← key is "using"
}
return IRStatement(stype="CALL", data=data)
```

**IR output / consumers expect:**
```json
"data": {
  "program": "DATECALC",
  "using_params": []   // ← key is "using_params"
}
```

**Possible causes:**
1. Different IR builder (AntlrIrBuilder vs CobolIrBuilder) emits different schema
2. Serialization step renames `using` → `using_params` but leaves it empty
3. AST for CALL USING has different structure (e.g. `data_name` nodes) — `_find_children_by_type(using_clause, "word")` returns nothing

**Recommendation:** Trace the full CALL parsing path; ensure USING clause children are correctly identified and copied to `using_params` (or `using`) in emitted IR.
