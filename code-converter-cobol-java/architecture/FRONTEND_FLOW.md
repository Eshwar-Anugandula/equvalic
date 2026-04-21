# Frontend Flow — Analysis Engine & Conversion Engine

**Version:** 1.0  
**Date:** March 4, 2026  
**Platform:** COBOL-to-Java Conversion Platform

---

## 1. System Overview

The frontend is a vanilla HTML/CSS/JS SPA served from `Frontend2/` via FastAPI static file mounts on the Analysis Engine (port 8000). All API calls go through `api.js` → `APIClient` class using `fetch()`. The frontend never communicates directly with the Conversion Engine (port 8001) — the Analysis Engine acts as the gateway.

```
┌──────────────────────────────────────────────────────────────────┐
│                         BROWSER (Frontend2 SPA)                   │
│                                                                   │
│  index.html ── conversion-status.html ── project-dna.html        │
│       │              │                        │                   │
│  plan-conversion.html ── risk-assessment.html ── Login/Register   │
│                                                                   │
│  All requests → http://localhost:8000/api/v1/*                    │
│  Static files → http://localhost:8000/static/*                    │
└───────────────────────────┬──────────────────────────────────────┘
                            │
                            ▼
┌──────────────────────────────────────────────────────────────────┐
│                   ANALYSIS ENGINE (Port 8000)                     │
│                                                                   │
│  Serves Frontend2/ as static files                                │
│  Handles all /api/v1/* routes                                     │
│  Manages Conversion Engine as subprocess                          │
│                                                                   │
│  ConversionEngineClient (httpx async) ──────────────────────┐    │
│    → POST http://localhost:8001/convert-wave                 │    │
│    → POST http://localhost:8001/convert-all-waves            │    │
│    → GET  http://localhost:8001/health                       │    │
│    → GET  http://localhost:8001/jobs/{id}                    │    │
│    ← SSE  http://localhost:8001/api/v1/events/{project_id}  │    │
└──────────────────────────────────────────────────────────────┘    │
                            │                                       │
                            ▼                                       │
┌──────────────────────────────────────────────────────────────┐   │
│                 CONVERSION ENGINE (Port 8001)                 │   │
│                                                               │   │
│  Reads analysis artifacts from filesystem                     │   │
│  Runs 9-phase pipeline + 5 validation gates                  │   │
│  Writes converted Java code to conversion_output/            │   │
│  Updates wave_plan.json (file-locked)                        │   │
│  Emits SSE events back to Analysis Engine                    │◄──┘
└──────────────────────────────────────────────────────────────┘
```

---

## 2. Frontend File Structure

```
Frontend2/
├── index.html                    # Main SPA — homepage, products, upload, conversion
├── conversion-status.html        # Conversion progress tracking
├── project-dna.html              # Project DNA dashboard (metrics, ROI, risk)
├── risk-assessment.html          # Risk assessment dashboard
├── plan-conversion.html          # Wave plan management + conversion trigger
├── Login.html                    # Authentication (session-based)
├── Register.html                 # User registration
├── app.js                        # Main application logic and SPA navigation
├── api.js                        # APIClient class — all backend communication
├── config.js                     # Environment-based API URL configuration
├── styles.css                    # Global styles
├── plan-conversion.js            # Wave plan page logic
├── plan-conversion.css           # Wave plan page styles
├── project-dna.js                # Project DNA page logic
├── project-dna.css               # Project DNA page styles
├── risk-assessment.js            # Risk assessment page logic
├── risk-assessment.css           # Risk assessment page styles
├── conversion-status.js          # Conversion status page logic
├── conversion-animation.js       # Animated progress messages during conversion
└── components/
    └── pipeline/
        ├── PipelineManager.js        # Pipeline state management
        ├── FlowDiagram.js            # Visual flow diagram
        ├── StageVisualizer.js        # Stage visualization
        ├── ProgressiveArtifactUI.js  # Artifact display
        └── SequentialArtifactDisplay.js  # Sequential artifact view
```

---

## 3. API Configuration

All API calls route through `config.js` → `api.js`:

```javascript
// config.js — resolves API base URL
const API_BASE_URL = window.APP_CONFIG?.API_BASE_URL || '/api/v1';

// api.js — APIClient uses fetch() with session-based auth
class APIClient {
    constructor() {
        this.baseURL = API_BASE_URL;           // /api/v1
        this.conversionType = 'cobol-java';    // apiPrefix = '/cobol'
    }
    getApiPrefix() { return '/cobol'; }        // all COBOL endpoints
    getAuthHeaders() {
        return {
            'Content-Type': 'application/json',
            'X-Session-ID': localStorage.getItem('shiftscripts_session_id')
        };
    }
}
```

Endpoint pattern: `{API_BASE_URL}{apiPrefix}/{project_id}/{action}`
Example: `/api/v1/cobol/MY_PROJECT/wave-plan/dashboard`

---

## 4. Flow 1 — Single File Analysis + Conversion

This is the primary user journey for converting a single COBOL file.

