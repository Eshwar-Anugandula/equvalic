# Root Cause Analysis — test3_2cb741bc (2026-04-03)

## Run Summary

| Metric | Value |
|---|---|
| Pipeline Run ID | `19bd719f-21d1-4bc7-a569-14425591d415` |
| Programs in IR | ORDINV, ORDVAL |
| Shared Module | **COMPILED OK** (42 files) |
| ORDVAL-module | **16 compilation errors** |
| ORDINV-module | **SKIPPED** (reactor blocked by ORDVAL) + **~50 errors** in parallel build |
| Gate D Healing | 3 iterations, 0 fixes applied, oscillation detected |
| Gate E Tests | 0 run (blocked by compilation failure) |
| Semantic Equivalence | **0% coverage** (43/43 statements UNKNOWN) |
| Total LLM Calls | 34 |

---

## Failure Category 1: LLM Hallucinated ProgramContext API (PRIMARY ROOT CAUSE)

The LLM generates service method bodies that call getters/setters and reference fields that **do not exist** in the generated `ProgramContext` DTO. This is the single root cause behind all 16 ORDVAL errors and the majority of ORDINV errors.

### What the DTO actually has (OrdvalProgramContext)

The DTO is generated from the IR's `data_model` (WORKING-STORAGE fields). It uses Lombok `@Data`, so getters/setters follow the Java bean convention on the field names:

| COBOL Field | Java Field | Available Getter |
|---|---|---|
| WS-EOF-FLAG | `wsEofFlag` | `getWsEofFlag()` / `setWsEofFlag(String)` |
| OS-CUSTOMER-ID | `osCustomerId` | `getOsCustomerId()` |
| OS-ORDER-ID | `osOrderId` | `getOsOrderId()` |
| WS-ORDERS-VALID | `wsOrdersValid` | `getWsOrdersValid()` / `setWsOrdersValid(Integer)` |
| WS-ORDERS-ERROR | `wsOrdersError` | `getWsOrdersError()` / `setWsOrdersError(Integer)` |
| WS-ORDERS-READ | `wsOrdersRead` | `getWsOrdersRead()` |
| SQL-CUSTOMER-ID | `sqlCustomerId` | `getSqlCustomerId()` |
| SQL-CUSTOMER-STATUS | `sqlCustomerStatus` | `getSqlCustomerStatus()` |
| SQLCODE | `sqlCode` | `getSqlCode()` |

### What the LLM invented (OrdvalService.java)

| Line | LLM Called | Should Have Called | Error Category |
|---|---|---|---|
| 56 | `ctx.isEndOfFile()` | `"Y".equals(ctx.getWsEofFlag())` | Semantic alias — LLM invented a boolean helper for a PIC X flag |
| 82 | `orderFileGateway` | N/A — no file gateway concept in DTO | Phantom dependency — LLM invented a Spring bean |
| 89 | `validOrderFileGateway` | N/A | Phantom dependency |
| 96 | `errorOrderFileGateway` | N/A | Phantom dependency |
| 179 | `ctx.getOrdCustomerId()` | `ctx.getOsCustomerId()` | Name mismatch — COBOL `ORD-CUSTOMER-ID` vs IR field `OS-CUSTOMER-ID` |
| 211 | `ctx.getOrderRecord()` | No such composite field in DTO | Phantom accessor — LLM assumed a record-level object |
| 217 | `ctx.getOrderRecord()` | Same as above | Phantom accessor |
| 231 | `ctx.setValidOrderRecord(Object)` | No such field | Phantom accessor |
| 232 | `ordvalWorkingStorageRepository` | N/A | Phantom dependency — LLM invented a repository |
| 232 | `ctx.getValidOrderRecord()` | No such field | Phantom accessor |
| 236 | `DataAccessResourceFailureException` | Missing import for `org.springframework.dao.*` | Missing import |
| 262 | `ctx.getOrderRecord()` | No such field | Phantom accessor |
| 266 | `ctx.setErrorOrderRecord(Object)` | No such field | Phantom accessor |
| 289 | `ctx.getOrderFile()` | No such field | Phantom accessor — file handle concept |
| 294 | `ctx.getValidOrderFile()` | No such field | Phantom accessor |
| 299 | `ctx.getErrorOrderFile()` | No such field | Phantom accessor |

