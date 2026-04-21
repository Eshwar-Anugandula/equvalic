# Design Document: Risk Assessment Page

## Overview

The Risk Assessment page is a dedicated dashboard that surfaces the full **Primitives → Derived Metrics → Business Scores** pipeline from the existing COBOL analysis engine. It reuses the four core modules (`complexity_primitives`, `complexity_analyzer`, `equivalic_complexity_score`, `equivalic_validation_framework`) and the `ProjectDnaService` to aggregate risk, complexity, classification, dependency health, and wave plan data into a single API response rendered by a vanilla HTML/CSS/JS frontend.

The page is accessed from the Project DNA page via the "Risk Assessment" button and follows the same session-authenticated, Chart.js-based frontend patterns already established.

### Data Flow

```mermaid
graph TD
    subgraph "Extraction Layer"
        IR[IR.json per program] --> CP[ComplexityPrimitives.extract]
        SRC[Source Code] --> CP
        CP --> PR[PrimitiveResult]
    end

    subgraph "Derived Metrics Layer"
        PR --> CA[ComplexityAnalyzer.calculate_all_metrics]
        CA --> CC[Cyclomatic Complexity]
        CA --> HV[Halstead Volume]
        CA --> HS[Heuristic Score]
        CA --> MI[Maintainability Index]
    end

    subgraph "Business Scoring Layer"
        CC --> EQ[EquivicComplexityScore.calculate_equivalic_score]
        HV --> EQ
        HS --> EQ
        MI --> EQ
        PR --> EQ
        EQ --> ES[Equivalic Score 0-100]
        EQ --> TS[T-Shirt Size]
        EQ --> CR[Conversion Risk]
        EQ --> EE[Effort Estimate]
    end

    subgraph "Aggregation Layer"
        ES --> RAS[RiskAssessmentService]
        TS --> RAS
        CR --> RAS
        EE --> RAS
        PDS[ProjectDnaService] --> RAS
        CLR[ClassificationReport] --> RAS
        DEP[DependencyGraph] --> RAS
    end

    subgraph "API Layer"
        RAS --> API["GET /api/v1/cobol/{project_id}/risk-assessment"]
    end

    subgraph "Frontend Layer"
        API --> JS[risk-assessment.js]
        JS --> HTML[risk-assessment.html]
        JS --> CJS[Chart.js Charts]
    end
```

## Architecture

### Backend

A new `RiskAssessmentService` class delegates to `ProjectDnaService` for the heavy lifting (it already computes risk_mitigation, modernization_readiness, migration_roadmap, and complexity_analysis with wave plans). The new service adds:

1. Classification summary extraction from the on-disk `classification_report.json`
2. Dependency health extraction from the on-disk `project_dependency_graph.json`
3. Per-program metrics enrichment with full Equivalic sub-dict (score, t-shirt, risk, effort)

A new route handler `get_risk_assessment` is added to `cobol_conversion_modular.py` following the exact same pattern as `get_project_dna`.

### Frontend

Three new files following the Project DNA conventions:

| File | Purpose |
|------|---------|
| `Frontend2/risk-assessment.html` | Page structure with nav bar, sections for each requirement |
| `Frontend2/risk-assessment.js` | Fetch, populate, Chart.js rendering, table sorting, pagination |
| `Frontend2/risk-assessment.css` | Section-specific styles extending `styles.css` |

### Module Reuse Map

| Existing Module | What It Provides to Risk Assessment |
|----------------|--------------------------------------|
| `ComplexityPrimitives` | Raw metrics already stored in IR metadata at analysis time |
| `ComplexityAnalyzer` | Derived metrics already stored in IR `metadata.complexity` |
| `EquivicComplexityScore` | Business scores already in `complexity_metrics.equivalic` per program |
| `EquivicValidationFramework` | Correlation export for future tuning (not surfaced in UI) |
| `ProjectDnaService` | `_calculate_risk_mitigation`, `_calculate_modernization_readiness`, `_generate_migration_roadmap`, `_analyze_program_complexity`, `_extract_programs_from_classification` |
| `ClassificationReportGenerator` | On-disk `classification_report.json` with environment/access/role distributions |
| `CrossFileDependencyResolver` | On-disk `project_dependency_graph.json` with nodes, edges, circular deps, semantic validation |