```
┌─────────────────────────────────────────────────────────────────┐
│  STEP 1: Homepage (#homepage)                                    │
│  ─────────────────────────────────────────────────────────────  │
│  User lands on ShiftScripts platform                             │
│  Clicks "Try Me" button                                          │
└──────────────────────────┬──────────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│  STEP 2: Products Page (#products-page)                          │
│  ─────────────────────────────────────────────────────────────  │
│  User selects "Code Conversion" product card                     │
│  (Code Optimization and Code Wiki are "Coming Soon")             │
└──────────────────────────┬──────────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│  STEP 3: Conversion Page (#conversion-page)                      │
│  ─────────────────────────────────────────────────────────────  │
│  User chooses upload mode:                                       │
│    📄 Single File Upload  →  #single-file-page                  │
│    📂 Folder Upload       →  #folder-page                       │
└──────────────────────────┬──────────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│  STEP 4: Upload Page (#single-file-page)                         │
│  ─────────────────────────────────────────────────────────────  │
│  User drags .cbl/.cob/.cobol file into drop zone                 │
│  Enters project name                                             │
│                                                                  │
│  API Calls:                                                      │
│    → POST /api/v1/projects                                       │
│      Body: { name: "my-project", description: "" }               │
│      Returns: { project_id: "abc123" }                           │
│                                                                  │
│    → POST /api/v1/projects/{project_id}/files/upload             │
│      Body: FormData with .cbl file                               │
│      Returns: { file_id, filename, file_size }                   │
│                                                                  │
│  User clicks "Start Conversion"                                  │
└──────────────────────────┬──────────────────────────────────────┘
                           ▼
```

```
┌─────────────────────────────────────────────────────────────────┐
│  STEP 5: Conversion Process (Animated Progress)                  │
│  ─────────────────────────────────────────────────────────────  │
│                                                                  │
│  API Call:                                                       │
│    → POST /api/v1/cobol/{project_id}/convert                    │
│      (single file conversion)                                    │
│    OR                                                            │
│    → POST /api/v1/cobol/{project_id}/convert-batch              │
│      (batch/folder conversion)                                   │
│                                                                  │
│  This triggers the FULL internal pipeline:                       │
│    Parse COBOL → AST → IR → Dependency Graph → Summary →        │
│    Blueprint → Enriched Manifest → Unified Architecture →        │
│    Java Code Generation (via Conversion Engine)                  │
│                                                                  │
│  Frontend shows animated progress messages:                      │
│    🔍 Analyzing COBOL source code...                             │
│    📖 Parsing COBOL syntax...                                    │
│    🔗 Resolving copybook dependencies...                         │
│    🏗️ Building Abstract Syntax Tree...                           │
│    🧬 Generating Intermediate Representation...                  │
│    📊 Analyzing data structures...                               │
│    🔄 Mapping COBOL types to Java...                             │
│    ⚙️ Analyzing program logic...                                 │
│    🎯 Identifying business rules...                              │
│    📦 Creating Java package structure...                         │
│    🏛️ Generating Java domain classes...                          │
│    💾 Generating JPA entities...                                 │
│    🔧 Generating service layer...                                │
│    🎨 Generating REST API controllers...                         │
│    📝 Creating Maven configuration...                            │
│    🔨 Compiling generated Java code...                           │
│    ✨ Optimizing generated code...                               │
│    🧪 Validating conversion accuracy...                          │
│    📋 Generating conversion report...                            │
│    🎉 Finalizing conversion process...                           │
│                                                                  │
│  Polling:                                                        │
│    → GET /api/v1/cobol/{project_id}/convert/status               │
│      Returns: { status: "running"|"completed"|"failed" }        │
└──────────────────────────┬──────────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│  STEP 6: Results Display                                         │
│  ─────────────────────────────────────────────────────────────  │
│                                                                  │
│  API Calls:                                                      │
│    → GET /api/v1/cobol/{project_id}/converted                   │
│      Returns: { code: "...", file_path: "..." }                 │
│                                                                  │
│    → GET /api/v1/cobol/{project_id}/converted/all               │
│      Returns: all generated Java files                           │
│                                                                  │
│  UI Shows:                                                       │
│    • Converted Java code with syntax highlighting                │
│    • Download button for generated project                       │
│    • Conversion report and accuracy metrics                      │
│    • Navigation links to deeper analysis pages                   │
└─────────────────────────────────────────────────────────────────┘
```

---

## 5. Flow 2 — Folder/Batch Upload

Same as Flow 1 but uses the folder upload path:

```
#folder-page
    │  User drags folder or clicks "Browse Folder"
    │
    │  API Calls:
    │    → POST /api/v1/projects
    │    → POST /api/v1/projects/{project_id}/files/upload-directory
    │      Body: FormData with all files + relative paths
    │      Returns: { total_files, project_id, upload_type }
    │
    │  User clicks "Start Batch Conversion"
    │    → POST /api/v1/cobol/{project_id}/convert-batch
    │      Body: { parallel_processing: true, max_workers: 4 }
    │      Timeout: 24 hours (long-running operation)
    │
    │  Same animated progress + polling as Flow 1
    ▼
Results Display (same as Flow 1, but with multiple files)
```

---

## 6. Flow 3 — Analysis Artifact Inspection

After conversion completes, users navigate to dedicated dashboard pages to inspect analysis artifacts.

### 6.1 Project DNA Dashboard (`project-dna.html`)

