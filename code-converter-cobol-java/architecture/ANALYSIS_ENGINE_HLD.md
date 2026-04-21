# Analysis Engine — High-Level Design (HLD)

**Version:** 2.0  
**Date:** March 13, 2026  
**Engine:** COBOL Analysis Engine (Port 8000)

---

## 1. System Overview

The Analysis Engine is a FastAPI-based service that ingests COBOL source code, parses it into Abstract Syntax Trees (AST), builds Intermediate Representations (IR), generates dependency graphs, program summaries, enriched manifests, and dependency-aware wave plans. It serves as the front door for the entire COBOL-to-Java conversion platform, managing the Conversion Engine as a subprocess and exposing a unified API for the frontend dashboard.

Starting with v2.0, the Analysis Engine is the **authoritative source for COBOL-to-Java type resolution**. The IREnricher deterministically maps PIC/USAGE clauses to Java types, resolves REDEFINES overlay interpretations, and populates OCCURS array metadata — all stamped with confidence scores. The Conversion Engine trusts these pre-resolved types (confidence ≥ 0.8) and only re-derives when confidence is low.

Both engines now share a single IR model via the `ir-schema` package at the repository root, eliminating model drift and enabling schema version validation.

```
┌──────────────────────────────────────────────────────────────────────────┐
│                         ANALYSIS ENGINE (Port 8000)                       │
├──────────────────────────────────────────────────────────────────────────┤
│                                                                          │
│  ┌──────────┐   ┌──────────────┐   ┌──────────────┐   ┌─────────────┐  │
│  │ Frontend  │──►│  FastAPI      │──►│  Modules     │──►│  Artifacts  │  │
│  │ Dashboard │   │  API Layer    │   │  (Analysis,  │   │  (IR, AST,  │  │
│  │           │◄──│  (Routers)    │◄──│   Batch,     │   │  Manifests, │  │
│  └──────────┘   └──────┬───────┘   │   Generation) │   │  Wave Plan) │  │
│                         │           └──────────────┘   └─────────────┘  │
│                         │                                                │
│                         ▼                                                │
│              ┌──────────────────┐                                        │
│              │ Conversion Engine │                                        │
│              │ Manager (subprocess)                                       │
│              │ → Port 8001       │                                        │
│              └──────────────────┘                                        │
└──────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Architecture Principles

- **Artifact-based communication**: Engines communicate via file-system artifacts (JSON), not in-memory state
- **Modular pipeline**: Each analysis phase (parse, IR, summary, wave plan) is independently invocable
- **Pluggable parsers**: ANTLR ProLeap and Tree-sitter parsers are interchangeable via configuration
- **LLM-augmented analysis**: Summaries and complexity scoring leverage LLM calls for semantic understanding
- **Subprocess lifecycle management**: The Conversion Engine runs as a managed child process
- **Shared IR schema**: Both engines import IR model classes from the `ir-schema` package — single source of truth (v2.0)
- **Authoritative type resolution**: The Analysis Engine's IREnricher is the single authority for COBOL→Java type mapping; the Conversion Engine trusts pre-resolved types (v2.0)

---

## 3. High-Level Component Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        API Layer (FastAPI)                        │
│  ┌─────────────┐ ┌──────────────────────┐ ┌──────────────────┐  │
│  │ projects.py  │ │ cobol_conversion_    │ │ analysis_jobs.py │  │
│  │ (CRUD)       │ │ modular.py (50+ eps) │ │ (async jobs)     │  │
│  └─────────────┘ └──────────────────────┘ └──────────────────┘  │
├─────────────────────────────────────────────────────────────────┤
│                       Services Layer                             │
│  ┌──────────────────┐ ┌──────────────────┐ ┌────────────────┐  │
│  │ WavePlannerSvc   │ │ ConversionEngine │ │ ProjectDnaSvc  │  │
│  │ (wave planning)  │ │ Manager + Client │ │ (dependency     │  │
│  │                  │ │ (lifecycle mgmt) │ │  analysis)      │  │
│  └──────────────────┘ └──────────────────┘ └────────────────┘  │
│  ┌──────────────────┐ ┌──────────────────┐ ┌────────────────┐  │
│  │ CobolParserSvc   │ │ RiskAssessment   │ │ SQLAnalysisSvc │  │
│  │ (COBOL parsing)  │ │ Service          │ │                │  │
│  └──────────────────┘ └──────────────────┘ └────────────────┘  │
│  ┌──────────────────┐ ┌──────────────────┐ ┌────────────────┐  │
│  │ BMS Parser/      │ │ CICS CSD Parser  │ │ JCL Metadata   │  │
│  │ Resolver/Linker  │ │                  │ │ Extractor      │  │
│  └──────────────────┘ └──────────────────┘ └────────────────┘  │
├─────────────────────────────────────────────────────────────────┤
│                       Modules Layer                              │
│  ┌──────────────┐ ┌──────────────┐ ┌──────────────┐            │
│  │ Analysis     │ │ Batch        │ │ Generation   │            │
│  │ Module       │ │ Module       │ │ Module       │            │
│  └──────────────┘ └──────────────┘ └──────────────┘            │
│  ┌──────────────┐ ┌──────────────┐                              │
│  │ Ingestion    │ │ Testing      │                              │
│  │ Module       │ │ Module       │                              │
│  └──────────────┘ └──────────────┘                              │
├─────────────────────────────────────────────────────────────────┤
│                        Core Layer                                │
│  ┌──────────────┐ ┌──────────────┐ ┌──────────────┐            │
│  │ IR Builder   │ │ IR Enricher  │ │ IR Validation│            │
│  │ (AST → IR)   │ │ (SQL, types, │ │ (ir-schema   │            │
│  │              │ │  REDEFINES,  │ │  validators) │            │
│  │              │ │  OCCURS)     │ │              │            │
│  └──────────────┘ └──────────────┘ └──────────────┘            │
│  ┌──────────────┐ ┌──────────────┐ ┌──────────────┐            │
│  │ Complexity   │ │ Dependency   │ │ Symbol       │            │
│  │ Analyzer     │ │ Graph Utils  │ │ Registry     │            │
│  └──────────────┘ └──────────────┘ └──────────────┘            │
│  ┌──────────────┐ ┌──────────────┐ ┌──────────────┐            │
│  │ Type Mapper  │ │ SQL Extractor│ │ Blueprint    │            │
│  │              │ │ + IR Builder │ │ Aggregator   │            │
│  └──────────────┘ └──────────────┘ └──────────────┘            │
├─────────────────────────────────────────────────────────────────┤
│                  Shared IR Schema (ir-schema/)                   │
│  ┌──────────────┐ ┌──────────────┐ ┌──────────────┐            │
│  │ models.py    │ │ validators.py│ │ version.py   │            │
│  │ (IRField,    │ │ (validate_ir,│ │ (IR_SCHEMA_  │            │
│  │  IRFieldGroup│ │  validate_   │ │  VERSION,    │            │
│  │  IRProgram,  │ │  type_res.)  │ │  MIN_SUPP.)  │            │
│  │  IRRecord,   │ │              │ │              │            │
│  │  etc.)       │ │              │ │              │            │
│  └──────────────┘ └──────────────┘ └──────────────┘            │
├─────────────────────────────────────────────────────────────────┤
│                     Infrastructure                               │
│  ┌──────────────┐ ┌──────────────┐ ┌──────────────┐            │
│  │ LLM Config   │ │ Config       │ │ Logging      │            │
│  │ (multi-      │ │ Loader       │ │ (system,     │            │
│  │  provider)   │ │ (YAML)       │ │  enhanced)   │            │
│  └──────────────┘ └──────────────┘ └──────────────┘            │
│  ┌──────────────┐ ┌──────────────┐                              │
│  │ Parsers      │ │ Docker       │                              │
│  │ (ANTLR, TS)  │ │ Health Check │                              │
│  └──────────────┘ └──────────────┘                              │
└─────────────────────────────────────────────────────────────────┘
```