## Components and Interfaces

### RiskAssessmentService

```python
class RiskAssessmentService:
    """Aggregates risk assessment data by delegating to ProjectDnaService
    and enriching with classification and dependency health."""

    def __init__(self):
        self.dna_service = ProjectDnaService()
        self.logger = logging.getLogger(__name__)

    def generate_risk_assessment(
        self,
        project_id: str,
        project_dir: Path,
        raw_project_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Returns:
            {
                "success": bool,
                "project_id": str,
                "project_name": str,
                "generated_at": str,
                "risk_mitigation": {...},
                "modernization_readiness": {...},
                "migration_roadmap": {...},
                "complexity_analysis": {...},
                "classification_summary": {...},
                "dependency_health": {...},
                "per_program_metrics": [...]
            }
        """
```

Key methods:

| Method | Delegates To | Returns |
|--------|-------------|---------|
| `_get_risk_mitigation(programs, dep_graph)` | `dna_service._calculate_risk_mitigation` | dead_code_pct, dead_programs, missing_dependencies, etc. |
| `_get_modernization_readiness(programs, dep_graph)` | `dna_service._calculate_modernization_readiness` | quality_score, risk_level, readiness_status |
| `_get_migration_roadmap(programs)` | `dna_service._generate_migration_roadmap` | 3-phase roadmap dict |
| `_get_complexity_analysis(programs)` | `dna_service._analyze_program_complexity` | wave_plan, wave_statistics, recommended_sequence |
| `_get_classification_summary(project_dir)` | Reads `classification_report.json` | execution_environment, data_access, functional_role, hybrid, programming_model distributions |
| `_get_dependency_health(project_dir)` | Reads `project_dependency_graph.json` | node_count, edge_count, circular_dependencies, semantic_validation |
| `_build_per_program_metrics(programs)` | Iterates programs list | Flat list with Equivalic sub-fields promoted to top level |

### API Endpoint

```python
@router.get("/{project_id}/risk-assessment")
async def get_risk_assessment(project_id: str):
    """Get Risk Assessment dashboard data."""
    from services.risk_assessment_service import RiskAssessmentService

    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")

    project = projects_db[project_id]
    project_dir = Path(project["project_dir"])
    raw_project_name = project.get("name") or project_dir.name

    service = RiskAssessmentService()
    result = service.generate_risk_assessment(
        project_id, project_dir, raw_project_name=raw_project_name
    )

    if not result.get("success"):
        raise HTTPException(
            status_code=404,
            detail=result.get("error", "Risk assessment data not available"),
        )

    return result
```

### Frontend Components

```
risk-assessment.html
├── <nav> (same navbar as project-dna.html, "Risk Assessment" link active)
├── <section id="risk-overview">        → Req 4: gauge, badges, metric cards
├── <section id="complexity-dist">      → Req 5: Chart.js bar chart + wave stats table
├── <section id="migration-roadmap">    → Req 6: phased card layout, color-coded
├── <section id="classification">       → Req 7: 3 pie charts + hybrid/model tables
├── <section id="dependency-health">    → Req 8: stats cards + circular dep list
├── <section id="program-table">        → Req 9: sortable, paginated table
└── <section id="wave-plan">            → Req 10: 4 wave accordion panels
```

