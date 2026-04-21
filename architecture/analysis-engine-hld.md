# Analysis Engine HLD (High-Level Design)

This document describes the **COBOL Analysis Engine**: FastAPI service (default **port 8000**), batch analysis pipeline, persisted artifacts, **target architecture preview** (middle layer), and coordination with the **Conversion Engine** (typically **port 8001**).

**Entry point:** `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/main.py`

**How to run (project root)** — see root `README.md`:

```bash
pip install -r Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/requirements.txt
python Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/main.py
```

- **API base:** `http://localhost:8000`  
- **OpenAPI:** `http://localhost:8000/api/docs`

---

## 1. System context (who talks to whom)

**Preview note (Cursor / VS Code):** Diagrams in this file use **plain-text ASCII** inside ` ```text ` fences so they render in **any** Markdown preview. There is **no Mermaid** in this document.

### 1.1 System context — ASCII (horizontal flow)

```text
                    ┌─────────────────────────┐
                    │  User (browser / IDE)    │
                    └────────────┬────────────┘
                                 │
                                 ▼
                    ┌─────────────────────────┐
                    │  Frontend2 / dashboard   │
                    │  - Conversion Status     │
                    │    (tabbed: Overview |   │
                    │     Conv Report | Gates | │
                    │     Planning | Raw JSON) │
                    └────────────┬────────────┘
                                 │  HTTPS  /api/v1/...
                                 ▼
                    ┌─────────────────────────┐
                    │  Analysis Engine :8000   │
                    │  (FastAPI)               │
                    │  - /conversion-status    │
                    │  - /conversion-artifacts │
                    │  - /conversion-health-card│
                    └─────┬───────────┬────────┘
                          │           │
           optional       │           │ optional Docker / parsers
           LLM calls      │           ▼
              ▼           │    ┌──────────────┐
         ┌────────┐       │    │ Tree-sitter  │
         │  LLM   │       │    │ / COBOL jobs │
         └────────┘       │    └──────────────┘
                          │
                          │  optional HTTP to conversion service
                          ▼
                    ┌─────────────────────────┐
                    │  Conversion Engine :8001 │
                    │  (Java codegen)        │
                    └─────────────────────────┘
```

### 1.2 Same as §1.1 — compact left-to-right (ASCII)

```text
  User     Frontend2          Analysis :8000          Conversion :8001
    │           │                     │                      ▲
    │           │                     │                      │
    └───►───────┴── REST /api/v1 ────►│                      │
                                      │◄──── optional HTTP ──┘
                                      │
                    optional LLM ◄────┤
                                      │
                    Docker / parsers ◄┘
```

Legend: `───►` main path; `◄───` optional calls; Analysis may call LLM and Docker; may call Conversion for convert/health.

---

## 2. Entry point and application bootstrap (`main.py`)

`main.py` is the single entry point. It creates the FastAPI `app` instance, wires middleware, mounts routers, and defines the `lifespan` context manager that governs startup and shutdown.

### 2.1 Startup sequence (lifespan)

```text
main.py  lifespan(app)
  │
  ├─ 1. Display LLM config (provider, model, endpoint)
  ├─ 2. Docker health check (async, non-blocking)
  ├─ 3. Scan existing projects on disk → merge into in-memory projects_db
  ├─ 4. Auto-start Conversion Engine on :8001 (background asyncio task)
  │     └─ Non-blocking: API is reachable on :8000 while :8001 comes up
  ├─ 5. Load PlatformConfig → app.state.platform_config
  ├─ 6. Validate platform_config.json against JSON schema (if present)
  ├─ 7. Start periodic health-check loop for Conversion Engine
  └─ 8. Start periodic stale-job cleanup loop (every 1 h, max age 24 h)