---

## 4. Key Workflows

### 4.1 Single-Program Analysis Pipeline

```
COBOL Source → Parser (ANTLR/Tree-sitter) → AST
    → IR Builder → IR.json (base)
    → SQL Extractor → SQL IR (dialects.db2)
    → IREnricher → Type Resolution + REDEFINES + OCCURS (v2.0)
    → IR stamped with ir_schema_version
    → Dependency Graph Builder → dependency_graph.json
    → Program Summarizer (LLM-augmented) → program_summary.json
    → Blueprint Enrichment → enriched_manifest.json
```

### 4.2 Batch/Repository Analysis Pipeline

```
Repository Upload → File Discovery (COBOL, JCL, BMS, Copybooks)
    → Per-file Analysis (parallel)
    → Classification Report (BATCH, CICS, ONLINE, UTILITY)
    → Unified Architecture Generation
    → Project DNA Generation (metrics, risk, ROI)
    → Wave Plan Generation (dependency-aware waves)
```

### 4.3 Wave Plan Generation

```
Dependency Graph → Tarjan's SCC (cycle detection)
    → Condensation DAG → BFS Layering
    → T-shirt Size Sub-grouping (AUTOMATED, STANDARD, COMPLEX, CRITICAL_RISK)
    → Wave Capacity Slicing (max 20 programs, 5000 LOC per wave)
    → Effort/Cost Estimation per wave
    → wave_plan.json (filelock-protected)
```

