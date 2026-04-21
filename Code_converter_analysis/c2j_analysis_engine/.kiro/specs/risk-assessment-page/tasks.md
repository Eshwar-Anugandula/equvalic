# Tasks: Risk Assessment Page

## Task 1: Create RiskAssessmentService backend service

- [x] Create `backend_engine_cbl_java/services/risk_assessment_service.py` with `RiskAssessmentService` class
- [x] Implement `__init__` that instantiates `ProjectDnaService` and logger
- [x] Implement `generate_risk_assessment(project_id, project_dir, raw_project_name)` as the main entry point that orchestrates all sub-methods and returns the full response dict with keys: `success`, `project_id`, `project_name`, `generated_at`, `risk_mitigation`, `modernization_readiness`, `migration_roadmap`, `complexity_analysis`, `classification_summary`, `dependency_health`, `per_program_metrics`
- [x] Implement `_get_risk_mitigation(programs, dep_graph)` delegating to `dna_service._calculate_risk_mitigation`
- [x] Implement `_get_modernization_readiness(programs, dep_graph)` delegating to `dna_service._calculate_modernization_readiness`
- [x] Implement `_get_migration_roadmap(programs)` delegating to `dna_service._generate_migration_roadmap`
- [x] Implement `_get_complexity_analysis(programs)` delegating to `dna_service._analyze_program_complexity`
- [x] Implement `_get_classification_summary(project_dir)` that reads `classification_report.json` from disk and extracts `execution_environment`, `data_access`, `functional_role`, `hybrid_patterns`, `programming_model` distributions with `total_programs` count
- [x] Implement `_get_dependency_health(project_dir)` that reads `project_dependency_graph.json` from disk and extracts `node_count`, `edge_count`, `circular_dependencies` list, and `semantic_validation` (copybook_consistency, call_linkage_matching, errors, warnings)
- [x] Implement `_build_per_program_metrics(programs)` that iterates the programs list and flattens each program's `complexity_metrics.equivalic` sub-fields (`equivalic_score`, `tshirt_size`, `conversion_risk.risk_level`, `estimated_effort.adjusted_person_weeks`) to top-level keys alongside `program_name`, `lines_of_code`, `complexity`, `execution_environment`, `data_access_pattern`, `sql_statement_count`, `file_operation_count`, `dependency_count`
- [x] Wrap `generate_risk_assessment` in try/except returning `{"success": false, "error": "<message>"}` on failure; individual sub-sections that fail return empty dicts for partial data rendering

**Requirements addressed:** Req 3 (API data aggregation), Req 4-10 (data for each section)

## Task 2: Add risk-assessment API route to cobol_conversion_modular.py

- [x] Add `get_risk_assessment` route handler at `@router.get("/{project_id}/risk-assessment")` in `backend_engine_cbl_java/api/routers/cobol_conversion_modular.py`
- [x] Follow the same pattern as `get_project_dna`: check `projects_db`, get `project_dir` and `raw_project_name`, instantiate `RiskAssessmentService`, call `generate_risk_assessment`, raise `HTTPException(404)` if not successful
- [x] Return HTTP 404 with `"Project not found"` if `project_id` not in `projects_db`
- [x] Return HTTP 404 with service error message if `result.get("success")` is false

**Requirements addressed:** Req 3 (API endpoint)

## Task 3: Create risk-assessment.html page structure

- [x] Create `Frontend2/risk-assessment.html` with the same `<!DOCTYPE html>` structure, meta tags, and CSS includes as `project-dna.html`
- [x] Include the same navigation bar as `project-dna.html` with "Risk Assessment" as the active link
- [x] Add `<div id="loading-indicator">` for the loading state
- [x] Add `<div id="error-container">` (hidden by default) for error messages with a retry button
- [x] Add `<section id="risk-overview">` with placeholder elements for: quality score gauge, risk level badge, readiness status badge, and 6 metric cards (dead code %, missing dependencies, high complexity count, CICS programs, empty files, orphaned paragraphs)
- [x] Add `<section id="complexity-dist">` with a `<canvas>` for the Chart.js bar chart and a table placeholder for wave statistics
- [x] Add `<section id="migration-roadmap">` with 3 phase card containers
- [x] Add `<section id="classification">` with 3 `<canvas>` elements for pie charts (execution environment, data access, functional role) and containers for hybrid patterns and programming model tables
- [x] Add `<section id="dependency-health">` with stat card placeholders and a circular dependencies list container
- [x] Add `<section id="program-table">` with a `<table>` element with sortable column headers (program name, LOC, complexity, execution env, data access, SQL count, file ops, dependency count) and pagination controls (prev/next)
- [x] Add `<section id="wave-plan">` with 4 collapsible/accordion wave panels (Wave 1-4)
- [x] Include `<script src="https://cdn.jsdelivr.net/npm/chart.js"></script>`, `<script src="risk-assessment.js"></script>`, and `<link rel="stylesheet" href="risk-assessment.css">`