```

On shutdown the lifespan cancels background tasks, stops the Conversion Engine subprocess, and closes the shared httpx client.

### 2.2 Workspace-level shared modules

The backend has its own `shared/` package (exceptions, models, interfaces). The workspace-level `shared/` package (`platform_config`, `file_lock`, `path_resolver`, `artifact_validator`, `wave_plan_contract`, `layout_contract`, `sql_table_inference`) is loaded at import time via `importlib` to avoid shadowing.

### 2.3 Middleware

| Middleware | Purpose |
|------------|---------|
| CORS | `allow_origins=["*"]` (all origins in dev) |
| Session auth | Requires valid `X-Session-ID` header on `/api/v1/*` (except login, health, OPTIONS) |

### 2.4 Static file mounts

Frontend2 assets are served via FastAPI `StaticFiles` mounts at `/static`, `/lib`, and `/components`. SPA-style 404 fallback serves `index.html` for non-API paths.

---

## 3. Container view (logical building blocks)

### 3.1 Container view — ASCII (stacked)

```text
┌──────────────────────────────────────────────────────────────────┐
│ FastAPI (main.py + routers)                                       │
│  - Projects, files, jobs, cobol modular routes                     │
│  - GET /api/v1/cobol/:projectId/target-preview  → reads JSON     │
└────────────────────────────┬─────────────────────────────────────┘
                             │
                             ▼
┌──────────────────────────────────────────────────────────────────┐
│ batch_orchestrator.py  +  wave_planner_service.py                 │
│  - Stages: parse → IR → graph → unified blueprint + classification │
│  - Writes: analysis/unified/* , analysis/analysis/batch_* , waves  │
└───────┬────────────────────────────────────────────────────────────┘
        │
        ├──────────────────────┐
        ▼                      ▼
┌───────────────────┐   ┌─────────────────────────────────────────┐
│ Analysis core      │   │ Target preview (middle layer)           │
│ AST / IR / enrich  │   │ target_preview_builder.build_target_preview│
│ dependency graph   │   │ → target_preview.json (deterministic)     │
└───────────────────┘   └─────────────────────────────────────────┘
        │                      │
        └──────────┬───────────┘
                   ▼
        ┌──────────────────────┐
        │ Artifacts on disk     │
        │ …/analysis/unified/   │
        │ …/analysis/analysis/  │
        └──────────────────────┘
                   │
                   │ optional: client to codegen
                   ▼
        ┌──────────────────────┐
        │ Conversion Engine     │
        │ port 8001             │
        └──────────────────────┘
```

### 3.2 Same container — grouped boxes (ASCII "subgraphs")

```text
+---------------------------+     +---------------------------+
| API: FastAPI              |     | ORCH: orchestration       |
| - Routers, jobs           |     | - batch_orchestrator      |
| - target-preview handler  |     | - wave_planner_service    |
+-------------+-------------+     +-------------+-------------+
              |                                   |
              v                                   v
+-------------+-------------+     +---------------+---------------+
| CORE: analysis            |     | PREVIEW: middle layer        |
| Parse -> AST              |     | target_preview_builder       |
| IR build + enrich         |     | -> target_preview.json       |
| Dependency graph          |     +---------------+---------------+
| Unified blueprint (stg 6)   |                     |
+-------------+-------------+                     |
              \____________________________________/
                                |
                                v
              +-------------------------------------+
              | ART: artifacts on disk              |
              | analysis/unified/*                  |
              | analysis/analysis/batch_*/*         |
              +------------------+------------------+
                                 |
                    optional     |  HTTP to codegen
                                 v
              +-------------------------------------+
              | CE: Conversion Engine :8001         |
              +-------------------------------------+