```
project-dna.html
    │
    │  API Call:
    │    → GET /api/v1/cobol/{project_id}/dna
    │
    │  Dashboard Sections:
    │    ┌──────────────────────────────────────────────┐
    │    │  Hero Metrics                                 │
    │    │  Total programs, LOC, complexity distribution │
    │    ├──────────────────────────────────────────────┤
    │    │  System Anatomy                               │
    │    │  Program types, execution environments        │
    │    ├──────────────────────────────────────────────┤
    │    │  Dependency Graph Visualization               │
    │    │  Interactive graph of program dependencies    │
    │    ├──────────────────────────────────────────────┤
    │    │  Business Impact Assessment                   │
    │    │  Critical business processes identified       │
    │    ├──────────────────────────────────────────────┤
    │    │  Financial Impact                             │
    │    │  Cost savings, ROI calculation                │
    │    ├──────────────────────────────────────────────┤
    │    │  Modernization Readiness Score                │
    │    │  Overall readiness percentage                 │
    │    ├──────────────────────────────────────────────┤
    │    │  Risk Mitigation Analysis                     │
    │    │  Risk factors and mitigation strategies       │
    │    ├──────────────────────────────────────────────┤
    │    │  Migration Roadmap                            │
    │    │  Wave-based recommendations                  │
    │    └──────────────────────────────────────────────┘
    ▼
```

### 6.2 Risk Assessment Dashboard (`risk-assessment.html`)

```
risk-assessment.html
    │
    │  API Call:
    │    → GET /api/v1/cobol/{project_id}/risk-assessment
    │
    │  Dashboard Sections:
    │    ┌──────────────────────────────────────────────┐
    │    │  Risk Overview                                │
    │    │  Overall risk score, category breakdown       │
    │    ├──────────────────────────────────────────────┤
    │    │  Assessment Trending                          │
    │    │  Risk trends over time                        │
    │    ├──────────────────────────────────────────────┤
    │    │  Complexity Distribution                      │
    │    │  T-shirt sizing: AUTOMATED/STANDARD/          │
    │    │  COMPLEX/CRITICAL_RISK                        │
    │    ├──────────────────────────────────────────────┤
    │    │  Migration Roadmap                            │
    │    │  Phase-based migration plan                   │
    │    ├──────────────────────────────────────────────┤
    │    │  Classification Summary                       │
    │    │  BATCH/CICS/ONLINE/UTILITY breakdown          │
    │    ├──────────────────────────────────────────────┤
    │    │  Dependency Health                            │
    │    │  Circular deps, orphan programs               │
    │    ├──────────────────────────────────────────────┤
    │    │  Per-Program Metrics Table                    │
    │    │  Sortable table with LOC, complexity, risk    │
    │    ├──────────────────────────────────────────────┤
    │    │  Wave Plan Accordion                          │
    │    │  Expandable wave details                      │
    │    ├──────────────────────────────────────────────┤
    │    │  Equivalic Validation Framework               │
    │    │  Validation results and accuracy              │
    │    └──────────────────────────────────────────────┘
    ▼
```

### 6.3 Conversion Status (`conversion-status.html`)

```
conversion-status.html
    │
    │  API Call:
    │    → GET /api/v1/cobol/{project_id}/conversion-status
    │
    │  Shows:
    │    • Overall conversion progress percentage
    │    • Per-file conversion status
    │    • Error details for failed files
    ▼
```

### 6.4 Additional Analysis Endpoints (called from index.html)

```
Analysis artifacts accessible from the main SPA:

  → GET /api/v1/cobol/{project_id}/ast           # AST JSON
  → GET /api/v1/cobol/{project_id}/ast/html       # AST HTML visualization
  → GET /api/v1/cobol/{project_id}/ir             # Intermediate Representation
  → GET /api/v1/cobol/{project_id}/summary        # Program summary
  → GET /api/v1/cobol/{project_id}/blueprint      # Enriched manifest
  → GET /api/v1/cobol/{project_id}/statistics     # Analysis statistics
  → POST /api/v1/cobol/{project_id}/analyze/script  # JCL/CICS script analysis
  → POST /api/v1/cobol/{project_id}/analyze/blocks  # COBOL block analysis
```

---

## 7. Flow 4 — Wave Plan Management + Conversion Engine Trigger

This is the core flow where the Analysis Engine and Conversion Engine interact through the frontend. Managed entirely from `plan-conversion.html`.

