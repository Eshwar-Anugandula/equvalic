# Design Document: Conversion Diagnostic Drilldown

## Overview

This feature enriches the existing Conversion Status Dashboard's file detail slide-out panel with a rich diagnostic drill-down view. When a user clicks a file row for a program that has conversion data, the panel renders structured diagnostic sections — gate failure summary, compilation errors with Java-to-COBOL traceability, semantic gaps, healing telemetry, and per-paragraph coverage breakdown — instead of the current minimal stage list and one-liner issue text.

All diagnostic data is assembled server-side by the `ConversionStatusService.enrich_with_conversion_health_card()` method and delivered through the existing `/conversion-status` endpoint, so no new API endpoints are required. The frontend reads the `diagnostics` object from each file entry and renders collapsible accordion sections inside the existing `detail-panel`.

### Key Design Decisions

1. **Server-side enrichment over client-side assembly**: Diagnostic data is merged into file entries during enrichment rather than fetched separately. This avoids extra API calls and keeps the frontend rendering-only.
2. **Extend existing method**: The `enrich_with_conversion_health_card()` method already iterates over file entries and has access to all three report artifacts. Adding diagnostic enrichment here is the natural extension point.
3. **No new API endpoints**: The existing `/cobol/{project_id}/conversion-status` endpoint already returns file entries. Adding a `diagnostics` field to each entry is backward-compatible — the frontend simply checks for its presence.
4. **Collapsible accordion UI**: Diagnostic sections use a collapsible pattern to avoid overwhelming the user. The first failing gate's section is auto-expanded.

## Architecture

```mermaid
flowchart TD
    subgraph Backend ["Backend (Python)"]
        A[ConversionStatusService.enrich_with_conversion_health_card] --> B[Load conversion_report.json]
        A --> C[Load semantic_equivalence_report.json]
        A --> D[Load testing_report.json]
        B --> E[Parse compilation errors from Maven output]
        E --> F[Map Java errors to COBOL paragraphs]
        B --> G[Extract healing telemetry from gate_d.result]
        C --> H[Extract semantic gaps + paragraph breakdown]
        D --> I[Extract test summary from gate_e]
        E & F & G & H & I --> J[Build diagnostics object per file entry]
        J --> K[Write enriched conversion_status.json]
    end

    subgraph API ["API Layer"]
        K --> L["GET /cobol/{project_id}/conversion-status"]
        L --> M[Return file entries with diagnostics field]
    end

    subgraph Frontend ["Frontend (JS)"]
        M --> N[showFileDetail checks for diagnostics]
        N -->|has diagnostics| O[renderDiagnosticView]
        N -->|no diagnostics| P[Existing buildCOBOLDetail / buildJCLDetail]
        O --> Q[Gate Failure Section]
        O --> R[Compilation Errors Section]
        O --> S[Semantic Gaps Section]
        O --> T[Healing Attempts Section]
        O --> U[Paragraph Breakdown Section]
    end
```

## Components and Interfaces

### Backend: Diagnostic Enrichment (conversion_status_service.py)

#### Modified Method: `enrich_with_conversion_health_card()`

Extends the existing enrichment loop to add a `diagnostics` object to each file entry that has a matching program in the conversion report.

#### New Private Methods

| Method | Purpose |
|--------|---------|
| `_build_diagnostics(stem, report, sem_report, test_report)` | Orchestrates diagnostic assembly for one program |
| `_parse_compilation_errors(comp_programs, stem, gate_e_output)` | Extracts structured errors from `compilation_report.programs` and Maven output |
| `_parse_maven_error_lines(output_text)` | Regex-parses `[ERROR] /path/File.java:[line,col] message` lines from Maven output |
| `_relativize_java_path(abs_path)` | Converts absolute Java file paths to module-relative form (e.g. `ORDVAL-module/src/main/java/...`) |
| `_map_error_to_cobol_paragraph(error, sem_program)` | Matches a Java service class error to a COBOL paragraph via the naming convention |
| `_java_method_to_paragraph(method_name, paragraph_details)` | Reverse-maps a camelCase Java method name to a COBOL paragraph name |
| `_extract_healing_telemetry(gate_d)` | Extracts iteration count, error counts, oscillation, error families from `gate_d.result` |
| `_extract_semantic_gaps(sem_program)` | Extracts coverage %, missing operations, warning count |
| `_extract_paragraph_breakdown(sem_program)` | Extracts per-paragraph coverage list from `paragraph_details` |
| `_extract_test_summary(test_report)` | Extracts test run/failure/error counts and Maven output snippet |

