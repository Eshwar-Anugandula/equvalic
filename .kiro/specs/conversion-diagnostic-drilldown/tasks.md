# Implementation Plan: Conversion Diagnostic Drilldown

## Overview

Enrich the Conversion Status Dashboard's file detail panel with a rich diagnostic drill-down view. Backend enrichment adds a `diagnostics` object to each file entry (compilation errors, semantic gaps, healing telemetry, paragraph breakdown, gate failure, test summary). Frontend renders collapsible accordion sections inside the existing detail panel. No new API endpoints — data flows through the existing `/conversion-status` response.

## Tasks

- [x] 1. Implement Maven error line parser and path relativizer
  - [x] 1.1 Add `_parse_maven_error_lines(output_text)` to `ConversionStatusService`
    - Regex-parse `[ERROR] /path/File.java:[line,col] message` lines from Maven output
    - Capture `symbol:` and `location:` continuation lines, append to parent error's `message`
    - Non-matching `[ERROR]` lines produce `{"java_file": null, "line": null, "message": "<raw line>"}`
    - _Requirements: 2.1, 2.3, 7.3_
  - [x] 1.2 Add `_relativize_java_path(abs_path)` to `ConversionStatusService`
    - Convert absolute Java file paths to module-relative form (extract portion after module directory name)
    - If no recognizable module directory, return path as-is
    - _Requirements: 2.2_
  - [x] 1.3 Add `_parse_compilation_errors(comp_programs, stem, gate_e_output)` to `ConversionStatusService`
    - Use structured errors from `compilation_report.programs.<PROGRAM>.errors` as primary source
    - When errors array is empty, parse from Maven output via `_parse_maven_error_lines`
    - When errors array is non-empty, supplement with additional errors from Maven output
    - Deduplicate by `(java_file, line, message)` tuple
    - Truncate to 20 entries, set `compilation_errors_truncated` flag
    - _Requirements: 2.1, 2.4, 7.1, 7.2, 7.3, 6.3_
  - [ ]* 1.4 Write property test: Maven error line parsing round-trip
    - **Property 1: Compilation error parsing round-trip**
    - **Validates: Requirements 2.1**
  - [ ]* 1.5 Write property test: Absolute path relativization
    - **Property 2: Absolute path relativization preserves module structure**
    - **Validates: Requirements 2.2**
  - [ ]* 1.6 Write property test: Compilation error deduplication
    - **Property 3: Compilation error deduplication**
    - **Validates: Requirements 2.4**
  - [ ]* 1.7 Write property test: Maven continuation lines
    - **Property 12: Maven continuation lines are appended to parent error**
    - **Validates: Requirements 7.3**
  - [ ]* 1.8 Write property test: Error source merge
    - **Property 11: Error source merge uses structured errors as primary**
    - **Validates: Requirements 7.1, 7.2**

- [x] 2. Implement Java-to-COBOL paragraph mapping
  - [x] 2.1 Add `_java_method_to_paragraph(method_name, paragraph_details)` to `ConversionStatusService`
    - Implement forward mapping: strip numeric prefix from paragraph name, camelCase remaining parts
    - Compare against method name to find matching paragraph
    - Handle reserved word avoidance (e.g. `finalize` → `doFinalize`)
    - _Requirements: 3.1_
  - [x] 2.2 Add `_map_error_to_cobol_paragraph(error, sem_program)` to `ConversionStatusService`
    - For errors referencing `*Service.java`, extract method name from error context
    - Call `_java_method_to_paragraph` to find matching COBOL paragraph
    - Set `cobol_paragraph` to matched name or null if no match
    - _Requirements: 3.1, 3.2, 3.3_
  - [ ]* 2.3 Write property test: COBOL paragraph ↔ Java method round-trip
    - **Property 4: COBOL paragraph ↔ Java method name round-trip**
    - **Validates: Requirements 3.1, 3.2**

- [ ] 3. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 4. Implement diagnostic data extractors
  - [x] 4.1 Add `_extract_healing_telemetry(gate_d)` to `ConversionStatusService`
    - Extract `iterations_used`, `initial_error_count`, `final_error_count`, `oscillation_detected`, `manual_review_methods`
    - Extract `error_families` from the last iteration's telemetry
    - Return null if `gate_d` key is missing
    - _Requirements: 1.3_
  - [x] 4.2 Add `_extract_semantic_gaps(sem_program)` to `ConversionStatusService`
    - Extract `overall_coverage_pct`, `missing_operations` (as "PARAGRAPH: OPERATION" strings), `warning_count`
    - Return null if semantic report is missing for program
    - _Requirements: 1.4_
  - [x] 4.3 Add `_extract_paragraph_breakdown(sem_program)` to `ConversionStatusService`
    - Extract per-paragraph list with `paragraph_name`, `coverage_pct`, `matched`, `total`, `missing_operations`, `is_valid`
    - Truncate to 50 entries, set `paragraph_breakdown_truncated` flag
    - Return empty list if `paragraph_details` is null/missing
    - _Requirements: 1.5, 6.4_
  - [x] 4.4 Add `_extract_test_summary(test_report)` to `ConversionStatusService`
    - Extract `tests_run`, `failures`, `errors`, `maven_output_snippet` (first 500 chars)
    - Return null if testing report is missing
    - _Requirements: 1.7_
  - [ ]* 4.5 Write property test: Healing telemetry extraction
    - **Property 6: Healing telemetry extraction preserves all fields**
    - **Validates: Requirements 1.3**
  - [ ]* 4.6 Write property test: Semantic gaps extraction
    - **Property 7: Semantic gaps extraction preserves coverage data**
    - **Validates: Requirements 1.4**
  - [ ]* 4.7 Write property test: Paragraph breakdown extraction
    - **Property 8: Paragraph breakdown extraction preserves per-paragraph data**
    - **Validates: Requirements 1.5**
  - [ ]* 4.8 Write property test: List truncation
    - **Property 10: List truncation respects thresholds**
    - **Validates: Requirements 6.3, 6.4**

