# Requirements Document

## Introduction

The Conversion Planning & Wave Orchestrator (PLAN) enables enterprise program managers to plan, sequence, and track the conversion of COBOL programs to Java across multi-year modernization projects. It consumes the existing dependency graph and per-program Equivalic complexity scores to compute dependency-aware conversion waves, supports the strangler fig migration pattern with interface stubs, tracks program conversion status, estimates LLM and human effort costs per wave, and provides executive dashboards for progress, cost, and timeline visibility.

## Glossary

- **Wave_Planner**: The backend service that computes optimal conversion waves from the dependency graph and Equivalic scores.
- **Wave**: A group of programs scheduled for conversion together in a single iteration, respecting dependency ordering.
- **Dependency_Graph**: The existing JSON structure (`{ programs, calls, files, metadata }`) produced by the Batch Orchestrator's Stage 3 dependency resolution.
- **Equivalic_Score**: The composite complexity score (0–100) computed by the Equivalic Complexity Score module, combining cyclomatic, Halstead, heuristic, and anti-pattern metrics.
- **T_Shirt_Size**: Classification of program conversion difficulty: AUTOMATED (≤30), STANDARD (30–50), COMPLEX (50–85), CRITICAL_RISK (>85).
- **Strangler_Fig_Bridge**: An interface stub that allows a converted Java program to communicate with a program that remains on the mainframe (or vice versa), enabling incremental migration.
- **Conversion_Status**: The state of a program in the migration lifecycle: NOT_STARTED, IN_FLIGHT, CONVERTED, BLOCKED, DEFERRED.
- **Dashboard_API**: The backend endpoint that aggregates wave plan data, progress metrics, cost projections, and timeline estimates for the executive dashboard.
- **Plan_UI**: The frontend page (`plan-conversion.html`) that renders the wave plan, progress tracking, and executive dashboard using Chart.js and D3.js.
- **Topological_Sort**: A linear ordering of the dependency graph such that for every directed edge (A calls B), B appears before A in the ordering.
- **Interface_Stub**: A generated code skeleton that bridges communication between a converted Java program and an unconverted COBOL program during the strangler fig migration.
- **LLM_Cost_Estimate**: The projected token consumption and associated cost for converting a program or wave using the LLM pipeline, derived from the Equivalic token_multiplier.

## Requirements

### Requirement 1: Dependency-Aware Wave Computation

**User Story:** As a program manager, I want conversion waves computed from the dependency graph using topological ordering, so that programs are converted in the correct dependency sequence.

#### Acceptance Criteria

1. WHEN a wave plan is requested for a project, THE Wave_Planner SHALL perform a Topological_Sort on the Dependency_Graph to determine program conversion order.
2. WHEN the Dependency_Graph contains circular dependencies, THE Wave_Planner SHALL identify all cycles and group the programs in each cycle into the same Wave.
3. THE Wave_Planner SHALL assign each program to exactly one Wave.
4. WHEN Program A depends on Program B (A calls B), THE Wave_Planner SHALL assign Program B to a Wave that is equal to or earlier than the Wave assigned to Program A.
5. THE Wave_Planner SHALL incorporate the Equivalic_Score and T_Shirt_Size of each program as a secondary grouping factor within dependency-valid orderings.
6. WHEN a dependency layer produces a sub-wave that exceeds a configurable capacity limit (default: 20 programs or 5000 LOC), THE Wave_Planner SHALL split that sub-wave into multiple sequential waves ordered by Equivalic_Score ascending (easiest programs first).
7. WHEN a wave plan is computed, THE Wave_Planner SHALL persist the plan as `wave_plan.json` in the project output directory (`backend_engine_cbl_java/output/{project_name}_{hash}/analysis/`).

### Requirement 2: Wave Effort and Cost Estimation

**User Story:** As a program manager, I want effort, LLM cost, and risk estimates per wave, so that I can allocate budget and resources accurately.

#### Acceptance Criteria

1. THE Wave_Planner SHALL compute the following metrics for each Wave: total lines of code, total estimated person-weeks, total LLM_Cost_Estimate, aggregate risk score, and program count.
2. THE Wave_Planner SHALL derive the LLM_Cost_Estimate for each program from the Equivalic conversion_risk `estimated_token_multiplier` and the program's lines of code.
3. THE Wave_Planner SHALL compute a testing effort estimate for each Wave based on the sum of adjusted_person_weeks multiplied by a configurable testing ratio (default 0.4).
4. THE Wave_Planner SHALL compute an aggregate risk score for each Wave as the weighted average of the Equivalic_Scores of the programs in that Wave, weighted by lines of code.
5. WHEN a Wave contains at least one program with T_Shirt_Size CRITICAL_RISK, THE Wave_Planner SHALL flag that Wave with a `requires_architect_review` indicator.