**Requirements addressed:** Req 1 (page structure), Req 4-10 (section containers), Req 11 (consistent styling)

## Task 4: Create risk-assessment.css stylesheet

- [x] Create `Frontend2/risk-assessment.css` extending the same design tokens and patterns from `project-dna.css` and `styles.css`
- [x] Style the risk overview section: quality score gauge (circular or large number display), risk level badge with color variants (`.risk-low` green, `.risk-medium` amber, `.risk-high` red), readiness status badge, metric cards grid
- [x] Style the complexity distribution section: chart container sizing, wave statistics table
- [x] Style the migration roadmap section: phase cards with left border color-coding by risk level, card layout
- [x] Style the classification section: pie chart containers in a responsive grid, hybrid/model tables
- [x] Style the dependency health section: stat cards, circular dependency warning highlight (`.warning-highlight`)
- [x] Style the program table section: sortable header indicators (▲/▼), complexity cell color-coding (`.complexity-low` green, `.complexity-medium` amber, `.complexity-high` red), pagination controls, scrollable container with fixed header for 20+ rows
- [x] Style the wave plan section: accordion panels with expand/collapse, wave summary stats bar
- [x] Style error and loading states: loading spinner, error container with retry button, "No data available" placeholder
- [x] Ensure readable layout on viewport widths from 1024px to 1920px using appropriate media queries or fluid grid

**Requirements addressed:** Req 11 (responsive layout, consistent styling), Req 4.2/6.3/9.3 (color coding)

## Task 5: Create risk-assessment.js — core loading, auth, and error handling

- [x] Create `Frontend2/risk-assessment.js` with `getSessionHeaders()` returning `{'X-Session-ID': localStorage.getItem('shiftscripts_session_id')}`
- [x] Implement `loadRiskAssessment()` that: reads `project` query param from URL, validates it exists (show "No project ID provided" error if missing), checks session ID in localStorage (redirect to `/?redirect=...` if missing), fetches `GET /api/v1/cobol/${projectId}/risk-assessment` with session headers, shows loading indicator during fetch, dispatches response data to all `populate*` functions on success
- [x] Handle HTTP 401: remove session from localStorage, redirect to login page
- [x] Handle HTTP 404: display error detail from response in `#error-container`
- [x] Handle network failure (fetch catch): display "Connection error" message with retry button that re-calls `loadRiskAssessment()`
- [x] Add `DOMContentLoaded` event listener that calls `loadRiskAssessment()`
- [x] Implement shared `getRiskColor(level)` helper returning green/amber/red for LOW/MEDIUM/HIGH
- [x] Implement shared `createPieChart(canvasId, labels, data, colors)` and `createBarChart(canvasId, labels, data, colors)` using Chart.js, matching the patterns from `project-dna.js`

**Requirements addressed:** Req 1 (navigation/loading), Req 2 (session auth), Req 12 (error handling)

## Task 6: Implement populateRiskOverview() in risk-assessment.js

- [x] Implement `populateRiskOverview(data)` that receives `risk_mitigation` and `modernization_readiness` from the API response
- [x] Render the quality score (0-100) as a prominent score card or gauge element
- [x] Render the risk level (LOW/MEDIUM/HIGH) with color indicator using `getRiskColor()`
- [x] Render the readiness status (READY/NEEDS_PREPARATION/HIGH_RISK) as a labeled badge
- [x] Render dead code percentage as a metric card with the count of dead programs
- [x] Render missing dependencies count with a list of up to 10 missing dependency details (name + referenced_by)
- [x] Render high complexity program count, CICS program count, empty files count, and orphaned paragraphs count as metric cards
- [x] If `risk_mitigation` or `modernization_readiness` is null/empty, show "No data available" placeholder

**Requirements addressed:** Req 4 (risk overview section)

## Task 7: Implement populateComplexityDistribution() and populateWavePlan() in risk-assessment.js

