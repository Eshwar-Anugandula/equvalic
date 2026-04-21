# Remediation Strategy: Test-repos-navneeth/test1 Analysis Issues

**Reference:** [Test-repos-navneeth_test1_analysis_RCA.md](Test-repos-navneeth_test1_analysis_RCA.md)

---

## 1. Strategy Overview

| Principle | Approach |
|-----------|----------|
| **Risk** | Fix IR/build-time issues first (upstream); fix downstream consumers second |
| **Dependencies** | Address shared root causes before dependent fixes |
| **Testing** | Use test1 as regression baseline; validate on test2/test3/test4 before merge |
| **Rollback** | Each phase is independently revertible; avoid monolithic changes |

---

## 2. Fix Prioritization Matrix

| Issue | Impact | Effort | Risk | Phase |
|-------|--------|--------|------|-------|
| **#1 Conversion order** | High – affects conversion engine correctness | Low | Low | 1 |
| **#6 Classification (Subprograms)** | Medium – dashboard/reporting | Low | Low | 1 |
| **#3 Entry point** | Low – cosmetic in summaries | Low | Low | 1 |
| **#2 Call linkage validation** | Medium – validation noise | Medium | Medium | 2 |
| **#4 Unnamed field** | Medium – blueprint quality | Medium | Medium | 2 |
| **#5 Edited PIC type** | Low – type mapping edge case | Low | Low | 2 |

---

## 3. Dependency Graph

```
                    ┌─────────────────────────────────────┐
                    │  cross_file_dependency_resolver.py  │
                    │  (#1 _classify_node)                │
                    └─────────────────┬───────────────────┘
                                      │
                    ┌─────────────────▼───────────────────┐
                    │  conversion_order correct           │
                    │  (DATECALC before DATEDAYS)         │
                    └─────────────────────────────────────┘

┌─────────────────────────────────────┐     ┌─────────────────────────────────────┐
│  project_classifier.py              │     │  antlr_ir_builder.py                │
│  (#6 _get_linkage_section_params)   │     │  (#3 entry_point, #6 procedure_    │
│  Fallback uses same metadata.section│     │  interface, #4 field name)          │
└─────────────────────────────────────┘     └─────────────────┬───────────────────┘
                                                               │
                    ┌──────────────────────────────────────────▼───────────────────┐
                    │  IR is source of truth for:                                  │
                    │  - entry_point, procedure_interface, field names             │
                    └──────────────────────────────────────────┘

┌─────────────────────────────────────┐     ┌─────────────────────────────────────┐
│  ir_conversion.py                    │     │  blueprint_generator.py             │
│  (#5 infer_field_type_from_pic)      │     │  (#4 fallback for null field name)  │
│  Shared by IR + variable_registry     │     │  Downstream consumer               │
└─────────────────────────────────────┘     └─────────────────────────────────────┘
```

---

## 4. Implementation Phases

### Phase 1: Quick Wins (Low Risk, High Impact)

**Goal:** Fix conversion order, classification, and entry point with minimal changes.

| Step | Fix | File | Action |
|------|-----|------|--------|
| 1.1 | **#1 Conversion order** | `cross_file_dependency_resolver.py` | In `_classify_node`, replace `r.get('section') == 'LINKAGE_SECTION'` with check on `record.get('metadata', {}).get('section')` for `'LINKAGE'` |
| 1.2 | **#6 Classification** | `project_classifier.py` | Implement `_get_linkage_section_params` fallback: iterate records, check `metadata.section` for `'LINKAGE'`, return record names |
| 1.3 | **#3 Entry point** | `antlr_ir_builder.py` | In `_process_procedure_body`, after processing paragraphs, set `entry_point = paragraphs[0].name` if non-empty, else `"MAIN"` |

**Validation:**
- Re-run analysis on test1
- Assert: `conversion_order` = `["DATECALC", "DATEDAYS"]`
- Assert: DATECALC `functional_role` = "Subprograms"
- Assert: DATEDAYS summary `entry_point` = "MAIN-LOGIC"

**Estimated effort:** 1–2 hours

---

### Phase 2: Validation & Type Fixes

**Goal:** Relax call linkage validation and fix type/field naming issues.

| Step | Fix | File | Action |
|------|-----|------|--------|
| 2.1 | **#2 Call linkage** | `cross_file_dependency_resolver.py` | In `_validate_call_signature`, for BY REFERENCE: when param count matches, treat name mismatch as **warning** instead of error; add optional structure comparison (PIC/level) for stricter validation |
| 2.2 | **#5 Edited PIC** | `ir_conversion.py` | In `infer_field_type_from_pic`, add check for edited PIC chars (`-`, `+`, `Z`, `$`, `,`, etc.) before `if "9" in up`; return `STRING` (or new `EDITED_NUMERIC`) for edited numerics |
| 2.3 | **#4 Unnamed field (downstream)** | `blueprint_generator.py`, `field_enrichment_service.py` | When `field.get('name')` is null/empty for a record field, use `record.get('name')` as fallback |

**Validation:**
- Re-run analysis on test1
- Assert: `call_linkage_matching.status` = "PASS" (or name mismatch only in warnings)
- Assert: DISPLAY-DAYS `java_type` = "String" in variable_registry
- Assert: LsDaysDiff entity has no null/unnamed field in blueprint

**Estimated effort:** 2–3 hours

---

