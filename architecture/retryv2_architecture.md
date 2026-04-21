# Retry Engine V2 — Architecture

Date: April 2026
Status: Implemented
Source: `retry_orchestrator.py`, `retry_strategy.py`, `service_generator.py`, `snapshot_manager.py`, `runner.py`, `api/app.py`

---

## 1. Overview

The Retry Engine V2 provides targeted, program-scoped retry with method-level freeze, automatic rollback, and diminishing-returns detection. It operates exclusively on a single failed COBOL program at a time — never the full wave — and supports five strategies ranging from full pipeline re-execution to surgical method-level regeneration.

```text
┌─────────────────────────────────────────────────────────────────────────────────┐
│                           RETRY ENGINE V2 — SYSTEM CONTEXT                      │
│                                                                                 │
│  ┌──────────┐    POST /retry-program     ┌──────────────────────────────────┐   │
│  │ Frontend │ ──────────────────────────▶ │  Conversion API (:8001)          │   │
│  │ Dashboard│ ◀────── SSE events ──────── │  api/app.py                      │   │
│  └──────────┘    RetryResult JSON        └──────────┬───────────────────────┘   │
│                                                      │                          │
│                                                      ▼                          │
│                                           ┌──────────────────────┐              │
│                                           │  RetryOrchestrator   │              │
│                                           │  (single program)    │              │
│                                           └─────────┬────────────┘              │
│                                                     │                           │
│                          ┌──────────────────────────┼──────────────────┐        │
│                          ▼                          ▼                  ▼        │
│               ┌──────────────────┐    ┌──────────────────┐  ┌──────────────┐   │
│               │ ConversionEngine │    │ SnapshotManager  │  │ wave_plan    │   │
│               │ (scoped to 1     │    │ (create/restore/ │  │ .json        │   │
│               │  program's IR)   │    │  method extract) │  │ (FileLock)   │   │
│               └────────┬─────────┘    └──────────────────┘  └──────────────┘   │
│                        │                                                        │
│           ┌────────────┼────────────┐                                           │
│           ▼            ▼            ▼                                           │
│    ┌────────────┐ ┌─────────┐ ┌─────────┐                                     │
│    │ Service    │ │ Gate C  │ │ Gate D  │                                     │
│    │ Generator  │ │ Type    │ │ Compile │                                     │
│    │ (freeze or │ │ Check   │ │ + Heal  │                                     │
│    │  regen)    │ │         │ │         │                                     │
│    └────────────┘ └─────────┘ └─────────┘                                     │
└─────────────────────────────────────────────────────────────────────────────────┘
```


---

## 2. API Contract

```text
POST /retry-program

  Request:
  ┌──────────────────────────────────────────────────────────────┐
  │  {                                                           │
  │    "program_name":      "ORDINV",                            │
  │    "wave_plan_path":    "/path/to/wave_plan.json",           │
  │    "artifacts_base_dir":"/path/to/analysis/artifacts",       │
  │    "output_dir":        "/path/to/generated/output",         │
  │    "config_path":       "/path/to/config.yaml"  (optional),  │
  │    "strategy":          "method_level"           (optional),  │
  │    "project_id":        "proj-123"               (optional)  │
  │  }                                                           │
  └──────────────────────────────────────────────────────────────┘

  Response (200):
  ┌──────────────────────────────────────────────────────────────┐
  │  {                                                           │
  │    "success":              true/false,                       │
  │    "program_name":         "ORDINV",                         │
  │    "strategy_used":        "method_level",                   │
  │    "gate_results":         { "gate_b":"pass", ... },         │
  │    "compilation_status":   true/false,                       │
  │    "error_count_before":   4,                                │
  │    "error_count_after":    1,                                │
  │    "comparison":           { "before":{...}, "after":{...} },│
  │    "retry_count":          2,                                │
  │    "regression_detected":  false,                            │
  │    "rollback_available":   true,                             │
  │    "latest_snapshot_id":   "snap_20260406_143022_a1b2",      │
  │    "auto_rolled_back":     false,                            │
  │    "rollback_reason":      null                              │
  │  }                                                           │
  └──────────────────────────────────────────────────────────────┘

  Error Responses:
  ┌──────────┬──────────────────────────────────────────────────┐
  │  409     │  FrozenMarkerMissing — shared module not built   │
  │  409     │  ConcurrencyConflict — program already IN_FLIGHT │
  │  422     │  DiminishingReturnsWarning — fix_rate < 10% x2   │
  │  422     │  Invalid strategy name                           │
  │  404     │  Program not found in wave plan / IR              │
  │  500     │  Pipeline crash                                  │
  └──────────┴──────────────────────────────────────────────────┘
```

---

## 3. Retry Strategies

The engine auto-detects the optimal strategy from the `gate_failed` field in `conversion_report.json`, or accepts a caller override.