- [x] Implement `populateComplexityDistribution(data)` that receives `complexity_analysis` from the API response
- [x] Render a Chart.js bar chart showing program count per complexity level (LOW, MEDIUM, HIGH) derived from wave plan data (wave_1=LOW, wave_2=MEDIUM, wave_3+4=HIGH)
- [x] Display the overall complexity score alongside the chart
- [x] Render wave statistics table with columns: wave name, program count, total LOC, total effort weeks, automation percentage for each wave (wave_1 through wave_4)
- [x] Implement `populateWavePlan(data)` that renders 4 collapsible accordion panels (Wave 1: Automated, Wave 2: Standard, Wave 3: Complex, Wave 4: Critical Risk)
- [x] Each wave panel lists its programs with: program name, Equivalic score, t-shirt size, LOC, execution environment, conversion risk, estimated effort weeks
- [x] Each wave panel header shows summary stats: total program count, total LOC, total effort weeks, automation %
- [x] Display the recommended conversion sequence from `complexity_analysis.recommended_sequence`
- [x] If `complexity_analysis` is null/empty, show "No data available" placeholder in both sections

**Requirements addressed:** Req 5 (complexity distribution), Req 10 (wave plan details)

## Task 8: Implement populateMigrationRoadmap() in risk-assessment.js

- [x] Implement `populateMigrationRoadmap(data)` that receives `migration_roadmap` from the API response
- [x] Render 3 phase cards (phase1, phase2, phase3) each showing: phase name, duration in months, program count, effort percentage, risk level, and description
- [x] Color-code each phase card's left border or header by risk level using `getRiskColor()` (LOW=green, MEDIUM=amber, HIGH=red)
- [x] Layout as a visual timeline or horizontal phased card row
- [x] If `migration_roadmap` is null/empty, show "No data available" placeholder

**Requirements addressed:** Req 6 (migration roadmap visualization)

## Task 9: Implement populateClassificationSummary() in risk-assessment.js

- [x] Implement `populateClassificationSummary(data)` that receives `classification_summary` from the API response
- [x] Render a Chart.js pie chart for execution environment distribution (BATCH, ONLINE_CICS, IMS, DB2, VSAM, etc.)
- [x] Render a Chart.js pie chart for data access pattern distribution (SQL_HEAVY, FILE_IO, VSAM, MIXED, NONE)
- [x] Render a Chart.js pie chart for functional role distribution (Main Program, Subprogram, Utility, etc.)
- [x] Conditionally render hybrid pattern counts table only if `hybrid_patterns` is non-empty
- [x] Conditionally render programming model distribution (Structured vs Legacy) only if `programming_model` is non-empty
- [x] If `classification_summary` is null/empty, show "No data available" placeholder

**Requirements addressed:** Req 7 (classification summary section)

## Task 10: Implement populateDependencyHealth() in risk-assessment.js

- [x] Implement `populateDependencyHealth(data)` that receives `dependency_health` from the API response
- [x] Render stat cards for total node count and edge count
- [x] Render the count of circular dependencies and list the programs involved in each cycle
- [x] If circular dependencies exist, add a `.warning-highlight` class to the circular dependency section
- [x] Render semantic validation results: copybook consistency status/counts and CALL-LINKAGE matching (matched/unmatched counts)
- [x] If `dependency_health` is null/empty, show "No data available" placeholder

**Requirements addressed:** Req 8 (dependency health section)

## Task 11: Implement populateProgramTable() with sorting and pagination in risk-assessment.js

- [x] Implement `populateProgramTable(data)` that receives `per_program_metrics` array from the API response
- [x] Render a table with columns: program name, LOC, complexity level, execution environment, data access pattern, SQL statement count, file operation count, dependency count
- [x] Color-code the complexity level cells: LOW=green (`.complexity-low`), MEDIUM=amber (`.complexity-medium`), HIGH=red (`.complexity-high`)
- [x] Implement `sortTable(column, direction)` that sorts the table rows by the clicked column header, toggling between ascending and descending order, with visual sort indicators (▲/▼)
- [x] Implement pagination: show 20 rows per page with prev/next controls, update page indicator (e.g., "Page 1 of 5"), disable prev on first page and next on last page
- [x] Store the full `per_program_metrics` array in a module-level variable so sorting and pagination operate on the same dataset
- [x] If `per_program_metrics` is null/empty, show "No data available" placeholder

**Requirements addressed:** Req 9 (per-program metrics table)