```
plan-conversion.html
    │
    ▼
┌─────────────────────────────────────────────────────────────────┐
│  STEP 1: Check for Existing Wave Plan                            │
│  ─────────────────────────────────────────────────────────────  │
│                                                                  │
│  API Call:                                                       │
│    → GET /api/v1/cobol/{project_id}/wave-plan                   │
│                                                                  │
│  IF no wave plan exists:                                         │
│    Show "Generate Wave Plan" section with 🚀 button              │
│                                                                  │
│  IF wave plan exists:                                            │
│    Show full dashboard (skip to Step 3)                          │
└──────────────────────────┬──────────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│  STEP 2: Generate Wave Plan                                      │
│  ─────────────────────────────────────────────────────────────  │
│                                                                  │
│  API Call:                                                       │
│    → POST /api/v1/cobol/{project_id}/wave-plan/generate         │
│                                                                  │
│  Analysis Engine internally:                                     │
│    1. Loads dependency graph                                     │
│    2. Loads per-program Equivalic metrics                        │
│    3. Tarjan's SCC algorithm (cycle detection)                   │
│    4. Condensation DAG → BFS layering                            │
│    5. T-shirt size sub-grouping per layer                        │
│    6. Wave capacity slicing (max 20 programs, 5000 LOC/wave)    │
│    7. Effort/cost estimation per wave                            │
│    8. Writes wave_plan.json (file-locked)                        │
│                                                                  │
│  Returns: wave plan JSON with waves, programs, metrics           │
└──────────────────────────┬──────────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│  STEP 3: Wave Plan Dashboard                                     │
│  ─────────────────────────────────────────────────────────────  │
│                                                                  │
│  API Call:                                                       │
│    → GET /api/v1/cobol/{project_id}/wave-plan/dashboard         │
│                                                                  │
│  Dashboard Sections:                                             │
│    ┌──────────────────────────────────────────────────────────┐ │
│    │  Plan Header                                              │ │
│    │  Project name, total waves, total programs                │ │
│    │  [Convert All] [Regenerate] [Refresh Dashboard] buttons   │ │
│    ├──────────────────────────────────────────────────────────┤ │
│    │  Active Conversion Jobs                                   │ │
│    │  Per-job status cards (queued/running/completed/failed)   │ │
│    ├──────────────────────────────────────────────────────────┤ │
│    │  Conversion Progress Summary                              │ │
│    │  Status cards: Total | Converted | Failed | Pending |    │ │
│    │                Blocked | Skipped | In Progress            │ │
│    │  Progress bar with percentage                             │ │
│    ├──────────────────────────────────────────────────────────┤ │
│    │  Progress Chart                                           │ │
│    │  Conversion progress over time (line chart)               │ │
│    ├──────────────────────────────────────────────────────────┤ │
│    │  LLM Cost Tracking                                        │ │
│    │  Total cost, cost per program, cost per wave              │ │
│    ├──────────────────────────────────────────────────────────┤ │
│    │  Wave Timeline (Gantt)                                    │ │
│    │  Projected timeline per wave                              │ │
│    ├──────────────────────────────────────────────────────────┤ │
│    │  Wave Plan Table (Accordion)                              │ │
│    │  Per-wave expandable rows:                                │ │
│    │    Wave ID | Programs | Status | LOC | Complexity         │ │
│    │    [Convert Wave] button per wave                         │ │
│    │    Per-program rows with status badges                    │ │
│    ├──────────────────────────────────────────────────────────┤ │
│    │  Strangler Fig Bridges                                    │ │
│    │  Bridge definitions for incremental migration             │ │
│    └──────────────────────────────────────────────────────────┘ │
└──────────────────────────┬──────────────────────────────────────┘
                           ▼
```

```
┌─────────────────────────────────────────────────────────────────┐
│  STEP 4: Trigger Conversion (via Analysis Engine proxy)          │
│  ─────────────────────────────────────────────────────────────  │
│                                                                  │
│  User clicks "Convert Wave" on a specific wave:                  │
│    → POST /api/v1/cobol/{project_id}/conversion-engine/         │
│           convert-wave                                           │
│    Body: { wave_id: "wave_1" }                                   │
│                                                                  │
│  User clicks "Convert All":                                      │
│    → POST /api/v1/cobol/{project_id}/conversion-engine/         │
│           convert-all                                            │
│    Returns: { job_id: "uuid-xxx" }                               │
│                                                                  │
│  Internal flow (invisible to frontend):                          │
│    Analysis Engine (ConversionEngineClient)                      │
│      → POST http://localhost:8001/convert-wave                   │
│      OR                                                          │
│      → POST http://localhost:8001/convert-all-waves              │
│                                                                  │
│  Conversion Engine runs 9-phase pipeline per program:            │
│    Phase 0: IR Deduplication                                     │
│    Phase 1: Maven Structure (parent POM + module POMs)           │
│    Phase 2: Exceptions + Utilities (CobolMath)                   │
│    Phase 3: DTOs + Program Contexts (WORKING-STORAGE)            │
│    Phase 4: Entities (JPA from FILE SECTION + DB2 DDL)           │
│    Phase 5: Services (LLM-powered business logic)                │
│      → Gate B.2: Reviewer Agent validation                       │
│      → Gate B.8: Post-LLM sanitization                          │
│    Phase 6: Repositories (Spring Data JPA)                       │
│    Phase 7: Configuration (application.yml, MainApp.java)        │
│    Phase 8: Type Consistency (Gate C — convergence loop)         │
│    Phase 9: Compilation + Healing (Gate D — up to 20 iterations) │
│                                                                  │
│  Conversion Engine updates wave_plan.json per program:           │
│    status: NOT_STARTED → IN_PROGRESS → CONVERTED | FAILED       │
│    updated_at: ISO 8601 timestamp                                │
│    sequence: monotonically increasing counter                    │
└──────────────────────────┬──────────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│  STEP 5: Monitor Conversion Progress                             │
│  ─────────────────────────────────────────────────────────────  │
│                                                                  │
│  Job tracking:                                                   │
│    → GET /api/v1/cobol/{project_id}/conversion-engine/          │
│          job/{job_id}                                            │
│      Returns: { status: "queued"|"running"|"completed"|"failed",│
│                 summary: {...} }                                  │
│                                                                  │
│    → GET /api/v1/cobol/{project_id}/conversion-engine/jobs      │
│      Returns: list of all conversion jobs                        │
│                                                                  │
│  Dashboard refresh:                                              │
│    → GET /api/v1/cobol/{project_id}/wave-plan/dashboard         │
│      Returns updated per-wave metrics:                           │
│        { total, converted, failed, blocked, skipped,             │
│          in_progress, pending }                                  │
│                                                                  │
│  Conversion Engine health:                                       │
│    → GET /api/v1/cobol/{project_id}/conversion-engine/health    │
│      Returns: { status: "healthy"|"unhealthy" }                  │
│                                                                  │
│  Wave plan status updates:                                       │
│    → PUT /api/v1/cobol/{project_id}/wave-plan/status            │
│      Body: { program_name, status }                              │
│                                                                  │
│    → PUT /api/v1/cobol/{project_id}/wave-plan/move              │
│      Body: { program_name, target_wave_id }                      │
└─────────────────────────────────────────────────────────────────┘
```

