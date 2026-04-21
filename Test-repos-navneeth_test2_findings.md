## Test-repos-navneeth/test2: Input vs analysis output alignment

### Input folder
**`samples_for_testing/Test-repos-navneeth/test2`**

| Path | Role |
|------|------|
| `MAINPROG.cbl` | COBOL main program |
| `BALQUERY.cbl` | COBOL subprogram (called by MAINPROG) |
| `COPYBOOKS/ACCOUNT.cpy` | Copybook (account layout) |
| `COPYBOOKS/RESPONSE.cpy` | Copybook (response layout) |
| `BALQUERY.dylib` | Non-COBOL binary artifact (also present in output copy) |
| `MAINPROG` | Non-text/binary-like file (mirrored under `sources/test2`) |
| `.DS_Store` | macOS metadata (mirrored; not meaningful for analysis) |

### Output folder
**`Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/output/test2`**

---

### 1) Source alignment (byte-level)

SHA256 for input vs `output/test2/sources/test2/...` **match** for all primary sources:

| File | Status |
|------|--------|
| `MAINPROG.cbl` | Match (`73A06FD4CA7E5E0577548EC410CD11F6630DE56FD313F8F10F175A571A94310B`) |
| `BALQUERY.cbl` | Match (`A75A7E9063EF896D634629EE024380FE14D6369A4E47917423240CE43236AF57`) |
| `COPYBOOKS/ACCOUNT.cpy` | Match (`669783CF2DD4C3DF64E764C3E0D47BAB000B0AAB31F01E963B81E26DCB3CD89B`) |
| `COPYBOOKS/RESPONSE.cpy` | Match (`FC7FB1B0B2FB69AD4EDDC7124367F5393CE4C54936E3195DD80860E1A0CE3DD2`) |

**Conclusion:** Ingested project files used for analysis match the input folder content for COBOL and copybooks.

---

### 2) Program coverage vs classification

- **`classification_report.json`** reports `total_programs: 2`, `classified_programs: 2`, with **MAINPROG** and **BALQUERY** under Batch / Main Programs / Structured COBOL.
- **Batch / control-flow hints** for MAINPROG (`SPRING_BATCH_JOB`, `MAIN-PROCESS` / `PROCESS-INQUIRY`) are present in `control_flow_patterns` — reasonable heuristic labeling for this sample.

**Conclusion:** Both COBOL programs are recognized and classified consistently.

---

### 3) Per-program analysis artifacts (expected set)

For **MAINPROG** and **BALQUERY**, under `output/test2/analysis/analysis/batch_<PROGRAM>/`:

- `ast/*_ast.json`
- `ir/IR.json`
- `ir/dependency_graph.json` and `dependency_graph.pruned.json`
- `preprocessed/*_preprocessed.cbl`
- `source/<PROGRAM>.cbl`
- `summary/*_program_summary.json` / `.md`
- `summary/blueprint.json`

**Conclusion:** Full per-program artifact set is present for both programs.

---

### 4) Project-level and unified artifacts

Present examples:

- `analysis/analysis/project_dependency_graph.json`
- `analysis/analysis_cache.json`
- `analysis/classification_report.json`
- `analysis/project_dna.json`
- `analysis/unified/` — e.g. `blueprint.json`, `enriched_manifest.json`, `variable_registry.json`, `generation_manifest.json`, `batch_schedule.json`, `unified_architecture.json`, plus empty-schema stubs (`cics_resources.json`, `bms_maps.json`, `db2_ddl.json`) as applicable.

**Dependency graph highlights** (`project_dependency_graph.json`):

- Programs: **MAINPROG**, **BALQUERY**
- Copybooks as nodes: **ACCOUNT**, **RESPONSE** with consumers **MAINPROG** and **BALQUERY**
- Call edge: **MAINPROG** → **BALQUERY** (`CALL`)
- Copybook edges: **USES_COPYBOOK** from both programs to **ACCOUNT** and **RESPONSE**
- Suggested **conversion_order**: `ACCOUNT`, `RESPONSE`, `MAINPROG`, `BALQUERY`