```text
┌──────────────────────────────────────────────────────────────────────────┐
│                        STRATEGY SELECTION                                 │
│                                                                          │
│  conversion_report.json → gate_failed                                    │
│                                                                          │
│       ┌──────────┐    ┌──────────┐    ┌──────────┐    ┌──────────┐      │
│       │ Gate A/B │    │ Gate C   │    │ Gate D   │    │ Gate E   │      │
│       │ failed   │    │ failed   │    │ failed   │    │ failed   │      │
│       └────┬─────┘    └────┬─────┘    └────┬─────┘    └────┬─────┘      │
│            │               │               │               │            │
│            ▼               ▼               ▼               ▼            │
│       FULL_PIPELINE   FROM_GATE_B   FROM_GATE_B_     GATE_E_ONLY       │
│       (re-run A→E)    (B→E with     ENHANCED         (re-run tests     │
│                        type hints)  (B→E + feedback    only)            │
│                                      + learning                         │
│                                      cache)                             │
│                                                                          │
│       METHOD_LEVEL — available via caller override only                  │
│       (freeze working methods, regenerate only failed ones)              │
│                                                                          │
│       Unknown / missing gate_failed → defaults to FULL_PIPELINE          │
└──────────────────────────────────────────────────────────────────────────┘
```

### Strategy Capabilities

```text
┌──────────────────────┬──────────┬──────────┬──────────┬──────────┬──────────┐
│                      │ FULL_    │ FROM_    │ FROM_B_  │ GATE_E_  │ METHOD_  │
│                      │ PIPELINE │ GATE_B   │ ENHANCED │ ONLY     │ LEVEL    │
├──────────────────────┼──────────┼──────────┼──────────┼──────────┼──────────┤
│ Phase A (shared mod) │ skip     │ skip     │ skip     │ skip     │ skip     │
│ Gate B (LLM regen)   │ ALL meth │ ALL meth │ ALL meth │ skip     │ FAILED   │
│                      │          │          │          │          │ ONLY     │
│ Gate C (type check)  │ ✓        │ ✓        │ ✓        │ skip     │ ✓        │
│ Gate D (compile+heal)│ ✓        │ ✓        │ ✓        │ skip     │ ✓        │
│ Gate E (test)        │ ✓        │ ✓        │ ✓        │ ✓        │ ✓        │
│ gate_d_feedback      │ loaded   │ —        │ loaded   │ —        │ loaded   │
│ learning cache       │ —        │ —        │ pre-pop  │ —        │ pre-pop  │
│ method scope file    │ —        │ —        │ —        │ —        │ written  │
│ error context JSON   │ written  │ written  │ written  │ —        │ written  │
│ config overrides     │ written  │ written  │ written  │ —        │ written  │
│ Auto-rollback        │ ✓        │ ✓        │ ✓        │ ✓        │ ✓        │
├──────────────────────┼──────────┼──────────┼──────────┼──────────┼──────────┤
│ Typical LLM calls    │ ~15      │ ~15      │ ~15      │ 0        │ 2-3      │
│ Typical cost         │ ~$1.50   │ ~$1.50   │ ~$1.50   │ $0       │ ~$0.20   │
│ Regression risk      │ HIGH     │ HIGH     │ MEDIUM   │ NONE     │ LOW      │
└──────────────────────┴──────────┴──────────┴──────────┴──────────┴──────────┘
```


---

## 4. Retry Lifecycle

