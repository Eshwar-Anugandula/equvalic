# Design Document: Conversion Planning & Wave Orchestrator

## Overview

The Conversion Planning & Wave Orchestrator builds on top of the existing Risk Assessment pipeline to provide dependency-aware wave computation, strangler fig migration support, program status tracking, and executive dashboards. It reuses the existing dependency graph (`CrossFileDependencyResolver`), Equivalic scoring pipeline (`Primitives → Derived Metrics → Business Scores`), and the `RiskAssessmentService` aggregation pattern.

The key architectural shift from the current wave plan (which groups purely by T-shirt size) is the introduction of **topological ordering** as the primary wave assignment constraint, with T-shirt size as a secondary grouping factor within dependency-valid layers.

### Data Flow

```mermaid
graph TD
    subgraph "Existing Analysis Artifacts (on disk)"
        DG[project_dependency_graph.json] --> WP[WavePlannerService]
        CR[classification_report.json] --> WP
        EQ[Equivalic scores per program] --> WP
    end

    subgraph "Wave Computation"
        WP --> TS[Topological Sort with SCC]
        TS --> DL[Dependency Layers]
        DL --> WA[Wave Assignment]
        EQ --> WA
        WA --> WO[Wave Objects with metrics]
    end

    subgraph "Strangler Fig"
        WA --> SF[Strangler Fig Analyzer]
        SF --> IB[Interface Stub Bridges]
    end

    subgraph "Status Tracking"
        ST[conversion_status.json] --> DS[Dashboard Service]
        WO --> DS
        IB --> DS
    end

    subgraph "API Layer"
        DS --> API1["GET /{id}/wave-plan"]
        DS --> API2["POST /{id}/wave-plan/generate"]
        DS --> API3["PUT /{id}/wave-plan/programs/{name}/status"]
        DS --> API4["PUT /{id}/wave-plan/programs/{name}/wave"]
        DS --> API5["GET /{id}/wave-plan/dashboard"]
    end

    subgraph "Frontend"
        API1 --> UI[plan-conversion.html + .js + .css]
        API5 --> UI
        UI --> CJS[Chart.js Charts]
        UI --> D3[D3.js Gantt Timeline]
    end
```

## Architecture

### Backend

A new `WavePlannerService` class handles wave computation, status tracking, and dashboard aggregation. It follows the same delegation pattern as `RiskAssessmentService` — loading on-disk artifacts and computing derived data.

| New File | Purpose |
|----------|---------|
| `backend_engine_cbl_java/services/wave_planner_service.py` | Core wave computation, status tracking, dashboard metrics |
| `Frontend2/plan-conversion.html` | Page structure with nav, dashboard sections, wave table |
| `Frontend2/plan-conversion.js` | Fetch, populate, Chart.js/D3.js rendering, status updates |
| `Frontend2/plan-conversion.css` | Page-specific styles extending `styles.css` |

### Existing Module Reuse Map

| Existing Module | What It Provides |
|----------------|------------------|
| `CrossFileDependencyResolver._topological_sort` | Kahn's algorithm (already implemented) |
| `CrossFileDependencyResolver._detect_circular_dependencies` | DFS cycle detection (already implemented) |
| `CrossFileDependencyResolver._compute_semantic_conversion_order` | Copybook → Service → Main ordering (reference pattern) |
| `ProjectDnaService._load_dependency_graph` | Graph loading with fallback paths |
| `ProjectDnaService._analyze_program_complexity` | Current T-shirt-based wave plan (to be superseded) |
| `RiskAssessmentService._build_per_program_metrics` | Per-program Equivalic extraction |
| `EquivicComplexityScore` | T-shirt sizing, effort estimation, token multiplier |
| `dependency_graph_utils.load_dependency_graph` | Alternative graph loader |

### Key Design Decisions

1. **Topological layers, not flat sort**: Instead of a flat topological order, we compute dependency layers (level-based BFS from sources). Programs at the same layer have no inter-dependencies and can be converted in parallel. This naturally maps to waves.