---

## 8. Flow 5 — Unified Pipeline (New Integration)

The new automated end-to-end pipeline triggered by a single action. Replaces the manual step-by-step triggering.

```
┌─────────────────────────────────────────────────────────────────┐
│  STEP 1: Trigger Automated Pipeline                              │
│  ─────────────────────────────────────────────────────────────  │
│                                                                  │
│  API Call:                                                       │
│    → POST /api/v1/cobol/{project_id}/pipeline/run               │
│      Body: { config options }                                    │
│      Returns: { status: "ANALYZING", project_id, started_at }   │
│                                                                  │
│  Error case:                                                     │
│    HTTP 409 → Pipeline already running for this project          │
│    { error: "PIPELINE_ALREADY_RUNNING", project_id }            │
└──────────────────────────┬──────────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│  STEP 2: Pipeline State Machine                                  │
│  ─────────────────────────────────────────────────────────────  │
│                                                                  │
│  The pipeline progresses through these states automatically:     │
│                                                                  │
│  IDLE → ANALYZING → PLANNING → VALIDATING → CONVERTING →       │
│                                                      COMPLETED  │
│                                                  OR  FAILED     │
│                                                                  │
│  ANALYZING:                                                      │
│    Runs batch analysis (parse, IR, dependency graph, summary)    │
│    Delegates to BatchModule.analyze_repository()                 │
│                                                                  │
│  PLANNING:                                                       │
│    Generates wave plan from dependency graph                     │
│    Delegates to WavePlannerService.generate_wave_plan()          │
│                                                                  │
│  VALIDATING:                                                     │
│    Validates all artifacts against JSON schemas                  │
│    Uses ArtifactValidator.validate_project_artifacts()           │
│    Checks: enriched_manifest, unified_architecture, wave_plan,  │
│            per-program IR, source file presence                  │
│                                                                  │
│  CONVERTING:                                                     │
│    Triggers wave-by-wave conversion via Conversion Engine        │
│    Delegates to ConversionEngineClient.convert_all_waves()       │
│                                                                  │
│  If any step fails → status = FAILED with error_step details    │
└──────────────────────────┬──────────────────────────────────────┘
                           ▼
```