```
risk-assessment.js
├── getSessionHeaders()                 → Reused pattern from project-dna.js
├── loadRiskAssessment()                → Main fetch + dispatch to populate functions
├── populateRiskOverview(data)          → Req 4
├── populateComplexityDistribution(data)→ Req 5
├── populateMigrationRoadmap(data)      → Req 6
├── populateClassificationSummary(data) → Req 7
├── populateDependencyHealth(data)      → Req 8
├── populateProgramTable(data)          → Req 9 (sort + paginate)
├── populateWavePlan(data)              → Req 10
├── createPieChart(canvasId, labels, data, colors) → Shared chart helper
├── createBarChart(canvasId, labels, data, colors) → Shared chart helper
└── sortTable(column, direction)        → Table sort handler
```


## Data Models

### API Response Schema

```json
{
  "success": true,
  "project_id": "string",
  "project_name": "string",
  "generated_at": "ISO-8601 datetime",

  "risk_mitigation": {
    "dead_code_pct": 12.5,
    "dead_programs": ["PROG1", "PROG2"],
    "missing_dependencies": 3,
    "missing_deps_list": [
      {"name": "COPYLIB1", "referenced_by": ["PROGA"]}
    ],
    "high_complexity_count": 4,
    "cics_programs": 2,
    "empty_files_count": 1,
    "orphaned_paragraphs_count": 7
  },

  "modernization_readiness": {
    "quality_score": 72.5,
    "risk_level": "LOW | MEDIUM | HIGH",
    "readiness_status": "READY | NEEDS_PREPARATION | HIGH_RISK"
  },

  "migration_roadmap": {
    "phase1": {
      "name": "Low-Hanging Fruit",
      "duration_months": 2.5,
      "programs": 10,
      "effort_pct": 15.0,
      "risk": "LOW",
      "description": "Simple programs with no dependencies."
    },
    "phase2": { "...same shape..." },
    "phase3": { "...same shape..." }
  },

  "complexity_analysis": {
    "wave_plan": {
      "wave_1_automated": [
        {
          "name": "PROGX",
          "equivalic_score": 18.5,
          "tshirt_size": "AUTOMATED",
          "loc": 250,
          "execution_env": "BATCH",
          "conversion_risk": "LOW",
          "estimated_effort_weeks": 0.5
        }
      ],
      "wave_2_standard": ["..."],
      "wave_3_complex": ["..."],
      "wave_4_critical_risk": ["..."]
    },
    "wave_statistics": {
      "wave_1": {
        "count": 5,
        "total_loc": 1200,
        "total_effort_weeks": 2.5,
        "automation": "100%"
      },
      "wave_2": { "..." },
      "wave_3": { "..." },
      "wave_4": { "..." }
    },
    "recommended_sequence": [
      {
        "wave": "wave_1_automated",
        "label": "Wave 1: Automated",
        "recommendation": "..."
      }
    ]
  },

  "classification_summary": {
    "total_programs": 20,
    "execution_environment": {
      "BATCH": 12,
      "ONLINE_CICS": 5,
      "IMS": 2,
      "DB2": 1
    },
    "data_access": {
      "SQL_HEAVY": 8,
      "FILE_IO": 6,
      "VSAM": 3,
      "MIXED": 2,
      "NONE": 1
    },
    "functional_role": {
      "Main Program": 10,
      "Subprogram": 7,
      "Utility": 3
    },
    "hybrid_patterns": {
      "CICS-DB2": 3,
      "Batch-VSAM": 2
    },
    "programming_model": {
      "Structured": 15,
      "Legacy": 5
    }
  },

  "dependency_health": {
    "node_count": 25,
    "edge_count": 40,
    "circular_dependencies": [
      ["PROGA", "PROGB", "PROGA"]
    ],
    "semantic_validation": {
      "validation_passed": false,
      "copybook_consistency": {
        "status": "PASS | FAIL",
        "copybooks_validated": 10,
        "fields_validated": 45
      },
      "call_linkage_matching": {
        "matched": 15,
        "unmatched": 2,
        "details": ["..."]
      },
      "errors": ["..."],
      "warnings": ["..."]
    }
  },

  "per_program_metrics": [
    {
      "program_name": "PROGX",
      "lines_of_code": 500,
      "complexity": "LOW | MEDIUM | HIGH",
      "execution_environment": "BATCH",
      "data_access_pattern": "SQL_HEAVY",
      "sql_statement_count": 12,
      "file_operation_count": 3,
      "dependency_count": 5,
      "equivalic_score": 35.2,
      "tshirt_size": "STANDARD",
      "conversion_risk": "MEDIUM",
      "estimated_effort_weeks": 2.0
    }
  ]
}
```