#### Compilation Error Parsing

Maven `[ERROR]` lines follow the pattern:
```
[ERROR] /absolute/path/to/File.java:[108,15] cannot find symbol
```

Multi-line errors include continuation lines:
```
[ERROR]   symbol:   class DataAccessResourceFailureException
[ERROR]   location: class com.company.util.service.OrdvalService
```

The parser:
1. Matches primary error lines with regex: `\[ERROR\]\s+(/[^:]+\.java):\[(\d+),(\d+)\]\s+(.*)`
2. Captures continuation `symbol:` and `location:` lines and appends to the parent error's message
3. Falls back to raw line capture for non-matching `[ERROR]` lines

#### Java-to-COBOL Paragraph Mapping

The conversion engine uses a naming convention: `2200-UPDATE-INVENTORY` → `updateInventory` (strip numeric prefix, camelCase remaining parts). The enrichment service reverses this by:
1. Extracting the Java class name from the error's `java_file` path (looking for `*Service.java`)
2. Extracting the method name from the error context (from `symbol:` / `location:` continuation lines)
3. Comparing against `paragraph_details[].paragraph_name` entries using the forward mapping: strip numeric prefix, camelCase, then compare

### Frontend: Diagnostic Renderer (conversion-status.js)

#### New Functions

| Function | Purpose |
|----------|---------|
| `renderDiagnosticView(file)` | Entry point: builds all diagnostic sections as collapsible accordions |
| `renderGateFailureSection(diagnostics, stages)` | Renders gate pipeline with pass/fail indicators |
| `renderCompilationErrorsSection(errors, truncated)` | Renders error list with file, line, message, COBOL paragraph |
| `renderSemanticGapsSection(gaps)` | Renders coverage bar + missing operations grouped by paragraph |
| `renderHealingSection(telemetry)` | Renders iteration count, error delta, oscillation, error families |
| `renderParagraphBreakdownSection(paragraphs, truncated)` | Renders color-coded table of per-paragraph coverage |
| `createAccordionSection(title, content, expanded)` | Generic collapsible section builder |
| `toggleAccordion(header)` | Click handler for expand/collapse |

#### Modified Function: `showFileDetail(file)`

The existing function is modified to check for `file.diagnostics`. If present, it calls `renderDiagnosticView(file)` instead of `buildCOBOLDetail(file)`.

### Frontend: CSS (conversion-status.html)

New styles added to the existing `<style>` block:

- `.accordion-section` — collapsible container
- `.accordion-header` — clickable header with chevron indicator
- `.accordion-body` — content area with slide animation
- `.coverage-bar` — visual percentage bar for semantic coverage
- `.paragraph-row.green / .yellow / .red` — color-coded paragraph rows
- `.error-card` — compilation error display card
- `.cobol-trace` — COBOL paragraph trace badge

## Data Models

### `diagnostics` Object (added to File_Entry)

```json
{
  "diagnostics": {
    "gate_failed": "Compilation (Gate D)" | "Testing (Gate E)" | null,
    "compilation_errors": [
      {
        "java_file": "ORDVAL-module/src/main/java/com/company/util/service/OrdvalService.java",
        "line": 108,
        "column": 15,
        "message": "cannot find symbol; symbol: class DataAccessResourceFailureException; location: class com.company.util.service.OrdvalService",
        "cobol_paragraph": "2200-UPDATE-INVENTORY" | null
      }
    ],
    "compilation_errors_truncated": false,
    "semantic_gaps": {
      "overall_coverage_pct": 95.3,
      "missing_operations": [
        "1000-INITIALIZE: STRING",
        "2200-UPDATE-INVENTORY: COMPUTE"
      ],
      "warning_count": 2
    },
    "healing_telemetry": {
      "iterations_used": 3,
      "initial_error_count": 6,
      "final_error_count": 6,
      "oscillation_detected": true,
      "error_families": { "OTHER": 1 },
      "manual_review_methods": ["readOrder", "checkInventory"]
    },
    "paragraph_breakdown": [
      {
        "paragraph_name": "0000-MAIN-PROCESS",
        "coverage_pct": 100.0,
        "matched": 4,
        "total": 4,
        "missing_operations": [],
        "is_valid": true
      },
      {
        "paragraph_name": "2200-UPDATE-INVENTORY",
        "coverage_pct": 66.7,
        "matched": 2,
        "total": 3,
        "missing_operations": ["COMPUTE"],
        "is_valid": false
      }
    ],
    "paragraph_breakdown_truncated": false,
    "test_summary": {
      "tests_run": 0,
      "failures": 0,
      "errors": 0,
      "maven_output_snippet": "[INFO] Scanning for projects..."
    }
  }
}
```