The orchestrator executes a 6-step lifecycle for every retry attempt.

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│                     RETRY LIFECYCLE (execute_retry)                           │
│                                                                              │
│  ┌─── STEP 1: PRECONDITION CHECKS ──────────────────────────────────────┐   │
│  │                                                                       │   │
│  │  is_shared_module_frozen()?  ── NO ──▶ HTTP 409                      │   │
│  │  program status IN_FLIGHT?   ── YES ─▶ HTTP 409                      │   │
│  │  fix_rate < 10% last 2?      ── YES ─▶ HTTP 422                      │   │
│  │                                                                       │   │
│  └───────────────────────────────────────────────────────────────────────┘   │
│       │ all pass                                                             │
│       ▼                                                                      │
│  ┌─── STEP 2: CAPTURE STATE + SELECT STRATEGY ──────────────────────────┐   │
│  │                                                                       │   │
│  │  before = load_before_snapshot(program)                               │   │
│  │     → gate_failed, compilation_error_count, error_types,              │   │
│  │       error_scope, semantic_coverage_pct, test_pass_count             │   │
│  │                                                                       │   │
│  │  snapshot_id = SnapshotManager.create_snapshot(program)               │   │
│  │     → copies module src/ + reports to snapshots/{PROGRAM}/{id}/       │   │
│  │     → prunes old snapshots (retention_limit=3)                        │   │
│  │                                                                       │   │
│  │  strategy = select_retry_strategy(program, output_dir)                │   │
│  │     → auto-detect from gate_failed OR use caller override             │   │
│  │                                                                       │   │
│  └───────────────────────────────────────────────────────────────────────┘   │
│       │                                                                      │
│       ▼                                                                      │
│  ┌─── STEP 3: LOCK + NOTIFY ────────────────────────────────────────────┐   │
│  │                                                                       │   │
│  │  _set_program_status(program, "IN_FLIGHT")  ◄── FileLock on wave_plan│   │
│  │  _emit_event({ event_type: "retry_start", program, strategy })       │   │
│  │                                                                       │   │
│  └───────────────────────────────────────────────────────────────────────┘   │
│       │                                                                      │
│       ▼                                                                      │
│  ┌─── STEP 4: EXECUTE PIPELINE ─────────────────────────────────────────┐   │
│  │                                                                       │   │
│  │  _run_pipeline(program, strategy, errors, before_snapshot)            │   │
│  │     → writes retry artifacts (error context, config overrides, scope) │   │
│  │     → calls run_conversion(program_name=X)  ◄── single-program scope │   │
│  │     → ConversionEngine scoped to one IR                               │   │
│  │     → ServiceGenerator freezes or regenerates per method              │   │
│  │     → Gate B → C → D → E                                             │   │
│  │     → returns (gate_results, compilation_status)                      │   │
│  │                                                                       │   │
│  └───────────────────────────────────────────────────────────────────────┘   │
│       │                                                                      │
│       ▼                                                                      │
│  ┌─── STEP 5: COMPARE + AUTO-ROLLBACK ──────────────────────────────────┐   │
│  │                                                                       │   │
│  │  after = load_before_snapshot(program)  ◄── re-read post-pipeline     │   │
│  │                                                                       │   │
│  │  err_before vs err_after                                              │   │
│  │     │                                                                 │   │
│  │     ├── err_after > err_before (regression)                           │   │
│  │     │      → SnapshotManager.restore_snapshot(program, snapshot_id)   │   │
│  │     │      → _set_program_status(program, pre_retry_status)           │   │
│  │     │      → auto_rolled_back = True                                  │   │
│  │     │                                                                 │   │
│  │     └── err_after <= err_before (improvement or same)                 │   │
│  │            → _set_program_status(program, "CONVERTED" or "FAILED")    │   │
│  │            → keep new output                                          │   │
│  │                                                                       │   │
│  └───────────────────────────────────────────────────────────────────────┘   │
│       │                                                                      │
│       ▼                                                                      │
│  ┌─── STEP 6: RECORD + RETURN ──────────────────────────────────────────┐   │
│  │                                                                       │   │
│  │  _append_retry_history(program, strategy, success,                    │   │
│  │      error_count_before, error_count_after)                           │   │
│  │     → computes fix_rate, writes to wave_plan.json history[]           │   │
│  │                                                                       │   │
│  │  _emit_event({ event_type: "retry_complete", ... })                   │   │
│  │                                                                       │   │
│  │  return RetryResult { success, comparison, regression_detected,       │   │
│  │      auto_rolled_back, rollback_reason, latest_snapshot_id, ... }     │   │
│  │                                                                       │   │
│  └───────────────────────────────────────────────────────────────────────┘   │
└──────────────────────────────────────────────────────────────────────────────┘
```


---

## 5. Pipeline Execution Detail

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│                     _run_pipeline(program, strategy)                          │
│                                                                              │
│  ┌─── PHASE 1: PREPARE RETRY ARTIFACTS ─────────────────────────────────┐   │
│  │                                                                       │   │
│  │  For FULL / FROM_B / FROM_B_ENHANCED / METHOD_LEVEL:                  │   │
│  │     _load_gate_d_feedback()                                           │   │
│  │        → reads gate_d_feedback.json (error patterns from prior run)   │   │
│  │                                                                       │   │
│  │  For FROM_B_ENHANCED / METHOD_LEVEL:                                  │   │
│  │     _prepopulate_learning_cache(program)                              │   │
│  │        → seeds IntraRunLearningCache with prior error patterns        │   │
│  │                                                                       │   │
│  │  For METHOD_LEVEL only:                                               │   │
│  │     _write_method_scope_file(program, error_scope)                    │   │
│  │        → extracts manual_review_methods from conversion_report.json   │   │
│  │        → writes retry_method_scope.json with scope + failed_methods   │   │
│  │                                                                       │   │
│  │  For all (except GATE_E_ONLY):                                        │   │
│  │     _write_retry_error_context(program)                               │   │
│  │        → up to 30 prior compilation errors → retry_error_context.json │   │
│  │     _write_retry_config_overrides()                                   │   │
│  │        → higher Gate D budget (max_iterations: 3→6)                   │   │
│  │                                                                       │   │
│  └───────────────────────────────────────────────────────────────────────┘   │
│       │                                                                      │
│       ▼                                                                      │
│  ┌─── PHASE 2: CONVERSION (single-program scope) ──────────────────────┐    │
│  │                                                                      │    │
│  │  run_conversion(                                                     │    │
│  │      artifacts_dir, output_dir, config_path,                         │    │
│  │      program_name = "ORDINV",          ◄── scopes IR to 1 program   │    │
│  │      consolidated_architecture = {...}                               │    │
│  │  )                                                                   │    │
│  │       │                                                              │    │
│  │       ▼                                                              │    │
│  │  ConversionEngine                                                    │    │
│  │       │  ir_files = { "ORDINV": ir_data }  ◄── only this program    │    │
│  │       │  os.environ["CONVERSION_OUTPUT_DIR"] = output_dir            │    │
│  │       │                                                              │    │
│  │       ▼                                                              │    │
│  │  engine.generate_all()                                               │    │
│  │       │                                                              │    │
│  │       ├──▶ ServiceGenerator (Gate B)                                 │    │
│  │       │      reads retry_method_scope.json                           │    │
│  │       │      builds frozen method cache from snapshot                │    │
│  │       │      per paragraph: freeze or regenerate (see §6)            │    │
│  │       │                                                              │    │
│  │       ├──▶ Gate C: type consistency repairs                          │    │
│  │       │                                                              │    │
│  │       ├──▶ Gate D: compile + deterministic healing                   │    │
│  │       │      (with higher iteration budget from overrides)           │    │
│  │       │                                                              │    │
│  │       └──▶ Gate E: test generation + mvn test                        │    │
│  │                                                                      │    │
│  │  For GATE_E_ONLY: skips B/C/D, re-runs conversion for test phase    │    │
│  │                                                                      │    │
│  └──────────────────────────────────────────────────────────────────────┘    │
│                                                                              │
│  Returns (gate_results, compilation_status)                                  │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## 6. Method-Level Freeze Architecture

The METHOD_LEVEL strategy is the most cost-efficient path. It freezes working methods from a snapshot and only regenerates methods with compilation errors.

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│                    METHOD-LEVEL FREEZE FLOW                                   │
│                                                                              │
│  ┌─── A: SCOPE DETERMINATION (RetryOrchestrator) ──────────────────────┐    │
│  │                                                                      │    │
│  │  load_before_snapshot() classifies error_scope:                      │    │
│  │                                                                      │    │
│  │  ┌─────────────────────────────┐   ┌─────────────────────────────┐   │    │
│  │  │  CLASS-LEVEL errors:        │   │  METHOD-LOCAL errors:        │   │    │
│  │  │  • IMPORT_POISON            │   │  • CONTRACT_MISMATCH        │   │    │
│  │  │  • Missing Package          │   │  • TYPE_DRIFT               │   │    │
│  │  │  • Missing Import           │   │  • CONSTRUCTOR              │   │    │
│  │  │                             │   │  • ARITHMETIC               │   │    │
│  │  │  → scope = "class_level"    │   │                             │   │    │
│  │  │  → ALL methods regenerated  │   │  → scope = "method_local"   │   │    │
│  │  │    (freeze disabled)        │   │  → ONLY failed methods      │   │    │
│  │  │                             │   │    regenerated               │   │    │
│  │  └─────────────────────────────┘   └─────────────────────────────┘   │    │
│  │                                                                      │    │
│  │  _write_method_scope_file() → retry_method_scope.json:              │    │
│  │  {                                                                   │    │
│  │    "program_name": "ORDINV",                                         │    │
│  │    "scope": "method_local",                                          │    │
│  │    "failed_methods": ["checkInventory", "updateInventory"]           │    │
│  │  }                                                                   │    │
│  │  (failed_methods extracted from gate_d.manual_review_methods)        │    │
│  │                                                                      │    │
│  └──────────────────────────────────────────────────────────────────────┘    │
│       │                                                                      │
│       ▼                                                                      │
│  ┌─── B: FROZEN CACHE BUILD (ServiceGenerator) ────────────────────────┐    │
│  │                                                                      │    │
│  │  _load_retry_method_scope(output_dir, program)                       │    │
│  │     → validates program_name, returns scope + failed_methods         │    │
│  │                                                                      │    │
│  │  _build_frozen_method_cache(program, snapshot_manager)               │    │
│  │     → SnapshotManager.read_all_methods_from_snapshot(program)        │    │
│  │     → finds {Program}Service.java in latest snapshot                 │    │
│  │     → parses Java via brace-counting extractor                       │    │
│  │     → returns Dict[method_name → full_method_body_string]            │    │
│  │                                                                      │    │
│  └──────────────────────────────────────────────────────────────────────┘    │
│       │                                                                      │
│       ▼                                                                      │
│  ┌─── C: PER-PARAGRAPH DECISION LOOP ──────────────────────────────────┐    │
│  │                                                                      │    │
│  │  ORDINV: 10 paragraphs/methods                                       │    │
│  │                                                                      │    │
│  │  initProgram      ─── NOT in failed_methods ──▶ FROZEN ✅  (no LLM) │    │
│  │  validateOrder    ─── NOT in failed_methods ──▶ FROZEN ✅  (no LLM) │    │
│  │  checkInventory   ─── IN failed_methods     ──▶ REGEN  🔄  (LLM)   │    │
│  │  updateInventory  ─── IN failed_methods     ──▶ REGEN  🔄  (LLM)   │    │
│  │  insertOrder      ─── NOT in failed_methods ──▶ FROZEN ✅  (no LLM) │    │
│  │  insertBackorder  ─── NOT in failed_methods ──▶ FROZEN ✅  (no LLM) │    │
│  │  writeUpdated     ─── NOT in failed_methods ──▶ FROZEN ✅  (no LLM) │    │
│  │  handleError      ─── NOT in failed_methods ──▶ FROZEN ✅  (no LLM) │    │
│  │  closeFiles       ─── NOT in failed_methods ──▶ FROZEN ✅  (no LLM) │    │
│  │  mainLoop         ─── NOT in failed_methods ──▶ FROZEN ✅  (no LLM) │    │
│  │                                                                      │    │
│  │  Fallback: if a frozen method is NOT found in snapshot cache,        │    │
│  │  it falls back to LLM regeneration (logged as "fallback").           │    │
│  │                                                                      │    │
│  │  Result: 8 frozen + 2 regenerated = ~$0.20 cost, 0% regression risk │    │
│  │                                                                      │    │
│  └──────────────────────────────────────────────────────────────────────┘    │
│       │                                                                      │
│       ▼                                                                      │
│  ┌─── D: AUDIT TRACE ──────────────────────────────────────────────────┐    │
│  │                                                                      │    │
│  │  method_freeze_trace.json:                                           │    │
│  │  {                                                                   │    │
│  │    "program_name": "ORDINV",                                         │    │
│  │    "scope": "method_local",                                          │    │
│  │    "frozen_methods": ["initProgram","validateOrder",...],             │    │
│  │    "regenerated_methods": ["checkInventory","updateInventory"],       │    │
│  │    "fallback_methods": [],                                           │    │
│  │    "total_methods": 10                                               │    │
│  │  }                                                                   │    │
│  │                                                                      │    │
│  └──────────────────────────────────────────────────────────────────────┘    │
└──────────────────────────────────────────────────────────────────────────────┘
```