```

Flow summary: **API** hands work to **ORCH**; **ORCH** drives **CORE** then **PREVIEW**; both write **ART**; **ORCH** may call **CE** optionally.

---

## 4. Directory layout (under `backend_engine_cbl_java/`)

```text
backend_engine_cbl_java/
├── main.py                          # Entry point — FastAPI app, lifespan, inline endpoints
├── requirements.txt
├── Dockerfile
├── config/
│   ├── config_loader.py             # YAML config reader (config.yaml)
│   ├── config.yaml                  # App-level settings (LLM, ports, toggles)
│   └── type_mappings.json           # COBOL PIC → Java type map
├── api/
│   ├── routers/
│   │   ├── auth.py                  # POST /login, /logout, GET /me
│   │   ├── projects.py              # CRUD projects, file upload, scan
│   │   ├── analysis_jobs.py         # POST /analysis, GET /status, /result (async jobs)
│   │   └── cobol_conversion_modular.py  # Enterprise router (analysis, conversion, wave, wiki, pipeline)
│   ├── models/                      # Pydantic request/response schemas
│   └── services/
│       └── job_manager.py           # In-memory job store (QUEUED → RUNNING → COMPLETED/FAILED)
├── modules/
│   ├── analysis/
│   │   ├── core/                    # ir_builder, summarizer
│   │   ├── services/                # analysis_orchestrator, parser_service
│   │   ├── target_preview/          # target_preview_builder, route/folder/bms projections, evidence
│   │   └── utils/
│   ├── batch/
│   │   └── services/
│   │       ├── batch_orchestrator.py        # 6-stage pipeline (authoritative)
│   │       ├── classification_report_generator.py
│   │       ├── consolidation_agent.py       # Stage 6.8
│   │       ├── duplicate_logic_agent.py     # Stage 6.9
│   │       ├── repo_summary_generator.py    # Stage 6.7 (LLM, background)
│   │       ├── blueprint_merger.py
│   │       ├── copybook_resolver.py
│   │       ├── cross_file_dependency_resolver.py
│   │       ├── file_discovery_service.py
│   │       ├── project_classifier.py
│   │       └── analysis_cache.py
│   ├── generation/
│   │   └── services/
│   │       ├── blueprint_generator.py
│   │       └── field_enrichment_service.py
│   ├── ingestion/
│   │   └── git_ingestor.py
│   └── testing/                     # Placeholder module
├── core/                            # Low-level analysis primitives
│   ├── antlr_ir_builder.py          # ANTLR/ProLeap AST → IR
│   ├── ir_enricher.py               # Type resolution, REDEFINES, OCCURS
│   ├── ir_compacter.py / ir_pruner.py
│   ├── sql_extractor.py / sql_ir_builder.py / sql_glot_enricher.py
│   ├── blueprint_aggregator.py / blueprint_enhancer.py / blueprint_enrichment.py
│   ├── complexity_analyzer.py / confidence_scorer.py
│   ├── dependency_graph_utils.py
│   ├── variable_registry.py / variable_registry_builder.py
│   ├── symbol_registry.py
│   ├── cics_summary_builder.py / cics_documentation_generator.py
│   ├── batch_pattern_detector.py
│   └── rule_based_summarizer.py / cobol_program_summarizer.py
├── services/                        # Application-level services
│   ├── cobol_parser_service.py      # Docker-based COBOL parsing
│   ├── bms_parser.py / bms_map_resolver.py / bms_field_resolver.py / bms_program_linker.py
│   ├── cics_ir_extractor.py / cics_csd_parser.py
│   ├── jcl_metadata_extractor.py / batch_schedule_extractor.py
│   ├── db2_ddl_parser.py / db2_ddl_inference.py
│   ├── wave_planner_service.py      # Wave plan generation + editing
│   ├── conversion_engine_manager.py # Subprocess / lifecycle for :8001
│   ├── conversion_engine_client.py  # HTTP client to :8001
│   ├── conversion_status_service.py
│   ├── pipeline_manager.py / progress_hub.py
│   ├── project_overview_service.py / project_dna_service.py
│   ├── risk_assessment_service.py
│   ├── sql_analysis_service.py
│   ├── health_aggregator.py
│   └── unified_parser_service.py
├── parsers/
│   ├── antlr_proleap_parser_wrapper.py   # Docker ANTLR/ProLeap
│   ├── tree_sitter_parser_wrapper.py     # Tree-sitter fallback
│   └── base_parser.py
├── helpers/                         # COBOL AST extraction helpers
├── llm_config/                      # LLM factory, config, logging wrapper
├── utils/                           # Logging, Docker check, naming, observability
├── shared/                          # Backend-local shared (exceptions, models, interfaces)
├── login_creds/                     # Hardcoded login credentials (dev)
├── output/                          # Per-project analysis output
└── tests/                           # Unit + integration tests
```

---

## 5. API surface (route map)

All API routes are prefixed `/api/v1` unless noted. Session auth (`X-Session-ID`) is required on all `/api/v1/*` routes except login and health.

### 5.1 Routers registered in `main.py`

| Router module | Prefix | Tag |
|---------------|--------|-----|
| `auth.py` | `/api/v1/auth` | auth |
| `projects.py` | `/api/v1` | projects |
| `analysis_jobs.py` | `/api/v1/analysis` | analysis-jobs |
| `cobol_conversion_modular.py` | `/api/v1` | cobol (enterprise) |

### 5.2 Inline endpoints (defined directly in `main.py`)

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/health` | Basic health |
| GET | `/api/v1/health` | API health |
| GET | `/health/docker` | Docker + parser image health |
| GET | `/api/v1/health/docker` | Same, under `/api/v1` |
| GET | `/api/v1/output/list` | List output folder contents |
| DELETE | `/api/v1/output/items/{path}` | Delete output file/folder |
| GET | `/api/v1/cobol/{project_id}/overview` | Project overview (classification, SQL, recommendations) |
| GET | `/api/v1/cobol/{project_id}/dependency-graph` | Serve `project_dependency_graph.json` |
| GET | `/api/v1/cobol/{project_id}/repo-summary` | Get or generate repo-level LLM summary on demand |
| GET | `/` | Serve `index.html` |
| GET | `/Login.html` | Serve login page |
| GET | `/Register.html` | Serve register page |
| GET | `/output` | Serve output management page |

### 5.3 Auth router (`auth.py`)

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/api/v1/auth/login` | Authenticate (returns session ID) |
| POST | `/api/v1/auth/logout` | End session |
| GET | `/api/v1/auth/me` | Current user info |

### 5.4 Projects router (`projects.py`)

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/api/v1/projects` | Create project |
| GET | `/api/v1/projects` | List projects |
| GET | `/api/v1/projects/{id}` | Get project details |
| GET | `/api/v1/projects/{id}/status` | Project status |
| POST | `/api/v1/projects/{id}/upload` | Upload file |
| POST | `/api/v1/projects/{id}/upload-directory` | Upload directory |
| GET | `/api/v1/projects/{id}/files-summary` | File summary |
| GET | `/api/v1/projects/{id}/files` | List files |
| GET | `/api/v1/projects/{id}/files/{fid}` | Get file content |
| GET | `/api/v1/projects/{id}/files/{fid}/download` | Download file |
| GET | `/api/v1/projects/{id}/project-files` | List project files |
| POST | `/api/v1/projects/{id}/project-files/{fid}/select` | Select active file |
| DELETE | `/api/v1/projects/{id}` | Delete project |

### 5.5 Analysis jobs router (`analysis_jobs.py`)

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/api/v1/analysis` | Start async analysis job (returns `job_id`) |
| GET | `/api/v1/analysis/status/{job_id}` | Poll job status |
| GET | `/api/v1/analysis/result/{job_id}` | Get completed job result |

The background task calls `BatchModule.analyze_repository()` and auto-generates a wave plan on success.

### 5.6 Enterprise modular router (`cobol_conversion_modular.py`)

This is the largest router. Key endpoint groups:

| Group | Key endpoints | Purpose |
|-------|---------------|---------|
| Analysis | `POST /cobol/convert-modular`, `POST /cobol/batch-convert` | Trigger single/batch analysis |
| Parsing | `POST /cobol/parse-modular`, `GET /cobol/{id}/ast`, `GET /cobol/{id}/ast-html` | Parse COBOL, retrieve AST |
| Conversion status | `GET /cobol/{id}/conversion-status/{task}`, `GET /cobol/{id}/latest-status`, `GET /cobol/{id}/status` | Track conversion progress |
| Code retrieval | `GET /cobol/{id}/converted-code`, `GET /cobol/{id}/all-converted-code` | Fetch generated Java |
| IR / Blueprint | `GET /cobol/{id}/ir`, `GET /cobol/{id}/blueprint` | Retrieve IR and blueprint |
| Target preview | `GET /cobol/{id}/target-preview` | Target architecture preview JSON |
| Project DNA | `GET /cobol/{id}/project-dna` | Project DNA analysis |
| Risk assessment | `GET /cobol/{id}/risk-assessment` | Migration risk scoring |
| Validation | `GET /cobol/{id}/validation-framework` | Equivalence validation |
| Issues | `POST /cobol/{id}/analyze-issues`, `GET /cobol/{id}/issues-analysis` | Issue analysis |
| Refinement | `POST /cobol/{id}/refine`, `GET /cobol/{id}/refinement-status`, `GET /cobol/{id}/refined-code`, `GET /cobol/{id}/all-refined-code` | Code refinement |
| Testing | `POST /cobol/{id}/generate-tests`, `GET /cobol/{id}/test-status`, `GET /cobol/{id}/test-files` | Test generation |
| Script analysis | `POST /cobol/{id}/analyze-script`, `GET /cobol/{id}/script-analysis`, `GET /cobol/{id}/analysis-statistics` | Deep script analysis |
| Wiki | `GET /cobol/{id}/wiki/dashboard`, `GET /cobol/{id}/wiki/architecture`, `GET /cobol/{id}/wiki/files/{name}`, `GET /cobol/{id}/wiki/download` | Understanding wiki |
| Block analysis | `POST /cobol/{id}/analyze-blocks` | Block-level analysis |
| Summary | `POST /cobol/{id}/generate-summary`, `GET /cobol/{id}/summary` | LLM summary |
| Wave planning | `POST /cobol/{id}/wave-plan/generate`, `GET /cobol/{id}/wave-plan`, `PUT /cobol/{id}/wave-plan/programs/{prog}/status`, `PUT /cobol/{id}/wave-plan/programs/{prog}/move`, `GET /cobol/{id}/wave-plan/dashboard`, `GET /cobol/{id}/wave-plan/dashboard-enhanced` | Wave plan CRUD + dashboard |
| Conversion engine | `GET /cobol/{id}/conversion-engine/health`, `POST /cobol/{id}/convert-wave`, `POST /cobol/{id}/convert-all-waves`, `GET /cobol/{id}/conversion-jobs/{jid}`, `GET /cobol/{id}/conversion-jobs` | Conversion orchestration |
| Conversion artifacts | `GET /cobol/{id}/conversion-artifacts` | All conversion JSON artifacts for tabbed detail view (§17) |
| Conversion health card | `GET /cobol/{id}/conversion-health-card` | Developer-facing diagnostics summary |
| Pipeline | `POST /cobol/{id}/pipeline`, `GET /cobol/{id}/pipeline/status`, `POST /cobol/{id}/pipeline-async`, `GET /cobol/{id}/pipeline-async/state`, `POST /cobol/{id}/retry-failed` | Pipeline execution |
| Platform | `GET /platform/health` | Platform-wide health |
| WebSocket | `WS /cobol/{id}/pipeline/progress` | Real-time pipeline progress |
| GitHub | `POST /cobol/convert-github` | Clone + analyze GitHub repo |
| JCL | `GET /cobol/{id}/jcl/{name}/metadata`, `GET /cobol/{id}/jcl/{name}/source` | JCL metadata + source |
| Synthetic data | `POST /cobol/{id}/synthetic-data`, `GET /cobol/{id}/synthetic-data` | Synthetic test data |
| Optimization | `POST /cobol/{id}/optimize`, `GET /cobol/{id}/optimized-code`, `GET /cobol/{id}/optimization-status` | Code optimization |
| Chat | `POST /cobol/{id}/chat` | Code assistant chat |

---

## 6. End-to-end analysis pipeline (batch_orchestrator stages)

The authoritative implementation lives in **`batch_orchestrator.py`** (`BatchOrchestrator.analyze_repository`). Java generation stages (7-9) have been removed — codegen lives in the separate Conversion Engine repo.

```text
  Upload / sources
        │
        ▼
 ┌──────────────────┐
 │ Stage 1           │
 │ File Discovery &  │──► programs[], copybooks[], bms[], cics_definitions[], ddl[]
 │ Classification    │    + empty_files[], program_source_categories
 └──────┬───────────┘
        ▼
 ┌──────────────────┐
 │ Stage 2           │
 │ Parallel AST/IR  │──► batch_<PROG>/ir/IR.json (per program)
 │ Generation       │    + jcl_metadata, discovered_programs, failed_programs
 └──────┬───────────┘
        │
        ├──► Stage 2.5 ──► Batch LLM polish (parallel, non-blocking)
        │                  Polishes rule-based summaries via LLM (max_workers=8)
        │
        ├──► IR Cache populated (write-through, eliminates redundant file reads)
        │
        ▼
 ┌──────────────────┐
 │ Stage 3           │
 │ Cross-File       │──► project_dependency_graph.json
 │ Dependency       │    + conversion_order[]
 │ Analysis         │
 └──────┬───────────┘
        ▼
 ┌──────────────────┐
 │ Stage 4           │
 │ Copybook         │──► Resolved copybook references
 │ Resolution       │
 └──────┬───────────┘
        ▼
 ┌──────────────────┐
 │ Stage 5           │
 │ Enhanced         │──► program summaries (LLM-augmented)
 │ Summarization    │
 └──────┬───────────┘
        │
        ├──► Stage 5b ──► Unified artifact extraction
        │                  (batch schedule, BMS maps, CICS .csd, DB2 DDL)
        │
        ▼
 ┌──────────────────┐
 │ Stage 6           │
 │ Unified Blueprint│──► analysis/unified/
 │ + Classification │    enriched_manifest.json, unified_architecture.json,
 │                  │    classification_report.json, cics_resources.json, …
 └──────┬───────────┘
        │
        ├──► Stage 6.x ──► target_preview.json  (deterministic middle layer)
        │                  (+ javaScaffoldDryRun: planned Java FQNs / name collisions)
        │
        └──► Stage 6.7 ──► repo_summary.json (background LLM; may fallback on quota)
                 │
                 └──► [same background thread `finally`]
                        Stage 6.8 ──► consolidation_rules.json
                        Stage 6.9 ──► shared_util_candidates.json
```

### 6.1 Stage details

| Stage | Method | Key inputs | Key outputs |
|-------|--------|------------|-------------|
| 1 | `_stage1_discover_files` | `source_dir` | `files` dict (programs, copybooks, bms, cics_definitions, ddl), `empty_files`, `program_source_categories` |
| 2 | `_stage2_parallel_analysis` | files, project_name, output_dir, options | `irs` dict (stem → IR path), `jcl_metadata`, `discovered_programs`, `failed_programs`, `skipped_programs` |
| 2.5 | `batch_polish_summaries` | output_dir | Polished summaries count |
| 3 | `_stage3_resolve_dependencies` | irs, output_dir, jcl_metadata, ir_cache, copybooks, programs | `dependency_graph_path`, `conversion_order` |
| 4 | `_stage4_resolve_copybooks` | analysis_result, files | `copybooks_resolved` count |
| 5 | `_stage5_enhanced_summarization` | analysis_result, dependency_result, project_name, output_dir | `summaries` list |
| 5b | `_stage5b_unified_artifact_extraction` | source_dir, files, output_dir, ir_files | BMS maps, CICS CSD, DB2 DDL, batch schedule artifacts |
| 6 | `_stage6_unified_blueprint_generation` | irs, dependency_graph_path, output_dir, categories, ir_cache, skipped, jcl_metadata | `architecture_path`, `manifest_path`, `classification_report` |
| 6.x | `build_target_preview` | output_dir, project_name, architecture_path | `target_preview.json` |
| 6.7 | `generate_repo_summary` (background thread) | output_dir, project_name, categories | `repo_summary.json` |
| 6.8 | `generate_consolidation_rules` (background, in `finally`) | output_dir, project_name | `consolidation_rules.json` |
| 6.9 | `generate_shared_util_candidates` (background, in `finally`) | output_dir, project_name | `shared_util_candidates.json` |

**Stage 6.8 — Consolidation (deterministic):** `consolidation_agent.py` scans all `batch_*/ir/IR.json`, aggregates normalized PIC / 88-level signals across programs, writes **`consolidation_rules.json`**. Consumed by the Conversion Engine to merge **`semantic_tag_overrides`** into IR fields.

**Stage 6.9 — Duplicate logic scan (deterministic):** `duplicate_logic_agent.py` fingerprints `procedure_division.paragraphs[].statements` per program, clusters identical logic appearing in **≥2 programs**, writes **`shared_util_candidates.json`** (advisory shared Util class names; no manifest mutation).

### 6.2 Target Architecture Preview (Stage 6.x) — placement in HLD

After **unified blueprint + classification** succeed, the orchestrator calls **`build_target_preview(...)`**, which writes:

| Output path | Purpose |
|-------------|---------|
| `…/analysis/unified/target_preview.json` | **Single JSON contract** for UI: projected HTTP surface (CICS + online), **disabled** batch documentation, folder tree, `not_projected` transparency rows, `warnings` |

**API for UI:** `GET /api/v1/cobol/{project_id}/target-preview`  
- Handler reads `target_preview.json` from the project output tree and returns `{ success, target_preview }` or **404** if missing.

> **Design intent:** Preview is **not** code generation. It is a **read-only projection** of what the **generated Spring app** would expose (REST) vs what runs as **batch runners**, so users see "to-be" architecture before **Convert**.

Detailed behaviour, route rules, and acceptance criteria: **`architecture/target-architecture-preview-middle-layer-strategy.md`**.

#### 6.2.1 Preview Architecture functionality (what this middle layer does)

- **Input artifacts:** Uses deterministic analysis outputs already written by earlier stages (unified architecture, classification report, related manifests). Does not require code generation.
- **Projection logic:** Converts COBOL/CICS/online understanding into a target-oriented view:
  - projected REST surface (what the generated Spring app would expose),
  - batch runner visibility (explicitly marked as disabled from online API exposure),
  - transparent `not_projected` rows for unsupported or intentionally excluded items,
  - informational `warnings` for assumptions and gaps.
- **UI-ready contract:** Produces one normalized JSON so Frontend2 can render architecture preview screens without stitching multiple files.
- **Folder-tree preview:** Includes a target folder/package structure preview to show likely generated layout before convert is triggered.
- **Read-only behavior:** Does not mutate source COBOL and does not invoke Java generation.

**Target preview module structure:**

```text
modules/analysis/target_preview/
├── __init__.py                  # Exports build_target_preview
├── target_preview_builder.py    # Main builder logic
├── route_projection.py          # CICS/online → REST route projection
├── folder_projection.py         # Target folder/package structure
├── bms_dto_projection.py        # BMS → DTO type hints
└── evidence.py                  # Evidence/provenance tracking
```

### 6.3 Repo summary (Stage 6.7) — background

- Runs in a **daemon thread** after main stages complete.  
- Writes `analysis/unified/repo_summary.json`.  
- May fail with LLM **quota / 429**; analysis still completes; preview and IR artifacts remain valid.
- Also available on-demand via `GET /api/v1/cobol/{project_id}/repo-summary` (generates lazily if not on disk).

---

## 7. Sequence: user previews target architecture after analysis

```text
User/Frontend2         Analysis :8000              Project disk
     |                       |                          |
     |-- POST start job ---->|                          |
     |                       |-- batch_orchestrator     |
     |                       |-- write unified +        |
     |                       |   target_preview.json -->|
     |                       |                          |
     |-- GET .../target-preview ----------------------->|
     |                       |-- read target_preview.json
     |<-- JSON (endpoints, folderStructure,            |
     |         not_projected, warnings) ---------------|