### Requirement-to-Component Mapping

| Requirement | Backend Component | Frontend Component |
|-------------|-------------------|-------------------|
| Req 1: Page Navigation | — | URL param parsing, loading indicator in `risk-assessment.js` |
| Req 2: Session Auth | Session middleware (existing) | `getSessionHeaders()`, 401 redirect in `risk-assessment.js` |
| Req 3: API Endpoint | `get_risk_assessment` route + `RiskAssessmentService` | `loadRiskAssessment()` fetch call |
| Req 4: Risk Overview | `_get_risk_mitigation`, `_get_modernization_readiness` | `populateRiskOverview()` |
| Req 5: Complexity Dist | `_get_complexity_analysis` (wave_statistics) | `populateComplexityDistribution()` + Chart.js bar chart |
| Req 6: Migration Roadmap | `_get_migration_roadmap` | `populateMigrationRoadmap()` phased cards |
| Req 7: Classification | `_get_classification_summary` | `populateClassificationSummary()` + 3 Chart.js pie charts |
| Req 8: Dependency Health | `_get_dependency_health` | `populateDependencyHealth()` |
| Req 9: Program Table | `_build_per_program_metrics` | `populateProgramTable()` + `sortTable()` |
| Req 10: Wave Plan | `_get_complexity_analysis` (wave_plan) | `populateWavePlan()` accordion panels |
| Req 11: Responsive Style | — | `risk-assessment.css` + `styles.css` |
| Req 12: Error Handling | HTTP 404/401 responses | Error display, empty states, retry button |

### Key Design Decisions

1. **Delegate, don't duplicate**: `RiskAssessmentService` calls `ProjectDnaService` private methods rather than re-implementing metric calculations. This keeps the Primitives → Derived → Business pipeline as the single source of truth.

2. **Single API call**: The frontend makes one `GET /risk-assessment` request. The service aggregates all data server-side to avoid multiple round trips and simplify frontend error handling.

3. **Per-program Equivalic promotion**: The `per_program_metrics` list flattens `complexity_metrics.equivalic.equivalic_score`, `tshirt_size`, `conversion_risk.risk_level`, and `estimated_effort.adjusted_person_weeks` to top-level fields for simpler table rendering.

4. **Classification from disk**: Rather than re-running classification, the service reads the already-generated `classification_report.json`. This is consistent with how `ProjectDnaService` loads it.

5. **Chart.js consistency**: All charts use Chart.js (not D3) to match the Project DNA page. D3 is only used for the dependency graph visualization on the DNA page, which is not replicated here.

6. **Vanilla JS table sorting**: Client-side sort on the per-program table avoids API complexity. Pagination uses a simple page-size of 20 with prev/next controls.


## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: API response contains all required top-level keys

*For any* valid project ID with analyzed programs, the `GET /risk-assessment` response SHALL contain all 7 required keys: `risk_mitigation`, `modernization_readiness`, `migration_roadmap`, `complexity_analysis`, `classification_summary`, `dependency_health`, and `per_program_metrics`.

**Validates: Requirements 3.2**

### Property 2: Session header inclusion

*For any* session ID stored in localStorage, every API request made by the Risk Assessment page SHALL include an `X-Session-ID` header whose value equals that stored session ID.

**Validates: Requirements 2.1**

### Property 3: Risk level to color mapping consistency