### ORDINV-module errors (same pattern)

The ORDINV service has ~50 errors in the same categories:

| Category | Count | Examples |
|---|---|---|
| Phantom ProgramContext methods | ~30 | `getVoOrderId()`, `getVoCustomerId()`, `getBusinessZoneId()`, `getProcessedCount()`, `setBackorderCount()`, `getUpdOrderId()`, etc. |
| Type mismatch (String→Integer) | 7 | Lines 131-144: LLM passes String literals to Integer setters |
| Phantom classes | 3 | `UpdatedOrderRecord`, `UpdatedOrderRepository` — LLM invented entity/repo classes |
| Phantom methods on ctx | ~10 | `openValidOrderFileForInput()`, `openUpdatedFileForOutput()`, `getUpdatedOrderRepository()`, `getValidOrderFile()`, `getUpdatedFile()` |

### Why this happens — the contract gap

```
Phase A (shared_module_generator) → generates ProgramContext DTO from IR data_model
Phase B (service_generator)       → LLM generates service methods from IR paragraphs

The LLM prompt includes the IR paragraph logic but does NOT include
the actual ProgramContext class source or its field list.

Result: The LLM "guesses" getter/setter names based on COBOL field names
        and invents methods that don't exist in the DTO.
```

### Root cause chain

1. **Prompt builder** does not inject the ProgramContext API surface (field names + types) into the LLM prompt
2. LLM uses COBOL naming conventions (`ORD-CUSTOMER-ID` → `getOrdCustomerId()`) instead of the actual Java field names (`osCustomerId` → `getOsCustomerId()`)
3. LLM invents file I/O gateway beans, repository beans, and record-level composite objects that the architecture doesn't generate
4. Gate B.2 (Deep Agent correction loop) rewrites the entire file, so it can't fix what it doesn't know is wrong — it has no reference to the actual DTO
5. Gate D healing detects the errors but classifies them as `TYPE_DRIFT` and `OTHER`, and the deterministic fixers have no mapping for "method doesn't exist in DTO"
6. Gate D oscillates (same error fingerprint `a70cf1aaf9fc` across all 3 iterations) and gives up

---

## Failure Category 2: Gate D Healing Ineffective (140 errors → 140 errors)

| Metric | Value |
|---|---|
| Initial errors | 140 |
| Final errors | 140 |
| Iterations used | 3 |
| Fixes applied | 0 |
| Oscillation detected | Yes (2 events) |
| LLM attempts | 0 |
| Error families | TYPE_DRIFT (1), OTHER (1) |

### Why Gate D couldn't heal

- The `ORDVAL_compilation.log` shows `javac` was invoked incorrectly (output is the javac help/usage text, not compilation errors). This means the per-file compilation probe failed to even run.
- The Maven reactor build shows the real 16 errors, but Gate D's deterministic fixers don't have a strategy for "method doesn't exist in target class" — they handle type mismatches, missing imports, and syntax errors, not API surface mismatches.
- The `llm_phase` was `DETERMINISTIC_ONLY` for all 3 iterations — the LLM healing path was never triggered despite `allow_llm: true`.
- Stagnation counter hit 2, triggering early circuit breaker.

---

## Failure Category 3: Semantic Equivalence Validator — 0% Coverage

All 43 IR statements across 10 paragraphs show as `UNKNOWN` type.

### Root cause

The `_get_statement_type()` method in `semantic_equivalence_validator.py` reads `statement.get('type', '').upper()` and tries to match it against the `StatementType` enum. But the IR stores the node type as `"type": "statement"` (a generic AST node type), not the COBOL verb.

```python
# Current code
stmt_type = statement.get('type', '').upper()  # Returns "STATEMENT"
StatementType("STATEMENT")  # ValueError → falls to aliases → no match → UNKNOWN
```

