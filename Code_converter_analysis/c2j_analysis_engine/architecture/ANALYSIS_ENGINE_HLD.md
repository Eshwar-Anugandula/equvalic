# Analysis Engine - High-Level Design (HLD)

**Version:** 3.4  
**Date:** February 2026  
**System:** COBOL to Java Conversion - Analysis Engine

---

## Table of Contents

1. [Executive Summary](#executive-summary)
2. [System Overview](#system-overview)
3. [Architecture Diagram](#architecture-diagram)
4. [Component Details](#component-details)
5. [Data Flow](#data-flow)
6. [Pipeline Stages](#pipeline-stages)
7. [Output Artifacts](#output-artifacts)
8. [Technology Stack](#technology-stack)
9. [Integration Points](#integration-points)
10. [Performance Characteristics](#performance-characteristics)
11. [Project Overview & SQL Analysis](#project-overview--sql-analysis)
12. [Frontend Dashboard Architecture](#frontend-dashboard-architecture)
13. [Quick Start](#quick-start)
14. [References](#references)
15. [Error Handling & Resilience](#error-handling--resilience)

---

**To start the Analysis Engine:** From the repository root run `cd backend_engine_cbl_java && python main.py`. The server listens on **http://localhost:8000**; API docs at http://localhost:8000/api/docs.

---

## 1. Executive Summary

The **Analysis Engine** is the first stage of the COBOL-to-Java conversion pipeline. It transforms COBOL source code into a rich **Intermediate Representation (IR)** that captures:

- **Syntax**: AST from Tree-sitter/ANTLR parsers
- **Semantics**: Data models, control flow, dependencies
- **Context**: Program summaries, copybook relationships, SQL metadata
- **CICS Metadata**: Online transaction commands, maps, programs called (v3.2)
- **Business Metrics**: Project DNA dashboard with ROI and impact analysis (v3.3)

The Analysis Engine produces structured JSON artifacts that feed the **Conversion Engine** for Java code generation and executive dashboards for business stakeholders.

### Key Capabilities

- ✅ **Multi-Parser Support**: ANTLR ProLeap (default), Tree-sitter (fallback)
- ✅ **Batch Processing**: Parallel analysis of entire COBOL repositories
- ✅ **Dependency Resolution**: Call graphs, copybook tracking, file relationships
- ✅ **JCL Support** (v3.2): Complete JCL orchestration analysis and visualization
  - Metadata extraction (job names, programs, datasets, data flow)
  - Dependency graph integration (JCL → COBOL relationships)
  - Dashboard visualization (6 dedicated tabs with D3.js diagrams)
  - Classification report integration
  - API endpoints for metadata and source retrieval
- ✅ **LLM-Enhanced Summaries**: High-level program purpose and complexity analysis (GPT-5.2)
- ✅ **Advanced SQL Extraction** (v3.1): 95% accuracy with comprehensive pattern support
  - JOIN clauses (INNER, LEFT, RIGHT, FULL, CROSS)
  - Comma-separated tables (old-style joins)
  - Schema-qualified tables (SCHEMA.TABLE)
  - INSERT with SELECT (target + source tables)
  - Table alias filtering
  - Indicator variable detection (NULL handling)
  - Full SQL text preservation for documentation
- ✅ **Incremental Analysis**: Caching and reuse of previous analysis results
- ✅ **Control-Flow Fidelity**: PERFORM UNTIL, EVALUATE WHEN OTHER, GOTO support
- ✅ **SQL Lifecycle Coverage**: OPEN/CLOSE/COMMIT/DISCONNECT/ROLLBACK
- ✅ **Field Enrichment**: Automatic field metadata extraction from IR (v3.0)
- ✅ **Manifest Enhancement**: 95%+ completeness with Phase 1 enhancements
- ✅ **Classification System**: Automatic program classification (execution env, data access, complexity)
- ✅ **Project Overview Dashboard**: Comprehensive project insights with SQL analysis and recommendations
- ✅ **Modular Architecture**: Enterprise-ready modular router for production deployments
- ✅ **Variable Registry** (v3.3): Project-level field → java_type, parent_record; persisted as `variable_registry.json` and in enriched manifest; SQL host variables linked to registry
- ✅ **Batch Pattern Detection** (v3.3): PERFORM-UNTIL driver/processor detection; `control_flow_patterns.batch_loops_by_program`, `artifact_type` SPRING_BATCH_JOB, `batch_jobs` in classification report
- ✅ **CICS Dialect in IR** (v3.3): `metadata.dialects.cics` (commands, link_programs) per program; Rajesh-aligned shape
- ✅ **Dependency Graph Enrichment** (v3.3): Edge types **DB2_TABLE**, **FILE_IO**, **CICS_LINK** in project_dependency_graph.json
- ✅ **Blueprint Artifact** (v3.3): Rajesh-compatible `blueprint.json` (entities, repositories, services, cics_metadata, db2_metadata, batch_jobs, control_flow_patterns, variable_registry summary, conversion_order)
- ✅ **BMS Field Alignment** (v3.4): Resolves BMS screen field names to program commarea field names
  - BMS-to-program linkage extraction from CICS commands
  - Map name alias resolution (INQMAP → MENMAP)
  - Commarea wrapper resolution (WS-COMMAREA → INQCOM-AREA)
  - Intelligent field matching with confidence scores
  - Enables conversion engine to generate working REST DTOs

### Architecture Version

**Current Version**: 3.4  
**Last Updated**: February 2026  
**Status**: Production

**Key Changes in v3.4** (BMS Field Alignment, Code Wiki, Risk, System Diagnostics):
- **BMS Field Alignment System**: 3-phase pipeline resolves BMS screen field names to program commarea field names
  - BMS Program Linker: Extracts CICS SEND/RECEIVE MAP commands from IRs
  - BMS Map Resolver: Resolves map name aliases (INQMAP → MENMAP)
  - BMS Field Resolver: Matches BMS fields to commarea fields with confidence scores
  - Enables conversion engine to generate working REST controllers with correct field mappings
  - Solves critical zero-data-flow issue in REST DTO generation
- **Code Wiki tab**: Single “understanding the code” experience; no separate “Understanding Your Code” heading. **Project Structure** tree includes COBOL Programs, Copybooks, JCL Files, **Batch flow**, **Screens (BMS)** (mapset → maps), **CICS**, **Data model (DB2)**, **Application vs template** — same level as programs/copybooks/JCL, with distinct section icons (programs, copybooks, jcl, screens, db2). Selecting any node opens the same tabbed detail panel (Summary, Fields/Columns, JSON as applicable); wiki artifact nodes (batch, BMS, CICS, DB2, templates) use the same panel.
- **JCL in Code Wiki**: Backend `get_jcl_metadata` / `get_jcl_source` use `project_dir` from `projects_db` (not `base_dir/output/project_name`). Frontend sends normalized JCL name; 404 shows backend detail and Retry.
- **Risk tab**: Dedicated tab showing **dependency health**: health score, badge (Good / Attention / Action), and two tables — (1) **Unused COBOL programs** with evidence (“Why we said this”), (2) **Calls to programs not in the project** (missing references) with evidence. Data from `_compute_dependency_health`; dashboard includes `dependency_health`.
- **System Diagnostics tab**: Renamed from “Executive summary”; “Project DNA” heading removed from the tab. One-page technical overview: entry points (JCL + CICS), batch flow, risk snapshot, system personality, **most called programs** (program-level: CALLs + JCL steps, top 10 with callers), top copybooks by usage, top DB2 tables. Data from `_compute_project_dna` including `top_called_programs`.

**Key Changes in v3.3** (Phases 0–5 Roadmap):
- **Phase 0**: Foundation — IR/manifest schema doc (`ANALYSIS_ENGINE_IR_AND_MANIFEST_SCHEMA.md`), tests for SqlIR/dialects.db2, blueprint decision (`BLUEPRINT_DECISION.md`)
- **Phase 2**: Variable registry — `core/variable_registry_builder.py` builds from JSON IR; persisted as `analysis/unified/variable_registry.json` and `enriched_manifest.variable_registry`; optional host-variable linking in IR `metadata.dialects.db2.all_host_variables`
- **Phase 3**: Batch (PERFORM-UNTIL) — `core/batch_pattern_detector.py`; classification report gains `control_flow_patterns.batch_loops_by_program`, `artifact_type_by_program`, `batch_jobs`
- **Phase 4**: CICS + graph — IR gains `metadata.dialects.cics` (commands, link_programs); `CrossFileDependencyResolver` adds edges DB2_TABLE, FILE_IO, CICS_LINK
- **Phase 5**: Blueprint — `core/blueprint_aggregator.py` produces `analysis/unified/blueprint.json` (single contract for conversion)

**Key Changes in v3.2**:
- **JCL Support** (Complete 4-phase implementation):
  - Phase 1: JCL Metadata Extraction (regex-based, 8 unit tests)
  - Phase 2: Dependency Graph Enhancement (ORCHESTRATES edges)
  - Phase 3: Classification & Dashboard Integration
  - Phase 4: Dashboard Visualization (6 tabs, D3.js orchestration diagram)
- JCL files discovered, analyzed, and visualized alongside COBOL programs
- API endpoints for JCL metadata and source retrieval
- Frontend dashboards (Conversion Status + Project Overview) display JCL files
- 100% success rate on test projects (15/15 JCL files processed)

**Key Changes in v3.1**:
- Modular enterprise router architecture
- Project overview dashboard with classification and SQL analysis
- Enhanced LLM configuration (GPT-5.2-2025-12-11 default)
- **Advanced SQL Extraction** (95% accuracy):
  - JOIN clause support (all types)
  - Comma-separated table extraction
  - Schema-qualified table handling
  - INSERT with SELECT support
  - Table alias filtering
  - Indicator variable detection
  - Full SQL text preservation
  - 15 comprehensive tests (100% pass rate)
- Improved startup sequence with health checks
- UUID → project name resolution
- System event logging with structured metadata
- Clean console output with formatted boxes

**Key Changes in v3.0**:
- Field enrichment service for manifest completeness
- Phase 1 manifest enhancements (95%+ completeness)
- Simplified blueprint generation (uses dependency graph directly)
- ANTLR ProLeap as default parser (no Docker dependency)
- Enhanced SQL extraction with lifecycle support

---

## 2. System Overview

```
┌─────────────────────────────────────────────────────────────────────────┐
│                          ANALYSIS ENGINE                                │
│                                                                         │
│  Input: COBOL Source Files (.cob, .cbl, .cobol) + JCL Files (.jcl)   │
│  Output: IR JSON + Manifests + Dependency Graphs + Classification     │
│                                                                         │
│  ┌──────────────┐   ┌──────────────┐   ┌──────────────┐              │
│  │ Preprocessor │ → │    Parser    │ → │  IR Builder  │              │
│  │ (Hide SQL)   │   │   Service    │   │              │              │
│  └──────────────┘   └──────────────┘   └──────────────┘              │
│         ↓                   ↓                   ↓                      │
│  Preprocessed          AST (no SQL)        Base IR                     │
│  COBOL (markers)                                                       │
│         ↓                                       ↓                      │
│  ┌──────────────┐                       ┌──────────────┐              │
│  │ SQL Extractor│ ───────────────────→  │  Enrichment  │              │
│  │ (Extract SQL)│                       │   Services   │              │
│  └──────────────┘                       │ • SQL Meta   │              │
│         ↓                                │ • Summary    │              │
│  SQL Metadata                            │ • Classify   │              │
│                                          └──────────────┘              │
│  ┌──────────────┐                              ↓                      │
│  │JCL Metadata  │ ───────────────────→  ┌──────────────┐              │
│  │  Extractor   │                       │  Dependency  │              │
│  │ (Regex-based)│                       │    Graph     │              │
│  └──────────────┘                       │  (JCL→COBOL) │              │
│         ↓                                └──────────────┘              │
│  JCL Metadata                                   ↓                      │
│  (job, programs,                                                       │
│   datasets, flow)                                                      │
│                                                 ↓                      │
│  ┌──────────────┐                       ┌──────────────┐              │
│  │BMS Field     │ ───────────────────→  │  Unified     │              │
│  │  Alignment   │                       │  Artifacts   │              │
│  │ (v3.4)       │                       │              │              │
│  └──────────────┘                       └──────────────┘              │
│         ↓                                       ↓                      │
│  BMS-Program                                                           │
│  Linkage + Field                                                       │
│  Resolution                                                            │
│                                                 ↓                      │
│                          ┌──────────────────────────────────┐         │
│                          │   Unified Architecture JSON      │         │
│                          │ • enriched_manifest.json         │         │
│                          │   (+ variable_registry, v3.3)    │         │
│                          │ • blueprint.json (v3.3)          │         │
│                          │ • variable_registry.json (v3.3)  │         │
│                          │ • bms_program_linkage.json (v3.4)│         │
│                          │ • bms_maps.json (v3.4)           │         │
│                          │ • IR.json (SQL + CICS dialects)  │         │
│                          │ • classification_report.json     │         │
│                          │   (+ control_flow_patterns, v3.3) │         │
│                          │ • dependency_graph.json          │         │
│                          │   (CALL, DB2_TABLE, FILE_IO,     │         │
│                          │    CICS_LINK, JCL→COBOL; v3.3)   │         │
│                          │ • jcl_metadata.json (per JCL)    │         │
│                          │ • target_preview.json (+javaScaffoldDryRun) │
│                          │ • consolidation_rules.json (6.8)  │         │
│                          │ • shared_util_candidates.json (6.9)│        │
│                          └──────────────────────────────────┘         │
└─────────────────────────────────────────────────────────────────────────┘
```

### Design Principles

1. **Parser Agnostic**: Abstraction layer supports multiple COBOL parsers
2. **Semantic Fidelity**: Preserves COBOL semantics (OCCURS, REDEFINES, EVALUATE)
3. **Traceability**: Every IR element links back to original COBOL source
4. **Extensibility**: Modular services for adding new analysis capabilities

---

## 3. Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                    ANALYSIS ENGINE ARCHITECTURE (v2.0)                       │
│                      (backend_engine_cbl_java)                               │
└─────────────────────────────────────────────────────────────────────────────┘

  Entry points: POST /api/v1/cobol/{id}/convert-batch (sync) and
  POST /api/v1/analysis (async job). Both use BatchModule → BatchOrchestrator.

                              ┌──────────────────┐
                              │  FastAPI Server  │
                              │   (main.py)      │
                              │   Port: 8000     │
                              └────────┬─────────┘
                                       │
                    ┌──────────────────┼──────────────────┐
                    │                  │                  │
         ┌──────────▼─────────┐ ┌─────▼──────┐ ┌────────▼────────┐
         │  Project Manager   │ │ Batch /    │ │  Health Checks  │
         │  (projects.py)     │ │ analysis   │ │  (Docker/LLM)   │
         │                    │ │ jobs API   │ │                 │
         └──────────┬─────────┘ └─────┬──────┘ └─────────────────┘
                    │                  │
                    └──────────┬───────┘
                               │
                    ┌──────────▼──────────────┐
                    │ BatchOrchestrator /     │
                    │ AnalysisModule          │
                    └──────────┬──────────────┘
                               │
                    ┌──────────▼──────────────┐
                    │  Unified Parser Service │
                    │  (unified_parser_       │
                    │   service.py)           │
                    │  • Parser selection     │
                    │  • Fallback logic       │
                    └──────────┬──────────────┘
                               │
                    ┌──────────▼──────────────┐
                    │  COBOL Preprocessor     │
                    │  (cobol_preprocessor.py)│
                    │  ┌────────────────────┐ │
                    │  │ • Expand COPY      │ │
                    │  │ • Handle EXEC SQL  │ │
                    │  │ • Normalize syntax │ │
                    │  │ • Add markers      │ │
                    │  └────────────────────┘ │
                    └──────────┬──────────────┘
                               │
              ┌────────────────┼────────────────┐
              │                │                │
    ┌─────────▼────────┐ ┌────▼─────────┐ ┌───▼──────────┐
    │  Tree-sitter     │ │  ANTLR       │ │  Parser      │
    │  Parser Wrapper  │ │  ProLeap     │ │  Factory     │
    │  (Docker)        │ │  Wrapper     │ │              │
    │  • Invoke Docker │ │  • Fallback  │ │  • Config    │
    │  • Capture AST   │ │  • No Docker │ │  • Selection │
    └─────────┬────────┘ └────┬─────────┘ └──────────────┘
              │                │
              └────────┬───────┘
                       │
            ┌──────────▼──────────────┐
            │   AST Transformation    │
            │   (transform_*.py)      │
            │   ┌──────────────────┐  │
            │   │ • IF nesting     │  │
            │   │ • Data nesting   │  │
            │   │ • Save variants  │  │
            │   └──────────────────┘  │
            └──────────┬──────────────┘
                       │
            ┌──────────▼──────────────┐
            │   IR Conversion         │
            │   (ir_conversion.py)    │
            │   ┌──────────────────┐  │
            │   │ • Data Model     │  │
            │   │ • Control Flow   │  │
            │   │ • Loop Semantics │  │
            │   │ • GOTO Targets   │  │
            │   │ • I/O Files      │  │
            │   │ • Copybook track │  │
            │   └──────────────────┘  │
            └──────────┬──────────────┘
                       │
        ┌──────────────┼──────────────┐
        │              │              │
┌───────▼────────┐ ┌──▼──────────┐ ┌─▼────────────┐
│  SQL Extractor │ │  Summary    │ │  Dependency  │
│  (sql_         │ │  Service    │ │  Graph       │
│   extractor.py)│ │  (LLM)      │ │  Builder     │
│  ┌──────────┐  │ │  ┌───────┐  │ │  ┌────────┐  │
│  │ • Scan   │  │ │  │ GPT-5.2│ │ │  │ CALL   │  │
│  │   markers│  │ │  │ GPT-4o│  │ │  │ COPY   │  │
│  │ • Parse  │  │ │  │ Prompt│  │ │  │ Files  │  │
│  │   SQL    │  │ │  └───────┘  │ │  └────────┘  │
│  │ • Extract│  │ │             │ │              │
│  │   tables │  │ │             │ │              │
│  │   (JOIN, │  │ │             │ │              │
│  │   comma, │  │ │             │ │              │
│  │   schema)│  │ │             │ │              │
│  │ • Extract│  │ │             │ │              │
│  │   columns│  │ │             │ │              │
│  │ • Extract│  │ │             │ │              │
│  │   host   │  │ │             │ │              │
│  │   vars + │  │ │             │ │              │
│  │   indicat│  │ │             │ │              │
│  │ • SQL    │  │ │             │ │              │
│  │   lifecyc│  │ │             │ │              │
│  │ • Full   │  │ │             │ │              │
│  │   text   │  │ │             │ │              │
│  │   capture│  │ │             │ │              │
│  └──────────┘  │ │             │ │              │
└───────┬────────┘ └──┬──────────┘ └─┬────────────┘
        │              │              │
        └──────────────┼──────────────┘
                       │
            ┌──────────▼──────────────┐
            │   Manifest Enrichment   │
            │   ┌──────────────────┐  │
            │   │ • Domain classes │  │
            │   │ • SQL entities   │  │
            │   │ • SQL DTOs       │  │
            │   │ • Copybook track │  │
            │   │ • Dependencies  │  │
            │   │   (CALL/PERFORM │  │
            │   │    /GOTO)       │  │
            │   └──────────────────┘  │
            └──────────┬──────────────┘
                       │
            ┌──────────▼──────────────┐
            │   Output Artifacts      │
            │   ┌──────────────────┐  │
            │   │ Per-Program:     │  │
            │   │ • IR.json        │  │
            │   │ • AST variants   │  │
            │   │ • Summary        │  │
            │   │ • Preprocessed   │  │
            │   │                  │  │
            │   │ Project-Level:   │  │
            │   │ • enriched_      │  │
            │   │   manifest.json  │  │
            │   │ • unified_       │  │
            │   │   architecture   │  │
            │   │ • dependency_    │  │
            │   │   graph.json     │  │
            │   └──────────────────┘  │
            └─────────────────────────┘
```

**Key Components Added in v2.0**:
- ✅ **COBOL Preprocessor**: Copybook expansion, SQL handling, **graceful degradation** ✨
- ✅ **SQL Extractor**: Embedded SQL detection and metadata extraction
- ✅ **AST Transformation**: IF/Data nesting with multiple variants saved
- ✅ **Enhanced IR**: Copybook tracking, SQL metadata integration
- ✅ **Warning System**: Structured warnings for missing copybooks and preprocessing issues ✨

**AST Processing Note**:
- Parser generates `_ast.json` (main AST with transformations)
- Additional variants saved for debugging: `_original`, `_transformed`, `_cleaned`, `_simplified`
- **Only `_ast.json` is used for IR conversion**
- Other variants used for debugging, validation, and LLM analysis

---

## 4. Component Details

### 4.1 Entry Point: FastAPI Server (`main.py`)

**Responsibility**: HTTP API server for analysis requests

**Server Configuration**:
- **Host**: `0.0.0.0` (all interfaces)
- **Port**: `8000`
- **Framework**: FastAPI with Uvicorn
- **CORS**: Enabled for all origins (configure for production)
- **Lifespan Management**: Async context manager for startup/shutdown

**Key Features**:
- REST API endpoints for project management
- Modular enterprise conversion router
- Batch analysis orchestration
- Health checks (Docker, LLM)
- Static file serving for frontend (Frontend2)
- Automatic project discovery on startup
- Clean console logging with structured file logging
- Project overview dashboard with classification and SQL analysis

**Startup Sequence** (from logs):
```
1. Mount frontend static files (Frontend2)
2. Load modular enterprise router
3. Display LLM configuration box:
   - Provider: OPENAI
   - Model: gpt-5.2-2025-12-11 (hardcoded for OpenAI)
   - Endpoint: https://api.openai.com/v1
4. Check Docker health status
   - Warn if Docker not ready (parsing may fail)
   - Log detailed Docker status (daemon, image, etc.)
5. Scan for existing projects in output directory
   - Merge with in-memory projects_db
   - Resolve UUID → project name mappings
6. Display startup summary:
   - Frontend directory path
   - API documentation URL
   - Success message
```

**API Endpoints**:

Routers: `api/routers/projects.py` (prefix `/api/v1`), `api/routers/analysis_jobs.py` (prefix `/api/v1/analysis`), `api/routers/cobol_conversion_modular.py` (prefix `/api/v1/cobol`).

```
# Project Management (api/routers/projects.py)
POST   /api/v1/projects                          # Create project
GET    /api/v1/projects                          # List all projects
GET    /api/v1/projects/{project_id}             # Get project
GET    /api/v1/projects/{project_id}/status      # Project status
POST   /api/v1/projects/{project_id}/files/upload           # Upload file
POST   /api/v1/projects/{project_id}/files/upload-directory  # Upload directory
GET    /api/v1/projects/{project_id}/files/list  # List files
DELETE /api/v1/projects/{project_id}             # Delete project

# Async Analysis Jobs (api/routers/analysis_jobs.py)
POST   /api/v1/analysis                          # Start analysis job (returns job_id)
GET    /api/v1/analysis/status/{job_id}          # Job status
GET    /api/v1/analysis/result/{job_id}          # Job result
  Uses BatchModule.analyze_repository() in background.

# Batch Analysis (Modular Router - api/routers/cobol_conversion_modular.py)
POST   /api/v1/cobol/{project_id}/convert-batch  # Synchronous batch analysis
  Body: { "parallel_processing": true, "max_workers": 4, "analysis_only": true }
POST   /api/v1/cobol/{project_id}/convert        # Single-file conversion

# Conversion Status & Project DNA (dashboard)
GET    /api/v1/cobol/{project_id}/conversion-status  # File-level status (ConversionStatusService)
GET    /api/v1/cobol/{project_id}/project-dna        # Project DNA / ROI metrics (ProjectDNAService)

# Project Overview
GET    /api/v1/cobol/{project_id}/overview       # Comprehensive overview (ProjectOverviewService)
  Returns: project statistics, classification, SQL analysis, table usage, recommendations

# JCL
GET    /api/v1/cobol/{project_id}/jcl/{jcl_name}/metadata  # JCL metadata JSON
GET    /api/v1/cobol/{project_id}/jcl/{jcl_name}/source     # Raw JCL file content

# Artifacts (modular router)
GET    /api/v1/cobol/{project_id}/ir             # Get IR for program
GET    /api/v1/cobol/{project_id}/blueprint      # Get blueprint
GET    /api/v1/cobol/{project_id}/ast            # AST JSON
GET    /api/v1/cobol/{project_id}/convert/status # Latest conversion task status

# Health Checks
GET    /health                                    # Basic health check
GET    /api/v1/health                             # API health check
GET    /health/docker                             # Docker health check
GET    /api/v1/health/docker                      # API Docker health check

# Frontend
GET    /                                         # Serve index.html
GET    /Login.html                               # Serve login page
GET    /Register.html                            # Serve register page
GET    /static/*                                 # Static assets
GET    /lib/*                                    # Library files
GET    /components/*                             # UI components

# Documentation
GET    /api/docs                                 # Swagger UI
GET    /api/redoc                                # ReDoc UI
```

Additional modular-router endpoints (refinement, tests, wiki, pipeline, optimize, chat, etc.) are documented in `api/routers/cobol_conversion_modular.py` and at `/api/docs`.

**Batch and async analysis (code)**:
- **Synchronous batch**: `POST /api/v1/cobol/{project_id}/convert-batch` calls into the modular router, which uses `AnalysisModule` and the same 6-stage pipeline orchestrated by `BatchOrchestrator` (see §6 Pipeline Stages).
- **Async batch**: `POST /api/v1/analysis` (router `api/routers/analysis_jobs.py`) creates a job and runs `BatchModule().analyze_repository(project_dir/sources, project_name, project_dir, options)` in a background task. Status/result: `GET /api/v1/analysis/status/{job_id}`, `GET /api/v1/analysis/result/{job_id}`. `BatchModule` is in `modules/batch/`; it delegates to `BatchOrchestrator`.
- **Dashboard data**: `GET /api/v1/cobol/{project_id}/conversion-status` uses `ConversionStatusService` (reads/writes `analysis/conversion_status.json`). `GET /api/v1/cobol/{project_id}/project-dna` uses `ProjectDNAService` (builds/reads `analysis/project_dna.json`). `GET /api/v1/cobol/{project_id}/overview` uses `ProjectOverviewService` (aggregates classification, manifest, dependency graph, repo_summary). **Code Wiki**: `get_wiki_dashboard` returns `project_dna` (entry points, batch flow, risk snapshot, top_copybooks, top_tables, **top_called_programs**, system_personality) and `dependency_health` (unused_programs with evidence, missing_references, health_score, health_badge, health_label). JCL metadata/source use `get_jcl_metadata` / `get_jcl_source` with project_dir from projects_db.

**Logging Configuration**:
- **Console**: Clean output with formatted boxes (no spam)
- **File**: Single log file (`logs/conversion.log`)
- **Structured**: JSON logs for system events (`logs/main_application_structured.jsonl`)
- **LLM Calls**: Separate log (`logs/system/llm_calls.log`)
- **System Events**: Detailed trace logs (`logs/system/system_trace.log`)

**Configuration** (code uses `config.config_loader.get_config()`):
- **Parser & pipeline**: `config/config.yaml` — parser selection (`parser.active`: `antlr_proleap` | `tree_sitter`), paths, thresholds, AST simplification, security placeholders. See `config/config_loader.py`.
- **LLM**: `llm_config/llm_config.yaml` — provider (`openai` | `aws_bedrock`), model, API key (prefer `OPENAI_API_KEY` env), timeout, caching. Main startup reads provider from config; OpenAI model is `gpt-5.2-2025-12-11` in code.
- **Environment**: `.env` in `backend_engine_cbl_java` is loaded by config loader (e.g. `OPENAI_API_KEY`).

**Frontend Integration**:
- Frontend directory: `../Frontend2`
- Static files mounted at `/static`, `/lib`, `/components`
- SPA routing support (404 → index.html)
- Project overview dashboard with tabs:
  - Overview (statistics, classification)
  - SQL Analysis (commands, tables, patterns)
  - Programs (list with details)
  - Dependencies (call graph visualization)

**Project Discovery**:
- Scans `output/` directory on startup
- Loads existing projects into `projects_db`
- Merges by project directory path (prevents duplicates)
- Resolves UUID → project name mappings
- Logs count of loaded projects

**Docker Health Check**:
- Checks Docker installation and version
- Checks Docker daemon status
- Checks for `tree-sitter-cobol-parser` image
- Warns if Docker not ready (ANTLR fallback available)
- Logs detailed status to system logs

**Error Handling**:
- 404: JSON for API, index.html for frontend (SPA routing)
- 500: JSON with error details + exception logging
- HTTP exceptions: Logged with metadata (path, method, status, detail)
- System events: Logged to structured logs with component/event_type

---

### 4.2 Preprocessing Layer

#### 4.2.1 COBOL Preprocessor (`cobol_preprocessor.py`)

**Responsibility**: Normalize COBOL syntax and expand copybooks before parsing with graceful degradation

**Critical Functions**:

1. **Copybook Expansion with Graceful Degradation** ✨ NEW
   - Detects `COPY` statements in COBOL source
   - Searches for copybook files in configured paths (dynamic discovery)
   - Recursively expands nested copybooks
   - Prevents circular includes (per-section tracking)
   - Adds metadata markers around expanded content
   - **Graceful Degradation**: If copybook not found:
     - Comments out the COPY statement (keeps parser happy)
     - Records structured warning for frontend display
     - Continues processing (doesn't fail)

2. **EXEC SQL/CICS Handling**
   - Detects `EXEC SQL` and `EXEC CICS` blocks
   - Replaces with COBOL comments (preserves structure)
   - Adds placeholder `DISPLAY` statements
   - Enables SQL extraction in later stages

3. **Comment Normalization**
   - Converts traditional comments (`*` in column 7) to `*>` format
   - Ensures whitespace after `*>` for parser compatibility
   - Handles leading comments (before IDENTIFICATION DIVISION)

4. **Optional Paragraph Handling**
   - Comments out `AUTHOR`, `INSTALLATION`, `DATE-WRITTEN`, etc.
   - Improves parser compatibility across COBOL dialects

5. **Warning Collection System** ✨ NEW
   - Tracks all preprocessing warnings
   - Structured format for frontend display
   - Includes line numbers, severity, and context
   - Accessible via `get_warnings()` API

**Copybook Search Algorithm** (Enhanced with Dynamic Discovery):
```python
# Dynamic discovery based on project structure:
1. Source file directory
2. Walk up directory tree looking for:
   - copybook/, copybooks/, copy/, COPY/, COPYBOOK/, COPYBOOKS/
   - include/, includes/, inc/, INC/
   - Subdirectories (common/, batch/, online/, etc.)
3. Configured paths from config.yaml
4. Cache discovered paths for performance

# Extensions tried (in order):
.cpy, .cbl, .cob, (no extension)

# Graceful Degradation:
If copybook not found:
  1. Comment out COPY statement (parser-safe)
  2. Record warning with metadata
  3. Continue processing (don't fail)
```

**Graceful Degradation Example** ✨ NEW:

**Input (Missing Copybook)**:
```cobol
       WORKING-STORAGE SECTION.
       COPY MISSING-COPYBOOK.
       01 WS-COUNTER PIC 9(5).
```

**Output (Preprocessed with Warning)**:
```cobol
       WORKING-STORAGE SECTION.
      * COPY MISSING-COPYBOOK. (copybook not found - commented out)
       01 WS-COUNTER PIC 9(5).
```

**Warning Recorded**:
```json
{
  "line_number": 2,
  "severity": "WARNING",
  "message": "Copybook 'MISSING-COPYBOOK' not found in search paths",
  "warning_type": "MISSING_COPYBOOK",
  "copybook_name": "MISSING-COPYBOOK",
  "source_file": "PROGRAM.cbl",
  "searched_paths": [
    "/path/to/copybooks",
    "/path/to/source/dir"
  ]
}
```

**Example Transformation**:

**Input (Original COBOL)**:
```cobol
       WORKING-STORAGE SECTION.
       COPY CUSTOMER-RECORD.
       
       EXEC SQL
           SELECT CUSTOMER_ID, CUSTOMER_NAME
           FROM CUSTOMERS
           WHERE STATUS = :WS-STATUS
       END-EXEC.
```

**Output (Preprocessed)**:
```cobol
       WORKING-STORAGE SECTION.
      * COPYBOOK-START: CUSTOMER-RECORD
      * COPY-STATEMENT: COPY CUSTOMER-RECORD.
       01 CUSTOMER-RECORD.
          05 CUSTOMER-ID    PIC 9(10).
          05 CUSTOMER-NAME  PIC X(50).
      * COPYBOOK-END: CUSTOMER-RECORD
       
      *> [SQL] EXEC SQL
      *> [SQL]     SELECT CUSTOMER_ID, CUSTOMER_NAME
      *> [SQL]     FROM CUSTOMERS
      *> [SQL]     WHERE STATUS = :WS-STATUS
      *> [SQL] END-EXEC.
       DISPLAY "[SQL-PLACEHOLDER]"
```

**Metadata Markers**:
- `* COPYBOOK-START: {name}` - Marks beginning of expanded copybook
- `* COPY-STATEMENT: {original}` - Preserves original COPY statement
- `* COPYBOOK-END: {name}` - Marks end of expanded copybook
- `*> [SQL] {statement}` - Marks SQL statement lines
- `*> [CICS] {command}` - Marks CICS command lines
- `DISPLAY "[SQL-PLACEHOLDER]"` - Placeholder for EXEC SQL blocks

**Circular Include Prevention** (Enhanced):
```python
# Per-section tracking (avoids false positives)
self.processed_copybooks: Dict[str, Set[str]] = {}

# Before loading copybook:
section = determine_current_section(line)  # WORKING-STORAGE, FILE, etc.
if copybook_name in self.processed_copybooks.get(section, set()):
    return "* CIRCULAR INCLUDE: {copybook_name}"
```

**Warning Collection API** ✨ NEW:
```python
class CobolPreprocessor:
    def _record_warning(self, line_number: int, severity: str, 
                       message: str, warning_type: str, **extra_data):
        """Record a preprocessing warning for frontend display"""
        warning = {
            "line_number": line_number,
            "severity": severity,  # WARNING, ERROR, INFO
            "message": message,
            "warning_type": warning_type,  # MISSING_COPYBOOK, CIRCULAR_INCLUDE, etc.
            "source_file": self.current_file,
            **extra_data
        }
        self.warnings.append(warning)
    
    def get_warnings(self) -> List[Dict]:
        """Get all warnings collected during preprocessing"""
        return self.warnings.copy()
    
    def has_warnings(self) -> bool:
        """Check if any warnings were recorded"""
        return len(self.warnings) > 0
```

**Warning Types**:
- `MISSING_COPYBOOK` - Copybook file not found
- `CIRCULAR_INCLUDE` - Circular copybook reference detected
- `SYNTAX_NORMALIZATION` - Comment or syntax normalized
- `EXEC_SQL_HANDLED` - SQL block converted to comments
- `EXEC_CICS_HANDLED` - CICS block converted to comments

**Integration Points**:
- Called by `CobolParserService` before Docker parsing
- Output fed to Tree-sitter/ANTLR parsers
- Metadata markers used by SQL Extractor
- **Warnings accessible via API** for frontend display ✨ NEW
- **Graceful degradation** ensures parsing continues even with missing copybooks ✨ NEW

**Frontend Integration** ✨ NEW:
```python
# After preprocessing:
preprocessor = CobolPreprocessor()
preprocessed_code = preprocessor.preprocess(cobol_code, source_file)

# Check for warnings:
if preprocessor.has_warnings():
    warnings = preprocessor.get_warnings()
    # Display warnings in UI:
    # - Missing copybooks
    # - Circular includes
    # - Syntax normalizations
```

**Benefits of Graceful Degradation**:
1. ✅ **No Analysis Failures**: Missing copybooks don't stop the pipeline
2. ✅ **Visibility**: Warnings shown in frontend for user awareness
3. ✅ **Parser Compatibility**: Commented-out COPY statements don't break parser
4. ✅ **Partial Analysis**: Can analyze programs even with incomplete dependencies
5. ✅ **Production Ready**: Handles real-world scenarios (missing/moved copybooks)

---

### 4.3 Parser Layer

### 4.3.1 Unified Parser Service (`unified_parser_service.py`)

**Responsibility**: Parser abstraction and selection

**Features**:
- Dynamic parser selection (config/env-driven)
- Fallback mechanism (ANTLR → Tree-sitter)
- Consistent API across parsers

**Configuration**: Parser config in `config/config.yaml` (see §4.1 Configuration). LLM in `llm_config/llm_config.yaml`.
```yaml
# config/config.yaml
parser:
  active: "antlr_proleap"  # Default: ANTLR ProLeap (no Docker)
  parsers:
    antlr_proleap: { ... }
    tree_sitter: { ... }
```

**Default Parser**: ANTLR ProLeap (no Docker dependency)  
**Fallback Parser**: Tree-sitter (requires Docker)

#### 4.3.2 ANTLR ProLeap Parser (`antlr_proleap_parser_wrapper.py`)

**Responsibility**: Primary COBOL parser using ANTLR grammar

**Advantages**:
- ✅ No Docker dependency
- ✅ Handles more COBOL dialects
- ✅ Better error messages
- ✅ Faster startup time
- ✅ Production-ready

**Use Cases**:
- Default parser for all COBOL files
- Handles COBOL 85 standard
- Supports embedded SQL/CICS

#### 4.3.3 Tree-sitter Parser Wrapper (`cobol_parser_service.py`)

**Responsibility**: Fallback COBOL parsing via Tree-sitter (Docker-based)

**Process**:
1. **Preprocess COBOL** (via `CobolPreprocessor`)
   - Normalize format (FIXED/VARIABLE)
   - Expand COPY statements
   - Handle EXEC SQL/CICS blocks
2. **Invoke Docker container** with Tree-sitter parser
3. **Capture AST JSON** from stdout
4. **Apply AST transformations**:
   - IF block nesting (flat → nested structure)
   - Data Division nesting (parent-child relationships)
5. **Save AST files**:
   - Original AST (raw from parser)
   - Transformed AST (nested structure)

**Docker Command**:
```bash
docker run --rm \
  -v /workspace:/workspace \
  tree-sitter-cobol-parser \
  /workspace/program.cob
```

**AST Transformations**:

1. **IF Block Nesting** (`transform_if_blocks_from_ast_dict`):
   - Converts flat IF/ELSE/END-IF to nested structure
   - Preserves COBOL semantics (nested IF conditions)
   - Enables proper control flow analysis

2. **Data Division Nesting** (`transform_data_division_from_ast_dict`):
   - Builds parent-child relationships based on COBOL levels
   - Level 01 → parent, Level 05 → child
   - Enables hierarchical data model extraction

**Output Files**:
- `{program}_original.json` - Raw AST from parser
- `{program}_transformed.json` - Nested AST (IF blocks, data entries)

**Error Handling**:
- Captures Docker stdout/stderr
- Logs parse failures with line numbers
- Falls back to ANTLR on failure

**Use Cases**:
- ANTLR parse failures
- COBOL dialects not supported by ANTLR
- Validation/comparison

---

### 4.4 IR Conversion Layer

#### 4.4.1 IR Builder (`ir_conversion.py`)

**Responsibility**: Transform AST → Intermediate Representation

**IR Data Model**:
```python
@dataclass
class IRProgram:
    program_name: str
    data_model: Dict[str, List[IRRecord]]  # WORKING-STORAGE, FILE SECTION
    io: Dict[str, List[IRFile]]            # File definitions
    control_flow: IRControlFlow            # Paragraphs, statements
    copybooks: List[CopybookMetadata]      # Copybook tracking
    metadata: Dict[str, Any]
```

**Key Transformations**:
1. **Data Model Extraction**:
   - Parse PIC clauses → Java types (String, BigDecimal, Integer)
   - Handle OCCURS (arrays), REDEFINES (unions)
   - Track Level-88 conditions, Level-66 RENAMES

2. **Control Flow Extraction**:
   - PROCEDURE DIVISION → paragraphs
   - Statements: MOVE, COMPUTE, IF, EVALUATE, PERFORM, GOTO, CALL
   - Preserve COBOL semantics (EVALUATE → switch, IF nesting, WHEN OTHER)
   - Compound condition trees (AND/OR/NOT) retained in IR
   - Loop semantics preserved (PERFORM UNTIL / VARYING)

3. **I/O Extraction**:
   - FILE SECTION → file definitions
   - OPEN, READ, WRITE, CLOSE operations

4. **Copybook Tracking**:
   - COPY statement detection
   - Copybook expansion (via preprocessor)
   - Provenance tracking (which fields came from which copybook)

**Output**: `IR.json` (per program)

---

### 4.5 Enrichment Services

#### 4.5.1 SQL Extractor (`sql_extractor.py`) - ENHANCED v3.1

> **🎯 SQL EXTRACTION ENHANCEMENTS (v3.1)**
> 
> **Accuracy Improvement**: 70% → 95% (25% increase)
> 
> **6 Critical Patterns Fixed**:
> 1. ✅ JOIN clauses (INNER, LEFT, RIGHT, FULL, CROSS)
> 2. ✅ Comma-separated tables (FROM T1, T2, T3)
> 3. ✅ Schema-qualified tables (SCHEMA.TABLE)
> 4. ✅ INSERT with SELECT (target + source)
> 5. ✅ Table aliases (filtered out)
> 6. ✅ Indicator variables (NULL handling)
> 
> **Test Coverage**: 15 comprehensive tests (100% pass rate)
> 
> **Impact**: Better data lineage, accurate table inventory, complete SQL documentation

**Responsibility**: Extract embedded SQL from preprocessed COBOL with 95%+ accuracy

**How It Works**:

The SQL Extractor operates on **preprocessed COBOL files** where EXEC SQL blocks have been converted to comments by the preprocessor.

**Detection Algorithm**:

1. **Scan for SQL Markers**:
   ```cobol
   *> [SQL] EXEC SQL
   *> [SQL]     SELECT CUSTOMER_ID, CUSTOMER_NAME
   *> [SQL]     FROM CUSTOMERS
   *> [SQL]     WHERE STATUS = :WS-STATUS
   *> [SQL] END-EXEC.
   DISPLAY "[SQL-PLACEHOLDER]"
   ```

2. **Extract SQL Content**:
   - Collect lines between `*> [SQL]` markers
   - Skip `EXEC SQL` and `END-EXEC` lines
   - Join lines to reconstruct SQL statement
   - Skip non-executable directives (BEGIN/END DECLARE, INCLUDE SQLCA)
   - **Preserve original SQL text** for documentation

3. **Parse SQL Statement** (ENHANCED):
   - Determine SQL type (SELECT, INSERT, UPDATE, DELETE, etc.)
   - Extract host variables with indicator variable detection
   - Extract table names using multiple patterns:
     - ✅ **FROM clause** (single and comma-separated)
     - ✅ **JOIN clauses** (INNER, LEFT, RIGHT, FULL, CROSS)
     - ✅ **Schema-qualified tables** (SCHEMA.TABLE)
     - ✅ **INSERT with SELECT** (both target and source tables)
     - ✅ **Table aliases** (filtered out)
   - Extract column names (SELECT clause)

**SQL Statement Data Model**:
```python
@dataclass
class SQLStatement:
    line_number: int           # Line in preprocessed file
    sql_type: str             # SELECT, INSERT, UPDATE, DELETE, etc.
    original_sql: str         # Full SQL text (preserved)
    host_variables: List[str] # COBOL variables used in SQL
    indicator_variables: List[str] # Indicator variables (NULL handling)
    tables: List[str]         # Database tables referenced
    columns: List[str]        # Columns in SELECT clause
    conversion_hint: str      # How to convert to Java
```

**Enhanced Table Extraction (v3.1)**:

The SQL extractor now handles **6 critical patterns** that were previously missed:

1. **Comma-Separated Tables** (Old-Style Joins):
   ```sql
   FROM TABLE1, TABLE2, TABLE3
   -- Extracts: [TABLE1, TABLE2, TABLE3]
   ```

2. **JOIN Clauses** (All Types):
   ```sql
   FROM T1 
   INNER JOIN T2 ON ...
   LEFT JOIN T3 ON ...
   RIGHT OUTER JOIN T4 ON ...
   -- Extracts: [T1, T2, T3, T4]
   ```

3. **Schema-Qualified Tables**:
   ```sql
   FROM MYSCHEMA.MYTABLE
   -- Extracts: MYTABLE (not MYSCHEMA)
   ```

4. **INSERT with SELECT**:
   ```sql
   INSERT INTO TARGET SELECT * FROM SOURCE
   -- Extracts: [TARGET, SOURCE]
   ```

5. **Table Aliases** (Filtered):
   ```sql
   FROM CUSTOMERS c JOIN ORDERS o ON ...
   -- Extracts: [CUSTOMERS, ORDERS] (not c, o)
   ```

6. **Multiple JOIN Types**:
   ```sql
   FROM T1
   LEFT OUTER JOIN T2 ON ...
   FULL JOIN T3 ON ...
   CROSS JOIN T4
   -- Extracts: [T1, T2, T3, T4]
   ```

**Extraction Accuracy**:
- **Before v3.1**: ~70% (missed JOINs, comma-separated, schema-qualified)
- **After v3.1**: ~95% (handles all common patterns)
- **Test Coverage**: 15 comprehensive tests (100% pass rate)

**Supported SQL Types**:

| SQL Type | Detection | Metadata Extracted |
|----------|-----------|-------------------|
| `SELECT` | `SELECT ... FROM` | Tables, columns, host variables |
| `INSERT` | `INSERT INTO` | Table, host variables |
| `INSERT with SELECT` | `INSERT INTO ... SELECT` | Target + source tables |
| `UPDATE` | `UPDATE ... SET` | Table, columns, host variables |
| `DELETE` | `DELETE FROM` | Table, host variables |
| `DECLARE CURSOR` | `DECLARE ... CURSOR` | Cursor name, SELECT metadata |
| `OPEN/FETCH/CLOSE` | `OPEN/FETCH/CLOSE` | Cursor name, host variables |
| `CONNECT/DISCONNECT` | `CONNECT/DISCONNECT` | Connection metadata |
| `COMMIT/ROLLBACK` | `COMMIT/ROLLBACK` | Transaction control |
| `MERGE` | `MERGE INTO ... USING` | Target + source tables |

**Host Variable Extraction (ENHANCED)**:

Host variables are COBOL variables used in SQL, prefixed with `:`:
```sql
SELECT CUSTOMER_ID, CUSTOMER_NAME
FROM CUSTOMERS
WHERE STATUS = :WS-STATUS
  AND REGION = :WS-REGION
  AND BALANCE > :WS-MIN-BALANCE :WS-BALANCE-IND
```

**Extracted**: 
- Host variables: `['WS-STATUS', 'WS-REGION', 'WS-MIN-BALANCE']`
- Indicator variables: `['WS-BALANCE-IND']` (for NULL handling)

**Indicator Variable Detection**:
- Pattern: Two consecutive `:VAR` without comma = data + indicator pair
- Used for NULL handling in DB2
- Preserved separately for accurate conversion

**Table Name Extraction (ENHANCED)**:

Uses multiple regex patterns with priority:

```python
# 1. FROM clause with comma-separated tables
r'FROM\s+([\w\s,\.]+?)(?:\s+WHERE|\s+LEFT|\s+RIGHT|...)'

# 2. JOIN clauses (all types)
r'(?:INNER\s+|LEFT\s+OUTER\s+|LEFT\s+|...)?JOIN\s+([\w\.]+)'

# 3. Schema-qualified handling
parts = table_ref.split('.')
table_name = parts[-1]  # Extract last part

# 4. Alias filtering
table_name = re.split(r'\s+', table_name)[0]  # Remove alias
```

**Column Name Extraction**:

For SELECT statements, extracts column list:
```sql
SELECT CUSTOMER_ID, CUSTOMER_NAME, STATUS
FROM CUSTOMERS
```

**Extracted**: `['CUSTOMER_ID', 'CUSTOMER_NAME', 'STATUS']`

**Special Cases**:
- `SELECT *` → Empty column list (all columns)
- Function calls (e.g., `COALESCE(...)`) → Preserved in column list
- Aliases (e.g., `AS customer_name`) → Cleaned

**CICS Command Support**:

The extractor also handles CICS commands:
```cobol
*> [CICS] EXEC CICS READ
*> [CICS]     FILE('CUSTFILE')
*> [CICS]     INTO(:CUSTOMER-RECORD)
*> [CICS]     RIDFLD(:WS-CUSTOMER-ID)
*> [CICS] END-EXEC.
DISPLAY "[CICS-PLACEHOLDER]"
```

**Extracted Metadata**:
- `sql_type`: `CICS_READ`, `CICS_WRITE`, etc.
- `host_variables`: COBOL data structures used
- `tables`: File names (CICS files)

**Output Format**:

```json
{
  "42": {
    "line_number": 42,
    "sql_type": "SELECT",
    "original_sql": "SELECT CUSTOMER_ID, CUSTOMER_NAME FROM CUSTOMERS c LEFT JOIN ORDERS o ON c.ID = o.CUST_ID WHERE STATUS = :WS-STATUS",
    "host_variables": ["WS-STATUS"],
    "indicator_variables": [],
    "tables": ["CUSTOMERS", "ORDERS"],
    "columns": ["CUSTOMER_ID", "CUSTOMER_NAME"],
    "conversion_hint": "repository_query"
  }
}
```

**Integration with IR**:

SQL metadata is added to IR JSON:
```json
{
  "program_name": "CUSTOMER-QUERY",
  "sql_statements": {
    "42": { ... }
  },
  "sql_tables": ["CUSTOMERS", "ORDERS"],
  "sql_host_variables": ["WS-STATUS"]
}
```

**Downstream Usage**:

1. **Entity Generation**:
   - `tables` → JPA entity classes
   - `columns` → entity fields

2. **DTO Generation**:
   - `DECLARE CURSOR` → DTO classes
   - `columns` → DTO fields

3. **Repository Generation**:
   - `sql_type` → repository method hints
   - `tables` → repository interfaces

4. **Service Generation**:
   - `host_variables` → method parameters
   - SQL operations → service method logic

5. **Documentation**:
   - `original_sql` → SQL documentation
   - Full text displayed in Project Overview dashboard

**Example End-to-End Flow**:

```cobol
EXEC SQL
    DECLARE CUSTOMER_CURSOR CURSOR FOR
    SELECT CUSTOMER_ID, CUSTOMER_NAME, STATUS
    FROM CUSTOMERS c
    LEFT JOIN ORDERS o ON c.ID = o.CUST_ID
    WHERE REGION = :WS-REGION
END-EXEC.
```

↓ **Preprocessor** ↓

```cobol
*> [SQL] EXEC SQL
*> [SQL]     DECLARE CUSTOMER_CURSOR CURSOR FOR
*> [SQL]     SELECT CUSTOMER_ID, CUSTOMER_NAME, STATUS
*> [SQL]     FROM CUSTOMERS c
*> [SQL]     LEFT JOIN ORDERS o ON c.ID = o.CUST_ID
*> [SQL]     WHERE REGION = :WS-REGION
*> [SQL] END-EXEC.
DISPLAY "[SQL-PLACEHOLDER]"
```

↓ **SQL Extractor (ENHANCED)** ↓

```json
{
  "sql_type": "DECLARE",
  "original_sql": "DECLARE CUSTOMER_CURSOR CURSOR FOR SELECT...",
  "tables": ["CUSTOMERS", "ORDERS"],
  "columns": ["CUSTOMER_ID", "CUSTOMER_NAME", "STATUS"],
  "host_variables": ["WS-REGION"],
  "conversion_hint": "cursor_to_stream"
}
```

↓ **Conversion Engine** ↓

```java
// Generated DTO
public class CustomerCursorDto {
    private Long customerId;
    private String customerName;
    private String status;
}

// Generated RowMapper
public class CustomerCursorDtoRowMapper implements RowMapper<CustomerCursorDto> {
    @Override
    public CustomerCursorDto mapRow(ResultSet rs, int rowNum) throws SQLException {
        // ...
    }
}
```

**Testing**:

Comprehensive test suite with 15 tests:
```bash
cd backend_engine_cbl_java
python test_sql_extractor_comprehensive.py
```

**Test Coverage**:
- ✅ Simple LEFT JOIN
- ✅ Comma-separated tables (TABLE1, TABLE2, TABLE3)
- ✅ INSERT with SELECT
- ✅ Schema-qualified tables (SCHEMA.TABLE)
- ✅ Multiple JOINs (INNER, LEFT, RIGHT)
- ✅ MERGE statements
- ✅ Table aliases
- ✅ Complex FROM clauses
- ✅ LEFT OUTER JOIN
- ✅ INSERT/UPDATE/DELETE with schema
- ✅ Mixed comma and JOIN syntax
- ✅ CROSS JOIN
- ✅ FULL OUTER JOIN
- ✅ Indicator variables
- ✅ Full text preservation

**Output**: SQL metadata in IR + extracted SQL statements JSON + full text for documentation

#### 4.5.2 BMS Field Alignment System - NEW in v3.4

> **🎯 BMS FIELD ALIGNMENT (v3.4)**
> 
> **Critical Fix**: Resolves BMS screen field names to program commarea field names
> 
> **Problem Solved**: Conversion engine was generating REST DTOs with zero data flow because BMS field names (OPTION, ERRMSG) didn't match program field names (INQCOM-FUNCTION, INQCOM-ERROR-MSG)
> 
> **Solution**: 3-phase pipeline that extracts CICS command metadata, resolves commarea structures, and matches BMS fields to program fields
> 
> **Impact**: Enables conversion engine to generate working REST controllers with correct field mappings

**Responsibility**: Extract BMS-to-program linkage and resolve field names for REST DTO generation

**Architecture**: 3-service pipeline integrated into Stage 5b (Unified Artifact Extraction)

**Services**:

1. **BMS Program Linker** (`services/bms_program_linker.py`)
   - Extracts CICS SEND/RECEIVE MAP commands from program IRs
   - Identifies which programs use which BMS maps
   - Extracts commarea field references (FROM/INTO clauses)
   - Supports both `cics_ir.terminal_io` and `metadata.cics_commands` formats
   - Handles dict and list parameter structures

2. **BMS Map Resolver** (`services/bms_map_resolver.py`)
   - Resolves map name aliases (INQMAP → MENMAP)
   - Handles cases where CICS commands reference maps by different names than BMS definitions
   - Uses substring matching and position-based fallback
   - Creates alias entries for conversion engine

3. **BMS Field Resolver** (`services/bms_field_resolver.py`)
   - Resolves commarea wrappers to actual structures (WS-COMMAREA → INQCOM-AREA)
   - Matches BMS fields to commarea fields using intelligent algorithms:
     - Position matching (50% weight)
     - Name similarity (30% weight)
     - Data type matching (20% weight)
   - Generates confidence scores and match methods

**Pipeline Integration** (Stage 5b):

```python
# Stage 5b: Unified Artifact Extraction
def _stage5b_unified_artifact_extraction(self, source_dir, files, output_dir, ir_files):
    # 1. Extract BMS-program linkage from IRs
    from services.bms_program_linker import extract_bms_program_linkage
    program_linkage = extract_bms_program_linkage(list(ir_files.values()))
    
    # Save linkage for debugging
    save_linkage_to_file(program_linkage, unified_dir / "bms_program_linkage.json")
    
    # 2. Parse BMS with enhanced field resolution
    from services.bms_parser import parse_bms_files_enhanced
    result = parse_bms_files_enhanced(
        bms_list,
        unified_dir / "bms_maps.json",
        program_linkage=program_linkage,
        ir_files=ir_files
    )
```

**Data Flow**:

```
CICS Commands in IR
  ↓
[BMS Program Linker]
  • Extract SEND/RECEIVE MAP commands
  • Identify programs → maps → commareas
  ↓
BMS-Program Linkage JSON
  ↓
[BMS Map Resolver]
  • Resolve map name aliases (INQMAP → MENMAP)
  • Create alias entries
  ↓
[BMS Field Resolver]
  • Resolve commarea wrappers (WS-COMMAREA → INQCOM-AREA)
  • Match BMS fields to commarea fields
  • Generate confidence scores
  ↓
Enhanced BMS Maps JSON
  • Fields use commarea names (INQCOM-FUNCTION not OPTION)
  • Includes original BMS symbols
  • Includes confidence scores
  ↓
Conversion Engine
  • Generates REST DTOs with matching field names
  • Creates working controller mappings
```

**BMS-Program Linkage Output**:

```json
{
  "INQSET": {
    "INQMAP": {
      "programs": ["INQONLN"],
      "commarea_fields": ["WS-COMMAREA"],
      "operations": [
        {
          "program": "INQONLN",
          "operation": "RECEIVE",
          "line_number": 43,
          "into_field": "WS-COMMAREA"
        }
      ]
    }
  }
}
```

**Enhanced BMS Maps Output**:

```json
{
  "mapsets": [{
    "mapset": "INQSET",
    "maps": [
      {
        "name": "MENMAP",
        "fields": ["OPTION", "ERRMSG"]
      },
      {
        "name": "INQMAP",
        "alias_for": "MENMAP",
        "commarea": "INQCOM-AREA",
        "programs": ["INQONLN"],
        "fields": [
          {
            "name": "INQCOM-FUNCTION",
            "bms_symbol": "OPTION",
            "pic": "X(4)",
            "java_name": "inqcomFunction",
            "match_confidence": 0.60,
            "match_method": "position"
          },
          {
            "name": "INQCOM-ACCOUNT-NO",
            "bms_symbol": "ERRMSG",
            "pic": "X(10)",
            "java_name": "inqcomAccountNo",
            "match_confidence": 0.60,
            "match_method": "position"
          }
        ]
      }
    ]
  }]
}
```

**Commarea Resolution Algorithm**:

```python
def _get_commarea_structure(ir_data, commarea_name):
    """
    Resolve commarea wrappers to actual structures.
    
    Strategies:
    1. Direct match (if commarea has fields)
    2. Name similarity (WS-COMMAREA → INQCOM-AREA)
    3. LINKAGE SECTION records (high priority)
    4. Records containing "COM" (communication area)
    """
    # Try direct match first
    for record in records:
        if record.name == commarea_name and has_fields(record):
            return record
    
    # Search for actual structure
    candidates = []
    
    # Strategy 1: Name similarity
    for record in records:
        if similar_names(commarea_name, record.name) and has_fields(record):
            candidates.append((record, similarity_score, 'name_similarity'))
    
    # Strategy 2: LINKAGE SECTION (high priority)
    for record in linkage_records:
        if has_fields(record):
            candidates.append((record, 0.8, 'linkage_section'))
    
    # Strategy 3: Contains "COM"
    for record in records:
        if 'COM' in record.name and has_fields(record):
            candidates.append((record, 0.6, 'contains_com'))
    
    # Select best candidate
    return max(candidates, key=lambda x: x[1])[0]
```

**Field Matching Algorithm**:

```python
def _find_matching_commarea_field(bms_field, commarea_fields, used_indices, bms_index):
    """
    Match BMS field to commarea field using multiple strategies.
    
    Returns: (commarea_field, index, confidence, method)
    """
    best_match = None
    best_confidence = 0.0
    
    for i, commarea_field in enumerate(commarea_fields):
        if i in used_indices:
            continue
        
        # Calculate confidence scores
        position_conf = calculate_position_confidence(bms_index, i, total_fields)
        name_conf = calculate_name_similarity(bms_field, commarea_field.name)
        type_conf = calculate_type_confidence(bms_field, commarea_field)
        
        # Combined confidence (weighted)
        confidence = (
            position_conf * 0.5 +  # Position is most important
            name_conf * 0.3 +       # Name similarity helps
            type_conf * 0.2         # Type matching is secondary
        )
        
        if confidence > best_confidence:
            best_confidence = confidence
            best_match = commarea_field
            best_index = i
    
    # Return match if confidence above threshold
    if best_confidence > 0.3:
        return (best_match, best_index, best_confidence, method)
    
    return None
```

**Map Alias Resolution**:

```python
def resolve_map_aliases(bms_data, program_linkage):
    """
    Resolve map name aliases between BMS definitions and CICS references.
    
    Example:
      BMS file: MENMAP
      CICS command: EXEC CICS SEND MAP('INQMAP')
      Result: INQMAP → MENMAP alias
    """
    bms_maps = [m.name for m in bms_data.maps]
    cics_maps = list(program_linkage[mapset].keys())
    
    aliases = {}
    
    # Strategy 1: Exact match
    for cics_map in cics_maps:
        if cics_map in bms_maps:
            aliases[cics_map] = cics_map
    
    # Strategy 2: Substring/prefix matching
    for cics_map in remaining_cics:
        for bms_map in remaining_bms:
            score = calculate_map_name_similarity(cics_map, bms_map)
            if score > 0.3:  # Minimum 30% similarity
                aliases[cics_map] = bms_map
    
    # Strategy 3: Position-based fallback
    if len(remaining_cics) == len(remaining_bms):
        for cics_map, bms_map in zip(remaining_cics, remaining_bms):
            aliases[cics_map] = bms_map
    
    return aliases
```

**Output Artifacts**:

1. **`unified/bms_program_linkage.json`** - Map-to-program linkage with commarea references
2. **`unified/bms_maps.json`** - Enhanced BMS maps with resolved field names and aliases

**Integration with Conversion Engine**:

**Before BMS Field Alignment**:
```java
// Generated REST controller (BROKEN)
@PostMapping("/menmap")
public MenmapResponse process(MenmapRequest dto) {
    ctx.setOption(dto.getOption());  // ❌ No such method!
    ctx.setErrmsg(dto.getErrmsg());  // ❌ No such method!
    // Result: NullPointerException
}
```

**After BMS Field Alignment**:
```java
// Generated REST controller (WORKING)
@PostMapping("/inqmap")
public InqmapResponse process(InqmapRequest dto) {
    ctx.setInqcomFunction(dto.getInqcomFunction());  // ✅ Works!
    ctx.setInqcomAccountNo(dto.getInqcomAccountNo());  // ✅ Works!
    // Result: Data flows correctly
}
```

**Performance**:
- Linkage extraction: < 1 second per program
- Field resolution: < 100ms per map
- No parsing overhead (uses existing IR data)
- Scales linearly with number of maps

**Success Metrics**:
- BMS linkage extraction: 100% success rate
- Map alias resolution: 100% success rate
- Commarea resolution: 100% success rate (when wrapper used)
- Field matching: 15-70% (varies by map complexity)

**Testing**:
```bash
# Test BMS linkage extraction
python test_bms_linkage_extraction.py

# Test complete flow
python test_bms_complete_flow.py

# Verify with actual output
cat output/project/analysis/unified/bms_program_linkage.json
cat output/project/analysis/unified/bms_maps.json
```

**Documentation**:
- **Solution Architecture**: `BMS_FIELD_ALIGNMENT_SOLUTION.md`
- **Implementation Summary**: `BMS_FIELD_ALIGNMENT_IMPLEMENTATION_SUMMARY.md`
- **Testing Guide**: `BMS_FIELD_ALIGNMENT_TESTING_GUIDE.md`
- **Verification Report**: `BMS_ALIGNMENT_VERIFICATION_REPORT.md`
- **Requirements**: `ANALYSIS_ENGINE_BMS_FIELD_ALIGNMENT_REPORT.md`

**Output**: Enhanced BMS maps with resolved field names + BMS-program linkage + map aliases

#### 4.5.3 JCL Metadata Extractor (`jcl_metadata_extractor.py`) - NEW in v3.2

> **🎯 JCL SUPPORT (v3.2)**
> 
> **Complete 4-Phase Implementation**: Discovery → Metadata → Dependencies → Visualization
> 
> **Capabilities**:
> 1. ✅ Regex-based metadata extraction (no parsing required)
> 2. ✅ Job name, programs, datasets, data flow detection
> 3. ✅ Dependency graph integration (ORCHESTRATES edges)
> 4. ✅ Classification report integration
> 5. ✅ Dashboard visualization (6 tabs with D3.js)
> 6. ✅ API endpoints for metadata and source
> 
> **Test Coverage**: 8 unit tests + end-to-end validation (100% pass rate)
> 
> **Impact**: Complete JCL orchestration visibility, better migration planning

**Responsibility**: Extract metadata from JCL files using regex patterns (no parsing required)

**How It Works**:

The JCL Metadata Extractor operates on raw JCL files and uses regex patterns to extract orchestration metadata.

**Detection Algorithm**:

1. **Extract Job Name**:
   ```jcl
   //RPTAUD   JOB (ACCT),'AUDIT REPORT'
   ```
   Pattern: `^//(\w+)\s+JOB\s+`
   Extracted: `RPTAUD`

2. **Extract Program Calls**:
   ```jcl
   //STEP1    EXEC PGM=RPTAUD00
   ```
   Pattern: `//(\w+)\s+EXEC\s+PGM=(\w+)`
   Extracted: `{step: "STEP1", program: "RPTAUD00", order: 1}`

3. **Extract Datasets**:
   ```jcl
   //INPUT    DD DSN=PORTFOLIO.MASTER.FILE,DISP=SHR
   ```
   Pattern: `//(\w+)\s+DD\s+DSN=([^,\s]+)`
   Extracted: `{dd_name: "INPUT", dataset: "PORTFOLIO.MASTER.FILE", disposition: "INPUT"}`

4. **Detect Data Flow**:
   - If dataset is OUTPUT in one step and INPUT in another → data flows between steps
   - Builds producer → consumer relationships

**JCL Metadata Data Model**:
```python
@dataclass
class JCLMetadata:
    jcl_name: str              # JCL file name (without extension)
    file_name: str             # Full file name
    file_type: str             # Always "jcl"
    job_name: str              # Job name from JOB statement
    programs_called: List[Dict]  # Programs orchestrated
    datasets: List[Dict]       # Datasets used
    procedures: List[Dict]     # Procedure calls (EXEC PROC=)
    data_flow: List[Dict]      # Data flow between steps
    step_count: int            # Number of execution steps
    dataset_count: int         # Number of datasets
```

**Metadata Extraction Patterns**:

| Element | Pattern | Example |
|---------|---------|---------|
| Job Name | `^//(\w+)\s+JOB\s+` | `//RPTAUD JOB` → `RPTAUD` |
| Program Call | `//(\w+)\s+EXEC\s+PGM=(\w+)` | `//STEP1 EXEC PGM=PROG` → `STEP1, PROG` |
| Dataset | `//(\w+)\s+DD\s+DSN=([^,\s]+)` | `//INPUT DD DSN=FILE` → `INPUT, FILE` |
| Disposition | `DISP=\(([^)]+)\)` | `DISP=(NEW,CATLG)` → `OUTPUT` |
| Procedure | `//(\w+)\s+EXEC\s+(?:PROC=)?(\w+)` | `//STEP EXEC PROC=MYPROC` → `MYPROC` |

**Disposition Detection**:
- `NEW` → OUTPUT (file is created)
- `SHR`, `OLD` → INPUT (file is read)
- `MOD` → OUTPUT (file is modified)
- Unknown → UNKNOWN

**Data Flow Detection**:
```python
# Build dataset usage map
for dataset in datasets:
    if disposition == 'OUTPUT':
        producers.append(dataset)
    elif disposition == 'INPUT':
        consumers.append(dataset)

# Detect flow: producer → consumer for same dataset
for dataset_name in all_datasets:
    if has_producers(dataset_name) and has_consumers(dataset_name):
        data_flow.append({
            "dataset": dataset_name,
            "flow_type": "DATA",
            "producers": [...],
            "consumers": [...]
        })
```

**Output Format**:

```json
{
  "jcl_name": "RPTAUD",
  "file_name": "RPTAUD.jcl",
  "file_type": "jcl",
  "job_name": "RPTAUD00",
  "programs_called": [
    {
      "step": "STEP1",
      "program": "RPTAUD00",
      "order": 1
    }
  ],
  "datasets": [
    {
      "dd_name": "STEPLIB",
      "dataset": "PROD.LOAD.LIBRARY",
      "disposition": "INPUT"
    },
    {
      "dd_name": "AUDITLOG",
      "dataset": "PROD.AUDIT.LOG",
      "disposition": "INPUT"
    },
    {
      "dd_name": "RPTFILE",
      "dataset": "PROD.AUDIT.REPORT",
      "disposition": "OUTPUT"
    }
  ],
  "procedures": [],
  "data_flow": [
    {
      "dataset": "PROD.AUDIT.LOG",
      "flow_type": "DATA",
      "producers": ["STEP0"],
      "consumers": ["STEP1"]
    }
  ],
  "step_count": 1,
  "dataset_count": 3
}
```

**Integration with Pipeline**:

JCL metadata extraction is integrated into the 6-stage pipeline:

**Stage 1: Discovery**
- JCL files (`.jcl`) discovered alongside COBOL files
- Added to project file list with `type: "jcl"`

**Stage 2: Metadata Extraction**
- `JCLMetadataExtractor` processes each JCL file
- Metadata saved to `batch_{jcl_name}/jcl_metadata.json`
- No parsing required (regex-based)

**Stage 3: Dependency Graph**
- JCL nodes added to dependency graph
- ORCHESTRATES edges created (JCL → COBOL)
- Edge metadata includes step, order, label

**Stage 6: Classification Report**
- JCL orchestration summary included
- Total JCLs, programs orchestrated, datasets counted

**Dependency Graph Integration**:

```json
{
  "nodes": [
    {
      "id": "RPTAUD",
      "type": "jcl",
      "label": "RPTAUD.jcl",
      "metadata": {
        "job_name": "RPTAUD00",
        "step_count": 1,
        "dataset_count": 3
      }
    },
    {
      "id": "RPTAUD00",
      "type": "program",
      "label": "RPTAUD00.cbl"
    }
  ],
  "edges": [
    {
      "source": "RPTAUD",
      "target": "RPTAUD00",
      "type": "ORCHESTRATES",
      "metadata": {
        "step": "STEP1",
        "order": 1,
        "label": "STEP1: RPTAUD00"
      }
    }
  ]
}
```

**Classification Report Integration**:

```json
{
  "jcl_orchestration": {
    "total_jcl_files": 15,
    "programs_orchestrated": [
      "RPTAUD00",
      "RPTPOS00",
      "RPTSTA00",
      ...
    ],
    "total_datasets": 60,
    "orchestration_patterns": [
      {
        "jcl": "RPTAUD",
        "programs": ["RPTAUD00"],
        "datasets": 3
      }
    ]
  }
}
```

**Frontend Integration**:

**Conversion Status Dashboard**:
- JCL files displayed with "📋 Metadata" badge
- "Orchestrates: PROGRAM" shown in Issue column
- Detail panel shows JCL metadata (programs, datasets, steps)

**Project Overview Dashboard**:
- JCL files clickable in sidebar
- 6 dedicated tabs:
  1. **📋 Overview** - Job summary, stats, execution summary
  2. **🔄 Orchestration** - D3.js visual flow diagram (JCL → Programs → Datasets)
  3. **📊 Datasets** - Table of datasets with INPUT/OUTPUT badges
  4. **🔗 Dependencies** - Program cards with step/order info
  5. **📄 Source** - Raw JCL code with syntax highlighting
  6. **🔍 JSON** - Metadata in JSON format

**API Endpoints**:

```
GET /api/v1/cobol/{project_id}/jcl/{jcl_name}/metadata
Returns: JCL metadata JSON

GET /api/v1/cobol/{project_id}/jcl/{jcl_name}/source
Returns: Raw JCL file content (text/plain)
```

**Testing**:

Comprehensive test suite with 8 unit tests:
```bash
cd backend_engine_cbl_java
python -m pytest tests/test_jcl_metadata_extractor.py -v
```

**Test Coverage**:
- ✅ Job name extraction
- ✅ Program call extraction (EXEC PGM=)
- ✅ Dataset extraction (DD DSN=)
- ✅ Disposition detection (INPUT/OUTPUT)
- ✅ Procedure call extraction (EXEC PROC=)
- ✅ Data flow detection
- ✅ Multiple steps handling
- ✅ Error handling (malformed JCL)

**Example End-to-End Flow**:

```jcl
//RPTAUD   JOB (ACCT),'AUDIT REPORT'
//STEP1    EXEC PGM=RPTAUD00
//STEPLIB  DD DSN=PROD.LOAD.LIBRARY,DISP=SHR
//INPUT    DD DSN=PORTFOLIO.MASTER.FILE,DISP=SHR
//OUTPUT   DD DSN=AUDIT.REPORT.FILE,DISP=(NEW,CATLG)
```

↓ **JCL Metadata Extractor** ↓

```json
{
  "jcl_name": "RPTAUD",
  "job_name": "RPTAUD00",
  "programs_called": [{"step": "STEP1", "program": "RPTAUD00", "order": 1}],
  "datasets": [
    {"dd_name": "STEPLIB", "dataset": "PROD.LOAD.LIBRARY", "disposition": "INPUT"},
    {"dd_name": "INPUT", "dataset": "PORTFOLIO.MASTER.FILE", "disposition": "INPUT"},
    {"dd_name": "OUTPUT", "dataset": "AUDIT.REPORT.FILE", "disposition": "OUTPUT"}
  ],
  "step_count": 1,
  "dataset_count": 3
}
```

↓ **Dependency Graph** ↓

```
RPTAUD.jcl (JCL)
    │
    │ ORCHESTRATES (STEP1)
    ↓
RPTAUD00.cbl (COBOL Program)
```

↓ **Frontend Dashboard** ↓

**Conversion Status**:
```
RPTAUD.jcl    📋 Metadata    Orchestrates: RPTAUD00
```

**Project Overview** (Orchestration Tab):
```
       [RPTAUD]
       (JCL Job)
           │
           ↓
      [RPTAUD00]
      (Program)
           │
    ┌──────┼──────┐
    ↓      ↓      ↓
 [INPUT] [WORK] [OUTPUT]
 (Files)
```

**Performance**:
- Extraction time: < 100ms per JCL file
- No parsing overhead (regex-based)
- Scales linearly with file size
- Parallel processing supported

**Output**: JCL metadata JSON + dependency graph edges + classification report integration

#### 4.5.3 Summary Service (`cobol_summary_service.py`)

**Responsibility**: LLM-powered program summarization

**Process**:
1. Extract first 5000 chars of COBOL code
2. Send to LLM (GPT-5 or GPT-4o fallback)
3. Parse JSON response:
   ```json
   {
     "purpose": "Customer account management",
     "key_components": ["Account validation", "Balance calculation"],
     "complexity": "Medium"
   }
   ```

**Output**: `{program}_summary.json`

#### 4.5.3 Classification System (NEW in v3.1)

**Responsibility**: Automatic program classification for migration planning

**Classification Dimensions**:

1. **Execution Environment**:
   - `BATCH`: Standalone batch programs
   - `ONLINE_CICS`: CICS transaction programs
   - `ONLINE_IMS`: IMS transaction programs
   - `MIXED`: Programs with both batch and online characteristics

2. **Data Access Pattern**:
   - `SQL_HEAVY`: Programs with extensive SQL operations
   - `FILE_HEAVY`: Programs with file I/O operations
   - `MIXED`: Programs with both SQL and file operations
   - `NONE`: Programs with no data access

3. **Complexity Level**:
   - `LOW`: Simple programs (< 500 LOC, few dependencies)
   - `MEDIUM`: Moderate complexity (500-2000 LOC)
   - `HIGH`: Complex programs (> 2000 LOC, many dependencies)

**Classification Algorithm**:
```python
# Execution Environment Detection
if has_cics_commands(ir):
    execution_env = "ONLINE_CICS"
elif has_ims_calls(ir):
    execution_env = "ONLINE_IMS"
elif has_batch_indicators(ir):
    execution_env = "BATCH"
else:
    execution_env = "MIXED"

# Data Access Pattern Detection
sql_count = count_sql_statements(ir)
file_count = count_file_operations(ir)

if sql_count > 5 and file_count < 3:
    data_access = "SQL_HEAVY"
elif file_count > 5 and sql_count < 3:
    data_access = "FILE_HEAVY"
elif sql_count > 0 or file_count > 0:
    data_access = "MIXED"
else:
    data_access = "NONE"

# Complexity Assessment
loc = count_lines_of_code(ir)
dependencies = count_dependencies(ir)

if loc < 500 and dependencies < 3:
    complexity = "LOW"
elif loc < 2000 and dependencies < 10:
    complexity = "MEDIUM"
else:
    complexity = "HIGH"
```

**Output**: `classification_report.json`
```json
{
  "programs": [
    {
      "program_name": "CUSTOMER-QUERY",
      "execution_environment": "ONLINE_CICS",
      "data_access_pattern": "SQL_HEAVY",
      "complexity": "MEDIUM",
      "sql_statement_count": 12,
      "file_operation_count": 2,
      "lines_of_code": 850,
      "dependencies": 5
    }
  ],
  "summary": {
    "total_programs": 10,
    "execution_environment_breakdown": {
      "BATCH": 6,
      "ONLINE_CICS": 3,
      "ONLINE_IMS": 1
    },
    "data_access_breakdown": {
      "SQL_HEAVY": 4,
      "FILE_HEAVY": 3,
      "MIXED": 3
    },
    "complexity_breakdown": {
      "LOW": 3,
      "MEDIUM": 5,
      "HIGH": 2
    }
  }
}
```

**Integration**: Classification runs automatically during Stage 6 (Unified Blueprint Generation)

#### 4.5.4 Project Overview Service (NEW in v3.1)

**Responsibility**: Generate comprehensive project insights for dashboard

**Service**: `ProjectOverviewService` (`services/project_overview_service.py`)

**Data Sources**:
1. `classification_report.json` - Program classifications
2. `enriched_manifest.json` - SQL entities and metadata
3. `project_dependency_graph.json` - Call graph and dependencies
4. Per-program IR files - Detailed SQL and data flow analysis

**Generated Insights**:

1. **Project Statistics**:
   - Total programs analyzed
   - Total SQL statements
   - Total tables accessed
   - Classification breakdown

2. **SQL Analysis**:
   - SQL command distribution (SELECT, INSERT, UPDATE, DELETE)
   - Most accessed tables
   - Cursor usage patterns
   - Transaction patterns (COMMIT/ROLLBACK)

3. **Table Usage**:
   - Which programs access which tables
   - Read vs. write operations per table
   - Table access frequency

4. **Data Flow Insights**:
   - Transaction boundaries
   - Cursor lifecycle patterns
   - Connection management

5. **Migration Recommendations**:
   - Suggested Spring Boot architecture
   - JPA entity recommendations
   - Service layer design hints
   - Transaction management strategy

**API Endpoint**:
```
GET /api/v1/cobol/{project_id}/overview

Response:
{
  "success": true,
  "data": {
    "project_statistics": {...},
    "classification_summary": {...},
    "sql_analysis": {...},
    "table_usage": {...},
    "data_flow_insights": {...},
    "recommendations": {...}
  }
}
```

**Frontend Integration**:
- Project Overview Dashboard (tabbed interface)
- Real-time data visualization
- Interactive charts and graphs
- Drill-down capabilities

#### 4.5.5 Dependency Graph Builder

**Responsibility**: Build program call graph and file dependencies

**Tracked Relationships**:
- **CALL** statements → program dependencies
- **COPY** statements → copybook dependencies
- **File I/O** → shared file dependencies

**Output**: `project_dependency_graph.json`
```json
{
  "nodes": [
    {"id": "PROGRAM-A", "type": "program"},
    {"id": "PROGRAM-B", "type": "program"}
  ],
  "edges": [
    {"from": "PROGRAM-A", "to": "PROGRAM-B", "type": "CALL"}
  ]
}
```

---

### 4.6 Manifest Generation

#### 4.6.1 Enriched Manifest Builder

**Responsibility**: Aggregate IR into unified manifest

**Manifest Structure**:
```json
{
  "project_metadata": {
    "name": "banking-system",
    "programs": ["ACCOUNT", "TRANSACTION"]
  },
  "classes": [
    {
      "name": "AccountRecord",
      "type": "DOMAIN",
      "package": "com.bank.model",
      "fields": [...],
      "mapped_from": "ACCOUNT-RECORD"
    }
  ],
  "copybooks": [...],
  "sql_entities": [...],
  "dependencies": {...}
}
```

**Output**: `enriched_manifest.json`

---

## 5. Data Flow

### 5.1 Single Program Analysis

```
COBOL Source (.cob)
    ↓
[COBOL Preprocessor]
  • Expand COPY statements (recursive)
  • Handle EXEC SQL/CICS (convert to comments)
  • Normalize comments (* → *>)
  • Add metadata markers
    ↓
Preprocessed COBOL (with markers)
    ↓
[Parser Service] → Tree-sitter Docker container
    ↓
AST JSON (original)
    ↓
[AST Transformation]
  • Nest IF blocks
  • Nest Data Division entries
    ↓
AST JSON (transformed)
    ↓
[IR Conversion]
  • Extract data model (records, fields, PIC)
  • Extract control flow (paragraphs, statements)
  • Extract I/O (files, operations)
  • Track copybooks
    ↓
IR JSON
    ↓
[SQL Extractor]
  • Scan for *> [SQL] markers
  • Extract SQL statements
  • Parse tables, columns, host variables
    ↓
[Summary Service] → LLM-powered summary
    ↓
IR JSON (enriched) + Summary JSON + SQL Metadata
```

### 5.2 Batch Repository Analysis

```
COBOL Repository (folder)
    ↓
[Project Manager] → Create project, upload files
    ↓
[Batch Orchestrator] → Parallel analysis (max_workers=4)
    ↓
┌─────────────┬─────────────┬─────────────┐
│  Program 1  │  Program 2  │  Program 3  │  (Parallel)
└──────┬──────┴──────┬──────┴──────┬──────┘
       │             │             │
       └─────────────┼─────────────┘
                     ↓
[Dependency Graph Builder] → Build call graph
                     ↓
[Manifest Enrichment] → Aggregate all IRs
                     ↓
Unified Architecture JSON
    ↓
┌────────────────────────────────────┐
│  enriched_manifest.json            │
│  project_dependency_graph.json     │
│  unified_architecture.json         │
│  {program}_summary.json (per prog) │
│  IR.json (per program)             │
└────────────────────────────────────┘
```

---

## 6. Pipeline Stages

The Analysis Engine implements a **6-stage pipeline** that transforms COBOL source code into structured JSON artifacts:

### Stage 1: File Discovery & Classification
- **Input**: COBOL repository folder path
- **Process**: 
  - Scan for COBOL files (`.cob`, `.cbl`, `.cobol`)
  - Scan for JCL files (`.jcl`) - NEW in v3.2
  - Identify copybooks (`.cpy`, `.copy`)
  - Classify files by type (programs vs copybooks vs JCL)
- **Output**: Classified file list (includes JCL files)
- **Service**: `FileDiscoveryService` (`modules/batch/services/file_discovery_service.py`)
- **JCL Handling**: JCL files discovered and added to project file list with `type: "jcl"`
- **Orchestration**: Stages 1–6 are implemented in `BatchOrchestrator` (`modules/batch/services/batch_orchestrator.py`), invoked via `BatchModule.analyze_repository()` (`modules/batch/interfaces.py`)

### Stage 2: Parallel AST/IR Generation
- **Input**: COBOL source files + JCL files
- **Process**:
  1. **Preprocessing** (per COBOL file):
     - Expand COPY statements (recursive)
     - Handle EXEC SQL/CICS blocks (convert to comments with markers)
     - Normalize comments (`*` → `*>`)
     - Comment out optional paragraphs (AUTHOR, etc.)
  2. **Parsing** (Tree-sitter or ANTLR):
     - Parse preprocessed COBOL to AST
     - Transform AST (nest IF blocks, nest data entries)
     - Save original + transformed AST
  3. **IR Conversion**:
     - Extract data model (records, fields, PIC clauses)
     - Extract control flow (paragraphs, statements, loops, GOTO)
     - Extract I/O (files, operations)
     - Track copybook usage
  4. **SQL Extraction**:
     - Scan for `*> [SQL]` markers in preprocessed code
     - Extract SQL statements (SELECT, INSERT, UPDATE, DELETE, cursors)
     - Parse tables, columns, host variables
  5. **JCL Metadata Extraction** (per JCL file) - NEW in v3.2:
     - Extract job name (JOB statement)
     - Extract program calls (EXEC PGM=)
     - Extract datasets (DD DSN=)
     - Detect data flow (INPUT/OUTPUT)
     - Save metadata to `batch_{jcl_name}/jcl_metadata.json`
  6. **LLM Summarization**:
     - Generate program purpose summary
     - Identify key components
     - Assess complexity
- **Output**: Per-program artifacts (AST, IR, SQL metadata, summary) + Per-JCL metadata
- **Parallelization**: Configurable workers (default: 4)
- **Services**: Analysis orchestration in `modules/analysis`; per-file parsing via `CobolParserService` / unified parser; `core/ir_conversion.py` (IRBuilder); `core/sql_extractor.py`; `services/jcl_metadata_extractor.py`; summary via `services/cobol_summary_service.py` or analysis summarizer

### Stage 3: Cross-File Dependency Analysis
- **Input**: All program IRs + JCL metadata files
- **Process**:
  - Extract CALL relationships (COBOL → COBOL)
  - Extract COPY relationships (COBOL → Copybook)
  - Extract ORCHESTRATES relationships (JCL → COBOL) - NEW in v3.2
  - Build dependency graph (includes JCL nodes)
  - Determine conversion order (topological sort)
- **Output**: `analysis/analysis/project_dependency_graph.json` (with JCL nodes and ORCHESTRATES edges), conversion order
- **Service**: `CrossFileDependencyResolver` (writes to the same `analysis/analysis/` directory used for batch_*)
- **JCL Integration**: JCL nodes added with metadata (job_name, step_count, dataset_count), ORCHESTRATES edges include step/order/label

### Stage 4: Copybook Resolution
- **Input**: Analysis results, copybook files
- **Process**:
  - Track copybook usage across programs
  - Resolve copybook paths
  - Count resolved copybooks
- **Output**: Copybook resolution metadata
- **Service**: `CopybookResolver`

### Stage 5: Enhanced Summarization
- **Input**: IRs, dependency graph, summaries
- **Process**:
  - Aggregate per-program summaries
  - Add cross-file context
  - Generate program blueprints
- **Output**: Enhanced summaries, program blueprints
- **Service**: `CobolProgramSummarizer`

### Stage 6: Unified Blueprint Generation
- **Input**: All IRs, dependency graph, blueprints, JCL metadata
- **Process**:
  1. Generate unified architecture from dependency graph
  2. Create generation manifest (domain classes, SQL entities)
  3. **Field Enrichment** (NEW in v3.0):
     - Enrich manifest with field data from IR files
     - Add field metadata (PIC, type, level)
     - Generate boolean accessor methods
  4. **Variable Registry** (v3.3):
     - Build from IR data_model (field → java_type, parent_record, pic, level)
     - Persist `variable_registry.json`; add to enriched_manifest
     - Optionally link SQL host variables in IR to registry (registry_java_type, registry_parent_record)
  5. **Manifest Enhancement** (Phase 1):
     - Add missing metadata
     - Enhance class definitions
     - Improve completeness to 95%+
  6. **BMS Field Alignment** (NEW in v3.4):
     - Extract BMS-program linkage from IRs (CICS SEND/RECEIVE MAP commands)
     - Resolve map name aliases (INQMAP → MENMAP)
     - Resolve commarea wrappers (WS-COMMAREA → INQCOM-AREA)
     - Match BMS fields to commarea fields with confidence scores
     - Generate enhanced BMS maps with resolved field names
  7. **Program Classification** (NEW in v3.1):
     - Classify by execution environment (BATCH, ONLINE_CICS, etc.)
     - Classify by data access pattern (SQL_HEAVY, FILE_HEAVY, etc.)
     - Assess complexity (LOW, MEDIUM, HIGH)
     - Generate classification report
  8. **Batch Pattern Detection** (v3.3): PERFORM-UNTIL driver→processor; write `control_flow_patterns` into classification report
  9. **JCL Orchestration Summary** (NEW in v3.2):
     - Count total JCL files
     - List programs orchestrated
     - Summarize datasets used
     - Add JCL orchestration section to classification report
  10. **Project Overview Generation** (NEW in v3.1):
     - Aggregate project statistics
     - Analyze SQL patterns and table usage
     - Generate migration recommendations
  11. **Blueprint Aggregation** (v3.3): Build Rajesh-compatible `blueprint.json` from manifest, classification, variable_registry, IRs (dialects), dependency graph
- **Output**: 
  - `unified_architecture.json`
  - `generation_manifest.json`
  - `enriched_manifest.json` (with field data, variable_registry)
  - `variable_registry.json` (v3.3)
  - `blueprint.json` (v3.3)
  - `bms_program_linkage.json` (v3.4)
  - `bms_maps.json` (v3.4)
  - `classification_report.json` (includes JCL orchestration, control_flow_patterns)
- **Post–Stage 6 (orchestrator, background thread after 6.7 attempt)**:
  - `target_preview.json` — deterministic “to-be” routes + folder structure + **`javaScaffoldDryRun`** (planned Java FQNs / collisions; `build_target_preview`)
  - `repo_summary.json` — optional LLM repo narrative (`repo_summary_generator`)
  - **`consolidation_rules.json` (Stage 6.8)** — cross-program PIC / 88-level statistics → `semantic_tag_overrides` for the Conversion Engine (`consolidation_agent`)
  - **`shared_util_candidates.json` (Stage 6.9)** — duplicate `procedure_division` statement-tree fingerprints → advisory shared Util names (`duplicate_logic_agent`)
- **Services**: `BlueprintGenerator`, `FieldEnrichmentService`, `ManifestEnhancementPipeline`, `VariableRegistryBuilder`, `BatchPatternDetector`, `BmsFieldResolver`, `BmsProgramLinker`, `BmsMapResolver`, `ClassificationReportGenerator`, `BlueprintAggregator`, `ProjectOverviewService`, `build_target_preview`, `generate_consolidation_rules`, `generate_shared_util_candidates`

---

### Pipeline Flow Diagram

```
┌─────────────────────────────────────────────────────────────────┐
│                    ANALYSIS PIPELINE (6 STAGES)                  │
└─────────────────────────────────────────────────────────────────┘

Stage 1: File Discovery
    ↓
    COBOL Files + Copybooks
    ↓
Stage 2: Parallel AST/IR Generation (per file)
    ├─ Preprocess → Parse → IR → SQL → Summary
    ├─ Preprocess → Parse → IR → SQL → Summary
    └─ Preprocess → Parse → IR → SQL → Summary
    ↓
    Per-Program: AST, IR, SQL, Summary
    ↓
Stage 3: Cross-File Dependencies
    ↓
    Dependency Graph + Conversion Order
    ↓
Stage 4: Copybook Resolution
    ↓
    Copybook Metadata
    ↓
Stage 5: Enhanced Summarization
    ↓
    Enhanced Summaries + Blueprints
    ↓
Stage 6: Unified Blueprint Generation
    ↓
    Unified Architecture + Manifests
    ↓
┌─────────────────────────────────────────────────────────────────┐
│  OUTPUT: JSON Artifacts Ready for Conversion Engine             │
└─────────────────────────────────────────────────────────────────┘
```

---

## 7. Output Artifacts

### 7.1 Directory Structure

Actual layout produced by `BatchOrchestrator` and consumed by APIs (see `modules/batch/services/batch_orchestrator.py`):

```
output/
└── {project_name}_{project_id}/
    ├── sources/                    # Original COBOL + JCL (uploaded)
    │   ├── PROGRAM.cob
    │   └── JOBNAME.jcl             # JCL may be in subdirectories
    ├── analysis/
    │   ├── analysis/               # Per-program/JCL batch dirs (code: output_dir/analysis/analysis)
    │   │   ├── batch_{PROGRAM}/    # Per-program analysis
    │   │   │   ├── ast/
    │   │   │   │   ├── {PROGRAM}_ast_original.json
    │   │   │   │   ├── {PROGRAM}_ast_transformed.json
    │   │   │   │   ├── {PROGRAM}_ast_simplified.json
    │   │   │   │   ├── {PROGRAM}_ast_cleaned.json
    │   │   │   │   └── {PROGRAM}_ast.json
    │   │   │   ├── ir/
    │   │   │   │   ├── IR.json
    │   │   │   │   ├── dependency_graph.json
    │   │   │   │   └── dependency_graph.pruned.json
    │   │   │   ├── preprocessed/
    │   │   │   │   └── {PROGRAM}_preprocessed.cbl
    │   │   │   └── summary/
    │   │   │       ├── blueprint.json
    │   │   │       ├── dependency_graph.json
    │   │   │       └── {program}_program_summary.json
    │   │   ├── batch_{JCL_NAME}/   # Per-JCL (v3.2)
    │   │   │   └── jcl_metadata.json
    │   │   └── project_dependency_graph.json   # Cross-file graph (from CrossFileDependencyResolver)
    │   ├── classification_report.json          # From ClassificationReportGenerator
    │   ├── conversion_status.json              # Dashboard cache (ConversionStatusService, on demand)
    │   ├── project_dna.json                    # Project DNA / ROI (ProjectDNAService, on demand)
    │   └── unified/
    │       ├── enriched_manifest.json
    │       ├── unified_architecture.json
    │       ├── generation_manifest.json
    │       ├── variable_registry.json          # (v3.3) Field→java_type, parent_record
    │       ├── blueprint.json                  # (v3.3) Rajesh-compatible conversion contract
    │       ├── bms_program_linkage.json        # (v3.4) BMS-to-program linkage
    │       ├── bms_maps.json                   # (v3.4) Enhanced BMS maps with field resolution
    │       ├── target_preview.json             # Stage 6.x + javaScaffoldDryRun (preview_schema 1.2+)
    │       ├── consolidation_rules.json        # Stage 6.8 (optional)
    │       ├── shared_util_candidates.json     # Stage 6.9 (optional)
    │       └── repo_summary.json               # From repo_summary_generator (Stage 6.7 bg)
    ├── debug/                      # Optional LLM prompts/responses
    └── logs/
        └── project_trace.log
```

**Key Files Explained**:

**AST Variants** (5 versions for debugging/analysis):
- `_ast_original.json` - Raw AST from parser
- `_ast_transformed.json` - After IF/Data nesting
- `_ast_simplified.json` - Reduced complexity
- `_ast_cleaned.json` - Removed noise
- `_ast.json` - Final AST version

**IR Files**:
- `IR.json` - Complete intermediate representation; includes **metadata.dialects.db2** (SqlIR: statements, cursors, transactions, host variables), **metadata.dialects.cics** (commands, link_programs) (v3.3), and SQL metadata
- `dependency_graph.json` - Program-level dependencies
- `dependency_graph.pruned.json` - Simplified dependency graph

**Preprocessed**:
- `{PROGRAM}_preprocessed.cbl` - COBOL after preprocessing (with SQL markers)

**Summary**:
- `blueprint.json` - Program blueprint for conversion
- `dependency_graph.json` - Local dependency info
- `{program}_program_summary.json` - LLM-generated summary

**JCL Metadata** (NEW in v3.2):
- `jcl_metadata.json` - JCL orchestration metadata (job name, programs, datasets, data flow)

**Dashboard / summary (generated on demand or during pipeline)**:
- `conversion_status.json` - File-level status for dashboard; produced/cached by `ConversionStatusService` when `GET .../conversion-status` is called.
- `project_dna.json` - Project DNA / ROI metrics; produced by `ProjectDNAService` when `GET .../project-dna` is called.
- `repo_summary.json` - Repository summary; written by `modules/batch/services/repo_summary_generator.py` during Stage 6.7 (background).
- `target_preview.json` — includes **`javaScaffoldDryRun`** (Java FQN / collision dry-run aligned with conversion naming).
- `consolidation_rules.json` — Stage **6.8**; `modules/batch/services/consolidation_agent.py`.
- `shared_util_candidates.json` — Stage **6.9**; `modules/batch/services/duplicate_logic_agent.py`.

**Project-Level**:
- `analysis/analysis/project_dependency_graph.json` - Cross-program/copybook/JCL graph; edge types CALL, USES_COPYBOOK, ORCHESTRATES, **DB2_TABLE**, **FILE_IO**, **CICS_LINK** (v3.3)
- `analysis/classification_report.json` - Program classifications, JCL orchestration, **control_flow_patterns** (batch_loops_by_program, artifact_type_by_program, batch_jobs) (v3.3)
- `analysis/conversion_status.json` - Dashboard file-level status (cached by ConversionStatusService)
- `analysis/project_dna.json` - Project DNA / ROI metrics (ProjectDNAService)
- `analysis/unified/repo_summary.json` - Repository summary (RepoSummaryGenerator)
- `analysis/unified/enriched_manifest.json` - Complete project manifest with field data and **variable_registry** (v3.3)
- `analysis/unified/unified_architecture.json` - Unified architecture view
- `analysis/unified/generation_manifest.json` - Code generation instructions
- `analysis/unified/variable_registry.json` - (v3.3) Project-level variable registry (field → java_type, parent_record)
- `analysis/unified/blueprint.json` - (v3.3) Rajesh-compatible blueprint (entities, repositories, services, cics_metadata, db2_metadata, batch_jobs, control_flow_patterns, conversion_order)
- `analysis/unified/bms_program_linkage.json` - (v3.4) BMS-to-program linkage with commarea references
- `analysis/unified/bms_maps.json` - (v3.4) Enhanced BMS maps with resolved field names and aliases
- `analysis/unified/target_preview.json` - To-be preview + **`javaScaffoldDryRun`** (`meta.preview_schema_version` 1.2+)
- `analysis/unified/consolidation_rules.json` - Stage **6.8** cross-program consolidation (`consolidation_agent`)
- `analysis/unified/shared_util_candidates.json` - Stage **6.9** duplicate logic clusters (`duplicate_logic_agent`)

### 7.2 Key Artifacts

#### `IR.json` (Per Program)
**Location**: `analysis/analysis/batch_{PROGRAM}/ir/IR.json`

```json
{
  "program_name": "DISCOUNT-FINAL",
  "data_model": {
    "records": [
      {
        "name": "DISCOUNT-RECORD",
        "fields": [
          {
            "name": "DISCOUNT-CODE",
            "type": "STRING",
            "pic": "X(10)",
            "level": 5
          }
        ],
        "metadata": {"section": "WORKING-STORAGE"}
      }
    ]
  },
  "control_flow": {
    "entry_point": "MAIN-LOGIC",
    "paragraphs": [...]
  },
  "io": {"files": [...]},
  "metadata": {
    "sql_statements": {"count": 1, "types": ["SELECT"], "tables": ["CUSTOMERS"]},
    "dialects": {
      "db2": {"statements": [...], "cursors": [...], "transactions": [...], "all_host_variables": [...]},
      "cics": {"commands": [...], "link_programs": [...]}
    }
  }
}
```
**Note**: `metadata.dialects.db2` (SqlIR) and `metadata.dialects.cics` are populated by the IR enricher (v3.3). Host variables may include `registry_java_type` and `registry_parent_record` when linked to the variable registry.

#### `enriched_manifest.json`
**Location**: `analysis/unified/enriched_manifest.json`

```json
{
  "project_metadata": {
    "name": "discount-system",
    "base_package": "com.company.cobol"
  },
  "classes": [
    {
      "name": "DiscountRecord",
      "type": "DOMAIN",
      "package": "com.company.cobol.shared.model",
      "fields": [...],
      "mapped_from": "DISCOUNT-RECORD"
    }
  ],
  "sql_entities": [...],
  "copybooks": [...],
  "variable_registry": {"entries": [...], "by_program": {...}, "summary": {...}}
}
```
**Note**: `variable_registry` is added in v3.3 (Phase 2); same structure as `variable_registry.json`.

#### `project_dependency_graph.json`
**Location**: `analysis/analysis/project_dependency_graph.json` (written by CrossFileDependencyResolver)

Edge types: **CALL**, **USES_COPYBOOK**, **ORCHESTRATES** (JCL→program); (v3.3) **DB2_TABLE** (program→table), **FILE_IO** (program→file), **CICS_LINK** (program→linked program).

```json
{
  "nodes": [
    {"id": "DISCOUNT-FINAL", "type": "program"},
    {"id": "VALIDATION-MODULE", "type": "program"}
  ],
  "edges": [
    {"from": "DISCOUNT-FINAL", "to": "VALIDATION-MODULE", "type": "CALL"},
    {"from": "DISCOUNT-FINAL", "to": "CUSTOMERS", "type": "DB2_TABLE"},
    {"from": "DISCOUNT-FINAL", "to": "INFILE", "type": "FILE_IO"}
  ],
  "conversion_order": [...]
}
```

#### `classification_report.json` (NEW in v3.1)
**Location**: `analysis/classification_report.json`

```json
{
  "project_name": "discount-system",
  "analysis_timestamp": "2026-02-04T11:31:50Z",
  "programs": [
    {
      "program_name": "DISCOUNT-FINAL",
      "execution_environment": "BATCH",
      "data_access_pattern": "SQL_HEAVY",
      "complexity": "MEDIUM",
      "sql_statement_count": 8,
      "file_operation_count": 2,
      "lines_of_code": 650,
      "dependencies": 3,
      "tables_accessed": ["DISCOUNTS", "CUSTOMERS"],
      "has_cursors": true,
      "has_transactions": true
    }
  ],
  "summary": {
    "total_programs": 1,
    "total_sql_statements": 8,
    "total_tables": 2,
    "execution_environment_breakdown": {
      "BATCH": 1
    },
    "data_access_breakdown": {
      "SQL_HEAVY": 1
    },
    "complexity_breakdown": {
      "MEDIUM": 1
    }
  },
  "jcl_orchestration": {...},
  "control_flow_patterns": {
    "batch_loops_by_program": {"PROG1": {"MAIN-LOOP": "PROCESS-RECORD"}},
    "artifact_type_by_program": {"PROG1": "SPRING_BATCH_JOB"},
    "batch_jobs": [{"program": "PROG1", "job_name": "PROG1", "processor_service": "PROCESS-RECORD"}]
  }
}
```
**Note**: `control_flow_patterns` (v3.3) is populated by batch pattern detection (PERFORM-UNTIL driver→processor).

#### `variable_registry.json` (v3.3)
**Location**: `analysis/unified/variable_registry.json`

Project-level registry: every data-model field → java_type, parent_record, pic, level. Consumed by conversion and LLM for type accuracy. Structure: `entries` (list of field records), `by_program`, `summary` (total_fields, program_count). Also embedded in `enriched_manifest.variable_registry`.

#### `blueprint.json` (v3.3)
**Location**: `analysis/unified/blueprint.json`

Rajesh-compatible single contract for conversion. Contains: `entities`, `repositories`, `services`, `cics_metadata` (per program), `db2_metadata` (per program), `batch_jobs`, `control_flow_patterns`, `variable_registry` (summary), `conversion_order`, `project_metadata`. Built by `core/blueprint_aggregator.py` from enriched_manifest, classification_report, variable_registry, IRs (dialects), and project_dependency_graph.

#### `jcl_metadata.json` (Per JCL) - NEW in v3.2
**Location**: `analysis/analysis/batch_{JCL_NAME}/jcl_metadata.json`

```json
{
  "jcl_name": "RPTAUD",
  "file_name": "RPTAUD.jcl",
  "file_type": "jcl",
  "job_name": "RPTAUD00",
  "programs_called": [
    {
      "step": "STEP1",
      "program": "RPTAUD00",
      "order": 1
    }
  ],
  "datasets": [
    {
      "dd_name": "STEPLIB",
      "dataset": "PROD.LOAD.LIBRARY",
      "disposition": "INPUT"
    },
    {
      "dd_name": "AUDITLOG",
      "dataset": "PROD.AUDIT.LOG",
      "disposition": "INPUT"
    },
    {
      "dd_name": "RPTFILE",
      "dataset": "PROD.AUDIT.REPORT",
      "disposition": "OUTPUT"
    }
  ],
  "procedures": [],
  "data_flow": [
    {
      "dataset": "PROD.AUDIT.LOG",
      "flow_type": "DATA",
      "producers": ["STEP0"],
      "consumers": ["STEP1"]
    }
  ],
  "step_count": 1,
  "dataset_count": 3
}
```

#### `{PROGRAM}_preprocessed.cbl`
**Location**: `analysis/analysis/batch_{PROGRAM}/preprocessed/{PROGRAM}_preprocessed.cbl`

Shows COBOL after preprocessing with SQL markers:
```cobol
       WORKING-STORAGE SECTION.
      * COPYBOOK-START: CUSTOMER-RECORD
       01 CUSTOMER-RECORD.
          05 CUSTOMER-ID    PIC 9(10).
      * COPYBOOK-END: CUSTOMER-RECORD
       
      *> [SQL] EXEC SQL
      *> [SQL]     SELECT * FROM CUSTOMERS
      *> [SQL] END-EXEC.
       DISPLAY "[SQL-PLACEHOLDER]"
```

#### AST Variants
**Location**: `analysis/analysis/batch_{PROGRAM}/ast/`

**Multiple AST versions for debugging/analysis**:

1. **`{PROGRAM}_ast_original.json`** - Raw AST from parser (before any transformations)
2. **`{PROGRAM}_ast_transformed.json`** - After IF/Data nesting transformations
3. **`{PROGRAM}_ast_cleaned.json`** - Location/comments removed (smaller size)
4. **`{PROGRAM}_ast_simplified.json`** - LLM-ready version (minimal structure)
5. **`{PROGRAM}_ast.json`** - **MAIN AST** (used for IR conversion)

**Which AST is Used for IR Conversion?**

The **`{PROGRAM}_ast.json`** (main AST) is used for IR conversion. This is the transformed AST that includes:
- ✅ IF block nesting (flat IF/ELSE → nested structure)
- ✅ Data Division nesting (parent-child relationships)
- ✅ All COBOL semantics preserved

**Why Multiple AST Files?**

| AST File | Purpose | Used For |
|----------|---------|----------|
| `_ast.json` | **Main AST** | **IR Conversion** ✅ |
| `_ast_original.json` | Raw parser output | Debugging, comparison |
| `_ast_transformed.json` | After transformations | Validation, testing |
| `_ast_cleaned.json` | Reduced size | Storage optimization |
| `_ast_simplified.json` | Minimal structure | LLM analysis, visualization |

**AST Transformation Pipeline**:

```
Parser Output
    ↓
_ast_original.json (saved)
    ↓
[IF Block Nesting]
[Data Division Nesting]
    ↓
_ast_transformed.json (saved)
    ↓
_ast.json (MAIN - used for IR) ← IR Builder reads this
    ↓
[Remove location/comments]
    ↓
_ast_cleaned.json (saved)
    ↓
[Simplify for LLM]
    ↓
_ast_simplified.json (saved)
```

**Key Point**: Only `_ast.json` is used for IR conversion. The other variants are for debugging, analysis, and optimization purposes.

---

## 8. Technology Stack

### Core Technologies
- **Language**: Python 3.9+
- **Web Framework**: FastAPI (with async lifespan management)
- **Parser**: ANTLR ProLeap (default), Tree-sitter COBOL (Docker fallback)
- **LLM**: OpenAI GPT-5.2-2025-12-11 (default), GPT-4o (fallback)
- **Data Format**: JSON
- **Logging**: Structured JSON + clean console output

### Key Libraries
- `tree-sitter` - AST parsing (fallback)
- `antlr4-python3-runtime` - ANTLR parser runtime (default)
- `langchain` - LLM integration
- `pydantic` - Data validation
- `fastapi` - REST API with async support
- `uvicorn` - ASGI server
- `docker` - Parser containerization (optional)

### Infrastructure
- **Docker**: Tree-sitter parser container (optional, fallback only)
- **File System**: Local storage for artifacts
- **Logging**: Multi-tier logging system
  - Console: Clean formatted output
  - File: Single conversion log
  - Structured: JSON event logs
  - System: Detailed trace logs

---

## 9. Integration Points

### 9.1 Upstream (Input)
- **COBOL Source Files**: `.cob`, `.cbl`, `.cobol` files
- **JCL Files**: `.jcl` files (metadata extraction via regex)
- **Copybooks**: `.cpy`, `.copy` files (expanded during preprocessing)
- **Configuration**: `config/config.yaml` (parser, paths, thresholds); `llm_config/llm_config.yaml` (LLM provider, model); `.env` for secrets (e.g. `OPENAI_API_KEY`)

### 9.2 Downstream (Output)
- **Conversion Engine**: Consumes `enriched_manifest.json` + IR files
- **Frontend Dashboard**: Displays analysis results, dependency graphs, project overview, JCL orchestration
- **Classification System**: Consumes classification reports (including JCL orchestration) for migration planning
- **Project Overview Service**: Aggregates insights for dashboard visualization
- **JCL Dashboard**: 6-tab visualization (Overview, Orchestration, Datasets, Dependencies, Source, JSON)
- **Reporting**: Generates HTML reports from analysis data

### 9.3 External Services
- **Docker**: Tree-sitter parser container
- **OpenAI API**: LLM summarization (GPT-5 / GPT-4o)
- **File System**: Artifact storage

---

## 10. Performance Characteristics

### 10.1 Throughput

| Metric | Value | Notes |
|--------|-------|-------|
| Single Program Parse | 2-5 seconds | Includes preprocessing + parsing |
| IR Conversion | 1-2 seconds | AST → IR transformation |
| SQL Extraction | < 1 second | Marker-based extraction |
| JCL Metadata Extraction | < 100ms | Regex-based, no parsing |
| LLM Summary | 3-8 seconds | GPT-5 or GPT-4o |
| **Total per Program** | **6-15 seconds** | End-to-end single file |
| **Total per JCL** | **< 100ms** | Metadata extraction only |

### 10.2 Batch Processing

| Repository Size | Processing Time | Notes |
|----------------|-----------------|-------|
| 10 programs | 1-2 minutes | Parallel (4 workers) |
| 100 programs | 5-10 minutes | Parallel (4 workers) |
| 1000 programs | 50-100 minutes | Parallel (4 workers) |
| 15 JCL files | < 2 seconds | Regex-based, minimal overhead |

**Parallelization**: 
- Default: 4 workers
- Configurable via `max_workers` parameter
- Linear speedup up to CPU core count

### 10.3 Resource Usage

| Resource | Usage | Notes |
|----------|-------|-------|
| Memory | 500MB - 2GB | Depends on program size |
| CPU | 2-4 cores | Parallel processing |
| Disk | 10-50MB per program | AST + IR + artifacts |
| Docker | 1 container per parse | Ephemeral (Tree-sitter only) |

### 10.4 Scalability

- **Horizontal**: Batch processing with configurable workers
- **Vertical**: Handles programs up to 50K LOC
- **Caching**: Reuses previous analysis results (incremental)
- **Bottlenecks**: 
  - LLM API calls (rate limits)
  - Docker container startup (Tree-sitter)
  - Disk I/O for large repositories

### 10.5 Optimization Strategies

1. **Parser Selection**: ANTLR (no Docker) faster for small files
2. **Parallel Processing**: Enable for repositories > 5 programs
3. **LLM Batching**: Group small files for single LLM call
4. **Incremental Analysis**: Skip unchanged files (future)

---

## 11. Project Overview & SQL Analysis

The **Project Overview** feature aggregates analysis results into a single API and dashboard view for migration planning and SQL insights.

**Service**: `ProjectOverviewService` (`services/project_overview_service.py`). See [§4.5.4 Project Overview Service](#454-project-overview-service-new-in-v31) for full details.

**Data sources**: `classification_report.json`, `enriched_manifest.json`, `project_dependency_graph.json`, and per-program IR files.

**Delivered via**:
- **API**: `GET /api/v1/cobol/{project_id}/overview` — returns project statistics, classification breakdown, SQL analysis (commands, tables, patterns), table usage (program → table mapping), data flow insights, and migration recommendations.
- **Frontend**: Project Overview dashboard (tabbed UI: Overview, SQL Analysis, Programs, Dependencies).

**SQL analysis** is powered by the [SQL Extractor (§4.5.1)](#451-sql-extractor-sql_extractorpy---enhanced-v31) (95%+ accuracy, JOIN/comma/schema/INSERT-SELECT/indicator support) and is reflected in the overview payload and in the Project Overview dashboard.

---

## 12. Frontend Dashboard Architecture

The Analysis Engine serves the **Frontend2** SPA and exposes APIs consumed by the main dashboards and the **Code Wiki**:

**Served assets** (from `../Frontend2`):
- Root `/` → `index.html`; `/Login.html`, `/Register.html`
- Static: `/static/*`, `/lib/*`, `/components/*`
- SPA fallback: non-API 404s return `index.html`

### 12.1 Code Wiki (v3.4)

The **Code Wiki** tab is the primary place for users to **understand the code**. It has no separate "Understanding Your Code" heading; the whole tab is oriented toward that goal.

**Code Wiki sub-tabs**: (1) **Project Structure** — tree + detail panel; (2) **Risk** — dependency health and evidence-based findings; (3) **System Diagnostics** — one-page technical overview (renamed from "Executive summary"; "Project DNA" heading removed).

**Project Structure tree**: COBOL Programs, Copybooks, JCL Files (with distinct section icons); **Batch flow** (unified batch schedule); **Screens (BMS)** (mapset → maps); **CICS** (transactions, programs, mapsets, files); **Data model (DB2)** (tables/columns); **Application vs template**. Selecting any node opens the same tabbed detail panel (Summary, Fields/JSON as applicable). Wiki artifact nodes use `showWikiArtifactDetails`.

**JCL in Code Wiki**: Backend `get_jcl_metadata` / `get_jcl_source` use **project_dir** from `projects_db`. Frontend sends normalized JCL name; 404 shows backend detail and Retry.

**Risk tab**: Health strip (score + badge: Good/Attention/Action); **Unused COBOL programs** table with "Why?" evidence; **Calls to missing programs** table with evidence. Data from `dependency_health` (`_compute_dependency_health`).

**System Diagnostics tab**: Entry points (JCL + CICS), batch flow, risk snapshot, system personality, **most called programs** (from `project_dna.top_called_programs`), top copybooks, top DB2 tables. Data from `get_wiki_dashboard` (`project_dna`, `dependency_health`).

### 12.2 Conversion Status Dashboard
- Lists COBOL programs and JCL files with status (e.g. 📋 Metadata for JCL).
- Shows orchestration (e.g. “Orchestrates: PROGRAM”) and detail panels (IR, manifest, JCL metadata).
- Backed by batch analysis results and `project_dependency_graph.json` (includes JCL nodes).

### 12.3 Project Overview Dashboard

- Tabs: Overview (statistics, classification), SQL Analysis (commands, tables, patterns), Programs, Dependencies (call graph).
- For JCL files: 6 tabs — Overview, Orchestration (D3.js flow), Datasets, Dependencies, Source, JSON.
- Data from `GET /api/v1/cobol/{project_id}/overview` and JCL metadata endpoints.

**Related docs**: `Frontend2/PROJECT_OVERVIEW_DASHBOARD_REQUIREMENTS.md`, `Frontend2/SQL_ANALYSIS_UI_REQUIREMENTS.md`.

---

## 13. Quick Start

### Start command

From the repository root:

```bash
cd backend_engine_cbl_java && python main.py
```

Server: **http://localhost:8000** · API docs: **http://localhost:8000/api/docs**

### Prerequisites

1. **Python 3.9+** installed
2. **LLM API key** configured (OpenAI or Azure)
3. **Docker** (optional, only for Tree-sitter parser fallback)

### Run Analysis Engine

```bash
# 1. Navigate to backend directory
cd backend_engine_cbl_java

# 2. Install dependencies (first time only)
pip install -r requirements.txt

# 3. Configure LLM API key
# Option A: Environment variable
export OPENAI_API_KEY="your-api-key"

# Option B: .env file
echo "OPENAI_API_KEY=your-api-key" > .env

# 4. Start the FastAPI server
python main.py
# Server starts on http://localhost:8000
# API docs available at http://localhost:8000/api/docs

# 5. Run batch analysis (in a new terminal)
python quick_test_folder.py /path/to/cobol_folder project_name

# Example:
python quick_test_folder.py samples_for_testing/Discount discount

# 6. Check output
ls output/{project_name}_{project_id}/analysis/
```

### Quick Test Script (`quick_test_folder.py`)

The `quick_test_folder.py` script automates the complete analysis workflow:

**Features**:
- Automatic server health check
- COBOL file discovery and counting
- Project creation via API
- File upload with directory structure preservation
- Batch analysis with progress tracking
- Results visualization (dependency graph, relationships)
- Performance metrics (time, files processed)

**Usage**:
```bash
python quick_test_folder.py <cobol_folder> [project_name]

# Examples:
python quick_test_folder.py samples_for_testing mybatch
python quick_test_folder.py /path/to/cobol_repo myproject
```

**Output**:
```
==========================================
COBOL REPOSITORY ANALYSIS
==========================================
Project: discount
Files:   1 processed
Time:    15s
==========================================
✓ BATCH ANALYSIS SUCCESSFUL 🎉
==========================================
```

**What It Does**:
1. ✅ Checks if backend server is running
2. ✅ Counts COBOL files in folder
3. ✅ Creates project via API
4. ✅ Uploads all COBOL files (preserving structure)
5. ✅ Triggers batch analysis (6-stage pipeline)
6. ✅ Shows dependency relationships
7. ✅ Displays analysis results
8. ✅ Prints final summary with metrics

### Output Location
```
backend_engine_cbl_java/output/{project_name}_{project_id}/
├── sources/                    # Original COBOL + JCL files
│   ├── {folder_structure}/     # Preserved directory structure
│   └── *.jcl                   # JCL files (may be in subdirectories)
├── analysis/
│   ├── analysis/               # Per-program/JCL + dependency graph
│   │   ├── batch_{program}/    # Per-program: ast/, ir/, summary/, preprocessed/
│   │   ├── batch_{jcl_name}/  # Per-JCL: jcl_metadata.json
│   │   └── project_dependency_graph.json
│   ├── unified/                # enriched_manifest, unified_architecture, generation_manifest, target_preview, consolidation_rules, shared_util_candidates, repo_summary
│   ├── classification_report.json
│   ├── conversion_status.json  # Cached when conversion-status API is called
│   └── project_dna.json       # When project-dna API is called
└── logs/
    └── project_trace.log
```

### Verify Analysis Results

```bash
# Check unified artifacts
cat output/{project}/analysis/unified/enriched_manifest.json | jq '.classes | length'

# Check dependency graph (includes JCL nodes)
cat output/{project}/analysis/analysis/project_dependency_graph.json | jq '.edges'

# Check per-program IR
cat output/{project}/analysis/analysis/batch_{program}/ir/IR.json | jq '.program_name'

# Check SQL extraction
cat output/{project}/analysis/analysis/batch_{program}/ir/IR.json | jq '.sql_statements'

# Check JCL metadata (v3.2)
cat output/{project}/analysis/analysis/batch_{jcl_name}/jcl_metadata.json | jq '.job_name'

# Check classification and repo summary
cat output/{project}/analysis/classification_report.json | jq '.jcl_orchestration'
cat output/{project}/analysis/unified/repo_summary.json | jq '.'
```

---

## 14. References

- **Conversion Engine HLD**: `architecture/CONVERSION_ENGINE_HLD.md`
- **IR Specification**: `backend_engine_cbl_java/core/ir_conversion.py`
- **Parser Documentation**: `backend_engine_cbl_java/parsers/README.md`
- **API Documentation**: `http://localhost:8000/api/docs`
- **Config**: `backend_engine_cbl_java/config/config.yaml` (parser, paths), `backend_engine_cbl_java/llm_config/llm_config.yaml` (LLM)
- **Batch pipeline**: `backend_engine_cbl_java/modules/batch/interfaces.py` (BatchModule), `modules/batch/services/batch_orchestrator.py` (BatchOrchestrator)
- **Async analysis**: `backend_engine_cbl_java/api/routers/analysis_jobs.py`
- **IR and manifest schema** (v3.3): `architecture/ANALYSIS_ENGINE_IR_AND_MANIFEST_SCHEMA.md`
- **Blueprint decision**: `architecture/BLUEPRINT_DECISION.md`
- **Detailed analysis and roadmap** (Phases 0–5): `architecture/ANALYSIS_ENGINE_DETAILED_ANALYSIS_AND_ROADMAP.md`
- **v3.3 components**: `core/variable_registry_builder.py`, `core/batch_pattern_detector.py`, `core/blueprint_aggregator.py`; `core/ir_enricher.py` (dialects.cics); `modules/batch/services/cross_file_dependency_resolver.py` (DB2_TABLE, FILE_IO, CICS_LINK edges); `modules/batch/services/classification_report_generator.py` (control_flow_patterns)

---

## 15. Error Handling & Resilience

### 15.1 Parser Failures
- **Fallback**: Tree-sitter → ANTLR ProLeap
- **Partial Success**: Continue batch even if some programs fail
- **Error Logging**: Detailed error messages with line numbers

### 15.2 LLM Failures
- **Fallback**: GPT-5 → GPT-4o
- **Retry**: 3 attempts with exponential backoff
- **Graceful Degradation**: Continue without summary if LLM unavailable

### 15.3 Docker Issues
- **Health Check**: Pre-flight Docker availability check
- **Clear Errors**: User-friendly messages if Docker not running
- **Fallback**: ANTLR parser doesn't require Docker

---

**Document Owner**: Architecture Team  
**Last Updated**: February 2026  
**Version**: 3.4  
**Status**: Production

**Change Log**:
- **v3.4** (February 2026): BMS Field Alignment System — 3-phase pipeline (BMS Program Linker, BMS Map Resolver, BMS Field Resolver) resolves BMS screen field names to program commarea field names, enabling conversion engine to generate working REST DTOs with correct field mappings; Code Wiki — Project Structure tree (Batch flow, Screens (BMS), CICS, Data model (DB2), Application vs template; section icons); Risk tab (dependency health, unused programs, missing references, evidence); System Diagnostics tab (renamed from Executive summary; most called programs, top copybooks/tables); JCL metadata/source via project_dir from projects_db; wiki dashboard API (project_dna, dependency_health).
- **v3.2.1** (February 2026): Architecture doc aligned with code: config paths (config/config.yaml, llm_config/llm_config.yaml), API endpoints (projects, analysis jobs, conversion-status, project-dna, JCL), output layout (analysis/analysis/, project_dependency_graph location), BatchModule/BatchOrchestrator, ConversionStatusService, ProjectDNAService, repo_summary.
- **v3.2** (February 2026): JCL support (4-phase implementation: discovery, metadata extraction, dependency graph integration, dashboard visualization)
- **v3.1** (February 2026): Modular router, project overview dashboard, classification system, GPT-5.2 integration
- **v3.0** (January 2026): Field enrichment, manifest enhancement, ANTLR default parser
- **v2.0** (January 2026): SQL extraction, 6-stage pipeline, unified blueprint generation
- **v1.0** (December 2025): Initial architecture

**Related Documents**:
- **Conversion Engine HLD**: `architecture/CONVERSION_ENGINE_HLD.md`
- **IR Specification**: `backend_engine_cbl_java/core/ir_conversion.py`
- **Parser Documentation**: `backend_engine_cbl_java/parsers/README.md`
- **API Documentation**: `http://localhost:8000/api/docs`
- **SQL Extraction Analysis**: `backend_engine_cbl_java/SQL_EXTRACTOR_IMPROVEMENTS_COMPLETE.md`
- **Classification Guide**: `backend_engine_cbl_java/CLASSIFICATION_COMPLETE_GUIDE.md`
- **Project Overview Requirements**: `Frontend2/PROJECT_OVERVIEW_DASHBOARD_REQUIREMENTS.md`
- **SQL Analysis UI**: `Frontend2/SQL_ANALYSIS_UI_REQUIREMENTS.md`
- **Graceful Degradation Guide**: `backend_engine_cbl_java/GRACEFUL_DEGRADATION_GUIDE.md` ✨ NEW
- **Graceful Degradation Architecture**: `backend_engine_cbl_java/GRACEFUL_DEGRADATION_ARCHITECTURE.md` ✨ NEW
- **JCL Support Complete Summary**: `JCL_COMPLETE_SUMMARY.md` ✨ NEW in v3.2
- **JCL Architecture Diagram**: `JCL_ARCHITECTURE_DIAGRAM.md` ✨ NEW in v3.2
- **JCL Implementation Guide**: `JCL_IMPLEMENTATION_COMPLETE_GUIDE.md` ✨ NEW in v3.2
- **JCL User Guide**: `JCL_USER_GUIDE.md` ✨ NEW in v3.2
- **BMS Field Alignment Solution**: `BMS_FIELD_ALIGNMENT_SOLUTION.md` ✨ NEW in v3.4
- **BMS Field Alignment Implementation**: `BMS_FIELD_ALIGNMENT_IMPLEMENTATION_SUMMARY.md` ✨ NEW in v3.4
- **BMS Field Alignment Testing**: `BMS_FIELD_ALIGNMENT_TESTING_GUIDE.md` ✨ NEW in v3.4
- **BMS Alignment Verification**: `BMS_ALIGNMENT_VERIFICATION_REPORT.md` ✨ NEW in v3.4
- **BMS Alignment Complete**: `BMS_ALIGNMENT_COMPLETE.md` ✨ NEW in v3.4