*For any* risk level value in {LOW, MEDIUM, HIGH}, the mapping function SHALL return green for LOW, amber for MEDIUM, and red for HIGH. This applies uniformly to the risk overview badge (Req 4.2), migration roadmap phase cards (Req 6.3), and program table complexity cells (Req 9.3).

**Validates: Requirements 4.2, 6.3, 9.3**

### Property 4: Risk overview renders all metric fields

*For any* risk_mitigation and modernization_readiness response objects, the risk overview section SHALL render: quality_score, risk_level, readiness_status, dead_code_pct, dead_programs count, missing_dependencies count (capped at 10 details), high_complexity_count, cics_programs, empty_files_count, and orphaned_paragraphs_count.

**Validates: Requirements 4.1, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9**

### Property 5: Missing dependencies list capped at 10

*For any* risk_mitigation response with N missing dependencies where N > 10, the displayed list SHALL contain exactly 10 items.

**Validates: Requirements 4.5**

### Property 6: Complexity distribution chart data matches program counts

*For any* list of programs with complexity levels, the bar chart data SHALL contain exactly the count of programs at each level (LOW, MEDIUM, HIGH), and the sum of all chart segments SHALL equal the total program count.

**Validates: Requirements 5.1, 5.2**

### Property 7: Wave statistics contain all required fields

*For any* wave (wave_1 through wave_4), the wave statistics SHALL include program count, total LOC, total effort in weeks, and automation percentage. The program count SHALL equal the length of the corresponding wave program list.

**Validates: Requirements 5.3, 10.3**

### Property 8: Migration roadmap phases contain all required fields

*For any* migration roadmap response, each of the 3 phases SHALL contain: name, duration_months, programs (count), effort_pct, risk, and description. The sum of effort_pct across all phases SHALL approximate 100%.

**Validates: Requirements 6.1**

### Property 9: Classification charts reflect distribution counts

*For any* classification_summary response, the chart data for execution_environment, data_access, and functional_role SHALL have labels and values that exactly match the keys and counts in the corresponding summary dictionaries.

**Validates: Requirements 7.1, 7.2, 7.3**

### Property 10: Conditional rendering of hybrid patterns and programming model

*For any* classification_summary response, hybrid patterns SHALL be rendered if and only if the hybrid_patterns dict is non-empty, and programming model distribution SHALL be rendered if and only if the programming_model dict is non-empty.

**Validates: Requirements 7.4, 7.5**

### Property 11: Dependency health renders node/edge counts and circular dependencies

*For any* dependency_health response, the rendered section SHALL display the exact node_count and edge_count values, and the circular dependency list length SHALL equal the count of circular_dependencies arrays.

**Validates: Requirements 8.1, 8.2**

### Property 12: Per-program table contains all required columns

*For any* per_program_metrics list, each rendered table row SHALL contain: program_name, lines_of_code, complexity, execution_environment, data_access_pattern, sql_statement_count, file_operation_count, and dependency_count.

**Validates: Requirements 9.1**

### Property 13: Table sorting produces correctly ordered rows

