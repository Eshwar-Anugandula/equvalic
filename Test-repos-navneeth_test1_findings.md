## Test-repos-navneeth/test1: Input vs Output Artifact Coverage (test1)

### Follow-up request
You later asked to **scale the analysis output**. No scaling has been applied yet in this report; consider this an open action item.

### Analysis output rating (0-10)
**Rating: 6/10**

I rate the analysis fairly good on *coverage* (artifacts present for both programs and source ingestion matches byte-for-byte), but weaker on *semantic correctness* because the cross-program CALL contract validation fails:
- `semantic_validation.validation_passed` is `false` in `output/test1/analysis/analysis/project_dependency_graph.json`
- `DATEDAYS -> DATECALC` shows `CALL ... USING` actuals (`INPUT-DATE`, `CURRENT-DATE-DATA`, `DAYS-DIFFERENCE`) not matching the callee `LINKAGE` expectations (`LS-INPUT-DATE`, `LS-CURRENT-DATE`, `LS-DAYS-DIFF`)

### Input folder
**`samples_for_testing/Test-repos-navneeth/test1`**

Found exactly **2** COBOL programs in the input folder:
- `DATECALC.cbl`
- `DATEDAYS.cbl`

### Output folder under validation
**`Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/output/test1`**

#### 1) Byte-identical source ingestion (strongest coverage check)
The pipeline-generated sources under `output/test1/sources/test1/` were verified to be **byte-identical** to the corresponding input files by SHA256:
- `DATECALC.cbl`
  - `DATECALC_input` SHA256: `0EFD0754FF5C7FF4DAE553A37AE24DBC5F732A1AFF19E4086EF0170258C11E59`
  - `DATECALC_output_source` SHA256: `0EFD0754FF5C7FF4DAE553A37AE24DBC5F732A1AFF19E4086EF0170258C11E59`
- `DATEDAYS.cbl`
  - `DATEDAYS_input` SHA256: `621F87FFED9732BF81315621D4A90ACCD8DDF2A06755E8149E2A16D2CC62A415`
  - `DATEDAYS_output_source` SHA256: `621F87FFED9732BF81315621D4A90ACCD8DDF2A06755E8149E2A16D2CC62A415`

This confirms the analysis outputs were produced from the correct input program contents (no content loss/mismatch during ingestion).

#### 2) Presence of per-program analysis artifacts (coverage check)
For **both** programs (`DATECALC` and `DATEDAYS`), the following artifacts exist under:
`output/test1/analysis/analysis/batch_<PROGRAM>/...`
- `ast/*_ast.json`
- `ir/IR.json`
- `ir/dependency_graph.json`
- `ir/dependency_graph.pruned.json`
- `preprocessed/*_preprocessed.cbl`
- `source/<PROGRAM>.cbl`
- `summary/*_program_summary.json`
- `summary/*_program_summary.md`
- `summary/blueprint.json`

Unified-level artifacts also include both programs, e.g.:
- `output/test1/analysis/unified/enriched_manifest.json`
- `output/test1/analysis/unified/variable_registry.json`
- `output/test1/analysis/unified/blueprint.json`
- `output/test1/analysis/unified/generation_manifest.json`
- `output/test1/analysis/classification_report.json` (reports `total_programs: 2` and includes `DATECALC`, `DATEDAYS`)

**Conclusion on artifact coverage:** artifact generation appears correct and both programs are covered end-to-end at the filesystem artifact level.

### Semantic validation finding (CALL linkage mismatch)
Although artifact coverage is present, semantic validation for the cross-program CALL contract is failing.

#### Evidence: `project_dependency_graph.json`
**`output/test1/analysis/analysis/project_dependency_graph.json`** has:
- `semantic_validation.validation_passed`: `false`
- `call_linkage_matching`: `FAIL`
- Errors include:
  - `DATEDAYS -> DATECALC: Parameter 1 mismatch: USING 'INPUT-DATE' but LINKAGE expects 'LS-INPUT-DATE'`
  - `DATEDAYS -> DATECALC: Parameter 2 mismatch: USING 'CURRENT-DATE-DATA' but LINKAGE expects 'LS-CURRENT-DATE'`
  - `DATEDAYS -> DATECALC: Parameter 3 mismatch: USING 'DAYS-DIFFERENCE' but LINKAGE expects 'LS-DAYS-DIFF'`

#### Evidence: IR shows the exact mismatch inputs
1) Caller side (`DATEDAYS`) CALL USING operands:
**`output/test1/analysis/analysis/batch_DATEDAYS/ir/IR.json`**
```json
"stype": "CALL",
"data": {
  "program": "DATECALC",
  "using_params": [
    "INPUT-DATE",
    "CURRENT-DATE-DATA",
    "DAYS-DIFFERENCE"
  ],
  ...
}
```

2) Callee side (`DATECALC`) formal parameters exposed via `LINKAGE`:
**`output/test1/analysis/analysis/batch_DATECALC/ir/IR.json`**
Formal parameter entries in `LINKAGE` include:
- `LS-INPUT-DATE`
- `LS-CURRENT-DATE`
- `LS-DAYS-DIFF`

#### Evidence: runtime log confirms this validator family
**`backend_engine_cbl_java/logs/system/system_trace.log`** contains entries from:
`modules.batch.services.cross_file_dependency_resolver`
including:
- `DATEDAYS -> DATECALC: Parameter 1 mismatch: USING 'INPUT-DATE' but LINKAGE expects 'LS-INPUT-DATE'`
- `DATEDAYS -> DATECALC: Parameter 2 mismatch: USING 'CURRENT-DATE-DATA' but LINKAGE expects 'LS-CURRENT-DATE'`

### Root cause (as inferred from the evidence)
The call contract matcher is enforcing **strict name equality** between:
- caller `CALL ... USING` actual data-names (e.g. `INPUT-DATE`)
and
- callee linkage parameter names (e.g. `LS-INPUT-DATE`)

However, in COBOL CALL linkage validation, the contract should primarily be validated by:
- parameter count
- parameter order/position
- passing mode (IN/INOUT) and call-by-reference/by-value behavior
- compatibility via PIC/type/size/sign, not by identical symbol names

### Suggested improvisations (actionable)
1. **Fix call contract matching logic (`call_linkage_matching`)**
   - Map parameters **by index/position** (1..N), not by strict data-name string equality.
   - Validate compatibility (PIC/type/size and passing mode) for each positional pair.
2. **Harden CALL USING parameter extraction**
   - Ensure IR always captures `using_params` and `procedure_interface.using` correctly (logs indicate other scenarios where it sees 0 params; even though this particular failure shows 3, extraction robustness is still important).
3. **Improve reporting**
   - Add a dedicated, top-level semantic validation report artifact (similar to `classification_report.json`) that clearly separates “artifact coverage OK” vs “semantic validation failed”.