**Conclusion:** Cross-file structure (calls + copybooks + ordering) is represented and aligned with the sample layout.

---

### 5) Semantic validation (CALL linkage)

`semantic_validation.validation_passed` is **`false`** in `project_dependency_graph.json`.

Reported issues include:

- `MAINPROG calls BALQUERY with 2 params, but LINKAGE expects 4`
- `MAINPROG → BALQUERY: Parameter 1 mismatch: USING 'WS-INPUT-ACCOUNT' but LINKAGE expects 'ACCOUNT-RECORD'`

**Ground truth from source COBOL:**

- `BALQUERY.cbl`: `PROCEDURE DIVISION USING LS-ACCOUNT-NUMBER LS-RESPONSE.` → **two** formal parameters.
- `MAINPROG.cbl`: `CALL 'BALQUERY' USING WS-INPUT-ACCOUNT INQUIRY-RESPONSE.` → **two** actual parameters.

So the **parameter count “expects 4” is inconsistent with the real program** (likely the validator is counting linkage/copybook items incorrectly or comparing against the wrong callee signature list).

The **name mismatch** (`WS-INPUT-ACCOUNT` vs `ACCOUNT-RECORD`) is the same class of issue as in test1: COBOL **does not require** caller item names to match callee linkage names — matching is by **position** and **layout compatibility** (PIC/structure), not identical data names.

**`copybook_consistency`** for this run: **PASS** (`copybooks_validated: 2`, `fields_validated: 8`) — positive signal for copybook handling on this sample.

---

### 6) Minor / non-COBOL inputs

- **`.DS_Store`** and **`MAINPROG`** (non-`.cbl`) are copied into `sources/test2`; they do not need to appear as “programs” in IR (and they should not).
- **`BALQUERY.dylib`** is a binary; carrying it in `sources` is fine for fidelity; the analysis pipeline correctly centers on **`.cbl` / copybooks** for semantic artifacts.

**Improvement:** Optionally ignore or filter `.DS_Store`, and treat extensionless / binary files as **assets** only (exclude from program scan) to reduce noise.

---

## Analysis process rating (scale 0–10)

**Rating: 7 / 10**

| Dimension | Score (informal) | Notes |
|-----------|------------------|--------|
| Input ↔ output file fidelity | High | COBOL + copybooks SHA256-aligned with `sources/test2`. |
| Artifact completeness | High | Full batch + unified artifacts for both programs. |
| Cross-file graph (CALL + COPY) | High | Matches MAINPROG→BALQUERY and shared copybooks. |
| Copybook consistency check | Good | `copybook_consistency`: PASS. |
| CALL linkage semantic validation | Low | `validation_passed: false`; count and name rules disagree with actual COBOL contract. |

---

## Suggested improvements (application)

1. **CALL / linkage validation**
   - Compare **number of USING operands** to **Procedure Division USING** top-level parameters only (here: **2**), not expanded subordinate fields or unrelated records.
   - Match parameters **by position**; validate **PIC / group layout compatibility**; treat name differences as **warning**, not hard **FAIL** unless optional strict mode is enabled.

2. **Distinguish “copybook record in working-storage” from “linkage parameter”**
   - Avoid comparing caller `WS-INPUT-ACCOUNT` to callee `ACCOUNT-RECORD` when the callee’s formal parameter is `LS-ACCOUNT-NUMBER` (numeric) + `LS-RESPONSE` (group).

3. **Project ingestion hygiene**
   - Skip or `.gitignore`-style ignore `.DS_Store`; optionally tag **dylib** / binaries as non-analyzed assets in manifests.

4. **Reporting**
   - Surface **validator false positives** vs **real mismatches** (e.g. when source shows 2 vs 2 but tool reports 4).

---

*Generated from comparison of `samples_for_testing/Test-repos-navneeth/test2` and `backend_engine_cbl_java/output/test2`.*