```
┌─────────────────────────────────────────────────────────────────┐
│  STEP 3: Poll Pipeline Status                                    │
│  ─────────────────────────────────────────────────────────────  │
│                                                                  │
│  API Call:                                                       │
│    → GET /api/v1/cobol/{project_id}/pipeline/status             │
│      Returns:                                                    │
│        {                                                         │
│          "project_id": "MY_PROJECT",                             │
│          "status": "CONVERTING",                                 │
│          "current_step": "Converting waves",                     │
│          "started_at": "2026-03-04T10:00:00Z",                  │
│          "completed_at": null,                                   │
│          "error_step": null,                                     │
│          "error_details": null,                                  │
│          "progress": { ... }                                     │
│        }                                                         │
│                                                                  │
│  If pipeline not active:                                         │
│    Returns: { "status": "IDLE", "project_id": "MY_PROJECT" }   │
└──────────────────────────┬──────────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│  STEP 4: Real-Time Progress via WebSocket                        │
│  ─────────────────────────────────────────────────────────────  │
│                                                                  │
│  WebSocket Connection:                                           │
│    → WS /api/v1/cobol/{project_id}/pipeline/progress            │
│                                                                  │
│  Events received from server:                                    │
│                                                                  │
│  Program Start:                                                  │
│    {                                                             │
│      "event_type": "program_start",                              │
│      "program": "PROG001",                                       │
│      "wave_id": "wave_1",                                        │
│      "status": "IN_PROGRESS"                                     │
│    }                                                             │
│                                                                  │
│  Program Complete:                                               │
│    {                                                             │
│      "event_type": "program_complete",                           │
│      "program": "PROG001",                                       │
│      "wave_id": "wave_1",                                        │
│      "status": "CONVERTED",                                      │
│      "duration_seconds": 45.2,                                   │
│      "error": null                                               │
│    }                                                             │
│                                                                  │
│  Wave Summary:                                                   │
│    {                                                             │
│      "event_type": "wave_summary",                               │
│      "wave_id": "wave_1",                                        │
│      "total": 5,                                                 │
│      "converted": 4,                                             │
│      "failed": 1,                                                │
│      "skipped": 0                                                │
│    }                                                             │
│                                                                  │
│  Pipeline Step:                                                  │
│    {                                                             │
│      "event_type": "pipeline_step",                              │
│      "status": "CONVERTING",                                     │
│      "message": "Starting wave 2 of 5"                           │
│    }                                                             │
│                                                                  │
│  If WebSocket disconnects:                                       │
│    Fall back to polling GET /pipeline/status                     │
│    Reconnect WebSocket when possible                             │
└──────────────────────────┬──────────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│  STEP 5: Retry Failed Programs                                   │
│  ─────────────────────────────────────────────────────────────  │
│                                                                  │
│  API Call:                                                       │
│    → POST /api/v1/cobol/{project_id}/wave-plan/retry-failed     │
│                                                                  │
│  Server-side behavior:                                           │
│    1. Resets all FAILED programs → PENDING                       │
│    2. Cascades BLOCKED dependents → PENDING                      │
│       (if their only blocker was a FAILED program)               │
│    3. Re-submits for conversion via ConversionEngineClient       │
│                                                                  │
│  Returns: { "reset": ["PROG001", "PROG005"] }                  │
└──────────────────────────┬──────────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│  STEP 6: Unified Health Check                                    │
│  ─────────────────────────────────────────────────────────────  │
│                                                                  │
│  API Call:                                                       │
│    → GET /api/v1/health                                          │
│                                                                  │
│  Returns:                                                        │
│    {                                                             │
│      "overall": "HEALTHY",                                       │
│      "analysis_engine": {                                        │
│        "status": "up",                                           │
│        "version": "1.0.0"                                        │
│      },                                                          │
│      "conversion_engine": {                                      │
│        "status": "up",                                           │
│        "uptime": 3600.5,                                         │
│        "last_health_check": "2026-03-04T10:30:00Z"              │
│      },                                                          │
│      "timestamp": "2026-03-04T10:30:05Z"                        │
│    }                                                             │
│                                                                  │
│  Overall status logic:                                           │
│    Both engines up        → HEALTHY                              │
│    Conversion Engine down → DEGRADED                             │
│    Internal error         → UNHEALTHY                            │
└─────────────────────────────────────────────────────────────────┘
```

---

## 9. Conversion Engine Internal Pipeline (What Happens Behind the Scenes)

When the frontend triggers conversion, the Conversion Engine (port 8001) runs this pipeline per program. The frontend never sees this directly — it only sees status updates via the Analysis Engine proxy.

```
┌─────────────────────────────────────────────────────────────────┐
│  CONVERSION ENGINE — 9-Phase Pipeline + 5 Validation Gates       │
│                                                                  │
│  Input Artifacts (from Analysis Engine):                         │
│    • enriched_manifest.json — class structure blueprint          │
│    • unified_architecture.json — module organization             │
│    • IR.json (per program) — intermediate representation         │
│    • program_summary.json (per program) — LLM summaries         │
│    • wave_plan.json — dependency-ordered conversion waves        │
│                                                                  │
│  ┌────────────────────────────────────────────────────────────┐ │
│  │ Phase 0: IR Deduplication                                   │ │
│  │   Collapse duplicate IR fragments and shared copybooks      │ │
│  ├────────────────────────────────────────────────────────────┤ │
│  │ Phase 1: Maven Structure                                    │ │
│  │   Parent POM + main-module + shared-module + util-module    │ │
│  │   Spring Boot 3.2.1, Java 17                                │ │
│  ├────────────────────────────────────────────────────────────┤ │
│  │ Phase 2: Exceptions + Utilities                             │ │
│  │   Exception hierarchy + CobolMath utility class             │ │
│  ├────────────────────────────────────────────────────────────┤ │
│  │ Phase 3: DTOs + Program Contexts                            │ │
│  │   ProgramContext DTOs from WORKING-STORAGE                  │ │
│  │   BMS DTOs for CICS screen fields                           │ │
│  │   Shared copybook DTOs                                      │ │
│  ├────────────────────────────────────────────────────────────┤ │
│  │ Phase 4: Entities                                           │ │
│  │   JPA entities from FILE SECTION records                    │ │
│  │   SQL entities from DB2 DDL                                 │ │
│  ├────────────────────────────────────────────────────────────┤ │
│  │ Phase 5: Services (LLM-powered)                             │ │
│  │   Business logic via LLM with tiered prompts                │ │
│  │   ┌──────────────────────────────────────────────────────┐ │ │
│  │   │ Gate B.2: Reviewer Agent                              │ │ │
│  │   │   Compile check → Intent validation → Import check    │ │ │
│  │   │   → Registry validation → Up to 3 correction cycles   │ │ │
│  │   ├──────────────────────────────────────────────────────┤ │ │
│  │   │ Gate B.8: Guaranteed Post-LLM Validation              │ │ │
│  │   │   BigDecimal unwrap → Method signature enforce →      │ │ │
│  │   │   Import cleanup → Annotation validation →            │ │ │
│  │   │   Package declaration fix                             │ │ │
│  │   └──────────────────────────────────────────────────────┘ │ │
│  ├────────────────────────────────────────────────────────────┤ │
│  │ Phase 6: Repositories                                       │ │
│  │   Spring Data JPA repositories + SQL repositories           │ │
│  ├────────────────────────────────────────────────────────────┤ │
│  │ Phase 7: Configuration                                      │ │
│  │   application.yml, MainApplication.java                     │ │
│  │   JCL batch runners, CICS transaction controllers           │ │
│  ├────────────────────────────────────────────────────────────┤ │
│  │ Phase 8: Type Consistency (Gate C)                          │ │
│  │   Convergence loop: scan types → compare to IR ground       │ │
│  │   truth → fix mismatches → detect oscillation → repeat      │ │
│  │   until stable (max 5 iterations)                           │ │
│  ├────────────────────────────────────────────────────────────┤ │
│  │ Phase 9: Compilation + Healing (Gate D)                     │ │
│  │   Maven compile → parse errors → LLM error resolver →      │ │
│  │   apply fixes → retry compile                               │ │
│  │   Circuit breaker: max 20 iterations, abort if errors 3x   │ │
│  └────────────────────────────────────────────────────────────┘ │
│                                                                  │
│  Output:                                                         │
│    {project}_converted/                                          │
│    ├── pom.xml                                                   │
│    ├── compilation.log                                           │
│    ├── main-module/        (business logic)                      │
│    ├── shared-module/      (entities, DTOs, exceptions)          │
│    └── util-module/        (CobolMath, utilities)                │
└─────────────────────────────────────────────────────────────────┘
```