### Requirement 3: Strangler Fig Pattern Support

**User Story:** As an architect, I want to designate programs to remain on the mainframe while others are converted, so that the migration can proceed incrementally using the strangler fig pattern.

#### Acceptance Criteria

1. WHEN a program is marked with Conversion_Status DEFERRED, THE Wave_Planner SHALL exclude that program from all conversion Waves.
2. WHEN a converted program depends on a DEFERRED program, THE Wave_Planner SHALL generate an Interface_Stub entry in the wave plan specifying the caller, the callee, and the communication direction.
3. WHEN a DEFERRED program depends on a converted program, THE Wave_Planner SHALL generate an Interface_Stub entry for the reverse communication direction.
4. THE Wave_Planner SHALL include a `strangler_fig_bridges` array in the wave plan listing all required Interface_Stubs with caller name, callee name, direction (JAVA_TO_COBOL or COBOL_TO_JAVA), the Wave in which the stub is needed, and a `wrapper_type` field (null for JAVA_TO_COBOL, REST_API or MQ for COBOL_TO_JAVA indicating the wrapper needed for legacy COBOL to invoke the modernized Java service).
5. WHEN the user updates a program's Conversion_Status from DEFERRED to NOT_STARTED, THE Wave_Planner SHALL recompute the wave plan to include that program and remove the corresponding Interface_Stub entries.

### Requirement 4: Program Conversion Status Tracking

**User Story:** As a program manager, I want to track which programs are converted, in-flight, blocked, or not started, so that I can monitor migration progress in real time.

#### Acceptance Criteria

1. THE Dashboard_API SHALL maintain a Conversion_Status for each program in the project, with valid states: NOT_STARTED, IN_FLIGHT, CONVERTED, BLOCKED, DEFERRED.
2. WHEN a program's Conversion_Status is updated via the API, THE Dashboard_API SHALL persist the status change with a timestamp to the project's `conversion_status.json` file.
3. WHEN a program's Conversion_Status is set to BLOCKED, THE Dashboard_API SHALL require a `blocked_reason` field describing the blocking condition.
4. THE Dashboard_API SHALL expose a status summary endpoint returning counts per Conversion_Status and a list of programs per status.
5. WHEN all dependencies of a BLOCKED program have Conversion_Status CONVERTED or DEFERRED, THE Dashboard_API SHALL automatically transition that program's status to NOT_STARTED and record the transition. A DEFERRED dependency is considered satisfied because the Strangler_Fig_Bridge handles cross-boundary communication.

### Requirement 5: Wave Plan Editing and Reordering

**User Story:** As a program manager, I want to manually move programs between waves and reorder waves, so that I can adjust the plan based on business priorities.

#### Acceptance Criteria

1. WHEN the user moves a program from one Wave to another via the API, THE Wave_Planner SHALL validate that the move does not violate dependency ordering constraints.
2. IF a program move would violate a dependency constraint, THEN THE Wave_Planner SHALL reject the move and return an error message identifying the conflicting dependency.
3. WHEN the user reorders Waves, THE Wave_Planner SHALL validate that the new ordering preserves all dependency constraints across Waves.
4. WHEN a valid edit is applied, THE Wave_Planner SHALL recompute the effort, cost, and risk estimates for all affected Waves.
5. THE Wave_Planner SHALL maintain an edit history log recording each manual change with timestamp, user action, and previous state.

### Requirement 6: Executive Dashboard API

**User Story:** As an executive sponsor, I want a dashboard showing conversion progress, cost to date, and projected timeline, so that I can report status to stakeholders.

#### Acceptance Criteria

1. THE Dashboard_API SHALL return the following project-level metrics: percentage of programs converted, percentage of lines of code converted, total cost to date, projected total cost, projected completion date, and current Wave in progress.
2. THE Dashboard_API SHALL compute the projected completion date based on the average velocity of completed Waves (programs per week) applied to remaining Waves.
3. WHEN fewer than two Waves are completed, THE Dashboard_API SHALL compute the projected completion date using the effort estimates from the wave plan instead of velocity.
4. THE Dashboard_API SHALL return a time-series array of weekly progress snapshots containing: week number, cumulative programs converted, cumulative LOC converted, and cumulative cost.
5. THE Dashboard_API SHALL return a per-wave breakdown containing: wave identifier, status (PENDING, IN_PROGRESS, COMPLETED), program count, LOC, estimated cost, actual cost, start date, and end date.

