# Root Cause Analysis (RCA): Test-repos-navneeth/test1 Analysis Issues

**Generated:** 2026-03-21  
**Reference:** [Test-repos-navneeth_test1_analysis_findings.md](Test-repos-navneeth_test1_analysis_findings.md)

---

## Summary of Issues and Root Causes

| # | Issue | Root Cause | Location |
|---|-------|------------|----------|
| 1 | Conversion order reversed (DATEDAYS before DATECALC) | `_classify_node` checks wrong key for LINKAGE section | `cross_file_dependency_resolver.py:311` |
| 2 | Call linkage validation FAIL (parameter name mismatch) | Validation requires exact name match; COBOL BY REFERENCE allows different names | `cross_file_dependency_resolver.py:804-806` |
| 3 | Entry point shows "MAIN" instead of "MAIN-LOGIC" | `entry_point` hardcoded to "MAIN" and never updated | `antlr_ir_builder.py:1965` |
| 4 | LsDaysDiff unnamed field (name: null) | IR creates field with `name: null` for 01-level elementary; downstream uses it as-is | `antlr_ir_builder.py` + `blueprint_generator.py:449` |
| 5 | DISPLAY-DAYS (PIC -(7)9) mapped to int | `infer_field_type_from_pic` treats any PIC with "9" as INTEGER; no edited-numeric handling | `ir_conversion.py:311-318` |
| 6 | Both programs classified as "Main Programs" | `_get_linkage_section_params` fallback unimplemented; `procedure_interface` not in IR | `project_classifier.py:248-260` |

---

## 1. Conversion Order Reversed

### Symptom
`conversion_order` is `["DATEDAYS", "DATECALC"]`. For conversion, DATECALC (callee) should be converted before DATEDAYS (caller).

### Root Cause

**File:** `modules/batch/services/cross_file_dependency_resolver.py`  
**Method:** `_classify_node()` (lines 298-315)

```python
has_linkage = any(r.get('section') == 'LINKAGE_SECTION' for r in records)
if has_linkage:
    return 'subroutine'
return 'program'
```

**Problem:** The code checks `r.get('section') == 'LINKAGE_SECTION'`, but the IR stores section in `record.metadata.section` with value `"LINKAGE"`, not `"LINKAGE_SECTION"`. Records do not have a top-level `section` key.

**Evidence:** DATECALC IR has:
```json
"metadata": { "section": "LINKAGE" }
```
So `r.get('section')` is `None`, and `has_linkage` is always `False`. Both programs are classified as `'program'` (mains). With no subroutines, the order comes from the topological sort of mains only, which yields DATEDAYS → DATECALC instead of the desired DATECALC → DATEDAYS.

### Fix
Check `record.get('metadata', {}).get('section')` and treat `'LINKAGE'` (or `'LINKAGE_SECTION'`) as linkage:

```python
section = r.get('metadata', {}).get('section', '') or r.get('section', '')
has_linkage = section and 'LINKAGE' in str(section).upper()
```

---

## 2. Call Linkage Validation FAIL

### Symptom
`call_linkage_matching` fails with errors like:
```
Parameter 1 mismatch: USING 'INPUT-DATE' but LINKAGE expects 'LS-INPUT-DATE'
```

### Root Cause

**File:** `modules/batch/services/cross_file_dependency_resolver.py`  
**Method:** `_validate_call_signature()` (lines 764-833)

```python
# Check name match
if using_param_name.upper() != linkage_param_name.upper():
    errors.append(...)
    matched = False
```

**Problem:** The validation requires parameter names to match exactly. In COBOL BY REFERENCE, the caller and callee can use different names for the same memory; only layout (size, alignment) must match. DATEDAYS passes `INPUT-DATE` and DATECALC receives it as `LS-INPUT-DATE`—a valid COBOL pattern.

### Fix
For BY REFERENCE parameters, validate by structure (type, size, layout) instead of name. Options:

1. **Relax name check:** If count and types match, treat as valid for BY REFERENCE.
2. **Add structure comparison:** Compare PIC, level, and size of corresponding parameters.
3. **Document as warning:** Downgrade to a warning instead of an error when only names differ.

---

## 3. Entry Point Shows "MAIN" Instead of "MAIN-LOGIC"

### Symptom
DATEDAYS program summary has `entry_point: "MAIN"` but the first paragraph is `MAIN-LOGIC`.

### Root Cause

**File:** `core/antlr_ir_builder.py`  
**Method:** `_process_procedure_body()` (lines 1962-2013)

```python
def _process_procedure_body(self, node: Dict[str, Any], ir: IRProgram) -> None:
    # Set default entry point
    ir.control_flow.entry_point = "MAIN"   # ← Hardcoded, never updated
    
    main_paragraph = IRParagraph(name="MAIN")
    # ... process children, append paragraphs ...
    if main_paragraph.statements:
        ir.control_flow.paragraphs.insert(0, main_paragraph)
```

**Problem:** `entry_point` is set to `"MAIN"` at the start and never updated when real paragraphs (e.g. `MAIN-LOGIC`) are found. The rule-based summarizer reads `control_flow.entry_point` from the IR, so it always reports `"MAIN"`.

### Fix
Set `entry_point` from the first paragraph after processing:

```python
if ir.control_flow.paragraphs:
    ir.control_flow.entry_point = ir.control_flow.paragraphs[0].name
else:
    ir.control_flow.entry_point = "MAIN"
```

---

## 4. LsDaysDiff Unnamed Field (name: null)

### Symptom
`LsDaysDiff` entity has a field with `name: null` in enriched manifest and `unnamed_field` in blueprint.

### Root Cause

**IR structure:** For `01 LS-DAYS-DIFF PIC S9(8)`, the IR has:
```json
{
  "name": "LS-DAYS-DIFF",
  "fields": [{ "name": null, "pic": "S9(8)", ... }],
  "metadata": { "section": "LINKAGE" }
}
```

**Problem 1 (IR):** The AntlrIrBuilder creates a field for this 01-level elementary item, but in some paths the field ends up with `name: null`. This can happen when the AST has a nested structure where the subordinate data item has no explicit name, or when `_extract_field_name` returns `None` for certain entry formats.

**Problem 2 (Blueprint):** `modules/generation/services/blueprint_generator.py` (around line 449):
```python
field_name = field.get('name', '')
if not field_name:
    # Uses empty string or fallback
```
`field_enrichment_service.py` uses `ir_field.get('java_name', ir_field.get('name', ''))`, so a null `name` propagates as null/empty.

### Fix
1. **IR:** In `_create_record_from_entry` when creating a field for a 01-level with PIC, ensure the field uses the record name when the data name is missing: `field_name = name or record_name`.
2. **Blueprint/Enrichment:** For 01-level records with a single field and `name` null, use the record name as the field name: `field_name = field.get('name') or record.get('name')`.

---

## 5. DISPLAY-DAYS (PIC -(7)9) Mapped to int

### Symptom
`DISPLAY-DAYS` has `PIC -(7)9` (edited numeric) but `variable_registry` maps it to `java_type: "int"`.

### Root Cause

**File:** `core/ir_conversion.py`  
**Function:** `infer_field_type_from_pic()` (lines 311-318)

```python
def infer_field_type_from_pic(pic: str, usage: Optional[str] = None) -> IRFieldType:
    if not pic:
        return IRFieldType.GROUP
    up = pic.upper().replace(" ", "")
    if "X" in up or "A" in up: return IRFieldType.STRING
    if "V" in up or "." in up: return IRFieldType.DECIMAL
    if "9" in up: return IRFieldType.INTEGER   # ← Catches -(7)9
    return IRFieldType.UNKNOWN
```