---

## 10. Complete API Endpoint Reference

### 10.1 Project Management

| Method | Endpoint | Purpose |
|--------|----------|---------|
| POST | `/api/v1/projects` | Create new project |
| GET | `/api/v1/projects` | List all projects |
| GET | `/api/v1/projects/{id}` | Get project details |
| GET | `/api/v1/projects/{id}/status` | Get project status |
| POST | `/api/v1/projects/{id}/files/upload` | Upload single file |
| POST | `/api/v1/projects/{id}/files/upload-directory` | Upload folder |
| GET | `/api/v1/projects/{id}/files` | List project files |
| GET | `/api/v1/projects/{id}/files/summary` | File summary |
| GET | `/api/v1/projects/{id}/files/list` | List files with details |
| POST | `/api/v1/projects/{id}/files/{fid}/select` | Select active file |

### 10.2 Analysis Pipeline

| Method | Endpoint | Purpose |
|--------|----------|---------|
| POST | `/api/v1/cobol/{project_id}/convert` | Single file analysis + conversion |
| POST | `/api/v1/cobol/{project_id}/convert-batch` | Batch/folder analysis + conversion |
| POST | `/api/v1/cobol/{project_id}/parse` | Parse COBOL to AST only |
| GET | `/api/v1/cobol/{project_id}/ast` | Get AST JSON |
| GET | `/api/v1/cobol/{project_id}/ast/html` | Get AST HTML visualization |
| GET | `/api/v1/cobol/{project_id}/ir` | Get Intermediate Representation |
| GET | `/api/v1/cobol/{project_id}/summary` | Get program summary |
| GET | `/api/v1/cobol/{project_id}/blueprint` | Get enriched manifest |
| GET | `/api/v1/cobol/{project_id}/converted` | Get converted Java code |
| GET | `/api/v1/cobol/{project_id}/converted/all` | Get all converted files |
| GET | `/api/v1/cobol/{project_id}/convert/status` | Get conversion status |
| GET | `/api/v1/cobol/{project_id}/statistics` | Get analysis statistics |
| POST | `/api/v1/cobol/{project_id}/analyze/script` | Analyze JCL/CICS scripts |
| GET | `/api/v1/cobol/{project_id}/analysis/script` | Get script analysis |
| POST | `/api/v1/cobol/{project_id}/analyze/blocks` | Analyze COBOL blocks |

### 10.3 Wave Plan Management

| Method | Endpoint | Purpose |
|--------|----------|---------|
| POST | `/api/v1/cobol/{project_id}/wave-plan/generate` | Generate wave plan |
| GET | `/api/v1/cobol/{project_id}/wave-plan` | Get wave plan |
| GET | `/api/v1/cobol/{project_id}/wave-plan/dashboard` | Wave plan dashboard metrics |
| PUT | `/api/v1/cobol/{project_id}/wave-plan/status` | Update program status |
| PUT | `/api/v1/cobol/{project_id}/wave-plan/move` | Move program between waves |
| POST | `/api/v1/cobol/{project_id}/wave-plan/retry-failed` | Retry all failed programs (new) |

