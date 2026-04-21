# GNU COBOL SCREEN SECTION — Current Behavior (RCA #9)

**Status:** Documented  
**Date:** 2026-03-22  
**Component:** Preprocessor, ANTLR parser  
**Source:** IMPLEMENTATION_STRATEGY_RCA_FINDINGS.md

---

## Summary

GNU COBOL `SCREEN SECTION` is **currently stripped** by the preprocessor during analysis. Screen field definitions (LINE, COLUMN, PIC, etc.) are **not** represented in the IR `data_model` or in any downstream artifact.

---

## Current Behavior

1. **Preprocessor** (`parsers/Antler-proleap_parser/tools/cobol_preprocessor.py`):
   - Detects `SCREEN SECTION` in source code
   - `_handle_screen_section()` comments out or removes the SCREEN SECTION block
   - Rationale: SCREEN SECTION causes parser errors (e.g., TO clause); terminal screen layouts have no direct equivalent in Java conversion

2. **IR / data_model**:
   - Screen items (e.g., MAIN-SCREEN, CONTINUE-SCREEN, LINE/COLUMN/PIC definitions) do **not** appear in `data_model.records`
   - Screen fields are procedural screen layout definitions, not data records in the traditional sense

3. **Impact**:
   - Programs using SCREEN SECTION (e.g., ACCTINQ-SCREEN.cbl) have valid IR for file I/O, working storage, and PROCEDURE DIVISION
   - Screen layout and field mappings are lost; no `screen_fields` artifact exists

---

## Enhancement (Backlog)

**Proposed:** Optionally parse SCREEN SECTION before stripping and emit:

- A `screen_fields` artifact, or
- A `data_model` extension with screen field definitions

Schema example:

```json
{
  "screen_fields": [
    {
      "name": "MAIN-SCREEN",
      "line": 5,
      "column": 10,
      "pic": "X(20)",
      "from": "WS-ACCOUNT-NUMBER"
    }
  ]
}
```

---

## References

- RCA_ARTIFACT_FINDINGS_CONSOLIDATED.md § 3.1
- ARTIFACT_FINDINGS_Test-repos-navneeth-test4.md
- cobol_preprocessor.py: `_handle_screen_section()`, lines 661–696