```

---

## 8. Conversion Engine integration

### 8.1 Lifecycle management

`services/conversion_engine_manager.py` manages the Conversion Engine as a subprocess:
- Auto-started during lifespan (background task, non-blocking)
- Periodic health-check loop (configurable interval, default 30 s)
- Graceful stop on shutdown

### 8.2 HTTP client

`services/conversion_engine_client.py` provides an async httpx client for:
- Wave conversion (`POST /cobol/{id}/convert-wave`, `POST /cobol/{id}/convert-all-waves`)
- Conversion job status polling
- Health checks
- Shared client is closed on shutdown

### 8.3 Post-conversion enrichment and output pointer

When `convert-all-waves` completes, the router performs two post-processing steps:

1. **Health card enrichment:** Extracts `output_dir` from `wave_results[0].output_dir` in the conversion engine response, calls `ConversionStatusService.enrich_with_conversion_health_card()` to merge gate-by-gate health card data into `conversion_status.json`.

2. **Output pointer persistence:** Writes `project_dir/analysis/conversion_output_pointer.json` containing the absolute path to the conversion output directory. This enables the `/conversion-artifacts` endpoint to locate conversion output even though the conversion engine writes to a separate directory tree (`code-converter-cobol-java/backend_conversion_engine/output/`).

```text
convert-all-waves response
    │
    ├─ wave_results[0].output_dir  (absolute path to batch/repo)
    │
    ├─► enrich_with_conversion_health_card(project_dir, conv_output)
    │     └─► updates analysis/conversion_status.json with health card
    │
    └─► write analysis/conversion_output_pointer.json
          └─► {"output_dir": "/.../output/test3_xxx/YYYYMMDD_HHMMSS/batch/repo"}