---

## 7. Snapshot Manager

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│                         SNAPSHOT MANAGER                                      │
│                                                                              │
│  Disk Layout:                                                                │
│  output_dir/                                                                 │
│  ├── ordinv-module/                     ◄── live program module              │
│  │   └── src/main/java/...                                                  │
│  ├── snapshots/                         ◄── snapshot storage                 │
│  │   └── ORDINV/                                                            │
│  │       ├── snap_20260406_143022_a1b2/                                     │
│  │       │   ├── manifest.json          ◄── timestamp + before_metrics      │
│  │       │   ├── src/                   ◄── full copy of module src/         │
│  │       │   └── reports/               ◄── compilation.log, etc.           │
│  │       ├── snap_20260406_150115_c3d4/                                     │
│  │       └── snap_20260406_153200_e5f6/                                     │
│  └── active_snapshot_ORDINV.json        ◄── pointer to latest snapshot      │
│                                                                              │
│  Operations:                                                                 │
│  ┌────────────────────────────────────────────────────────────────────────┐  │
│  │  create_snapshot(program, before_metrics)                              │  │
│  │     → mkdir snapshots/{PROGRAM}/{id}/                                 │  │
│  │     → copytree(module/src → snapshot/src)                             │  │
│  │     → copy reports                                                    │  │
│  │     → write manifest.json                                             │  │
│  │     → prune old snapshots (keep latest N, default 3)                  │  │
│  │     → return snapshot_id                                              │  │
│  ├────────────────────────────────────────────────────────────────────────┤  │
│  │  restore_snapshot(program, snapshot_id)                                │  │
│  │     → rm module/src                                                   │  │
│  │     → copytree(snapshot/src → module/src)                             │  │
│  │     → restore reports                                                 │  │
│  ├────────────────────────────────────────────────────────────────────────┤  │
│  │  read_all_methods_from_snapshot(program)                               │  │
│  │     → find {Program}Service.java in latest snapshot                   │  │
│  │     → parse Java with brace-counting method extractor                 │  │
│  │     → return Dict[method_name, method_body_string]                    │  │
│  │     → used by ServiceGenerator for method-level freeze                │  │
│  └────────────────────────────────────────────────────────────────────────┘  │
│                                                                              │
│  Retention: configurable via SNAPSHOT_RETENTION_LIMIT env var (default 3)    │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## 8. Auto-Rollback

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│                        AUTO-ROLLBACK DECISION                                 │
│                                                                              │
│  After pipeline completes:                                                   │
│                                                                              │
│  err_before = before["compilation_error_count"]                              │
│  err_after  = after["compilation_error_count"]                               │
│                                                                              │
│  regression = (err_after > err_before) AND (err_before > 0)                  │
│                                                                              │
│                    ┌──────────────────┐                                      │
│                    │  err_after vs    │                                      │
│                    │  err_before      │                                      │
│                    └────────┬─────────┘                                      │
│                             │                                                │
│              ┌──────────────┴──────────────┐                                │
│              │                             │                                │
│              ▼                             ▼                                │
│     err_after > err_before        err_after <= err_before                   │
│     (REGRESSION)                  (IMPROVEMENT or SAME)                     │
│              │                             │                                │
│              ▼                             ▼                                │
│  ┌───────────────────────┐    ┌───────────────────────┐                    │
│  │  ROLLBACK              │    │  KEEP RESULT           │                    │
│  │                        │    │                        │                    │
│  │  restore_snapshot()    │    │  set status =          │                    │
│  │  revert wave_plan      │    │  CONVERTED or FAILED   │                    │
│  │  status to pre-retry   │    │                        │                    │
│  │                        │    │  snapshot kept for      │                    │
│  │  auto_rolled_back=True │    │  manual rollback        │                    │
│  │  rollback_reason=      │    │                        │                    │
│  │  "Regression: 4→34"    │    │  rollback_available=   │                    │
│  │                        │    │  True                   │                    │
│  └───────────────────────┘    └───────────────────────┘                    │
│                                                                              │
│  Guarantee: retries can never leave the program in a worse state.            │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## 9. Diminishing Returns Detection

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│                     STOP CONDITION: DIMINISHING RETURNS                       │
│                                                                              │
│  wave_plan.json → conversion_statuses.{PROGRAM}.history[]                    │
│                                                                              │
│  Each retry entry records fix_rate:                                          │
│     fix_rate = max(0, err_before - err_after) / err_before                   │
│                                                                              │
│  ┌──────────────────────────────────────────────────────────────────┐        │
│  │  history:                                                        │        │
│  │  ┌─────────┐  ┌─────────┐  ┌─────────┐                         │        │
│  │  │ retry 1 │  │ retry 2 │  │ retry 3 │                         │        │
│  │  │ fix_rate│  │ fix_rate│  │ fix_rate│                         │        │
│  │  │  = 50%  │  │  = 8%   │  │  = 5%   │                         │        │
│  │  └─────────┘  └─────────┘  └─────────┘                         │        │
│  │                    ▲             ▲                               │        │
│  │                    └─────┬───────┘                               │        │
│  │                          │                                      │        │
│  │                   both < 10%                                    │        │
│  │                          │                                      │        │
│  │                          ▼                                      │        │
│  │              DiminishingReturnsWarning                           │        │
│  │              HTTP 422: "Manual intervention recommended"         │        │
│  └──────────────────────────────────────────────────────────────────┘        │
│                                                                              │
│  Requires at least 2 retry entries with recorded fix_rate before triggering. │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## 10. Error Context Injection

