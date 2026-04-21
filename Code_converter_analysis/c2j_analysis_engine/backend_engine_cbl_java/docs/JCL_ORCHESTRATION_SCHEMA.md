# JCL Orchestration Schema

**RCA-3:** Field semantics for `classification_report.json` → `jcl_orchestration` and JCL metadata.

---

## jcl_orchestration

| Field | Semantics |
|-------|-----------|
| `total_jcl_files` | Number of JCL files analyzed. |
| `total_programs_orchestrated` | Unique program names across all JCL (e.g. ORDVAL, ORDINV, IKJEFT01). |
| `total_datasets` | Sum of dataset counts across all JCL files. |
| `jcl_files` | Array of per-JCL summaries. |

### jcl_files[].step_count

**Meaning:** Number of program invocations extracted from the JCL (PGM= plus TSO DSN RUN PROGRAM).

- May exceed the number of `//STEPnnn EXEC` steps.
- Example: 2 EXEC steps (STEP010, STEP020) each running `IKJEFT01` with `DSN RUN PROGRAM(ORDVAL)` or `DSN RUN PROGRAM(ORDINV)` yields 4 program invocations (IKJEFT01×2, ORDVAL, ORDINV).
- **Not** the count of EXEC steps.

### jcl_files[].program_count

Same as `step_count` for that JCL file (`len(programs_called)`).

### jcl_files[].dataset_count

Number of DD statements (datasets) referenced in the JCL.
