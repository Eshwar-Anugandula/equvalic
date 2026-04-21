# Requirements Document

## Introduction

The Risk Assessment page is a dedicated dashboard within the COBOL-to-Java analysis engine that surfaces all metrics from the "Primitives → Derived metrics" pipeline. It is accessed from the Project DNA page via the existing "Risk Assessment" button and provides a comprehensive, visual breakdown of migration risk, code quality, complexity, dependency health, and modernization readiness for a COBOL project portfolio.

## Glossary

- **Risk_Assessment_Page**: The frontend HTML page served at `/static/risk-assessment.html` that displays all risk and derived metrics for a given project.
- **Risk_Assessment_API**: The backend FastAPI endpoint that aggregates and returns all risk assessment data for a given project.
- **Project_DNA_Service**: The existing backend service (`ProjectDnaService`) that computes hero metrics, business impact, risk mitigation, modernization readiness, migration roadmap, and complexity analysis.
- **Classification_Report**: The JSON artifact produced by `ClassificationReportGenerator` containing execution environment, data access, functional role, hybrid patterns, and programming model per program.
- **Dependency_Graph**: The JSON artifact produced by `CrossFileDependencyResolver` containing nodes, edges, circular dependencies, semantic validation results, copybook consistency, and CALL-LINKAGE matching.
- **Primitives**: Raw metrics extracted from the Intermediate Representation (IR) of each COBOL program, including LOC, paragraph count, SQL statement count, file I/O count, CICS command count, copybook dependency count, and call target count.
- **Derived_Metrics**: Metrics computed from Primitives, including complexity scores, dead code percentage, readiness scores, risk levels, migration effort estimates, and wave plan assignments.
- **Equivalic_Score**: A composite complexity score per program that factors in LOC, SQL density, CICS usage, dependency count, and control flow complexity to produce a t-shirt size (AUTOMATED, STANDARD, COMPLEX, CRITICAL_RISK).
- **Wave_Plan**: A 4-wave migration plan that assigns programs to waves based on their Equivalic_Score t-shirt size.
- **Session_ID**: The `X-Session-ID` header value stored in `localStorage` under the key `shiftscripts_session_id`, used for authenticating API requests.

## Requirements

### Requirement 1: Page Navigation and Loading

**User Story:** As an analyst, I want to navigate to the Risk Assessment page from the Project DNA page, so that I can view detailed risk metrics for my project.

#### Acceptance Criteria

1. WHEN the analyst clicks the "Risk Assessment" button on the Project DNA page, THE Risk_Assessment_Page SHALL load at the URL `/static/risk-assessment.html?project={projectId}`.
2. WHEN the Risk_Assessment_Page loads, THE Risk_Assessment_Page SHALL read the `project` query parameter from the URL and use it to fetch data from the Risk_Assessment_API.
3. WHEN the Risk_Assessment_Page loads, THE Risk_Assessment_Page SHALL display a loading indicator until all data has been fetched and rendered.
4. IF the `project` query parameter is missing, THEN THE Risk_Assessment_Page SHALL display an error message stating "No project ID provided".
5. IF the Session_ID is missing from localStorage, THEN THE Risk_Assessment_Page SHALL redirect the user to the login page with a redirect parameter back to the Risk_Assessment_Page.

### Requirement 2: Session Authentication

**User Story:** As a system administrator, I want the Risk Assessment page to enforce session authentication, so that only authenticated users can access risk data.

#### Acceptance Criteria

1. WHEN the Risk_Assessment_Page makes an API request, THE Risk_Assessment_Page SHALL include the `X-Session-ID` header with the value from localStorage key `shiftscripts_session_id`.
2. IF the Risk_Assessment_API returns HTTP status 401, THEN THE Risk_Assessment_Page SHALL remove the Session_ID from localStorage and redirect the user to the login page.

### Requirement 3: Risk Assessment API Endpoint

**User Story:** As a frontend developer, I want a single API endpoint that returns all risk assessment data, so that the Risk Assessment page can render all metrics from one request.