Prior compilation errors flow from the orchestrator through file artifacts into the LLM prompt.

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│                    ERROR CONTEXT FLOW                                         │
│                                                                              │
│  RetryOrchestrator                                                           │
│       │                                                                      │
│       ├── _write_retry_error_context(program)                                │
│       │      reads conversion_report.json                                    │
│       │      extracts up to 30 compilation errors                            │
│       │      writes → retry_error_context.json                               │
│       │                                                                      │
│       ├── _write_retry_config_overrides()                                    │
│       │      writes → retry_config_overrides.json                            │
│       │      (Gate D max_iterations: 3 → 6)                                  │
│       │                                                                      │
│       ├── _prepopulate_learning_cache(program)                               │
│       │      seeds IntraRunLearningCache with prior error patterns           │
│       │      (FROM_B_ENHANCED and METHOD_LEVEL only)                         │
│       │                                                                      │
│       └── os.environ["CONVERSION_OUTPUT_DIR"] = output_dir                   │
│                                                                              │
│                          │                                                   │
│                          ▼                                                   │
│                                                                              │
│  ConversionEngine.generate_all()                                             │
│       │                                                                      │
│       ▼                                                                      │
│  ServiceGenerator → PromptBuilder                                            │
│       │                                                                      │
│       │  reads retry_error_context.json from CONVERSION_OUTPUT_DIR           │
│       │  injects prior errors into Gate B prompt:                            │
│       │  "⚠️ PRIOR COMPILATION ERRORS — MUST AVOID THESE MISTAKES..."        │
│       │                                                                      │
│       ▼                                                                      │
│  LLM receives method-generation prompt with:                                 │
│  • prior compilation errors (file, line, message)                            │
│  • accumulated learning cache patterns                                       │
│  • gate_d_feedback error patterns                                            │
│                                                                              │
│  Gate D receives:                                                            │
│  • higher iteration budget (6 instead of 3)                                  │
│  • more room for deterministic healers to resolve errors                     │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## 11. Concurrency Model

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│                       CONCURRENCY + STATE MANAGEMENT                         │
│                                                                              │
│  wave_plan.json is the single source of truth for program status.            │
│  All access is serialized via FileLock with exponential backoff.             │
│                                                                              │
│  ┌──────────┐     ┌──────────┐     ┌──────────┐                            │
│  │ Retry    │     │ Retry    │     │ Frontend │                            │
│  │ ORDINV   │     │ ORDVAL   │     │ polling  │                            │
│  └────┬─────┘     └────┬─────┘     └────┬─────┘                            │
│       │                │                │                                   │
│       ▼                ▼                ▼                                   │
│  ┌──────────────────────────────────────────────────────┐                   │
│  │           wave_plan.json.lock (FileLock)              │                   │
│  │           Backoff: 1s → 2s → 4s → RuntimeError       │                   │
│  └──────────────────────────────────────────────────────┘                   │
│       │                │                │                                   │
│       ▼                ▼                ▼                                   │
│  ┌──────────────────────────────────────────────────────┐                   │
│  │  wave_plan.json                                      │                   │
│  │  conversion_statuses:                                │                   │
│  │    ORDINV: { status: "IN_FLIGHT", history: [...] }   │                   │
│  │    ORDVAL: { status: "CONVERTED", history: [...] }   │                   │
│  └──────────────────────────────────────────────────────┘                   │
│                                                                              │
│  Status Transitions:                                                         │
│                                                                              │
│  FAILED ──┐                                                                 │
│            ├──▶ IN_FLIGHT ──┬──▶ CONVERTED  (success)                       │
│  CONVERTED┘                 ├──▶ FAILED     (pipeline error)                │
│                             └──▶ {previous} (auto-rollback)                 │
│                                                                              │
│  Concurrent retry on same program → HTTP 409 ConcurrencyConflict            │
│  Concurrent retries on different programs → allowed (separate status keys)   │
└──────────────────────────────────────────────────────────────────────────────┘
```


---

## 12. End-to-End Sequence

```text
Frontend          API (:8001)        RetryOrchestrator    ConversionEngine    ServiceGenerator    SnapshotManager
   │                  │                     │                    │                   │                  │
   │  POST /retry-    │                     │                    │                   │                  │
   │  program         │                     │                    │                   │                  │
   │  {ORDINV,        │                     │                    │                   │                  │
   │   method_level}  │                     │                    │                   │                  │
   │─────────────────▶│                     │                    │                   │                  │
   │                  │  execute_retry()     │                    │                   │                  │
   │                  │────────────────────▶│                    │                   │                  │
   │                  │                     │                    │                   │                  │
   │                  │                     │ 1. precondition    │                   │                  │
   │                  │                     │    checks          │                   │                  │
   │                  │                     │                    │                   │                  │
   │                  │                     │ 2. before snapshot │                   │                  │
   │                  │                     │──────────────────────────────────────────────────────────▶│
   │                  │                     │                    │                   │  create_snapshot │
   │                  │                     │◀──────────────────────────────────────────────────────────│
   │                  │                     │                    │                   │                  │
   │                  │                     │ 3. select strategy │                   │                  │
   │                  │                     │    set IN_FLIGHT   │                   │                  │
   │  SSE: retry_     │                     │    write artifacts │                   │                  │
   │  start           │◀───────────────────│                    │                   │                  │
   │◀─────────────────│                     │                    │                   │                  │
   │                  │                     │                    │                   │                  │
   │                  │                     │ 4. run_conversion()│                   │                  │
   │                  │                     │───────────────────▶│                   │                  │
   │                  │                     │                    │ generate_all()    │                  │
   │                  │                     │                    │──────────────────▶│                  │
   │                  │                     │                    │                   │                  │
   │                  │                     │                    │                   │ read scope file  │
   │                  │                     │                    │                   │ build frozen     │
   │                  │                     │                    │                   │ cache            │
   │                  │                     │                    │                   │─────────────────▶│
   │                  │                     │                    │                   │◀─────────────────│
   │                  │                     │                    │                   │                  │
   │                  │                     │                    │                   │ per method:      │
   │                  │                     │                    │                   │ frozen → reuse   │
   │                  │                     │                    │                   │ failed → LLM     │
   │                  │                     │                    │                   │                  │
   │                  │                     │                    │◀─────────────────│                  │
   │                  │                     │                    │                   │                  │
   │                  │                     │                    │ Gate C → D → E    │                  │
   │                  │                     │◀──────────────────│ return summary    │                  │
   │                  │                     │                    │                   │                  │
   │                  │                     │ 5. compare errors  │                   │                  │
   │                  │                     │    regression?     │                   │                  │
   │                  │                     │    YES → restore   │                   │                  │
   │                  │                     │──────────────────────────────────────────────────────────▶│
   │                  │                     │    NO → keep       │                   │  restore_snap   │
   │                  │                     │◀──────────────────────────────────────────────────────────│
   │                  │                     │                    │                   │                  │
   │                  │                     │ 6. update wave_plan│                   │                  │
   │  SSE: retry_     │                     │    append history  │                   │                  │
   │  complete         │◀───────────────────│                    │                   │                  │
   │◀─────────────────│                     │                    │                   │                  │
   │                  │                     │                    │                   │                  │
   │  200 OK          │  RetryResult        │                    │                   │                  │
   │◀─────────────────│◀───────────────────│                    │                   │                  │