### Maven Error Line Regex

```
Pattern: \[ERROR\]\s+(/[^:]+\.java):\[(\d+),(\d+)\]\s+(.*)
Groups:  (1) file_path  (2) line  (3) column  (4) message
```

### COBOL Paragraph → Java Method Naming Convention

| COBOL Paragraph | Strip Prefix | camelCase | Java Method |
|----------------|-------------|-----------|-------------|
| `0000-MAIN-PROCESS` | `MAIN-PROCESS` | `mainProcess` | `mainProcess` |
| `2200-UPDATE-INVENTORY` | `UPDATE-INVENTORY` | `updateInventory` | `updateInventory` |
| `3000-FINALIZE` | `FINALIZE` | `finalize` | `doFinalize` (reserved word) |


## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Compilation error parsing round-trip

*For any* Maven `[ERROR]` line matching the pattern `<file_path>:[<line>,<col>] <message>`, parsing it with `_parse_maven_error_lines()` SHALL produce a structured object where `java_file` contains the file path, `line` equals the line number, `column` equals the column number, and `message` contains the error text.

**Validates: Requirements 2.1**

### Property 2: Absolute path relativization preserves module structure

*For any* absolute Java file path containing a module directory (e.g. `PROGRAM-module/src/main/java/...`), `_relativize_java_path()` SHALL return a path that starts with the module directory name and preserves all path segments after it.

**Validates: Requirements 2.2**

### Property 3: Compilation error deduplication

*For any* two sets of compilation errors (one from `compilation_report.programs` and one parsed from Maven output) that share overlapping `(java_file, line, message)` tuples, the merged result SHALL contain exactly one entry per unique tuple and the total count SHALL be less than or equal to the sum of both input sets.

**Validates: Requirements 2.4**

### Property 4: COBOL paragraph ↔ Java method name round-trip

*For any* COBOL paragraph name from `paragraph_details`, converting it to a Java method name using the naming convention (strip numeric prefix, camelCase, reserved word avoidance) and then reverse-matching against the original paragraph list SHALL recover the original paragraph name.

**Validates: Requirements 3.1, 3.2**

### Property 5: Gate failure assignment correctness

*For any* program with a known compilation status (PASS/FAIL) and test result (success true/false/null), `diagnostics.gate_failed` SHALL be null when compilation passes and tests pass, "Compilation (Gate D)" when compilation fails, and "Testing (Gate E)" when compilation passes but tests fail. When gate_failed is "Testing (Gate E)", `diagnostics.test_summary` SHALL be present with `tests_run`, `failures`, `errors`, and `maven_output_snippet` fields.

**Validates: Requirements 1.6, 1.7**

### Property 6: Healing telemetry extraction preserves all fields

*For any* `gate_d.result` object containing `iterations_used`, `initial_error_count`, `final_error_count`, `oscillation_detected`, `manual_review_methods`, and `iteration_telemetry`, the extracted `diagnostics.healing_telemetry` SHALL contain all six required fields with values matching the source data, and `error_families` SHALL be taken from the last iteration's telemetry.

**Validates: Requirements 1.3**

### Property 7: Semantic gaps extraction preserves coverage data

*For any* semantic report program entry with `overall_coverage`, `missing_operations`, and `warnings`, the extracted `diagnostics.semantic_gaps` SHALL have `overall_coverage_pct` equal to the source coverage, `missing_operations` equal to the source list, and `warning_count` equal to the length of the source warnings list.

**Validates: Requirements 1.4**

### Property 8: Paragraph breakdown extraction preserves per-paragraph data

*For any* semantic report program entry with `paragraph_details`, each element in `diagnostics.paragraph_breakdown` SHALL have `paragraph_name`, `coverage_pct`, `matched`, `total`, `missing_operations`, and `is_valid` fields matching the corresponding source paragraph detail entry.

**Validates: Requirements 1.5**

### Property 9: Programs absent from conversion report have no diagnostics