The actual COBOL verb (MOVE, PERFORM, OPEN, etc.) is stored in a different field in the IR (likely `cobol_verb`, `verb`, or within the statement's `text` or `description` field). The validator never looks at the right field.

### Impact

- 0/43 statements matched → 0% semantic coverage
- All 10 paragraphs marked invalid
- No useful signal about whether the generated Java actually preserves COBOL semantics
- The semantic equivalence report is effectively useless for this run

---

## Failure Category 4: Gate E Tests — Blocked

| Metric | Value |
|---|---|
| Tests generated | 2 (OrdinvServiceTest.java in two locations) |
| Tests run | 0 |
| Success | false |
| Return code | 1 |

Gate E tests couldn't run because Maven compilation failed at ORDVAL-module. The reactor aborted before reaching the test phase.

---

## Failure Category 5: ORDINV Module — SKIPPED

In the Maven reactor sequential build (used for Gate E), ORDINV was SKIPPED because ORDVAL failed first. In the parallel build (compilation.log), ORDINV compiled simultaneously and showed its own ~50 errors — same root cause (hallucinated ProgramContext API).

---

## Error Taxonomy Summary

| Error Type | ORDVAL Count | ORDINV Count | Total |
|---|---|---|---|
| Phantom ProgramContext method | 10 | ~30 | ~40 |
| Phantom service field/dependency | 4 | ~5 | ~9 |
| Name mismatch (COBOL→Java) | 1 | ~5 | ~6 |
| Type mismatch (String→Integer) | 0 | 7 | 7 |
| Missing import | 1 | 0 | 1 |
| Phantom class reference | 0 | 3 | 3 |
| **Total** | **16** | **~50** | **~66** |

---

## Recommended Fixes (Priority Order)

### Fix 1: Inject ProgramContext API surface into LLM prompt (CRITICAL)

The service generator's LLM prompt must include the actual ProgramContext field list with types. After Phase A generates the DTO, extract its field names and types and pass them as a "contract" section in the prompt:

```
AVAILABLE FIELDS ON OrdvalProgramContext:
  - String osOrderId          (COBOL: OS-ORDER-ID)
  - String osCustomerId       (COBOL: OS-CUSTOMER-ID)
  - Integer osQuantity        (COBOL: OS-QUANTITY)
  - BigDecimal osOrderAmount  (COBOL: OS-ORDER-AMOUNT)
  - String wsEofFlag          (COBOL: WS-EOF-FLAG)
  ...

YOU MUST ONLY USE THESE FIELDS. Do not invent methods or fields.
```

This eliminates the hallucination problem at the source.

### Fix 2: Post-LLM contract validation gate (HIGH)

After the LLM generates each service method, parse the Java code and extract all `ctx.getXxx()` / `ctx.setXxx()` calls. Cross-reference against the actual ProgramContext field list. Flag any call that doesn't match a real field. This can be done deterministically without LLM.

### Fix 3: Fix semantic equivalence validator statement type extraction (MEDIUM)

Update `_get_statement_type()` to read the correct field from the IR that contains the COBOL verb, not the generic `"type": "statement"` node type.

### Fix 4: Fix Gate D per-file compilation probe (MEDIUM)

The `ORDVAL_compilation.log` shows javac help text instead of compilation output — the javac command was invoked without source files. Fix the command construction in the compilation probe.

### Fix 5: Add "cannot find symbol" healing strategy to Gate D (MEDIUM)

Gate D's deterministic fixers need a strategy for `cannot find symbol` on ProgramContext methods. When the error is `method getXxx() not found on type FooProgramContext`, the fixer should:
1. Read the actual ProgramContext class
2. Find the closest matching field (fuzzy match on COBOL name)
3. Replace the hallucinated call with the correct getter/setter

### Fix 6: Gate D LLM healing should actually trigger (LOW)

Despite `allow_llm: true`, the LLM phase was `DETERMINISTIC_ONLY` for all iterations. Investigate why the LLM healing path was never entered.

---

## Files Involved

| File | Role |
|---|---|
| `output/.../ORDVAL-module/.../OrdvalService.java` | Failed service — 16 errors |
| `output/.../ORDINV-module/.../OrdinvService.java` | Failed service — ~50 errors |
| `output/.../shared-module/.../OrdvalProgramContext.java` | DTO — compiles fine, but LLM doesn't know its API |
| `output/.../shared-module/.../OrdinvProgramContext.java` | DTO — same issue |
| `core/semantic_equivalence_validator.py` | 0% coverage due to wrong field lookup |
| `generators/service_generator.py` | Prompt builder — missing DTO contract injection |
| `core/generator.py` | Gate D orchestration |
| `core/guaranteed_post_llm_validation.py` | Gate B.8 — doesn't catch API mismatches |