*For any* column and any list of per-program metrics, sorting by that column in ascending order SHALL produce a list where each element is ≤ the next element (by that column's value), and descending order SHALL produce the reverse.

**Validates: Requirements 9.2**

### Property 14: Table pagination limits visible rows to 20

*For any* per_program_metrics list with more than 20 entries, the table SHALL display at most 20 rows per page, and navigating through all pages SHALL display every program exactly once.

**Validates: Requirements 9.4**

### Property 15: Wave plan displays all programs with required fields

*For any* wave in the wave_plan, each program entry SHALL contain: name, equivalic_score, tshirt_size, loc, execution_env, conversion_risk, and estimated_effort_weeks. The union of programs across all 4 waves SHALL equal the total set of analyzed programs with Equivalic data.

**Validates: Requirements 10.1, 10.2**

### Property 16: Empty/missing sections show placeholder

*For any* API response where a data section (classification_summary, dependency_health, or complexity_analysis) is null or an empty object, the corresponding UI section SHALL display the text "No data available".

**Validates: Requirements 12.2**

## Error Handling

### Backend Errors

| Condition | HTTP Status | Response Body |
|-----------|-------------|---------------|
| Project ID not in `projects_db` | 404 | `{"detail": "Project not found"}` |
| Invalid/missing session | 401 | `{"detail": "Invalid session"}` |
| No programs found in classification | 404 | `{"detail": "Risk assessment data not available"}` |
| Internal service error | 500 | `{"detail": "Internal server error"}` |

The `RiskAssessmentService.generate_risk_assessment` method wraps all computation in a try/except and returns `{"success": false, "error": "<message>"}` on failure, which the route handler converts to an HTTP 404.

Individual sub-sections (classification_summary, dependency_health) that fail to load return empty dicts rather than failing the entire request. This allows partial data rendering.

### Frontend Errors

| Condition | Behavior |
|-----------|----------|
| Missing `project` query param | Show error: "No project ID provided" |
| Missing session ID in localStorage | Redirect to `/?redirect=...` |
| HTTP 401 response | Remove session from localStorage, redirect to login |
| HTTP 404 response | Show error with API detail message |
| Network failure | Show "Connection error" with retry button |
| Empty data section | Show "No data available" placeholder in that section |

The `loadRiskAssessment()` function uses a try/catch around the fetch call. On catch, it checks for 401 first (redirect), then displays the error message in a dedicated `#error-container` div with a retry button that re-calls `loadRiskAssessment()`.

Each `populate*` function checks for null/undefined input and renders the "No data available" placeholder if the section data is missing.

## Testing Strategy

### Property-Based Testing

Library: **Hypothesis** (Python, for backend) and **fast-check** (JavaScript, for frontend)

Each correctness property maps to a single property-based test with a minimum of 100 iterations. Tests are tagged with the format:

```
Feature: risk-assessment-page, Property {N}: {property_text}
```

Backend property tests focus on:
- API response schema completeness (Property 1)
- `RiskAssessmentService` output shape for random program/classification/dependency inputs (Properties 1, 7, 8)
- Risk level to color mapping (Property 3)
- Missing dependencies capping (Property 5)

Frontend property tests focus on:
- Session header inclusion (Property 2)
- DOM rendering of metric values from random API responses (Properties 4, 6, 9, 10, 11, 12, 15, 16)
- Table sorting correctness (Property 13)
- Pagination invariants (Property 14)
- Conditional rendering (Property 10)

### Unit Testing

Unit tests complement property tests for specific examples and edge cases:

- **Backend unit tests**:
  - `test_risk_assessment_404_for_unknown_project` — verifies 404 for non-existent project
  - `test_risk_assessment_401_for_invalid_session` — verifies 401 for bad session
  - `test_classification_summary_from_empty_report` — verifies empty dict when no classification
  - `test_dependency_health_with_no_graph_file` — verifies graceful fallback
  - `test_per_program_metrics_with_missing_equivalic` — verifies defaults when Equivalic data absent

- **Frontend unit tests**:
  - `test_redirect_on_missing_project_param` — verifies error message display
  - `test_redirect_on_missing_session` — verifies login redirect
  - `test_retry_button_on_network_failure` — verifies retry button appears and re-fetches
  - `test_circular_dependency_warning_highlight` — verifies warning class when circular deps exist
  - `test_nav_bar_risk_assessment_active` — verifies active class on Risk Assessment link

### Test Configuration

- Python: `pytest` + `hypothesis` with `@settings(max_examples=100)`
- JavaScript: `vitest` + `fast-check` with `fc.assert(fc.property(...), { numRuns: 100 })`
- Each property test includes a comment: `# Feature: risk-assessment-page, Property N: <title>`