```

### 8.4 Conversion artifacts endpoint

`GET /api/v1/cobol/{project_id}/conversion-artifacts` returns all conversion JSON artifacts for the frontend tabbed detail view. Resolution order:

1. Pointer file (`analysis/conversion_output_pointer.json`)
2. Conversion engine output (`code-converter-cobol-java/backend_conversion_engine/output/{project_name}/`)
3. Analysis engine output (`backend_engine_cbl_java/output/{project_name}/`)
4. `project_dir/conversion_output/`
5. `project_dir/` itself

Returns: `conversion_report`, `gate_d_feedback`, `planning_phase`, `semantic_equivalence`, `testing_report` (each `null` when not found).

---

## 9. Original ASCII HLD (compact reference)

```text
┌───────────────────────────────┐
│ Frontend Dashboard / UI        │
└───────────────┬───────────────┘
                │ API requests
                ▼
┌───────────────────────────────┐
│ FastAPI API Layer (Port 8000) │
│ - Routers / endpoints          │
│ - Projects + Analysis Jobs   │
└───────────────┬───────────────┘
                │
                ▼
┌──────────────────────────────────────────────────────────────┐
│ Services Layer                                                │
│ - Parsing, IR, orchestration                                 │
│ - Program summarization (LLM where configured)               │
│ - Wave planning → wave_plan.json                             │
│ - Target preview builder (deterministic)                     │
│ - Conversion Engine client (subprocess / HTTP to :8001)      │
└───────────────┬──────────────────────────────────────────────┘
                │
                ▼
