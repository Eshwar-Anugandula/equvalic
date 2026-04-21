# Analysis Engine: BMS ↔ Program Field Name Alignment Report

**Audience:** Analysis Engine team  
**Purpose:** Fix BMS map field naming so the conversion engine can map REST request/response (BMS DTO) to program context (IR-derived) correctly.  
**Date:** February 2026  
**Reference artifacts:** `code_wiki_artifacts_01bf14b7-bb8b-4877-897e-ca6bba6696ac`

---

## 1. Executive summary

The conversion engine uses **BMS map fields** to generate validated REST DTOs and maps them to **program data (IR)** by **field name**. Today, **BMS field names and program/IR field names do not match**, so the mapping produces **no data flow** between the REST layer and the backend service.

**Ask:** Either (A) emit BMS fields using the **same names as the program’s commarea/copybook**, or (B) emit an **explicit BMS field → program field mapping** so the conversion engine can generate correct mapping code.

---

## 2. Problem statement

- **Conversion engine behavior:**  
  For CICS/online programs, when a BMS map is resolved for a program, it generates:
  - A **BMS DTO** (request/response) with one Java property per BMS field (e.g. `option`, `errmsg`).
  - A **REST controller** that does:
    - Request: copy each BMS DTO field into the program context: `ctx.setX(dto.getX())`.
    - Call: `service.execute(ctx)`.
    - Response: copy each context field back to the BMS DTO: `response.setX(result.getX())`.
  Matching is done **by Java property name** (camelCase). There is no manual mapping table today.

- **Current analysis output:**  
  - **BMS** (`unified/bms_maps.json`) uses **screen/map** names (e.g. `OPTION`, `ERRMSG`, `ACCTIN`).
  - **IR** (`analysis/batch_<program>/ir/IR.json`) uses **copybook/commarea** names (e.g. `INQCOM-FUNCTION`, `INQCOM-ERROR-MSG`, `INQCOM-ACCOUNT-NO`).

- **Result:**  
  No BMS field name (after camelCase) equals any IR/ProgramContext field name → **zero overlap** → REST body and program context are never connected.

---

## 3. How the conversion engine derives names

| Source | Location | Name used | Example (INQONLN) |
|--------|----------|-----------|-------------------|
| **IR (program)** | `IR.json` → `data_model.records[].fields[]` | `field.name` (COBOL) → camelCase, or `field.java_name` if present | `INQCOM-FUNCTION` → `inqcomFunction`; `INQCOM-ERROR-MSG` → `inqcomErrorMsg` |
| **BMS** | `bms_maps.json` → `mapsets[].maps[].fields[]` | Each element is a **string** (field name) → camelCase | `OPTION` → `option`; `ERRMSG` → `errmsg` |

So for mapping to work **without** a separate mapping file, every BMS field that corresponds to a program/commarea field must end up with the **same Java name** as in the IR (either by emitting the same COBOL-style name and letting conversion engine camelCase it, or by emitting a `program_field` reference — see options below).

---

## 4. Current data comparison (INQONLN)

### 4.1 BMS fields (from `unified/bms_maps.json`)

After camelCase, the conversion engine sees these BMS Java property names:

| Map | BMS field names (as in file) | Java names used by conversion engine |
|-----|------------------------------|--------------------------------------|
| **MENMAP** | OPTION, ERRMSG | `option`, `errmsg` |
| **POSMAP** | ACCTLBL, ACCTIN, FUNDLBL, FUNDOUT, NAMELBL, NAMEOUT, UNITLBL, UNITOUT, COSTLBL, COSTOUT, VALLBL, VALOUT, POSMSG | `acctlbl`, `acctin`, `fundlbl`, `fundout`, `namelbl`, `nameout`, `unitlbl`, `unitout`, `costlbl`, `costout`, `vallbl`, `valout`, `posmsg` |
| **HISMAP** | HISACCT, HISAIN, ROW1–ROW10, HISMSG | `hisacct`, `hisain`, `row1`–`row10`, `hismsg` |
| **ERRMAP** | ERRCODE, ERRCOUT, ERRDESC, ERRDOUT | `errcode`, `errcout`, `errdesc`, `errdout` |

### 4.2 Program/IR fields (from `analysis/batch_INQONLN/ir/IR.json`)

Relevant program data comes from **WORKING-STORAGE** and **LINKAGE**; the conversion engine builds ProgramContext from these. Example records/fields:

| Record | Field (COBOL name) | java_name in IR | Conversion engine ProgramContext property |
|--------|--------------------|------------------|-------------------------------------------|
| INQCOM-AREA | INQCOM-FUNCTION | inqcomFunction | `inqcomFunction` |
| INQCOM-AREA | INQCOM-ACCOUNT-NO | inqcomAccountNo | `inqcomAccountNo` |
| INQCOM-AREA | INQCOM-RESPONSE-CODE | inqcomResponseCode | `inqcomResponseCode` |
| INQCOM-AREA | INQCOM-ERROR-MSG | inqcomErrorMsg | `inqcomErrorMsg` |
| WS-FLAGS | WS-END-OF-SESSION | wsEndOfSession | `wsEndOfSession` |
| WS-FLAGS | WS-RESPONSE-CODE | wsResponseCode | `wsResponseCode` |
| … | … | … | (21 fields total for INQONLN) |

### 4.3 Overlap check (current artifacts)

- **BMS Java names:** `option`, `errmsg`, `acctin`, `acctlbl`, `fundout`, `nameout`, … (all from the table above).  
- **IR/ProgramContext Java names:** `inqcomFunction`, `inqcomAccountNo`, `inqcomResponseCode`, `inqcomErrorMsg`, `wsEndOfSession`, `wsResponseCode`, …  

**Overlap:** **none.** So the generated controller would do e.g. `ctx.setOption(dto.getOption())` and `ctx.setErrmsg(dto.getErrmsg())`, but ProgramContext has no `setOption`/`setErrmsg`; it has `setInqcomFunction`, `setInqcomErrorMsg`, etc. So BMS and program data are never connected.

### 4.4 Logical correspondence (for your reference)

These are **logical** equivalences (same data, different names). The conversion engine does **not** infer them; it only matches by name.

| BMS (current) | Likely program/commarea equivalent | IR field (example) |
|---------------|------------------------------------|---------------------|
| OPTION | Menu/function code | INQCOM-FUNCTION → `inqcomFunction` |
| ERRMSG | Error message text | INQCOM-ERROR-MSG → `inqcomErrorMsg` |
| ACCTIN | Account input | INQCOM-ACCOUNT-NO → `inqcomAccountNo` |
| (others) | Various map I/O areas | (would need commarea/BMS copybook analysis to align) |

---

## 5. Root cause

- BMS output uses **screen/map symbol names** (as in the BMS source: OPTION, ERRMSG, ACCTIN, …).
- IR uses **copybook/commarea names** (INQCOM-FUNCTION, INQCOM-ERROR-MSG, INQCOM-ACCOUNT-NO, …).
- The conversion engine has **no** logic to map “OPTION” → “INQCOM-FUNCTION”; it only matches **identical** Java property names. So the two naming schemes must be aligned in the **analysis output** (either by emitting the same names, or by emitting a mapping).

---

## 6. Recommended solutions

### Option A (recommended): Emit BMS fields with program/commarea names

**Idea:** For each BMS field that corresponds to a program/commarea field, emit the **same name** the program uses (copybook/commarea name), so that after camelCase the conversion engine sees the same Java name in both BMS and IR.

**Changes in analysis engine:**

1. When generating `bms_maps.json`, for each map field:
   - Resolve which program/commarea field (if any) it maps to (via BMS copybook, commarea layout, or symbol table).
   - Emit that **program field name** (e.g. `INQCOM-FUNCTION`, `INQCOM-ERROR-MSG`) in BMS instead of (or in addition to) the raw BMS symbol name.
2. Prefer reusing the **exact** `name` or `java_name` that appears in IR for that program’s data_model (so conversion engine’s camelCase matches IR’s java_name).

**Example – MENMAP today vs desired:**

- **Today:** `"fields": ["OPTION", "ERRMSG"]`  
  → Java: `option`, `errmsg` (no match to IR).

- **Desired (Option A):**  
  If OPTION maps to INQCOM-FUNCTION and ERRMSG to INQCOM-ERROR-MSG, then e.g.:  
  `"fields": ["INQCOM-FUNCTION", "INQCOM-ERROR-MSG"]`  
  → Java: `inqcomFunction`, `inqcomErrorMsg` (matches IR).

**Schema note:** If you need to keep the original BMS symbol for documentation, you can extend the field to an object and add a `program_field` (see Option B).

---

### Option B: Emit an explicit BMS → program field mapping

**Idea:** Keep BMS field names as today (screen names). Add a separate structure that says “BMS field X = program field Y” so the conversion engine can generate `ctx.setInqcomFunction(dto.getOption())` etc.

**New or extended artifact (example):**

- **Option B1 – inside `bms_maps.json`:**  
  For each map, each field can be an object with a **program field** reference:

```json
{
  "mapsets": [
    {
      "mapset": "INQSET",
      "source_file": "INQSET.bms",
      "maps": [
        {
          "name": "MENMAP",
          "fields": [
            { "name": "OPTION", "program_field": "INQCOM-FUNCTION", "length": 4 },
            { "name": "ERRMSG",  "program_field": "INQCOM-ERROR-MSG", "length": 80 }
          ]
        }
      ]
    }
  ]
}
```

- **Option B2 – separate file:** e.g. `unified/bms_to_program_field_mapping.json`:

```json
{
  "INQSET": {
    "MENMAP": {
      "OPTION": "INQCOM-FUNCTION",
      "ERRMSG": "INQCOM-ERROR-MSG"
    },
    "POSMAP": {
      "ACCTIN": "INQCOM-ACCOUNT-NO",
      ...
    }
  }
}
```

**Conversion engine change:** The conversion engine would need to be updated to read `program_field` (or the mapping file) and generate mapping code from BMS property to context setter by that mapping, instead of by identical names. This is feasible but requires a small implementation task on the conversion side.

---

## 7. Required schema / format (for Option A)

If you choose **Option A**, the conversion engine already supports it with **no schema change**:

- Keep `bms_maps.json` as today: `mapsets[].maps[].fields` = array of **strings** (field names).
- **Only change:** emit the **program/commarea field name** (the same name that appears in IR’s `data_model.records[].fields[].name` or that yields the same `java_name`) for each BMS field that corresponds to a program field.
- Names must be **consistent** with IR: same hyphenated COBOL name (e.g. `INQCOM-FUNCTION`) so that the conversion engine’s `to_camel_case()` produces the same Java name as in ProgramContext (e.g. `inqcomFunction`). If IR emits `java_name`, use the same naming rules so the result matches.

Optional but useful for validation and docs:

- You can extend a field to an object and keep both names, e.g.  
  `{ "name": "INQCOM-FUNCTION", "bms_symbol": "OPTION", "length": 4 }`  
  Conversion engine can use `name` (or `program_field`) for mapping and ignore `bms_symbol` unless we add doc generation later.

---

## 8. Optional: Richer BMS field object (for length/validation)

Today BMS `fields` is an array of strings. The conversion engine can also accept **objects** with at least a `name` (or `program_field`):

- `name` or `program_field`: string (used for Java property name after camelCase).
- `length` / `size` / `pic`: for validation (e.g. `@Size(max = length)` on strings).
- `bms_symbol`: optional, for documentation (original BMS name).

Example:

```json
"fields": [
  { "name": "INQCOM-FUNCTION", "bms_symbol": "OPTION", "length": 4 },
  { "name": "INQCOM-ERROR-MSG", "bms_symbol": "ERRMSG", "length": 80 }
]
```

This keeps alignment with the program (same names as IR) and preserves BMS metadata.

---

## 9. How to verify after changes

Use the conversion engine’s alignment script (run from `backend_conversion_engine`):

```bash
python scripts/check_bms_ir_field_alignment.py <artifacts_dir> [program_name]
```

Example:

```bash
python scripts/check_bms_ir_field_alignment.py /path/to/code_wiki_artifacts_xxx INQONLN
```

- **Before fix:** “In common with IR: (none)” for all maps.  
- **After fix:** For each map that corresponds to INQONLN, “In common with IR” should list the fields that are shared (same Java name in BMS and IR).

You can also open the generated REST controller: it should contain lines like `ctx.setInqcomFunction(dto.getInqcomFunction())` and `response.setInqcomFunction(result.getInqcomFunction())` for every BMS field that maps to a program field.

---

## 10. Summary table

| Item | Current state | Target state (Option A) |
|------|----------------|-------------------------|
| BMS field names in `bms_maps.json` | Screen names (OPTION, ERRMSG, ACCTIN, …) | Program/commarea names (INQCOM-FUNCTION, INQCOM-ERROR-MSG, INQCOM-ACCOUNT-NO, …) where they map to the same data |
| Match with IR/ProgramContext | 0 overlapping names | Same Java name for every BMS field that has a program equivalent |
| Conversion engine change | None | None (already matches by name) |
| Optional | — | Add `program_field` or object form with `bms_symbol` for docs; add length/pic for validation |

---

## 11. Contact

For conversion-engine-side behavior or script usage: conversion engine team.  
For analysis output format and naming rules: analysis engine team.  
This report can be shared as the single source of truth for “why BMS mapping is broken” and “what to change in analysis output.”
