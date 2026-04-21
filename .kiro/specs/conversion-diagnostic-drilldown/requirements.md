# Requirements Document

## Introduction

The Conversion Status Dashboard currently shows a one-liner issue description (e.g. "Compilation failed after healing") when a file has status "Partial" or "Failed". Users have no way to drill into the root cause. This feature adds a rich per-file diagnostic drill-down view inside the existing file detail slide-out panel, surfacing gate failure details, compilation errors with Java-to-COBOL traceability, semantic gaps, healing telemetry, and per-paragraph conversion quality — all derived from data already present in conversion engine reports.

## Glossary

- **Dashboard**: The Conversion Status Dashboard served by the Analysis Engine at `/static/conversion-status.html`
- **Detail_Panel**: The existing slide-out panel (500px, right-anchored) that appears when a user clicks a file row in the file table
- **Diagnostic_View**: The new rich content rendered inside the Detail_Panel for files with conversion data
- **Conversion_Report**: The `conversion_report.json` artifact produced by the Conversion Engine containing per-program outcomes, gate telemetry, compilation status, and semantic equivalence data
- **Gate_D_Feedback**: The `gate_d_feedback.json` artifact containing error patterns and healing summary from Gate D
- **Semantic_Report**: The `semantic_equivalence_report.json` artifact containing per-paragraph statement matching and missing operations
- **Testing_Report**: The `testing_report.json` artifact containing Gate E test results and Maven output
- **Enrichment_Service**: The `ConversionStatusService.enrich_with_conversion_health_card()` method that merges conversion engine data into per-file entries
- **Artifacts_Endpoint**: The `GET /cobol/{project_id}/conversion-artifacts` API endpoint that returns all conversion JSON artifacts
- **File_Entry**: A dictionary in the `conversion_status.json` `files` array representing one uploaded file with its status, stages, and issue description
- **Paragraph_Detail**: An object in the Semantic_Report's `paragraph_details` array containing per-paragraph coverage, missing operations, and warnings
- **Gate_Stage**: An object in a File_Entry's `stages` array representing one pipeline gate with name, status, and optional detail/errors fields
- **Healing_Telemetry**: The `gate_d.result` object in the Conversion_Report containing iteration count, error families, oscillation events, and fix counts

## Requirements

### Requirement 1: Enrich File Entries with Diagnostic Data

**User Story:** As a developer reviewing conversion results, I want each file entry to carry structured diagnostic data from the conversion reports, so that the frontend can render a rich drill-down without additional API calls.

#### Acceptance Criteria

1. WHEN the Enrichment_Service processes a program with a matching entry in the Conversion_Report, THE Enrichment_Service SHALL add a `diagnostics` object to the corresponding File_Entry containing `gate_failed`, `compilation_errors`, `semantic_gaps`, `healing_telemetry`, and `paragraph_breakdown` fields.
2. WHEN the Conversion_Report contains compilation errors for a program under `compilation_report.programs.<PROGRAM>`, THE Enrichment_Service SHALL populate `diagnostics.compilation_errors` as a list of objects each containing `java_file` (relative path from module root), `line`, and `message` fields parsed from the compilation log or error entries.
3. WHEN the Conversion_Report contains `gate_d.result` data for the batch, THE Enrichment_Service SHALL populate `diagnostics.healing_telemetry` with `iterations_used`, `initial_error_count`, `final_error_count`, `oscillation_detected`, `error_families` (from the last iteration), and `manual_review_methods`.
4. WHEN the Semantic_Report contains a matching program entry, THE Enrichment_Service SHALL populate `diagnostics.semantic_gaps` with `overall_coverage_pct`, `missing_operations` (list of strings like "PARAGRAPH: OPERATION"), and `warning_count`.
5. WHEN the Semantic_Report contains `paragraph_details` for a program, THE Enrichment_Service SHALL populate `diagnostics.paragraph_breakdown` as a list of objects each containing `paragraph_name`, `coverage_pct`, `matched`, `total`, `missing_operations`, and `is_valid`.
6. WHEN a program's compilation status is "FAIL", THE Enrichment_Service SHALL set `diagnostics.gate_failed` to the name of the first failing gate (e.g. "Compilation (Gate D)").
7. WHEN the Testing_Report contains test failure data and Gate E was the failing gate, THE Enrichment_Service SHALL set `diagnostics.gate_failed` to "Testing (Gate E)" and include `diagnostics.test_summary` with `tests_run`, `failures`, `errors`, and `maven_output_snippet` (first 500 characters of the output).
8. WHEN no conversion data exists for a program (the program stem is absent from the Conversion_Report), THE Enrichment_Service SHALL omit the `diagnostics` key from that File_Entry.

### Requirement 2: Parse Compilation Errors from Maven Output

**User Story:** As a developer, I want compilation errors extracted with specific Java file paths and line numbers, so that I can locate the exact source of failures.

#### Acceptance Criteria

1. WHEN the Conversion_Report `gate_e.test_result.output` or compilation logs contain Maven `[ERROR]` lines matching the pattern `<file_path>:[<line>,<col>] <message>`, THE Enrichment_Service SHALL parse each into a structured object with `java_file`, `line`, `column`, and `message`.
2. WHEN a parsed `java_file` path is absolute, THE Enrichment_Service SHALL convert the path to a module-relative form by extracting the portion after the module directory name (e.g. `ORDVAL-module/src/main/java/...`).
3. IF a compilation error line does not match the expected pattern, THEN THE Enrichment_Service SHALL include the raw error line as `message` with `java_file` set to null and `line` set to null.
4. THE Enrichment_Service SHALL deduplicate compilation errors that appear in both `compilation_report.programs` and `gate_e.test_result.output`, retaining only one copy per unique (`java_file`, `line`, `message`) tuple.