2. **SCC for cycle handling**: Strongly Connected Components (Tarjan's) collapse circular dependencies into single nodes before layering. All programs in an SCC are assigned to the same wave.

3. **Separate service, not extending RiskAssessmentService**: The wave planner has mutable state (conversion statuses, edit history) while risk assessment is read-only. Keeping them separate avoids coupling.

4. **File-based persistence with file locking**: Wave plan state is persisted as JSON files in the project's `analysis/` directory, consistent with how all other artifacts are stored. Since `WavePlannerService` introduces mutable state (status updates, wave edits), all read-modify-write cycles (`_load_wave_plan` → mutate → `_save_wave_plan`) are wrapped in a `filelock.FileLock` to prevent race conditions when concurrent API calls hit the same project. The lock file is `wave_plan.json.lock` adjacent to the data file. Lock timeout is 10 seconds — if a lock cannot be acquired, the API returns HTTP 503 with a retry-after hint.

5. **LLM cost model**: Token cost = `LOC × token_multiplier × cost_per_1k_tokens`. The `token_multiplier` comes from the existing Equivalic `estimated_token_multiplier` field. `cost_per_1k_tokens` is configurable (default: $0.03 input, $0.06 output).

6. **D3.js for Gantt only**: Chart.js handles bar/line/doughnut charts. D3.js is used only for the Gantt timeline visualization, which Chart.js doesn't support natively.

## Components and Interfaces

### WavePlannerService

```python
class WavePlannerService:
    """Computes dependency-aware conversion waves, tracks status, provides dashboard."""

    def __init__(self):
        self.logger = SystemLogger("services.wave_planner")

    # ── Wave Computation (Req 1, 2) ──

    def generate_wave_plan(
        self,
        project_id: str,
        project_dir: Path,
    ) -> Dict[str, Any]:
        """
        Main entry point. Loads dependency graph + Equivalic scores,
        computes dependency-aware waves, persists wave_plan.json.

        Returns:
            {
                "success": bool,
                "wave_plan": { ... },
                "error": str (if failed)
            }
        """

    def _load_program_metrics(
        self, project_dir: Path
    ) -> Dict[str, Dict[str, Any]]:
        """Load per-program Equivalic data from classification report + IR metadata.
        Returns dict keyed by program name."""

    def _build_adjacency_from_graph(
        self, dep_graph: Dict
    ) -> Tuple[Dict[str, List[str]], Dict[str, List[str]]]:
        """Convert dependency graph nodes/edges to adjacency list and reverse adjacency.
        Edge direction: caller → callee (A calls B = A → B).
        Reverse: callee → caller (B is called by A = B → A).
        Reverse adjacency is needed for COBOL_TO_JAVA bridge detection."""

    def _find_sccs(
        self, adjacency: Dict[str, List[str]]
    ) -> List[List[str]]:
        """Tarjan's SCC algorithm. Returns list of SCCs (each is a list of program names).
        Single-node SCCs are included."""

    def _compute_dependency_layers(
        self, adjacency: Dict[str, List[str]], sccs: List[List[str]]
    ) -> List[List[str]]:
        """
        Collapse SCCs into super-nodes, compute layers via BFS from sources.
        Layer 0 = no dependencies (leaf programs).
        Returns list of layers, each layer is a list of program names.
        """

    def _assign_waves(
        self, layers: List[List[str]], program_metrics: Dict[str, Dict],
        conversion_statuses: Dict[str, str],
        max_programs_per_wave: int = 20, max_loc_per_wave: int = 5000
    ) -> List[Dict[str, Any]]:
        """
        Assign programs to waves. Within each dependency layer, sub-group
        by T-shirt size for operational efficiency. DEFERRED programs excluded.
        If a sub-wave exceeds capacity limits, slice into multiple waves
        ordered by Equivalic score ascending (easiest first).
        Returns list of wave dicts.
        """

    def _compute_wave_metrics(
        self, wave: Dict[str, Any], program_metrics: Dict[str, Dict]
    ) -> Dict[str, Any]:
        """Compute effort, LLM cost, testing effort, risk score for a wave."""

    # ── Strangler Fig (Req 3) ──

    def _compute_strangler_fig_bridges(
        self, adjacency: Dict[str, List[str]],
        reverse_adjacency: Dict[str, List[str]],
        conversion_statuses: Dict[str, str],
        waves: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """Identify interface stubs needed between converted and DEFERRED programs.
        Scans both directions:
        - JAVA_TO_COBOL: converted program calls a DEFERRED program
        - COBOL_TO_JAVA: DEFERRED program calls a converted program
        COBOL_TO_JAVA bridges require REST/MQ wrapper generation around the
        Java service so legacy COBOL can invoke it via HTTP or message queue."""

    # ── Status Tracking (Req 4) ──

    def update_program_status(
        self, project_dir: Path, program_name: str,
        new_status: str, blocked_reason: Optional[str] = None
    ) -> Dict[str, Any]:
        """Update a program's conversion status. Auto-unblocks dependents."""

    def _load_conversion_statuses(
        self, project_dir: Path
    ) -> Dict[str, Dict[str, Any]]:
        """Load conversion_status.json. Returns dict keyed by program name."""

    def _save_conversion_statuses(
        self, project_dir: Path, statuses: Dict[str, Dict[str, Any]]
    ) -> None:
        """Persist conversion_status.json."""

    def _auto_unblock_dependents(
        self, adjacency: Dict[str, List[str]],
        statuses: Dict[str, Dict[str, Any]], program_name: str
    ) -> List[str]:
        """Check if any BLOCKED programs can be unblocked after a status change.
        A BLOCKED program is unblocked when ALL its callees are CONVERTED or DEFERRED."""

    # ── Wave Editing (Req 5) ──

    def move_program_to_wave(
        self, project_dir: Path, program_name: str, target_wave_id: str
    ) -> Dict[str, Any]:
        """Move program between waves with dependency validation."""

    def _validate_dependency_constraints(
        self, adjacency: Dict[str, List[str]],
        waves: List[Dict], program_name: str, target_wave_idx: int
    ) -> Optional[str]:
        """Returns error message if move violates constraints, None if valid."""

    # ── Dashboard (Req 6) ──

    def get_dashboard_metrics(
        self, project_dir: Path
    ) -> Dict[str, Any]:
        """Compute executive dashboard: progress, cost, timeline, per-wave breakdown."""

    def _compute_velocity(
        self, waves: List[Dict]
    ) -> Optional[float]:
        """Programs per week based on completed waves. None if < 2 completed."""

    def _project_completion_date(
        self, waves: List[Dict], velocity: Optional[float]
    ) -> str:
        """ISO-8601 projected completion date."""

    # ── Persistence (with file locking) ──

    def _load_wave_plan(self, project_dir: Path) -> Optional[Dict[str, Any]]:
        """Load wave_plan.json from project analysis dir."""

    def _save_wave_plan(self, project_dir: Path, plan: Dict[str, Any]) -> None:
        """Persist wave_plan.json."""

    def _locked_read_modify_write(
        self, project_dir: Path, mutator: Callable[[Dict], Dict]
    ) -> Dict[str, Any]:
        """Acquire filelock on wave_plan.json.lock, load plan, apply mutator,
        save plan, release lock. Timeout 10s → raises HTTP 503."""
```

### API Endpoints

Added to `cobol_conversion_modular.py`, following the existing `get_risk_assessment` pattern:

```python
@router.post("/{project_id}/wave-plan/generate")
async def generate_wave_plan(project_id: str):
    """Trigger wave plan computation from dependency graph + Equivalic scores."""
    # Validates project exists, delegates to WavePlannerService.generate_wave_plan()

@router.get("/{project_id}/wave-plan")
async def get_wave_plan(project_id: str):
    """Return the computed wave plan with all waves, programs, bridges."""
    # Loads persisted wave_plan.json, returns 404 if not generated yet

@router.put("/{project_id}/wave-plan/programs/{program_name}/status")
async def update_program_status(project_id: str, program_name: str, request: ProgramStatusUpdate):
    """Update a program's conversion status."""
    # Validates status enum, delegates to WavePlannerService.update_program_status()

@router.put("/{project_id}/wave-plan/programs/{program_name}/wave")
async def move_program_wave(project_id: str, program_name: str, request: ProgramWaveMove):
    """Move a program to a different wave."""
    # Validates dependency constraints, delegates to WavePlannerService.move_program_to_wave()

@router.get("/{project_id}/wave-plan/dashboard")
async def get_wave_plan_dashboard(project_id: str):
    """Return executive dashboard metrics."""
    # Delegates to WavePlannerService.get_dashboard_metrics()
```

### Request/Response Schemas

```python
# New Pydantic models in api/models/schemas.py

class ProgramStatusUpdate(BaseModel):
    status: str  # NOT_STARTED | IN_FLIGHT | CONVERTED | BLOCKED | DEFERRED
    blocked_reason: Optional[str] = None  # Required when status == BLOCKED

class ProgramWaveMove(BaseModel):
    target_wave_id: str  # e.g. "wave_3"
```

### Frontend Components

```
plan-conversion.html
├── <nav> (same navbar pattern, "Plan Conversion" active)
├── <section id="plan-header">           → Project name, generation controls
├── <section id="progress-summary">      → Req 7.1: status counts, % converted
├── <section id="progress-chart">        → Req 7.2: Chart.js line chart (cumulative)
├── <section id="cost-tracking">         → Req 7.3: cost cards + bar chart
├── <section id="timeline">              → Req 7.4: D3.js Gantt + projected date
├── <section id="wave-plan-table">       → Req 7.5: interactive wave accordion
├── <section id="strangler-fig">         → Interface stub bridges table
└── <section id="program-detail-panel">  → Req 7.6: slide-out detail panel
```

```
plan-conversion.js
├── loadWavePlan()                       → Main fetch + dispatch
├── generateWavePlan()                   → POST /wave-plan/generate
├── populateProgressSummary(data)        → Req 7.1
├── renderProgressChart(data)            → Req 7.2 (Chart.js line)
├── populateCostTracking(data)           → Req 7.3 (Chart.js bar)
├── renderGanttTimeline(data)            → Req 7.4 (D3.js)
├── populateWaveTable(data)              → Req 7.5 (accordion)
├── populateStranglerFig(data)           → Bridge table
├── showProgramDetail(programName)       → Req 7.6 (slide-out)
├── updateProgramStatus(name, status)    → PUT /programs/{name}/status
├── moveProgramToWave(name, waveId)      → PUT /programs/{name}/wave
├── refreshDashboard()                   → GET /wave-plan/dashboard
└── getSessionHeaders()                  → Reused auth pattern
```

## Data Models

### Wave Plan JSON Schema (`wave_plan.json`)

```json
{
  "metadata": {
    "project_id": "string",
    "generated_at": "ISO-8601",
    "algorithm_version": "1.0",
    "total_programs": 44,
    "total_waves": 6,
    "config": {
      "testing_ratio": 0.4,
      "cost_per_1k_input_tokens": 0.03,
      "cost_per_1k_output_tokens": 0.06,
      "tokens_per_loc": 4,
      "max_programs_per_wave": 20,
      "max_loc_per_wave": 5000
    }
  },

  "waves": [
    {
      "wave_id": "wave_1",
      "wave_index": 0,
      "label": "Wave 1: Leaf Services (Automated)",
      "status": "PENDING | IN_PROGRESS | COMPLETED",
      "start_date": null,
      "end_date": null,
      "actual_cost": 0,
      "programs": [
        {
          "name": "CSUTLDTC",
          "equivalic_score": 12.3,
          "tshirt_size": "AUTOMATED",
          "loc": 180,
          "execution_env": "BATCH",
          "conversion_risk": "LOW",
          "estimated_effort_weeks": 0.2,
          "dependency_layer": 0,
          "dependencies": [],
          "dependents": ["COTRN00C"]
        }
      ],
      "metrics": {
        "program_count": 8,
        "total_loc": 2400,
        "total_effort_weeks": 3.2,
        "testing_effort_weeks": 1.28,
        "llm_cost_estimate": 12.50,
        "aggregate_risk_score": 18.5,
        "requires_architect_review": false,
        "automation_level": "100%"
      }
    }
  ],

  "strangler_fig_bridges": [
    {
      "caller": "COTRN01C",
      "callee": "LEGACY-BATCH-PROC",
      "direction": "JAVA_TO_COBOL",
      "needed_in_wave": "wave_2",
      "communication_type": "CALL",
      "stub_complexity": "LOW",
      "wrapper_type": null
    },
    {
      "caller": "LEGACY-BATCH-PROC",
      "callee": "COTRN01C",
      "direction": "COBOL_TO_JAVA",
      "needed_in_wave": "wave_2",
      "communication_type": "CALL",
      "stub_complexity": "MEDIUM",
      "wrapper_type": "REST_API"
    }
  ],

  "conversion_statuses": {
    "CSUTLDTC": {
      "status": "NOT_STARTED",
      "updated_at": "ISO-8601",
      "blocked_reason": null,
      "history": [
        {"status": "NOT_STARTED", "timestamp": "ISO-8601", "action": "initial"}
      ]
    }
  },

  "edit_history": [
    {
      "timestamp": "ISO-8601",
      "action": "move_program",
      "program": "COTRN01C",
      "from_wave": "wave_2",
      "to_wave": "wave_3",
      "previous_state_snapshot": "..."
    }
  ],

  "dashboard_snapshot": {
    "programs_converted_pct": 0,
    "loc_converted_pct": 0,
    "cost_to_date": 0,
    "projected_total_cost": 156.80,
    "projected_completion_date": "2026-09-15",
    "current_wave": null,
    "weekly_snapshots": []
  }
}
```

### Dashboard API Response Schema (`GET /wave-plan/dashboard`)

```json
{
  "success": true,
  "project_id": "string",
  "project_name": "string",

  "progress": {
    "total_programs": 44,
    "programs_by_status": {
      "NOT_STARTED": 30,
      "IN_FLIGHT": 5,
      "CONVERTED": 7,
      "BLOCKED": 1,
      "DEFERRED": 1
    },
    "programs_converted_pct": 15.9,
    "loc_converted_pct": 12.3,
    "current_wave": "wave_2"
  },

  "cost": {
    "total_estimated_cost": 156.80,
    "cost_to_date": 24.50,
    "cost_remaining": 132.30,
    "per_wave_cost": [
      {
        "wave_id": "wave_1",
        "estimated_cost": 12.50,
        "actual_cost": 11.20,
        "status": "COMPLETED"
      }
    ]
  },

  "timeline": {
    "projected_completion_date": "2026-09-15",
    "velocity_programs_per_week": 3.5,
    "waves": [
      {
        "wave_id": "wave_1",
        "label": "Wave 1: Leaf Services",
        "status": "COMPLETED",
        "start_date": "2026-03-10",
        "end_date": "2026-03-24",
        "program_count": 8,
        "total_loc": 2400
      }
    ]
  },

  "weekly_snapshots": [
    {
      "week": 1,
      "date": "2026-03-10",
      "cumulative_programs_converted": 3,
      "cumulative_loc_converted": 850,
      "cumulative_cost": 5.20
    }
  ]
}
```

### Requirement-to-Component Mapping

| Requirement | Backend Component | Frontend Component |
|-------------|-------------------|-------------------|
| Req 1: Dependency-Aware Waves | `WavePlannerService._find_sccs`, `_compute_dependency_layers`, `_assign_waves` | — |
| Req 2: Effort & Cost Estimation | `WavePlannerService._compute_wave_metrics` | `populateCostTracking()` |
| Req 3: Strangler Fig | `WavePlannerService._compute_strangler_fig_bridges` | `populateStranglerFig()` |
| Req 4: Status Tracking | `WavePlannerService.update_program_status`, `_auto_unblock_dependents` | `updateProgramStatus()` |
| Req 5: Wave Editing | `WavePlannerService.move_program_to_wave`, `_validate_dependency_constraints` | `moveProgramToWave()` |
| Req 6: Dashboard API | `WavePlannerService.get_dashboard_metrics`, `_compute_velocity`, `_project_completion_date` | — |
| Req 7: Dashboard Frontend | — | `populateProgressSummary()`, `renderProgressChart()`, `renderGanttTimeline()`, `populateWaveTable()`, `showProgramDetail()` |
| Req 8: API Endpoints | 5 new routes in `cobol_conversion_modular.py` | `loadWavePlan()`, `generateWavePlan()` |
| Req 9: Serialization | `WavePlannerService._load_wave_plan`, `_save_wave_plan` | — |
| Req 10: Navigation | — | URL param parsing, nav links, "Generate Wave Plan" button |

## Algorithms

### Wave Computation Algorithm (Req 1)

```
Input: dependency_graph (nodes, edges), program_metrics (Equivalic per program)
Output: ordered list of waves

1. Build adjacency list from edges (caller → callee)
2. Build reverse adjacency list (callee → caller) for COBOL_TO_JAVA bridge detection
3. Find SCCs using Tarjan's algorithm
4. Build condensation graph (DAG of super-nodes)
5. Compute layers via BFS from source super-nodes (in-degree 0)
   - Layer 0: programs with no callees (leaf services, utilities)
   - Layer N: programs whose callees are all in layers < N
6. Exclude DEFERRED programs from all layers
7. Within each layer, sub-group by T-shirt size:
   - AUTOMATED programs → earlier sub-wave
   - STANDARD → next sub-wave
   - COMPLEX → next sub-wave
   - CRITICAL_RISK → last sub-wave
8. Apply wave capacity limits (configurable: max_programs_per_wave, max_loc_per_wave):
   - If a sub-wave exceeds either limit, slice it into wave_Na, wave_Nb, etc.
   - Slicing is by Equivalic score ascending (easiest programs first)
   - This prevents Layer 0 (which may contain thousands of leaf programs)
     from producing a single impossibly large wave
9. Merge small sub-waves (< 3 programs) into adjacent sub-waves of same layer
10. Number waves sequentially: wave_1, wave_2, ...
11. Compute metrics per wave
12. Identify strangler fig bridges for DEFERRED programs (both directions)
```

### LLM Cost Estimation Formula (Req 2)

```
For each program:
  input_tokens  = LOC × tokens_per_loc                    (default: 4)
  output_tokens = input_tokens × token_multiplier          (from Equivalic)
  program_cost  = (input_tokens × cost_per_1k_input / 1000)
                + (output_tokens × cost_per_1k_output / 1000)

For each wave:
  wave_llm_cost = sum(program_cost for each program in wave)
  wave_testing_effort = sum(adjusted_person_weeks) × testing_ratio
```

### Auto-Unblock Algorithm (Req 4.5)

```
When program P transitions to CONVERTED or DEFERRED:
  For each program Q where Q depends on P:
    If Q.status == BLOCKED:
      deps_of_Q = all programs that Q calls
      if all deps_of_Q have status IN (CONVERTED, DEFERRED):
        Q.status = NOT_STARTED
        record transition in Q.history
```

Note: DEFERRED programs will never reach CONVERTED — they stay on the mainframe
and communicate via Interface Stub Bridges. A program whose only remaining
unconverted dependencies are DEFERRED is safe to start because the strangler fig
bridge handles the cross-boundary communication.

### Dependency Constraint Validation (Req 5)

```
When moving program P from wave_X to wave_Y:
  For each callee C of P:
    if C is not DEFERRED and wave_index(C) > wave_index(Y):
      REJECT: "Cannot move P to wave_Y because it depends on C in wave_{C}"
  For each caller R of P:
    if R is not DEFERRED and wave_index(R) < wave_index(Y):
      REJECT: "Cannot move P to wave_Y because R in wave_{R} depends on P"
  ACCEPT: recompute metrics for wave_X and wave_Y
```

## Error Handling

### Backend Errors

| Condition | HTTP Status | Response Body |
|-----------|-------------|---------------|
| Project ID not in `projects_db` | 404 | `{"detail": "Project not found"}` |
| Invalid/missing session | 401 | `{"detail": "Invalid session"}` |
| Wave plan not yet generated | 404 | `{"detail": "Wave plan not generated. Use POST /wave-plan/generate first."}` |
| Dependency graph not found | 404 | `{"detail": "Dependency graph not found. Run analysis pipeline first."}` |
| Invalid status value | 422 | `{"detail": "Invalid status. Must be one of: NOT_STARTED, IN_FLIGHT, CONVERTED, BLOCKED, DEFERRED"}` |
| BLOCKED without reason | 422 | `{"detail": "blocked_reason is required when status is BLOCKED"}` |
| Program not found in plan | 404 | `{"detail": "Program {name} not found in wave plan"}` |
| Dependency constraint violation | 409 | `{"detail": "Cannot move {name} to {wave}: depends on {dep} in later wave"}` |
| Wave plan JSON corrupted | 500 | `{"detail": "Wave plan data corrupted. Regenerate with POST /wave-plan/generate."}` |
| File lock timeout (concurrent access) | 503 | `{"detail": "Wave plan is being modified by another request. Retry in a few seconds.", "retry_after": 3}` |

### Frontend Errors

| Condition | Behavior |
|-----------|----------|
| Missing `project` query param | Show error: "No project ID provided" |
| Missing session ID | Redirect to login with redirect param |
| HTTP 401 | Remove session, redirect to login |
| HTTP 404 (no wave plan) | Show "Generate Wave Plan" button |
| HTTP 409 (constraint violation) | Show toast with constraint error message |
| HTTP 422 (validation) | Show toast with validation error |
| HTTP 503 (lock timeout) | Show toast "Another update in progress, retrying..." and auto-retry after 3s |
| Network failure | Show "Connection error" with retry button |

## Correctness Properties

### Property 1: Dependency ordering preserved across waves

*For any* wave plan, *for all* programs P and Q where P calls Q, the wave index of Q SHALL be less than or equal to the wave index of P, unless Q has status DEFERRED.

**Validates: Requirements 1.4**

### Property 2: Every non-DEFERRED program assigned to exactly one wave

*For any* wave plan, *for all* programs in the dependency graph that are not DEFERRED, each program SHALL appear in exactly one wave. No program appears in zero waves or multiple waves.

**Validates: Requirements 1.3**

### Property 3: SCC programs share the same wave

*For any* wave plan, *for all* strongly connected components in the dependency graph, all programs in the SCC SHALL be assigned to the same wave.

**Validates: Requirements 1.2**

### Property 4: Wave metrics sum correctly

*For any* wave, the `total_loc` SHALL equal the sum of `loc` for all programs in that wave. The `program_count` SHALL equal the length of the programs array. The `total_effort_weeks` SHALL equal the sum of `estimated_effort_weeks` for all programs.

**Validates: Requirements 2.1**

### Property 5: LLM cost is non-negative and proportional

*For any* program, the LLM cost estimate SHALL be non-negative. *For any* two programs with the same LOC, the program with the higher `token_multiplier` SHALL have a higher or equal LLM cost estimate.

**Validates: Requirements 2.2**

### Property 6: Testing effort equals effort × ratio

*For any* wave, `testing_effort_weeks` SHALL equal `total_effort_weeks × testing_ratio` (within floating point tolerance of 0.01).

**Validates: Requirements 2.3**

### Property 7: DEFERRED programs excluded from all waves

*For any* wave plan, *for all* programs with status DEFERRED, that program SHALL NOT appear in any wave's program list.

**Validates: Requirements 3.1**

### Property 8: Strangler fig bridges cover all cross-boundary edges (both directions)

*For any* edge from a non-DEFERRED program to a DEFERRED program, there SHALL exist a JAVA_TO_COBOL entry in `strangler_fig_bridges`. *For any* edge from a DEFERRED program to a non-DEFERRED program, there SHALL exist a COBOL_TO_JAVA entry with a non-null `wrapper_type`.

**Validates: Requirements 3.2, 3.3, 3.4**

### Property 9: Wave capacity limits respected

*For any* wave in the plan, the number of programs SHALL NOT exceed `max_programs_per_wave` AND the total LOC SHALL NOT exceed `max_loc_per_wave` (both configurable). The only exception is an SCC that inherently exceeds the limit (all its programs must stay together).

**Validates: Requirements 1.6**

### Property 10: Status transitions are persisted with timestamps

*For any* status update, the program's status history SHALL contain an entry with the new status and a timestamp that is greater than or equal to all previous timestamps in the history.

**Validates: Requirements 4.2**

### Property 11: BLOCKED requires blocked_reason

*For any* program with status BLOCKED, the `blocked_reason` field SHALL be a non-empty string.

**Validates: Requirements 4.3**

### Property 12: Auto-unblock fires correctly

*For any* BLOCKED program whose all callees have status in {CONVERTED, DEFERRED}, the program's status SHALL be automatically transitioned to NOT_STARTED. A BLOCKED program with at least one callee in {NOT_STARTED, IN_FLIGHT, BLOCKED} SHALL remain BLOCKED.

**Validates: Requirements 4.5**

### Property 13: Wave move rejects dependency violations

*For any* program move from wave X to wave Y, if the program has a callee in a wave with index > Y, the move SHALL be rejected.

**Validates: Requirements 5.1, 5.2**

### Property 14: Wave plan round-trip serialization

*For any* valid wave plan data structure, serializing to JSON and deserializing back SHALL produce a data structure where all wave assignments, statuses, bridges, and metrics are equivalent to the original.

**Validates: Requirements 9.3**

### Property 15: Dashboard percentages are bounded 0-100

*For any* dashboard response, `programs_converted_pct` and `loc_converted_pct` SHALL be in the range [0, 100].

**Validates: Requirements 6.1**

### Property 16: Projected completion date is in the future or null

*For any* dashboard response where not all programs are CONVERTED, the `projected_completion_date` SHALL be a date in the future (relative to the current date) or null if insufficient data.

**Validates: Requirements 6.2, 6.3**

## Testing Strategy

### Property-Based Testing

Library: **Hypothesis** (Python backend)

Each correctness property maps to a property-based test with minimum 100 iterations. Tests generate random dependency graphs (varying sizes, cycle counts, T-shirt distributions) and verify invariants.

Key generators:
- `st_dependency_graph(min_nodes, max_nodes, cycle_probability)` — generates random DAGs with optional cycles
- `st_program_metrics(graph)` — generates Equivalic scores for each node in a graph
- `st_conversion_statuses(programs)` — generates random status assignments

### Unit Tests

- `test_wave_plan_empty_graph` — 0 programs → 0 waves
- `test_wave_plan_single_program` — 1 program → 1 wave
- `test_wave_plan_linear_chain` — A→B→C → 3 layers
- `test_wave_plan_diamond` — A→B, A→C, B→D, C→D → 3 layers
- `test_wave_plan_with_cycle` — A→B→A → same wave
- `test_wave_capacity_slicing` — 50 leaf programs with max_programs_per_wave=20 → 3 waves
- `test_strangler_fig_both_directions` — DEFERRED program generates both JAVA_TO_COBOL and COBOL_TO_JAVA bridges
- `test_cobol_to_java_wrapper_type` — COBOL_TO_JAVA bridge has non-null wrapper_type
- `test_auto_unblock_with_deferred` — BLOCKED program unblocked when deps are mix of CONVERTED and DEFERRED
- `test_auto_unblock_stays_blocked` — BLOCKED program stays blocked when a dep is still IN_FLIGHT
- `test_move_program_valid` — move within constraints succeeds
- `test_move_program_invalid` — move violating constraints returns 409
- `test_file_lock_concurrent` — two concurrent writes don't clobber each other
- `test_dashboard_no_completed_waves` — uses estimates instead of velocity
- `test_round_trip_serialization` — save + load produces equivalent plan