*For any* File_Entry whose program stem does not appear in the Conversion_Report's `program_outcomes` or `compilation_report.programs`, the File_Entry SHALL NOT contain a `diagnostics` key.

**Validates: Requirements 1.8**

### Property 10: List truncation respects thresholds

*For any* compilation error list of length N, if N > 20 then `diagnostics.compilation_errors` SHALL have exactly 20 entries and `compilation_errors_truncated` SHALL be true; if N ≤ 20 then all entries SHALL be present and `compilation_errors_truncated` SHALL be false. The same rule applies to `paragraph_breakdown` with a threshold of 50.

**Validates: Requirements 6.3, 6.4**

### Property 11: Error source merge uses structured errors as primary

*For any* program where `compilation_report.programs.<PROGRAM>.errors` is non-empty, those structured errors SHALL appear in `diagnostics.compilation_errors`. *For any* program where the errors array is empty but `gate_e.test_result.output` contains parseable `[ERROR]` lines, those parsed errors SHALL appear in `diagnostics.compilation_errors`.

**Validates: Requirements 7.1, 7.2**

### Property 12: Maven continuation lines are appended to parent error

*For any* Maven output containing an `[ERROR]` line followed by `symbol:` and `location:` continuation lines, the parsed error's `message` field SHALL contain the original error text plus the symbol and location information.

**Validates: Requirements 7.3**

### Property 13: Paragraph coverage color classification

*For any* coverage percentage value, the paragraph row color class SHALL be green when coverage is 100%, yellow when coverage is between 50% (inclusive) and 100% (exclusive), and red when coverage is below 50%.

**Validates: Requirements 4.7**

## Error Handling

| Scenario | Handling |
|----------|----------|
| `conversion_report.json` missing or unparseable | Skip diagnostic enrichment entirely; log warning. Existing health card logic already handles this. |
| `semantic_equivalence_report.json` missing | Omit `semantic_gaps` and `paragraph_breakdown` from diagnostics; set both to null. |
| `testing_report.json` missing | Omit `test_summary` from diagnostics; set to null. Gate E status derived from compilation report only. |
| `gate_d` key missing from conversion report | Omit `healing_telemetry` from diagnostics; set to null. |
| Maven output contains no parseable `[ERROR]` lines | `compilation_errors` is an empty list. |
| Absolute Java path has no recognizable module directory | Return the full path as-is (no relativization). |
| Paragraph name reverse-mapping fails | Set `cobol_paragraph` to null on the error object. |
| File entry stem doesn't match any program (case mismatch) | Existing case-insensitive matching (`.upper()`) handles this. |
| JSON decode errors in any report file | Catch `json.JSONDecodeError`, log warning, treat as missing report. |
| `paragraph_details` is null or missing in semantic report | Set `paragraph_breakdown` to empty list. |

## Testing Strategy

### Property-Based Tests (Python — using `hypothesis`)

Each correctness property above maps to one property-based test with minimum 100 iterations. Tests target the pure extraction/parsing functions in `ConversionStatusService`:

- `_parse_maven_error_lines()` — Properties 1, 12
- `_relativize_java_path()` — Property 2
- Deduplication logic — Property 3
- `_java_method_to_paragraph()` / naming convention — Property 4
- `_build_diagnostics()` gate_failed logic — Property 5
- `_extract_healing_telemetry()` — Property 6
- `_extract_semantic_gaps()` — Property 7
- `_extract_paragraph_breakdown()` — Property 8
- Enrichment loop (no-match path) — Property 9
- Truncation logic — Property 10
- Error source merge — Property 11
- Coverage color classification (JS) — Property 13

Each test is tagged: `# Feature: conversion-diagnostic-drilldown, Property N: <title>`

### Unit Tests (Example-Based)

- Frontend rendering: verify `renderDiagnosticView` produces correct HTML structure for known diagnostic data (Requirements 4.1–4.6, 4.8)
- Accordion behavior: verify default expanded sections and toggle (Requirements 5.1–5.3)
- Edge cases: non-matching error lines produce null java_file (Requirement 2.3), no-match paragraph produces null cobol_paragraph (Requirement 3.3)

### Integration Tests

- End-to-end: enrich a real conversion_status.json with a real conversion_report.json, verify the API response includes diagnostics (Requirement 6.1)
- Performance: verify response time < 2s for 50-program project (Requirement 6.2)