- [x] 5. Implement `_build_diagnostics` orchestrator and enrich file entries
  - [x] 5.1 Add `_build_diagnostics(stem, report, sem_report, test_report)` to `ConversionStatusService`
    - Orchestrate all extractors: gate_failed assignment, compilation errors, COBOL mapping, semantic gaps, healing telemetry, paragraph breakdown, test summary
    - Set `gate_failed` to "Compilation (Gate D)" when compilation fails, "Testing (Gate E)" when compilation passes but tests fail, null otherwise
    - Omit diagnostics entirely when program stem is absent from conversion report
    - _Requirements: 1.1, 1.6, 1.7, 1.8_
  - [x] 5.2 Extend `enrich_with_conversion_health_card()` to call `_build_diagnostics` per file entry
    - In the existing file entry loop, call `_build_diagnostics` for each matching program
    - Add the returned `diagnostics` object to the file entry
    - Skip files with no matching program in conversion report (no diagnostics key added)
    - _Requirements: 1.1, 1.8, 6.1_
  - [ ]* 5.3 Write property test: Gate failure assignment
    - **Property 5: Gate failure assignment correctness**
    - **Validates: Requirements 1.6, 1.7**
  - [ ]* 5.4 Write property test: Programs absent from conversion report
    - **Property 9: Programs absent from conversion report have no diagnostics**
    - **Validates: Requirements 1.8**

- [ ] 6. Checkpoint - Ensure backend tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 7. Implement frontend diagnostic view renderer
  - [x] 7.1 Add CSS styles for diagnostic accordion and sections to `conversion-status.html`
    - Add `.accordion-section`, `.accordion-header`, `.accordion-body` styles with slide animation
    - Add `.coverage-bar` for semantic coverage visual bar
    - Add `.paragraph-row.green`, `.paragraph-row.yellow`, `.paragraph-row.red` color-coded rows
    - Add `.error-card` for compilation error display and `.cobol-trace` badge
    - _Requirements: 4.2, 4.3, 4.4, 4.5, 4.6, 4.7_
  - [x] 7.2 Add `createAccordionSection(title, content, expanded)` and `toggleAccordion(header)` to `conversion-status.js`
    - Generic collapsible section builder with clickable header and chevron indicator
    - Toggle handler for expand/collapse states
    - _Requirements: 5.1, 5.3_
  - [x] 7.3 Add `renderGateFailureSection(diagnostics, stages)` to `conversion-status.js`
    - Render gate pipeline with red indicator for failed gate, green for passed gates
    - _Requirements: 4.2_
  - [x] 7.4 Add `renderCompilationErrorsSection(errors, truncated)` to `conversion-status.js`
    - Render error list with Java file path, line number, message, and COBOL paragraph trace badge
    - Show truncation notice when `compilation_errors_truncated` is true
    - _Requirements: 4.3_
  - [x] 7.5 Add `renderSemanticGapsSection(gaps)` to `conversion-status.js`
    - Render overall coverage as visual bar, missing operations count, operations grouped by paragraph
    - _Requirements: 4.4_
  - [x] 7.6 Add `renderHealingSection(telemetry)` to `conversion-status.js`
    - Render iterations used, initial/final error counts, oscillation flag, error families, manual review methods
    - _Requirements: 4.5_
  - [x] 7.7 Add `renderParagraphBreakdownSection(paragraphs, truncated)` to `conversion-status.js`
    - Render color-coded table: green (100%), yellow (50-99%), red (<50%)
    - Columns: Paragraph Name, Coverage %, Matched/Total, Status, Missing Operations
    - Show truncation notice when `paragraph_breakdown_truncated` is true
    - _Requirements: 4.6, 4.7_

- [x] 8. Wire diagnostic view into existing detail panel
  - [x] 8.1 Add `renderDiagnosticView(file)` entry point to `conversion-status.js`
    - Build all diagnostic sections as collapsible accordions
    - Auto-expand Gate Failure section and the section corresponding to the first failing gate
    - Collapse all other sections by default
    - _Requirements: 5.1, 5.2_
  - [x] 8.2 Modify `showFileDetail(file)` in `conversion-status.js`
    - Check for `file.diagnostics` presence
    - If present, call `renderDiagnosticView(file)` instead of `buildCOBOLDetail(file)`
    - If absent, render existing minimal detail view unchanged
    - _Requirements: 4.1, 4.8_
  - [ ]* 8.3 Write property test: Paragraph coverage color classification
    - **Property 13: Paragraph coverage color classification**
    - **Validates: Requirements 4.7**

- [ ] 9. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Backend changes are in `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/services/conversion_status_service.py`
- Frontend changes are in `Code_converter_analysis/c2j_analysis_engine/Frontend2/conversion-status.js` and `conversion-status.html`
- Property-based tests use `hypothesis` (Python) and go in `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/tests/`
- Property 13 (color classification) is a JS-side property; can be tested with a simple unit test or manually
- No new API endpoints needed — diagnostics flow through existing `/conversion-status` response
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