```

---

## 13. File Artifacts

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│                          RETRY FILE ARTIFACTS                                 │
│                                                                              │
│  WRITTEN by retry engine:                                                    │
│  output_dir/                                                                 │
│  ├── retry_error_context.json         prior errors for Gate B prompt         │
│  ├── retry_config_overrides.json      higher Gate D budget                   │
│  ├── retry_method_scope.json          failed methods list (METHOD_LEVEL)     │
│  ├── method_freeze_trace.json         freeze audit log                       │
│  ├── active_snapshot_{PROGRAM}.json   pointer to latest snapshot             │
│  └── snapshots/                                                              │
│      └── {PROGRAM}/                                                         │
│          └── snap_{timestamp}_{id}/                                         │
│              ├── manifest.json        before_metrics + metadata              │
│              ├── src/                 frozen Java source tree                │
│              └── reports/             compilation.log, etc.                  │
│                                                                              │
│  READ by retry engine:                                                       │
│  ├── wave_plan.json                   status, history, retry count           │
│  ├── conversion_report.json           gate_failed, errors, telemetry         │
│  ├── gate_d_feedback.json             error patterns for prompts             │
│  ├── semantic_equivalence_report.json coverage metrics                       │
│  └── testing_report.json              test pass/fail counts                  │
│                                                                              │
│  UPDATED by pipeline run:                                                    │
│  ├── conversion_report.json           new gate results + error counts        │
│  └── wave_plan.json                   status + history entry                 │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## 14. Component Ownership

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│                        MODULE RESPONSIBILITIES                                │
│                                                                              │
│  api/app.py                                                                  │
│     POST /retry-program endpoint                                             │
│     HTTP error mapping (409, 422, 404, 500)                                  │
│     asyncio.to_thread delegation                                             │
│                                                                              │
│  core/retry_orchestrator.py                                                  │
│     RetryOrchestrator class                                                  │
│     Full retry lifecycle (6 steps)                                           │
│     Wave plan locking + status management                                    │
│     Retry artifact writing (error context, config overrides, method scope)   │
│     Auto-rollback logic                                                      │
│     Diminishing returns detection                                            │
│     SSE event emission                                                       │
│     History tracking with fix_rate                                           │
│                                                                              │
│  core/retry_strategy.py                                                      │
│     RetryStrategy enum (5 strategies)                                        │
│     select_retry_strategy() — auto-detect from gate_failed                   │
│     load_before_snapshot() — capture pre-retry metrics + error_scope         │
│     _classify_error_type() — error family classification                     │
│                                                                              │
│  core/snapshot_manager.py                                                    │
│     SnapshotManager class                                                    │
│     create/restore/list/prune snapshots                                      │
│     read_all_methods_from_snapshot() — Java method extraction                │
│     Brace-counting Java parser for method body extraction                    │
│                                                                              │
│  core/runner.py                                                              │
│     run_conversion() — single-program scoped conversion                      │
│     Scopes ConversionEngine.ir_files to one program                          │
│     Sets CONVERSION_OUTPUT_DIR env var                                        │
│                                                                              │
│  generators/service_generator.py                                             │
│     _load_retry_method_scope() — reads retry_method_scope.json               │
│     _build_frozen_method_cache() — loads methods from snapshot               │
│     Per-paragraph freeze/regen decision loop                                 │
│     _write_freeze_trace() — audit log                                        │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## 15. Implementation Status

```text
┌──────────────────────────────────┬────────────┬──────────────────────────────┐
│  Feature                         │  Status    │  Notes                       │
├──────────────────────────────────┼────────────┼──────────────────────────────┤
│  Single-program retry scope      │  ✅ Done   │  run_conversion scoped       │
│  Phase A always skipped          │  ✅ Done   │  shared module frozen check  │
│  Strategy auto-detection         │  ✅ Done   │  from gate_failed            │
│  METHOD_LEVEL strategy           │  ✅ Done   │  caller override             │
│  Method-level freeze             │  ✅ Done   │  ServiceGenerator + snapshot │
│  Scope guard (class vs method)   │  ✅ Done   │  error_scope classification  │
│  Snapshot create/restore         │  ✅ Done   │  SnapshotManager             │
│  Auto-rollback on regression     │  ✅ Done   │  err_after > err_before      │
│  Diminishing returns detection   │  ✅ Done   │  fix_rate < 10% x2           │
│  Retry error context injection   │  ✅ Done   │  retry_error_context.json    │
│  Higher Gate D budget on retry   │  ✅ Done   │  retry_config_overrides.json │
│  Learning cache pre-population   │  ✅ Done   │  IntraRunLearningCache       │
│  Freeze trace audit log          │  ✅ Done   │  method_freeze_trace.json    │
│  Concurrency guard (FileLock)    │  ✅ Done   │  wave_plan.json.lock         │
│  SSE events (start/progress/end) │  ✅ Done   │  retry_start/complete        │
│  Wave plan history tracking      │  ✅ Done   │  fix_rate per retry          │
│  Snapshot retention/pruning      │  ✅ Done   │  configurable limit          │
├──────────────────────────────────┼────────────┼──────────────────────────────┤
│  Error Root Cause Collapsing     │  ❌ Planned│  V2 Design Layer 0           │
│  Error-Type Micro Prompts        │  ❌ Planned│  V2 Design Layer 2           │
│  Dynamic Classpath Scanner       │  ❌ Planned│  V2 Design Phase 4           │
│  Structured Fix Prompt (JSON)    │  ❌ Planned│  V2 Design Phase 5           │
│  Retry Metrics Dashboard         │  ❌ Planned│  V2 Design Phase 6           │
│  Rename → RepairOrchestrator     │  ❌ Planned│  V2 Design Phase 7           │
└──────────────────────────────────┴────────────┴──────────────────────────────┘
```