**Problem:** Any PIC containing `"9"` is treated as `INTEGER`. Edited numerics like `-(7)9`, `Z(5)9`, `$,$,$.99` contain `"9"` but are display/formatting masks and are usually represented as `String` in Java, not numeric types.

### Fix
Detect edited PICs (e.g. `-`, `+`, `Z`, `$`, `,`, `.` as edit characters) and return a distinct type, e.g. `IRFieldType.STRING` or a new `IRFieldType.EDITED_NUMERIC`:

```python
# Edited numerics: Z, +, -, $, comma, etc. → typically String for display
edited_chars = {'Z', '+', '-', '$', ',', '*', '/', 'B', '0'}
if any(c in up for c in edited_chars) and "9" in up:
    return IRFieldType.STRING  # or EDITED_NUMERIC
```

---

## 6. Both Programs Classified as "Main Programs"

### Symptom
DATECALC (subprogram with PROCEDURE DIVISION USING) is classified as "Main Programs" instead of "Subprograms".

### Root Cause

**File:** `modules/batch/services/project_classifier.py`  
**Method:** `_get_linkage_section_params()` (lines 248-260)

```python
def _get_linkage_section_params(self, ir_data: Dict[str, Any]) -> List[Any]:
    # Check procedure interface
    procedure_div = ir_data.get('metadata', {}).get('procedure_interface')
    if procedure_div and 'using' in procedure_div:
        return procedure_div['using']

    # Fallback: Check records marked as LINKAGE
    linkage_records = []
    for record in ir_data.get('data_model', {}).get('records', []):
         # This assumes we have section info in metadata or ownership
         # Standard IR builder logic needed to confirm
         pass   # ← UNIMPLEMENTED - never populates linkage_records
    return []
```

**Problem 1:** The primary check uses `metadata.procedure_interface.using`, but the AntlrIrBuilder does not populate `procedure_interface` in IR metadata. The DATECALC IR has no `procedure_interface` key.

**Problem 2:** The fallback that checks records for LINKAGE is a stub: the loop body is `pass`, so `linkage_records` stays empty and the method always returns `[]`.

**Result:** `linkage_params` is always empty, so `_determine_functional_role` never returns "Subprograms" and defaults to "Main Programs".

### Fix
1. **Populate procedure_interface:** In AntlrIrBuilder, when processing `procedure_division_using_clause`, set `ir.metadata['procedure_interface'] = {'using': [param_names]}`.
2. **Implement fallback:** Use records with `metadata.section == 'LINKAGE'`:
```python
for record in ir_data.get('data_model', {}).get('records', []):
    section = record.get('metadata', {}).get('section', '')
    if section and 'LINKAGE' in str(section).upper():
        linkage_records.append(record.get('name'))
return linkage_records
```

---

## 7. Dependency Graph: Section Check Mismatch

### Additional Finding
`_extract_linkage_section()` in `cross_file_dependency_resolver.py` (lines 664-704) correctly uses:
```python
section = record.get('metadata', {}).get('section', '')
if ownership == 'EXTERNAL' or 'LINKAGE' in section.upper():
```
So linkage extraction for call validation works. The bug is only in `_classify_node`, which uses the wrong `r.get('section')` check.

---

## Files to Modify (Summary)

| File | Changes |
|------|---------|
| `modules/batch/services/cross_file_dependency_resolver.py` | Fix `_classify_node` section check; relax `_validate_call_signature` for BY REFERENCE |
| `core/antlr_ir_builder.py` | Set `entry_point` from first paragraph; populate `procedure_interface` for USING |
| `modules/batch/services/project_classifier.py` | Implement `_get_linkage_section_params` fallback |
| `core/ir_conversion.py` | Handle edited PIC in `infer_field_type_from_pic` |
| `modules/generation/services/blueprint_generator.py` | Use record name when field name is null for 01-level |
| `core/antlr_ir_builder.py` (data extraction) | Ensure 01-level elementary fields get record name when data name is missing |