### Requirement 7: Executive Dashboard Frontend

**User Story:** As a program manager, I want a visual dashboard with charts for progress, cost, and timeline, so that I can quickly assess project health.

#### Acceptance Criteria

1. THE Plan_UI SHALL render a progress summary section displaying: percentage of programs converted, percentage of LOC converted, count of programs per Conversion_Status, and the current active Wave.
2. THE Plan_UI SHALL render a line chart (using Chart.js) showing cumulative programs converted and cumulative LOC converted over time.
3. THE Plan_UI SHALL render a cost tracking section displaying: total estimated cost, cost to date, cost remaining, and a bar chart comparing estimated versus actual cost per Wave.
4. THE Plan_UI SHALL render a projected timeline section displaying the estimated completion date and a Gantt-style visualization (using D3.js) of Wave start and end dates.
5. THE Plan_UI SHALL render an interactive wave plan table listing each Wave with its programs, effort estimate, cost estimate, risk score, and status, with the ability to expand each Wave to see individual program details.
6. WHEN the user clicks a program in the wave plan table, THE Plan_UI SHALL display a detail panel showing the program's Equivalic_Score, T_Shirt_Size, Conversion_Status, dependencies, and estimated effort.

### Requirement 8: Wave Plan API Endpoints

**User Story:** As a frontend developer, I want RESTful API endpoints for wave plan operations, so that the Plan_UI can fetch and modify wave plans.

#### Acceptance Criteria

1. THE Dashboard_API SHALL expose a `GET /{project_id}/wave-plan` endpoint that returns the computed wave plan with all Waves, programs, effort estimates, cost estimates, and strangler fig bridges.
2. THE Dashboard_API SHALL expose a `POST /{project_id}/wave-plan/generate` endpoint that triggers wave plan computation from the current Dependency_Graph and Equivalic scores.
3. THE Dashboard_API SHALL expose a `PUT /{project_id}/wave-plan/programs/{program_name}/status` endpoint that updates a program's Conversion_Status.
4. THE Dashboard_API SHALL expose a `PUT /{project_id}/wave-plan/programs/{program_name}/wave` endpoint that moves a program to a different Wave.
5. THE Dashboard_API SHALL expose a `GET /{project_id}/wave-plan/dashboard` endpoint that returns the executive dashboard metrics (progress, cost, timeline, per-wave breakdown).
6. THE Dashboard_API SHALL follow the existing router pattern using `@router` decorators with session authentication via the `X-Session-ID` header.

### Requirement 9: Wave Plan Data Serialization

**User Story:** As a developer, I want the wave plan to be serialized to and deserialized from JSON reliably, so that plan state is persisted correctly across sessions.

#### Acceptance Criteria

1. THE Wave_Planner SHALL serialize the wave plan to JSON format containing: waves (array of wave objects), strangler_fig_bridges (array), conversion_statuses (object keyed by program name), metadata (generation timestamp, project_id, algorithm version), and edit_history (array).
2. THE Wave_Planner SHALL deserialize a previously saved wave plan JSON back into the internal wave plan data structure.
3. FOR ALL valid wave plan data structures, serializing then deserializing SHALL produce a data structure equivalent to the original (round-trip property).
4. WHEN the wave plan JSON file is missing or corrupted, THE Wave_Planner SHALL return a descriptive error and not crash the application.

### Requirement 10: Navigation and Integration

**User Story:** As a user, I want to navigate from the risk assessment page to the conversion planning page seamlessly, so that the workflow feels continuous.

#### Acceptance Criteria

1. WHEN the user clicks the "🚀 Plan Conversion" button on the risk assessment page, THE Plan_UI SHALL load at `/static/plan-conversion.html?project={projectId}` with the project context preserved.
2. THE Plan_UI SHALL fetch the wave plan data from the Dashboard_API on page load using the project ID from the URL query parameter.
3. IF the wave plan does not exist for the project, THEN THE Plan_UI SHALL display a "Generate Wave Plan" button that triggers wave plan computation via the API.
4. THE Plan_UI SHALL include navigation links back to the risk assessment page and other existing project pages, consistent with the existing navigation pattern.