┌───────────────────────────────┐
│ Core Layer                     │
│ - IR Builder, enricher, validation                            │
│ - SQL / CICS / BMS ingestion                                 │
│ - Dependency graph + artifact writers                        │
└───────────────┬───────────────┘
                │
                ▼
┌───────────────────────────────────────────────────────────────┐
│ Artifacts (JSON / Markdown)                                   │
│ Per program: analysis/analysis/batch_<PROGRAM>/…             │
│ Unified: analysis/unified/ … + target_preview.json            │
│ Scheduling: analysis/wave_plan.json                            │
└───────────────┬───────────────────────────────────────────────┘
                │
                ▼
┌──────────────────────────────────────────────────────────────┐
│ Conversion Engine (Port 8001)                                │
│ - IR → Java, Maven layout, tests                             │
└──────────────────────────────────────────────────────────────┘
```

### Authoritative type resolution (IREnricher) subflow

```text
resolve_types() -> resolve_redefines() -> resolve_occurs()
```

---

## 10. Artifact-based contract (what the Analysis Engine produces)

Conversion Engine consumption mapping: **`architecture/conversion-engine-hld.md`** §2.

### 10.1 Per-program and graph artifacts

- **`IR.json`** (base + enriched): `ir_schema_version`, types, REDEFINES, OCCURS; **`metadata.called_programs`** for in-repo callee edges.  
- **`dependency_graph.json`**: edges for planning.  
- **`program_summary.json` / `.md`**: LLM-augmented semantic summary (when available).  
- **AST, pruned graphs, caches**: diagnostics; codegen may ignore.

### 10.2 Unified directory (`analysis/unified/`)

| File | Role |
|------|------|
| `enriched_manifest.json` | **Canonical** class blueprint for Conversion Engine (with optional `conversion_contract`). |
| `generation_manifest.json` | Parallel blueprint; human diff / tooling; conversion engine may not load. |
| `unified_architecture.json` | Summary: `base_package`, modules list, counts. |
| `classification_report.json` | Batch vs CICS / online; **`programs_by_environment`**, roles, `control_flow_patterns.batch_jobs`. |
| `cics_resources.json` | CICS transactions → programs (gateway preview input). |
| `bms_maps.json` | BMS structure (DTO hints for online `execute` typing in preview). |
| **`target_preview.json`** | **Target app** route + folder **preview** (middle layer). |
| `repo_summary.json` | Optional narrative repo summary (LLM + fallback). |
| `consolidation_rules.json` | Cross-program IR patterns (Stage 6.8). |
| `shared_util_candidates.json` | Duplicate logic clusters (Stage 6.9). |

### 10.3 Topology alignment note (classic vs consolidated)

`unified_architecture.json` and manifest rows may assume **classic** three-module layout, while the Conversion Engine may emit **one Maven module per program** in consolidated mode. The handoff must state topology explicitly (`maven_topology` / contract).

### 10.4 `wave_plan.json`

- Dependency-aware waves; entries may include **`requires_ir`**, **`conversion_mode`** (`cobol_ir`, `utility`, `jcl_dialect`, `copybook_inline`).  
- Older plans: consumers fall back to heuristics.  
- Failure modes: **`architecture/conversion-engine-hld.md`** §4–6.
- Operational-group planning is enabled by default (`WAVE_PLANNER_ENABLE_OPERATIONAL_GROUPS=true`).
- **Strict job-wave mode is now default ON** (`WAVE_PLANNER_STRICT_JOB_WAVES=true` unless explicitly overridden):
  - one `JCL_JOB` operational group maps to one primary wave,
  - optional fallback wave for ungrouped convertible programs,
  - optional final reference wave for ungrouped non-convertible items.
- Newer plans may include:
  - **`operational_groups`** (source + groups),
  - **`program_context_links`** (many-to-many linkage),
  - Per-wave **`delivery_preview`** overlay for UI.

### 10.5 Delivery Preview overlay (wave-planning UI contract)

The Analysis Engine enriches each wave with a **delivery-oriented** view used by the wave planning screen:

- **`delivery_preview.jcl_bundles`** and **`delivery_preview.cics_bundles`** include:
  - `members`, `direct_members`, `shared_members`, `shared_with`, `transactions`.
- **`delivery_preview.dependency_graph`**:
  - `nodes`, `edges`, `incoming_from_other_waves`, `outgoing_to_other_waves`.

Wave program rows may also include `execution_contexts` and `shared_across_groups`.

---

## 11. Trust model (v2.0+)

The Analysis Engine is authoritative for **COBOL→Java field/type semantics** in IR; the Conversion Engine consumes enriched IR and re-derives only when confidence is low (e.g. `confidence < 0.8`).

**Maven topology and package roots** should align via an explicit contract (`enriched_manifest` + topology flag + `wave_plan` keys).

---

## 12. Configuration

### 12.1 Application config

- `config/config.yaml` — main settings (LLM provider, model, ports, toggles)
- `config/type_mappings.json` — COBOL PIC → Java type mapping
- `llm_config/llm_config.yaml` — LLM-specific settings

### 12.2 LLM provider

Configured via `config.yaml` key `llm.provider`. For OpenAI provider, the model is hardcoded to `gpt-5.2-2025-12-11` in the lifespan. The LLM factory (`llm_config/llm_factory.py`) handles provider abstraction.

### 12.3 Environment variables

| Variable | Purpose | Default |
|----------|---------|---------|
| `ANALYSIS_ENGINE_BIND_HOST` | Override bind host | `0.0.0.0` (Windows), `::` (macOS/Linux) |
| `WAVE_PLANNER_STRICT_JOB_WAVES` | Strict job-wave mode | `true` |
| `WAVE_PLANNER_ENABLE_OPERATIONAL_GROUPS` | Operational group planning | `true` |

### 12.4 Platform config

`platform_config.json` (project root) is loaded into `app.state.platform_config` at startup and validated against a JSON schema in `shared/schemas/`.

---

## 13. Logging and observability

- **Single log file:** `logs/conversion.log` (file logging enabled, console spam disabled)
- **Enhanced logging:** `utils/enhanced_logging.py` — structured event logging with component/event_type metadata
- **System logging:** `utils/system_logging.py` — `SystemLogger` for component-scoped logging
- **Clean console:** `utils/clean_console_output.py` — formatted console output (headers, stages, success/warning/error)
- **LLM observability:** `utils/llm_observability.py` — LLM call tracking
- **Pipeline observability:** `utils/pipeline_observability.py` — pipeline stage tracking
- **WebSocket progress:** Real-time pipeline progress via `WS /cobol/{id}/pipeline/progress`

---

## 14. Docker and parsing

- **Docker health check:** `utils/docker_check.py` — verifies Docker daemon and COBOL parser image availability
- **ANTLR/ProLeap parser:** `parsers/antlr_proleap_parser_wrapper.py` — Docker-based COBOL parsing via ANTLR/ProLeap
- **Tree-sitter fallback:** `parsers/tree_sitter_parser_wrapper.py` — lightweight fallback parser
- **Dockerfile:** `Dockerfile` in backend root for containerized deployment

---

## 15. Related documents

| Document | Topic |
|----------|--------|
| `architecture/target-architecture-preview-middle-layer-strategy.md` | Preview JSON, routes, diagrams, acceptance criteria |
| `architecture/conversion-engine-hld.md` | Java codegen, gates, wave consumer, conversion artifacts tabs (§12) |
| Root `README.md` | Install & start commands |

---

## 16. Key implementation pointers (repo map)

| Area | Location (under `backend_engine_cbl_java/`) |
|------|---------------------------------------------|
| FastAPI app / entry point | `main.py` |
| Auth router | `api/routers/auth.py` |
| Projects router | `api/routers/projects.py` |
| Async analysis jobs | `api/routers/analysis_jobs.py` |
| Enterprise modular router | `api/routers/cobol_conversion_modular.py` |
| Job manager | `api/services/job_manager.py` |
| Batch orchestration + preview hook | `modules/batch/services/batch_orchestrator.py` |
| `build_target_preview` | `modules/analysis/target_preview/target_preview_builder.py` |
| Target preview API | `api/routers/cobol_conversion_modular.py` → `GET …/target-preview` |
| Wave planner | `services/wave_planner_service.py` |
| Conversion Engine manager | `services/conversion_engine_manager.py` |
| Conversion Engine client | `services/conversion_engine_client.py` |
| Conversion status service | `services/conversion_status_service.py` |
| Conversion artifacts endpoint | `api/routers/cobol_conversion_modular.py` → `GET …/conversion-artifacts` |
| Conversion health card proxy | `api/routers/cobol_conversion_modular.py` → `GET …/conversion-health-card` |
| Output pointer (post-convert) | `api/routers/cobol_conversion_modular.py` → `convert_all_waves()` |
| Conversion status tabs (HTML) | `Frontend2/conversion-status.html` |
| Conversion status tabs (JS) | `Frontend2/conversion-status.js` |
| IR builder (ANTLR) | `core/antlr_ir_builder.py` |
| IR enricher | `core/ir_enricher.py` |
| Dependency graph | `core/dependency_graph_utils.py` |
| Blueprint aggregation | `core/blueprint_aggregator.py` |
| BMS parsing | `services/bms_parser.py` |
| CICS extraction | `services/cics_ir_extractor.py`, `services/cics_csd_parser.py` |
| JCL metadata | `services/jcl_metadata_extractor.py` |
| SQL extraction | `core/sql_extractor.py`, `core/sql_ir_builder.py` |
| Consolidation agent | `modules/batch/services/consolidation_agent.py` |
| Duplicate logic agent | `modules/batch/services/duplicate_logic_agent.py` |
| Repo summary generator | `modules/batch/services/repo_summary_generator.py` |
| Project overview | `services/project_overview_service.py` |
| Risk assessment | `services/risk_assessment_service.py` |
| Tests | `tests/` |

---

## 17. Conversion Status Dashboard — Tabbed Artifact Viewer (April 2026)

The Conversion Status page (`Frontend2/conversion-status.html`) was extended with a tabbed interface for viewing all conversion JSON artifacts alongside the existing overview dashboard.

### 17.1 Tab layout

| Tab | Content | Data source |
|-----|---------|-------------|
| **Overview** | Existing dashboard: input/output counts, health card, file status table | `GET /{project_id}/conversion-status` |
| **Conversion Report** | Pipeline summary, runtime policy, program outcomes, dashboard metrics, gate status summary | `conversion_report.json` via `/conversion-artifacts` |
| **Gate Details** | Gate D healing data, compilation report, semantic equivalence, architecture lint violations | `gate_d_feedback.json` + `conversion_report.json` |
| **Planning** | Conversion goals, assumptions, service notes, risks, non-goals | `planning/planning_phase.json` |
| **Raw JSON** | Dropdown to select any artifact + syntax-highlighted JSON viewer | All 5 artifacts |

### 17.2 Frontend files

| File | Changes |
|------|---------|
| `Frontend2/conversion-status.html` | Tab bar CSS, tab panel containers, Raw JSON viewer markup |
| `Frontend2/conversion-status.js` | Tab switching logic, lazy artifact loading, per-tab renderers (`renderConversionReportTab`, `renderGateDetailsTab`, `renderPlanningTab`), JSON syntax highlighter |

### 17.3 Lazy loading

Artifacts are fetched from `/conversion-artifacts` only on the first click of a non-Overview tab. The response is cached in `artifactsData` for subsequent tab switches and the Raw JSON dropdown.

### 17.4 Cross-reference

- Backend endpoint: §8.4 (`GET /{project_id}/conversion-artifacts`)
- Output pointer mechanism: §8.3
- Conversion Engine HLD: `architecture/conversion-engine-hld.md` §12

---

## 18. Services not in original HLD (additions)

| Service | File | Purpose |
|---------|------|---------|
| `CobolLintingService` | `services/cobol_linting_service.py` | LLM-powered linting fallback for COBOL-derived Java |
| `HealthAggregator` | `services/health_aggregator.py` | Platform-wide health check (analysis + conversion engine) |
| `PipelineManager` | `services/pipeline_manager.py` | Pipeline state machine (IDLE → ANALYZING → CONVERTING → DONE) |
| `ProgressHub` | `services/progress_hub.py` | WebSocket progress broadcasting to frontend |
| `SQLAnalysisService` | `services/sql_analysis_service.py` | SQL data aggregation from IR files |
| `RiskAssessmentService` | `services/risk_assessment_service.py` | Migration risk scoring (delegates to ProjectDnaService) |
| `EnhancedIRSummaryServiceV2` | `services/enhanced_ir_summary_service_v2.py` | IR → text descriptions with intelligent truncation |