#### Acceptance Criteria

1. THE Risk_Assessment_API SHALL expose a GET endpoint at `/api/v1/cobol/{project_id}/risk-assessment`.
2. WHEN the Risk_Assessment_API receives a valid request, THE Risk_Assessment_API SHALL return a JSON response containing: risk_mitigation, modernization_readiness, migration_roadmap, complexity_analysis, classification_summary, dependency_health, and per_program_metrics.
3. IF the project_id does not exist, THEN THE Risk_Assessment_API SHALL return HTTP status 404 with an error message.
4. IF the session is invalid, THEN THE Risk_Assessment_API SHALL return HTTP status 401.

### Requirement 4: Risk Overview Section

**User Story:** As an analyst, I want to see a high-level risk overview at the top of the page, so that I can quickly assess the overall migration risk posture.

#### Acceptance Criteria

1. THE Risk_Assessment_Page SHALL display a modernization readiness quality score (0-100) as a prominent gauge or score card.
2. THE Risk_Assessment_Page SHALL display the risk level (LOW, MEDIUM, HIGH) with a corresponding color indicator (green, amber, red).
3. THE Risk_Assessment_Page SHALL display the readiness status (READY, NEEDS_PREPARATION, HIGH_RISK) as a labeled badge.
4. THE Risk_Assessment_Page SHALL display the dead code percentage as a metric card with the count of dead programs.
5. THE Risk_Assessment_Page SHALL display the missing dependencies count with a list of up to 10 missing dependency details.
6. THE Risk_Assessment_Page SHALL display the high complexity program count.
7. THE Risk_Assessment_Page SHALL display the CICS program count.
8. THE Risk_Assessment_Page SHALL display the empty files count.
9. THE Risk_Assessment_Page SHALL display the orphaned paragraphs count.

### Requirement 5: Complexity Distribution Visualization

**User Story:** As an analyst, I want to see how programs are distributed across complexity levels, so that I can understand the effort profile of the migration.

#### Acceptance Criteria

1. THE Risk_Assessment_Page SHALL display a chart showing the number of programs in each complexity level (LOW, MEDIUM, HIGH).
2. THE Risk_Assessment_Page SHALL display the overall complexity score (0-100) alongside the distribution chart.
3. WHEN the analyst views the complexity section, THE Risk_Assessment_Page SHALL display the Equivalic_Score wave plan statistics showing program count, total LOC, total effort in weeks, and automation percentage for each wave (wave_1 through wave_4).

### Requirement 6: Migration Roadmap Visualization

**User Story:** As a project manager, I want to see the migration roadmap with phased effort estimates, so that I can plan resources and timelines.

#### Acceptance Criteria

1. THE Risk_Assessment_Page SHALL display the 3-phase migration roadmap with phase name, duration in months, program count, effort percentage, risk level, and description for each phase.
2. THE Risk_Assessment_Page SHALL render the roadmap phases as a visual timeline or phased card layout.
3. THE Risk_Assessment_Page SHALL color-code each phase by its risk level (LOW=green, MEDIUM=amber, HIGH=red).

### Requirement 7: Classification Summary Section

**User Story:** As an analyst, I want to see the classification breakdown of all programs, so that I can understand the execution environments, data access patterns, and functional roles across the portfolio.

#### Acceptance Criteria

1. THE Risk_Assessment_Page SHALL display a chart showing the distribution of programs by execution environment (BATCH, ONLINE_CICS, IMS, DB2, VSAM, and other environments).
2. THE Risk_Assessment_Page SHALL display a chart showing the distribution of programs by data access pattern (SQL_HEAVY, FILE_IO, VSAM, MIXED, NONE).
3. THE Risk_Assessment_Page SHALL display a chart showing the distribution of programs by functional role (Main Program, Subprogram, Utility, and other roles).
4. THE Risk_Assessment_Page SHALL display hybrid pattern counts (CICS-DB2, Batch-VSAM, and other hybrid combinations) when hybrid patterns exist.
5. THE Risk_Assessment_Page SHALL display the programming model distribution (Structured vs Legacy) when programming model data is available.