### 10.4 Conversion Engine (via Analysis Engine proxy)

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/v1/cobol/{project_id}/conversion-engine/health` | CE health check |
| POST | `/api/v1/cobol/{project_id}/conversion-engine/convert-wave` | Convert single wave |
| POST | `/api/v1/cobol/{project_id}/conversion-engine/convert-all` | Convert all waves |
| GET | `/api/v1/cobol/{project_id}/conversion-engine/job/{job_id}` | Get conversion job status |
| GET | `/api/v1/cobol/{project_id}/conversion-engine/jobs` | List conversion jobs |

### 10.5 Unified Pipeline (New Integration)

| Method | Endpoint | Purpose |
|--------|----------|---------|
| POST | `/api/v1/cobol/{project_id}/pipeline/run` | Trigger automated pipeline |
| GET | `/api/v1/cobol/{project_id}/pipeline/status` | Get pipeline status |
| WS | `/api/v1/cobol/{project_id}/pipeline/progress` | WebSocket progress stream |

### 10.6 Platform Health (New Integration)

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/v1/health` | Unified health (both engines) |

### 10.7 Dashboards

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/v1/cobol/{project_id}/dna` | Project DNA dashboard |
| GET | `/api/v1/cobol/{project_id}/risk-assessment` | Risk assessment |
| GET | `/api/v1/cobol/{project_id}/conversion-status` | Conversion status |
| GET | `/api/v1/cobol/{project_id}/validation-framework` | Equivalic validation |

### 10.8 Additional Features

| Method | Endpoint | Purpose |
|--------|----------|---------|
| POST | `/api/v1/cobol/{project_id}/issues/analyze` | Analyze code issues |
| GET | `/api/v1/cobol/{project_id}/issues/analysis` | Get issues analysis |
| POST | `/api/v1/cobol/{project_id}/refine/sync` | Refine converted code |
| GET | `/api/v1/cobol/{project_id}/refine/code` | Get refined code |
| POST | `/api/v1/cobol/{project_id}/tests/generate` | Generate test cases |
| GET | `/api/v1/cobol/{project_id}/tests/files` | Get test files |
| POST | `/api/v1/cobol/{project_id}/summary/generate` | Generate code summary |
| POST | `/api/v1/cobol/{project_id}/optimize` | Optimize code |

---

## 11. Artifact Directory Structure

The filesystem layout that both engines read/write:

```
output/{project_name}/
├── analysis/
│   ├── analysis/
│   │   ├── project_dependency_graph.json
│   │   └── batch_{PROGRAM_NAME}/
│   │       ├── ast/
│   │       │   ├── {PROGRAM}_ast.json
│   │       │   ├── {PROGRAM}_ast_original.json
│   │       │   ├── {PROGRAM}_ast_cleaned.json
│   │       │   ├── {PROGRAM}_ast_transformed.json
│   │       │   └── {PROGRAM}_ast_simplified.json
│   │       ├── ir/
│   │       │   ├── IR.json
│   │       │   ├── dependency_graph.json
│   │       │   └── dependency_graph.pruned.json
│   │       ├── summary/
│   │       │   ├── {PROGRAM}_program_summary.json
│   │       │   ├── blueprint.json
│   │       │   └── dependency_graph.json
│   │       ├── source/
│   │       │   └── {PROGRAM}.cbl
│   │       └── preprocessed/
│   │           └── {PROGRAM}_preprocessed.cbl
│   ├── unified/
│   │   ├── enriched_manifest.json
│   │   ├── unified_architecture.json
│   │   └── generation_manifest.json
│   ├── classification_report.json
│   ├── project_dna.json
│   └── wave_plan.json              ← file-locked, shared between engines
├── sources/
│   └── *.cbl, *.cpy, *.jcl, *.bms
└── conversion_output/              ← written by Conversion Engine
    └── {project}_converted/
        ├── pom.xml
        ├── compilation.log
        ├── main-module/
        ├── shared-module/
        └── util-module/
```

---

## 12. Navigation Map

```
┌──────────────┐     ┌──────────────┐     ┌──────────────────┐
│  index.html  │────►│  Products    │────►│  Conversion Page │
│  (Homepage)  │     │  Page        │     │  (Upload Choice) │
└──────────────┘     └──────────────┘     └────────┬─────────┘
                                                    │
                                          ┌─────────┴─────────┐
                                          ▼                   ▼
                                   ┌────────────┐     ┌────────────┐
                                   │ Single File│     │  Folder    │
                                   │ Upload     │     │  Upload    │
                                   └─────┬──────┘     └─────┬──────┘
                                         │                   │
                                         └─────────┬─────────┘
                                                   ▼
                                          ┌────────────────┐
                                          │  Conversion    │
                                          │  Process       │
                                          │  (Animated)    │
                                          └────────┬───────┘
                                                   ▼
                                          ┌────────────────┐
                                          │  Results       │
                                          │  Display       │
                                          └────────┬───────┘
                                                   │
                     ┌─────────────┬───────────────┼───────────────┐
                     ▼             ▼               ▼               ▼
              ┌────────────┐ ┌──────────┐ ┌──────────────┐ ┌────────────┐
              │ Project    │ │ Risk     │ │ Conversion   │ │ Plan       │
              │ DNA        │ │ Assess.  │ │ Status       │ │ Conversion │
              │ Dashboard  │ │ Dashboard│ │              │ │ (Waves)    │
              └────────────┘ └──────────┘ └──────────────┘ └────────────┘

Top Navigation Bar (all dashboard pages):
  Code Wiki | Conversion Status | Project DNA | Risk Assessment | Plan Conversion | Logout
```