### Phase 3: IR Source Fix (Optional, Higher Risk)

**Goal:** Fix unnamed field at source so all consumers benefit.

| Step | Fix | File | Action |
|------|-----|------|--------|
| 3.1 | **#4 Unnamed field (IR)** | `antlr_ir_builder.py` | In `_create_record_from_entry`, when creating a field for 01-level with PIC, ensure `field.name = name` (record name) when `_extract_field_name` returns None. Trace AST path for `01 LS-DAYS-DIFF PIC S9(8)` to find where name is lost |
| 3.2 | **#6 procedure_interface** | `antlr_ir_builder.py` | In `_handle_procedure_division`, when processing `procedure_division_using_clause`, populate `ir.metadata['procedure_interface'] = {'using': [param_names]}` so classifier can use it |

**Validation:**
- Re-run analysis on test1, test2, test3, test4
- Assert: No `name: null` in IR for 01-level elementary records
- Assert: DATECALC `metadata.procedure_interface.using` present

**Estimated effort:** 2–4 hours (requires AST debugging)

**Risk:** IR schema change may affect conversion engine; coordinate with conversion team.

---

## 5. Testing Strategy

### 5.1 Regression Baseline

| Test Case | Input | Expected After Fixes |
|-----------|-------|----------------------|
| **test1** | DATEDAYS.cbl, DATECALC.cbl | conversion_order [DATECALC, DATEDAYS]; DATECALC=Subprograms; entry_point=MAIN-LOGIC; call_linkage PASS; no unnamed fields; DISPLAY-DAYS→String |
| **test2** | (existing) | No regressions |
| **test3** | (existing) | No regressions |
| **test4** | (existing) | No regressions |

### 5.2 Test Commands

```bash
# From project root
cd Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java

# Run analysis on test1 (ensure sources exist in output/test1/sources/test1/)
python -c "
from pathlib import Path
from modules.batch import BatchModule
batch = BatchModule()
result = batch.analyze_repository(
    Path('output/test1/sources/test1'),
    'test1',
    Path('output/test1'),
    {'parallel_processing': True, 'max_workers': 4}
)
print('Success:', result['success'])
print('Conversion order:', result.get('conversion_order'))
"
```

### 5.3 Assertion Checklist

- [ ] `project_dependency_graph.json`: `conversion_order` = ["DATECALC", "DATEDAYS"]
- [ ] `classification_report.json`: DATECALC in `programs_by_role["Subprograms"]`
- [ ] `DATEDAYS_program_summary.json`: `control_flow.entry_point` = "MAIN-LOGIC"
- [ ] `project_dependency_graph.json`: `semantic_validation.call_linkage_matching.status` = "PASS" (or no errors)
- [ ] `variable_registry.json`: DISPLAY-DAYS `java_type` = "String"
- [ ] `blueprint.json` / `enriched_manifest.json`: LsDaysDiff has no null/unnamed field

---

## 6. Rollback Plan

| Phase | Rollback |
|-------|----------|
| **Phase 1** | Revert 3 commits (one per fix); conversion_order and classification revert to current behavior |
| **Phase 2** | Revert 3 commits; call linkage returns to FAIL; edited PIC and unnamed field revert |
| **Phase 3** | Revert 2 commits; IR structure unchanged |

**Recommendation:** Use feature branch `fix/test1-analysis-rca`; merge only after all phases validated on test1–test4.

---

## 7. Risk Mitigation

| Risk | Mitigation |
|------|------------|
| **Edited PIC change breaks existing mappings** | Add unit test for `infer_field_type_from_pic` with PIC `-(7)9`, `Z(5)9`, `$,$,$.99`; verify no regressions on programs with only numeric PICs |
| **Call linkage relaxation hides real bugs** | Keep structure comparison (PIC/level) as optional strict mode; document that name mismatch is warning, not error |
| **IR change affects conversion engine** | Phase 3 is optional; Phase 2 downstream fix is sufficient for test1. If doing Phase 3, run conversion on test1 and verify generated Java compiles |
| **Section check breaks other IR formats** | Use `record.get('metadata', {}).get('section', '') or record.get('section', '')` to support both formats |

---

## 8. Implementation Order (Summary)

```
Phase 1 (Do First):
  1. cross_file_dependency_resolver._classify_node     → Fix section check
  2. project_classifier._get_linkage_section_params   → Implement fallback
  3. antlr_ir_builder._process_procedure_body         → Set entry_point from first paragraph

Phase 2 (Do Second):
  4. cross_file_dependency_resolver._validate_call_signature  → Relax name check for BY REFERENCE
  5. ir_conversion.infer_field_type_from_pic          → Handle edited PIC
  6. blueprint_generator + field_enrichment_service    → Fallback record name for null field

Phase 3 (Optional):
  7. antlr_ir_builder._create_record_from_entry       → Fix 01-level field name
  8. antlr_ir_builder._handle_procedure_division      → Populate procedure_interface
```

---

## 9. Success Criteria

- [ ] test1 analysis produces correct conversion_order
- [ ] DATECALC classified as Subprograms
- [ ] DATEDAYS entry_point = MAIN-LOGIC
- [ ] call_linkage_matching PASS or name mismatch only in warnings
- [ ] No null/unnamed fields in blueprint for test1
- [ ] DISPLAY-DAYS mapped to String in variable_registry
- [ ] No regressions on test2, test3, test4