### Requirement 8: Dependency Health Section

**User Story:** As an analyst, I want to see the health of the dependency graph, so that I can identify structural risks like circular dependencies and missing references.

#### Acceptance Criteria

1. THE Risk_Assessment_Page SHALL display the total number of nodes and edges in the dependency graph.
2. THE Risk_Assessment_Page SHALL display the count of circular dependencies and list the programs involved in each cycle.
3. THE Risk_Assessment_Page SHALL display semantic validation results including copybook consistency issues and CALL-LINKAGE mismatches.
4. IF circular dependencies exist, THEN THE Risk_Assessment_Page SHALL highlight the circular dependency section with a warning indicator.

### Requirement 9: Per-Program Metrics Table

**User Story:** As an analyst, I want to see a detailed table of per-program metrics, so that I can drill into individual program risk factors.

#### Acceptance Criteria

1. THE Risk_Assessment_Page SHALL display a sortable table listing each program with columns: program name, LOC, complexity level, execution environment, data access pattern, SQL statement count, file operation count, and dependency count.
2. WHEN the analyst clicks a column header, THE Risk_Assessment_Page SHALL sort the table by that column in ascending or descending order.
3. THE Risk_Assessment_Page SHALL color-code the complexity level column cells (LOW=green, MEDIUM=amber, HIGH=red).
4. WHEN the program list exceeds 20 entries, THE Risk_Assessment_Page SHALL paginate the table or provide a scrollable container with a fixed header.

### Requirement 10: Wave Plan Detail Section

**User Story:** As a project manager, I want to see which programs are assigned to each migration wave, so that I can plan conversion sprints.

#### Acceptance Criteria

1. THE Risk_Assessment_Page SHALL display a section for each wave (Wave 1: Automated, Wave 2: Standard, Wave 3: Complex, Wave 4: Critical Risk) showing the list of programs assigned to that wave.
2. THE Risk_Assessment_Page SHALL display for each program in a wave: program name, Equivalic_Score, t-shirt size, LOC, execution environment, conversion risk level, and estimated effort in weeks.
3. THE Risk_Assessment_Page SHALL display wave-level summary statistics: total program count, total LOC, total effort in weeks, and automation percentage.
4. THE Risk_Assessment_Page SHALL display the recommended conversion sequence from the wave plan analysis.

### Requirement 11: Responsive Layout and Consistent Styling

**User Story:** As an analyst, I want the Risk Assessment page to match the visual style of the Project DNA page, so that the experience feels cohesive across the application.

#### Acceptance Criteria

1. THE Risk_Assessment_Page SHALL use the same CSS framework and design tokens as the Project DNA page (referencing `styles.css` and a dedicated `risk-assessment.css`).
2. THE Risk_Assessment_Page SHALL include the same navigation bar as the Project DNA page with a link back to Project DNA marked as active context.
3. THE Risk_Assessment_Page SHALL render all sections in a readable layout on viewport widths from 1024px to 1920px.
4. THE Risk_Assessment_Page SHALL use Chart.js for all chart visualizations to maintain consistency with the Project DNA page.

### Requirement 12: Error Handling and Empty States

**User Story:** As an analyst, I want clear feedback when data is unavailable or an error occurs, so that I understand what happened and what to do next.

#### Acceptance Criteria

1. IF the Risk_Assessment_API returns an error response, THEN THE Risk_Assessment_Page SHALL display an error message with the error detail from the API response.
2. IF a specific data section (classification_summary, dependency_health, or complexity_analysis) is empty or missing from the API response, THEN THE Risk_Assessment_Page SHALL display a placeholder message "No data available" in that section instead of leaving it blank.
3. IF the network request fails, THEN THE Risk_Assessment_Page SHALL display a connection error message and provide a retry option.
