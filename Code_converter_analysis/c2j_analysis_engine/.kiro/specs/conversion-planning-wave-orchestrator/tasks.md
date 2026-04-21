# Implementation Tasks

## Task 1: Create WavePlannerService with core wave computation
- [x] Create `backend_engine_cbl_java/services/wave_planner_service.py`
- [x] Add `filelock` to project dependencies (pip install filelock)
- [x] Implement `__init__` with default WavePlanner config (testing_ratio=0.4, cost_per_1k_input_tokens=0.03, cost_per_1k_output_tokens=0.06, tokens_per_loc=4, max_programs_per_wave=20, max_loc_per_wave=5000) so the LLM cost engine has baseline numbers
- [x] Implement `_load_program_metrics`, `_build_adjacency_from_graph` (returns both forward and reverse adjacency)
- [x] Implement `_find_sccs` (Tarjan's algorithm)
- [x] Implement `_compute_dependency_layers` (BFS on condensation DAG)
- [x] Implement `_assign_waves` (layer + T-shirt sub-grouping, DEFERRED exclusion, wave capacity slicing with configurable `max_programs_per_wave=20` and `max_loc_per_wave=5000`)
- [x] Implement `_compute_wave_metrics` (effort, LLM cost, testing, risk, architect flag)
- [x] Implement `generate_wave_plan` orchestrator method
- [x] Implement `_save_wave_plan`, `_load_wave_plan`, and `_locked_read_modify_write` with `filelock.FileLock` (10s timeout, lock file = `wave_plan.json.lock`)
- [x] Verify: wave_plan.json is written to `{project_dir}/analysis/wave_plan.json`

Requirements: 1, 2, 9

## Task 2: Implement strangler fig bridge computation
- [x] Implement `_compute_strangler_fig_bridges` in WavePlannerService
- [x] Scan forward adjacency: converted program calls DEFERRED → JAVA_TO_COBOL bridge
- [x] Scan reverse adjacency: DEFERRED program calls converted → COBOL_TO_JAVA bridge with `wrapper_type` (REST_API or MQ) so legacy COBOL can invoke the modernized Java service
- [x] Generate bridge entries with caller, callee, direction, needed_in_wave, stub_complexity, wrapper_type
- [x] Integrate bridge computation into `generate_wave_plan`

Requirements: 3

## Task 3: Implement conversion status tracking
- [x] Implement `_load_conversion_statuses` and `_save_conversion_statuses`
- [x] Implement `update_program_status` with validation (BLOCKED requires reason)
- [x] Implement `_auto_unblock_dependents` — unblock when all callees are CONVERTED or DEFERRED (not just CONVERTED, since DEFERRED programs communicate via strangler fig bridges)
- [x] All status mutations use `_locked_read_modify_write` to prevent race conditions
- [x] Initialize all programs to NOT_STARTED on first wave plan generation
- [x] Persist status history with timestamps

Requirements: 4

## Task 4: Implement wave editing with dependency validation
- [x] Implement `_validate_dependency_constraints` (check callee/caller wave indices)
- [x] Implement `move_program_to_wave` with constraint validation
- [x] All wave mutations use `_locked_read_modify_write` to prevent race conditions
- [x] Recompute metrics for affected waves after valid move
- [x] Record edit in `edit_history` array with timestamp and previous state

Requirements: 5

## Task 5: Implement executive dashboard metrics
- [x] Implement `get_dashboard_metrics` aggregation method
- [x] Implement `_compute_velocity` (programs per week from completed waves)
- [x] Implement `_project_completion_date` (velocity-based or estimate-based)
- [x] Compute progress (% programs, % LOC, status counts)
- [x] Compute cost (estimated, actual, remaining, per-wave)
- [x] Compute timeline (per-wave start/end, projected completion)
- [x] Build weekly_snapshots time series

Requirements: 6

## Task 6: Add API endpoints to router
- [x] Add `ProgramStatusUpdate` and `ProgramWaveMove` Pydantic models to `api/models/schemas.py`
- [x] Add `POST /{project_id}/wave-plan/generate` endpoint to `cobol_conversion_modular.py`
- [x] Add `GET /{project_id}/wave-plan` endpoint
- [x] Add `PUT /{project_id}/wave-plan/programs/{program_name}/status` endpoint
- [x] Add `PUT /{project_id}/wave-plan/programs/{program_name}/wave` endpoint
- [x] Add `GET /{project_id}/wave-plan/dashboard` endpoint
- [x] All endpoints follow existing session auth pattern with `X-Session-ID` header

Requirements: 8

## Task 7: Create plan-conversion.html page structure
- [x] Create `Frontend2/plan-conversion.html` with nav bar (Plan Conversion active)
- [x] Add plan header section with project name and "Generate Wave Plan" / "Regenerate" buttons
- [x] Add progress summary section (status counts, % converted, current wave)
- [x] Add progress chart section (Chart.js line chart placeholder)
- [x] Add cost tracking section (cost cards + bar chart placeholder)
- [x] Add timeline section (D3.js Gantt placeholder + projected date)
- [x] Add wave plan table section (accordion with expand/collapse)
- [x] Add strangler fig bridges table section
- [x] Add program detail slide-out panel (hidden by default)
- [x] Add navigation links to risk assessment and other project pages
- [x] Include Chart.js and D3.js script tags

Requirements: 7, 10

## Task 8: Create plan-conversion.css styles
- [x] Create `Frontend2/plan-conversion.css`
- [x] Style progress summary cards (status badges with colors per status)
- [x] Style cost tracking cards and chart containers
- [x] Style Gantt timeline container
- [x] Style wave accordion (expand/collapse, wave header with metrics)
- [x] Style program detail slide-out panel
- [x] Style strangler fig bridges table
- [x] Style "Generate Wave Plan" button (consistent with risk assessment CTA)
- [x] Ensure consistent look with risk-assessment.css and styles.css

Requirements: 7, 10

## Task 9: Implement plan-conversion.js core loading and wave table
- [x] Create `Frontend2/plan-conversion.js`
- [x] Implement `getSessionHeaders()`, session validation, URL param parsing
- [x] Implement `loadWavePlan()` — fetch GET /wave-plan, handle 404 (show generate button)
- [x] Implement `generateWavePlan()` — POST /wave-plan/generate, reload on success
- [x] Implement `populateWaveTable(data)` — render wave accordion with programs
- [x] Implement `showProgramDetail(programName)` — slide-out panel with Equivalic details
- [x] Implement `populateStranglerFig(data)` — render bridges table with direction, wrapper_type (REST_API/MQ for COBOL_TO_JAVA bridges)
- [x] Implement `updateProgramStatus(name, status)` — PUT status, refresh UI
- [x] Implement `moveProgramToWave(name, waveId)` — PUT wave, handle 409 constraint errors and 503 lock timeout (auto-retry after 3s)
- [x] Add navigation link updates with project context

Requirements: 7.5, 7.6, 8, 10

## Task 10: Implement dashboard charts and visualizations
- [x] Implement `populateProgressSummary(data)` — status counts, % bars, current wave
- [x] Implement `renderProgressChart(data)` — Chart.js line chart (cumulative programs + LOC)
- [x] Implement `populateCostTracking(data)` — cost cards + Chart.js bar (estimated vs actual per wave)
- [x] Implement `renderGanttTimeline(data)` — D3.js horizontal bar Gantt with wave start/end dates
- [x] Wire up ResizeObserver on the Gantt SVG container so the D3.js visualization redraws correctly on window/panel resize (D3 SVGs distort without this)
- [x] Implement `refreshDashboard()` — fetch GET /wave-plan/dashboard, update all sections
- [x] Handle empty states (no completed waves, no snapshots)

Requirements: 7.1, 7.2, 7.3, 7.4