### 4.4 Conversion Engine Lifecycle

```
Analysis Engine Startup → Find Conversion Engine directory
    → Kill stale process on port 8001
    → Start subprocess (uvicorn)
    → Health check loop (30s interval)
    → 3 consecutive failures → auto-restart
    → Analysis Engine Shutdown → graceful stop (10s timeout)
```

### 4.5 Authoritative Type Resolution Pipeline (v2.0)

The IREnricher runs three resolution passes after the base IR is built:

```
IR.json (base)
    ↓
[resolve_types()]
  • USAGE clause: COMP-3 → BigDecimal (precision/scale/rounding)
  •               COMP/COMP-4/COMP-5 → Integer (≤9 digits) or Long (>9)
  •               COMP-2 → Double (confidence 0.8, WARNING logged)
  • PIC clause:   X → String, 9/S9 → Integer/Long, V → BigDecimal
  • Fallback:     String (naming_heuristic, confidence 0.7)
  • All fields get: java_type, resolution_source, resolution_confidence
    ↓
[resolve_redefines()]
  • Sets redefines_target to the redefined field name
  • Builds redefines_interpretations (interpretation_name, java_type, field_layout)
  • Circular chain detection via visited-set traversal → confidence 0.0
    ↓
[resolve_occurs()]
  • Variable OCCURS: occurs_max = y, occurs_depending_on = z
  •   Missing controlling field → WARNING, confidence 0.5
  • Fixed OCCURS: occurs_max = n, occurs_depending_on = None
    ↓
IR.json (enriched, stamped with ir_schema_version = "2.1")
```

---

## 5. Shared IR Schema (v2.0)

Both engines import IR model classes from the `ir-schema/` package at the repository root. This eliminates the previous model drift where each engine maintained its own `ir_model_v2.py`.

### 5.1 Package Structure

```
ir-schema/
├── pyproject.toml
├── ir_schema/
│   ├── __init__.py
│   ├── models.py        # Canonical IR model classes (superset of both engines)
│   ├── version.py        # IR_SCHEMA_VERSION = "2.1", MIN_SUPPORTED_VERSION = "2.1"
│   └── validators.py     # validate_ir(), validate_type_resolution_fields()
└── tests/
    ├── test_validators.py
    └── test_type_resolution_properties.py
```

### 5.2 Key Model Extensions (v2.0)

`IRField` gains 10 new fields for type resolution, REDEFINES, and OCCURS:

| Field | Type | Purpose |
|-------|------|---------|
| `java_type` | `str` | Resolved Java type (String, Integer, Long, BigDecimal, Double) |
| `java_precision` | `Optional[int]` | BigDecimal total digits |
| `java_scale` | `Optional[int]` | BigDecimal decimal digits |
| `rounding_mode` | `Optional[str]` | Java RoundingMode enum name |
| `resolution_source` | `str` | How type was resolved (pic_clause, usage_clause, naming_heuristic) |
| `resolution_confidence` | `float` | 0.0–1.0 confidence score |
| `redefines_target` | `Optional[str]` | Name of redefined field |
| `redefines_interpretations` | `List[dict]` | Overlay interpretations with java_type and field_layout |
| `occurs_max` | `Optional[int]` | Max array size |
| `occurs_depending_on` | `Optional[str]` | Controlling field name for variable OCCURS |

`IRFieldGroup` gains 4 structural fields: `redefines_target`, `redefines_interpretations`, `occurs_max`, `occurs_depending_on`.

### 5.3 Schema Versioning

- The Analysis Engine stamps `ir_schema_version` on every IR JSON output
- The Conversion Engine's ManifestLoader validates `ir_schema_version >= MIN_SUPPORTED_VERSION`
- Version mismatch raises `IRVersionError` with actionable message

### 5.4 Validation Rules

`validate_type_resolution_fields()` enforces:
- `resolution_confidence` in [0.0, 1.0]
- `resolution_source` in valid enum set
- `java_precision` only on BigDecimal fields
- `java_scale` requires `java_precision`, and `scale ≤ precision`
- `rounding_mode` in valid Java RoundingMode values
- `occurs_depending_on` requires `occurs_max`
- `occurs_max ≥ 1`
- REDEFINES interpretation entries have exactly 3 required keys

