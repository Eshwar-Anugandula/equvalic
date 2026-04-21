# Implementation Strategy: Minor Gaps (Test-repos-navneeth/test1)

**Reference:** [Test-repos-navneeth_test1_minor_gaps_RCA.md](Test-repos-navneeth_test1_minor_gaps_RCA.md)

---

## 1. Strategy Overview

| Principle | Approach |
|-----------|----------|
| **Risk** | Both fixes are low-risk, single-line or small-block changes |
| **Order** | Fix #2 first (IR source), then #1 (graph enrichment) — no dependencies between them |
| **Testing** | Use test1 as regression baseline; validate on test2/test3/test4 if available |
| **Rollback** | Each fix is independently revertible |

---

## 2. Fix Prioritization

| Gap | Effort | Risk | Impact | Phase |
|-----|--------|------|--------|-------|
| **#2 java_name** | ~5 min | Low | IR completeness; aligns with `_create_field_from_entry` | 1 |
| **#1 classification** | ~2 min | Low | Graph/dashboard consistency | 2 |

**Rationale:** Fix #2 improves IR at source; #1 improves graph output. Both can be done in one PR or sequentially.

---

## 3. Implementation Phases

### Phase 1: Fix #2 — `java_name` for 01-Level Elementary Fields

**Goal:** Ensure 01-level elementary fields (e.g. `01 LS-DAYS-DIFF PIC S9(8)`) get `java_name` in IR.

| Step | Action | File | Details |
|------|--------|------|---------|
| 1.1 | Add `java_name` and `naming_convention` to IRField creation | `core/antlr_ir_builder.py` | In `_create_record_from_entry()`, when `pic` is present, add `java_name=cobol_to_java_name(field_name)` and `naming_convention` to the IRField constructor |
| 1.2 | Ensure `cobol_to_java_name` is available | `core/antlr_ir_builder.py` | Already imported from `ir_conversion`; verify no circular import |

**Exact change (lines ~1426–1432):**

```python
# Before
field = IRField(
    name=field_name,
    level=level,
    pic=pic,
    type=infer_field_type_from_pic(pic),
    ownership=ownership
)

# After
field = IRField(
    name=field_name,
    level=level,
    pic=pic,
    type=infer_field_type_from_pic(pic),
    ownership=ownership,
    java_name=cobol_to_java_name(field_name),
    naming_convention="COBOL-HYPHENATED" if field_name and '-' in str(field_name) else "COBOL-UNDERSCORE"
)
```

**Validation:**
- Re-run analysis on test1
- Assert: `output/test1/analysis/analysis/batch_DATECALC/ir/IR.json` → LS-DAYS-DIFF field has `"java_name": "lsDaysDiff"` (or equivalent camelCase)
- Assert: No regression in blueprint or variable_registry

---

### Phase 2: Fix #1 — Classification for Subroutine Nodes

**Goal:** Ensure subroutine nodes in `project_dependency_graph` receive `classification` (including `functional_role`).

| Step | Action | File | Details |
|------|--------|------|---------|
| 2.1 | Extend classification condition to include subroutines | `modules/batch/services/cross_file_dependency_resolver.py` | Change `if node_data.get('type') == 'program'` to `if node_data.get('type') in ('program', 'subroutine')` |
| 2.2 | Verify project_summary_stats handling | Same file | Subroutines will now contribute to `functional_role_types`; ensure no duplicate or incorrect aggregation |

**Exact change (line ~112):**

```python
# Before
if node_data.get('type') == 'program' and node_name in irs:

# After
if node_data.get('type') in ('program', 'subroutine') and node_name in irs:
```

**Validation:**
- Re-run analysis on test1
- Assert: `output/test1/analysis/project_dependency_graph.json` → DATECALC node has `"classification": { "functional_role": "Subprograms", ... }`
- Assert: `project_summary.project_summary` includes "Subprograms" in `functional_role_types` (if not already present)
- Assert: DATEDAYS node classification unchanged

---

## 4. Validation Checklist

After both phases:

| Check | Expected |
|-------|----------|
| DATECALC IR: LS-DAYS-DIFF field | `java_name` present (e.g. `"lsDaysDiff"`) |
| project_dependency_graph: DATECALC node | `classification.functional_role` = `"Subprograms"` |
| project_dependency_graph: DATEDAYS node | Unchanged; `classification.functional_role` = `"Main Programs"` |
| Blueprint LsDaysDiff | No regression; field still maps correctly |
| Variable registry | No regression; LS-DAYS-DIFF still has `java_type: int` |

---

## 5. Test Plan

| Test | Scope | Command / Action |
|------|-------|------------------|
| Unit | `antlr_ir_builder` | Run existing tests; add test for 01-level elementary → `java_name` populated |
| Unit | `cross_file_dependency_resolver` | Run existing tests; add test for subroutine node → classification present |
| Integration | test1 | Trigger analysis via API or batch; inspect output artifacts |
| Regression | test2, test3, test4 | If available, re-run analysis and spot-check no regressions |

---

## 6. Rollback Plan

| Phase | Rollback |
|-------|----------|
| Phase 1 | Revert `antlr_ir_builder.py` change; downstream fallbacks (blueprint, variable_registry) continue to work |
| Phase 2 | Revert `cross_file_dependency_resolver.py` change; subroutines revert to no classification in graph |

---

## 7. Dependencies and Prerequisites

- No new package dependencies
- `cobol_to_java_name` already in `ir_conversion`; `antlr_ir_builder` already imports it
- `classifier.classify_program()` already used for programs; same call works for subroutines

---

## 8. Estimated Effort

| Phase | Time |
|-------|------|
| Phase 1 (java_name) | 10–15 min |
| Phase 2 (classification) | 5–10 min |
| Validation | 10–15 min |
| **Total** | **~30–40 min** |

---

## 9. Success Criteria

1. **Gap #2 resolved:** All 01-level elementary fields in IR have non-null `java_name`.
2. **Gap #1 resolved:** All program and subroutine nodes in `project_dependency_graph` have `classification` when IR is available.
3. **No regressions:** Existing test1 validation (findings report) still passes; blueprint and variable_registry unchanged in behavior.