### Requirement 3: Map Java Errors to COBOL Paragraphs

**User Story:** As a developer, I want to trace a Java compilation error back to the COBOL paragraph that produced the bad code, so that I can understand the root cause in the original source.

#### Acceptance Criteria

1. WHEN a compilation error references a Java service class file (matching pattern `*Service.java`), THE Enrichment_Service SHALL attempt to identify the originating COBOL paragraph by matching the Java method name from the error context against the Semantic_Report's `paragraph_details[].paragraph_name` entries using the naming convention (paragraph name → camelCase method name).
2. WHEN a COBOL paragraph match is found for a compilation error, THE Enrichment_Service SHALL add a `cobol_paragraph` field to the compilation error object containing the matched paragraph name.
3. IF no paragraph match can be determined for a compilation error, THEN THE Enrichment_Service SHALL set `cobol_paragraph` to null.

### Requirement 4: Render Diagnostic View in Detail Panel

**User Story:** As a developer, I want to see a rich diagnostic view when I click a failed or partial file in the file table, so that I can understand exactly what went wrong and where.

#### Acceptance Criteria

1. WHEN a user clicks a file row for a File_Entry that has a `diagnostics` object, THE Dashboard SHALL render the Diagnostic_View inside the Detail_Panel instead of the current minimal stage list and issue text.
2. THE Diagnostic_View SHALL display a "Gate Failure" section at the top showing which gate failed, styled with a red indicator for the failed gate and green indicators for passed gates.
3. WHEN `diagnostics.compilation_errors` contains entries, THE Diagnostic_View SHALL render a "Compilation Errors" section listing each error with the Java file path, line number, error message, and (when available) the originating COBOL paragraph name.
4. WHEN `diagnostics.semantic_gaps` contains data, THE Diagnostic_View SHALL render a "Semantic Gaps" section showing overall coverage percentage as a visual bar, the count of missing operations, and a list of the missing operations grouped by paragraph.
5. WHEN `diagnostics.healing_telemetry` contains data, THE Diagnostic_View SHALL render a "Healing Attempts" section showing iterations used, initial and final error counts, whether oscillation was detected, the dominant error families, and methods flagged for manual review.
6. WHEN `diagnostics.paragraph_breakdown` contains entries, THE Diagnostic_View SHALL render a "Paragraph Breakdown" section as a table with columns: Paragraph Name, Coverage %, Matched/Total, Status (valid/invalid), and Missing Operations.
7. WHEN `diagnostics.paragraph_breakdown` contains entries, THE Diagnostic_View SHALL color-code each paragraph row: green background for 100% coverage, yellow for 50-99%, and red for below 50%.
8. WHEN a File_Entry has no `diagnostics` object, THE Dashboard SHALL render the existing minimal detail view (stage list and issue text) unchanged.

### Requirement 5: Diagnostic View Sections are Collapsible

**User Story:** As a developer, I want to expand and collapse individual diagnostic sections, so that I can focus on the information relevant to my investigation.

#### Acceptance Criteria

1. THE Diagnostic_View SHALL render each section (Gate Failure, Compilation Errors, Semantic Gaps, Healing Attempts, Paragraph Breakdown) as a collapsible accordion with a clickable header.
2. WHEN the Diagnostic_View first opens, THE Dashboard SHALL expand the Gate Failure section and the section corresponding to the first failing gate by default, and collapse all other sections.
3. WHEN a user clicks a section header, THE Dashboard SHALL toggle that section between expanded and collapsed states.

### Requirement 6: Existing Conversion Status API Carries Diagnostic Data

**User Story:** As a frontend developer, I want the existing `/conversion-status` endpoint to include diagnostic data in file entries, so that no additional API call is needed to render the drill-down.

#### Acceptance Criteria

1. WHEN the `conversion_status.json` has been enriched by the Enrichment_Service, THE `/cobol/{project_id}/conversion-status` endpoint SHALL return File_Entry objects that include the `diagnostics` field where present.
2. THE `/cobol/{project_id}/conversion-status` endpoint SHALL return the response within 2 seconds for projects with up to 50 converted programs.
3. WHEN the `diagnostics.compilation_errors` list exceeds 20 entries for a single program, THE Enrichment_Service SHALL truncate the list to 20 entries and add a `compilation_errors_truncated` boolean field set to true.
4. WHEN the `diagnostics.paragraph_breakdown` list exceeds 50 entries for a single program, THE Enrichment_Service SHALL truncate the list to 50 entries and add a `paragraph_breakdown_truncated` boolean field set to true.

### Requirement 7: Compilation Error Log Parsing

**User Story:** As a developer, I want compilation errors parsed from the actual Maven output stored in the conversion report, so that I see real error details even when the `errors` array in the compilation report is empty.

#### Acceptance Criteria

1. WHEN the `compilation_report.programs.<PROGRAM>.errors` array is empty but `gate_e.test_result.output` contains `[ERROR]` lines with file paths and line numbers, THE Enrichment_Service SHALL parse errors from the Maven output text.
2. WHEN the `compilation_report.programs.<PROGRAM>.errors` array is non-empty, THE Enrichment_Service SHALL use those structured errors as the primary source and supplement with any additional errors found in the Maven output.
3. THE Enrichment_Service SHALL extract the error symbol name and location description from Maven error lines that include `symbol:` and `location:` continuation lines, appending them to the parent error's `message` field.