---

## 6. Data Flow Between Engines

```
Analysis Engine                          Conversion Engine
─────────────                          ─────────────────
enriched_manifest.json ──────────────► ManifestLoader
unified_architecture.json ───────────► ManifestLoader
IR.json (per program) ──────────────► ManifestLoader
  + ir_schema_version (v2.0)              → _validate_ir_version()
  + java_type, resolution_confidence      → EVR trust-but-verify
  + redefines_target, interpretations     → REDEFINES wrapper gen
  + occurs_max, occurs_depending_on       → OCCURS array gen
AST.json (per program) ─────────────► ManifestLoader.load_ast_files() (v2.0)
program_summary.json ───────────────► ManifestLoader
consolidation_rules.json ──────────► ManifestLoader.load_consolidation_rules() → IR merge (Stage 6.8)
shared_util_candidates.json ───────► ManifestLoader.load_shared_util_candidates() (Stage 6.9, advisory)
target_preview.json ───────────────► Analysis API / dashboard (javaScaffoldDryRun); not required for codegen
wave_plan.json ◄────────────────────► WavePlanConsumer
                                       (status updates)
```

The Conversion Engine's EVR (Enhanced Variable Registry) uses a trust-but-verify pattern:
- `confidence ≥ 0.8` → use `java_type` directly (trust path)
- `confidence < 0.8` → re-derive from PIC clause (re-derive path)
- `confidence == 0.0` → `byte[]` fallback (circuit breaker for circular REDEFINES)


---

## 7. API Surface Summary

| Router | Mount Point | Endpoints | Purpose |
|--------|-------------|-----------|---------|
| `cobol_conversion_modular` | `/api/v1/cobol` | 50+ | Primary conversion, analysis, wave plan, wiki, pipeline |
| `projects` | `/api/v1/projects` | 4 | Project CRUD |
| `auth` | `/api/v1/auth` | 2 | Session-based authentication |
| `analysis_jobs` | `/api/v1/analysis` | 3 | Async analysis job management |

Key endpoint categories:
- Parse/Convert: `/convert`, `/batch-convert`, `/parse`
- Analysis artifacts: `/{project_id}/ast`, `/ir`, `/blueprint`, `/summary`
- Wave planning: `/{project_id}/wave-plan/*` (generate, status, move, dashboard)
- Conversion engine proxy: `/{project_id}/conversion-engine/*` (health, convert-wave, convert-all, jobs)
- Pipeline: `/{project_id}/pipeline/run`, `/pipeline/status`
- Wiki/Dashboard: `/{project_id}/wiki/*`, `/dna`, `/risk-assessment`, `/statistics`

---

## 8. Configuration

### 8.1 Main Configuration (`config/config.yaml`)

```yaml
parser:
  active: "antlr_proleap"   # or "tree_sitter"
server:
  host: "0.0.0.0"
  port: 8000
conversion_engine:
  port: 8001
  health_check_interval: 30
  restart_on_failure: true
  max_restart_attempts: 3
```

### 8.2 LLM Configuration (`llm_config/llm_config.yaml`)

Supports OpenAI, Azure OpenAI, and AWS Bedrock providers. Selected via environment variables or config file.

### 8.3 Type Mappings (`config/type_mappings.json`)

Static COBOL PIC → Java type mappings used as a reference by the Variable Registry. Superseded at runtime by the IREnricher's authoritative type resolution (v2.0).

---

## 9. Changelog

### v2.0 (March 13, 2026)

- Added §4.5 Authoritative Type Resolution Pipeline — documents the IREnricher's three-pass resolution (resolve_types, resolve_redefines, resolve_occurs)
- Added §5 Shared IR Schema — documents the `ir-schema/` package structure, model extensions (10 new fields on IRField, 4 on IRFieldGroup), schema versioning, and validation rules
- Updated §1 System Overview — mentions authoritative type resolution and shared IR schema
- Updated §2 Architecture Principles — added shared IR schema and authoritative type resolution principles
- Updated §3 Component Architecture — added IR Enricher, IR Validation, and Shared IR Schema layers to the diagram
- Updated §4.1 Single-Program Analysis Pipeline — added IREnricher step and ir_schema_version stamping
- Updated §6 Data Flow Between Engines — added ir_schema_version, type resolution fields, AST files, and EVR trust-but-verify pattern

### v1.0 (March 4, 2026)

- Initial release covering system overview, architecture principles, component architecture, key workflows, data flow, API surface, and configuration

---

*Document version: 2.0 — March 13, 2026*
