# Conversion Engine — High-Level Design (HLD)

**Version:** 1.0  
**Date:** March 4, 2026  
**Engine:** COBOL-to-Java Conversion Engine (Port 8001)

---

## 1. System Overview

The Conversion Engine transforms COBOL programs into production-ready Java 17 + Spring Boot 3.x multi-module Maven projects. It consumes analysis artifacts (IR, manifests, summaries) produced by the Analysis Engine and generates complete, compilable Java code through a multi-phase pipeline combining Jinja2 templates for structural code and LLM calls for business logic translation.

```
┌──────────────────────────────────────────────────────────────────────────┐
│                      CONVERSION ENGINE (Port 8001)                        │
├──────────────────────────────────────────────────────────────────────────┤
│                                                                          │
│  ┌──────────────┐   ┌──────────────┐   ┌──────────────┐                │
│  │  Analysis     │   │  Conversion  │   │  Spring Boot │                │
│  │  Artifacts    │──►│  Pipeline    │──►│  Maven       │                │
│  │  (IR, Manifest│   │  (9 Phases + │   │  Project     │                │
│  │   Wave Plan)  │   │   5 Gates)   │   │  (Java 17)   │                │
│  └──────────────┘   └──────────────┘   └──────────────┘                │
│                                                                          │
│  ┌──────────────────────────────────────────────────────────────────┐   │
│  │                    Multi-Gate Quality Pipeline                     │   │
│  │  Phase 0    Phase 1-6    Gate B.2    Gate B.8    Gate C    Gate D │   │
│  │  IR Dedup → Generation → Reviewer → Post-LLM → Type   → Compile │   │
│  │                          Agent      Validation  Consist  + Heal  │   │
│  └──────────────────────────────────────────────────────────────────┘   │
└──────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Architecture Principles

- **Ground truth from IR**: IR.json is the authoritative source for all code generation decisions
- **Hybrid generation**: Templates for structural code (POMs, configs, DTOs) + LLM for business logic (services)
- **Multi-gate quality**: 5 validation gates ensure generated code compiles and is semantically correct
- **Self-learning**: Pattern library captures successful conversion patterns for reuse
- **Wave-aware batch processing**: Converts programs in dependency-ordered waves
- **Pluggable dialect architecture**: CICS, DB2, and other mainframe dialects handled via plugins

---

## 3. High-Level Component Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        API Layer (FastAPI)                        │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │ api/app.py — REST endpoints for conversion jobs,          │   │
│  │ health checks, wave conversion, learning status           │   │
│  └──────────────────────────────────────────────────────────┘   │
├─────────────────────────────────────────────────────────────────┤
│                     Orchestration Layer                           │
│  ┌──────────────────┐ ┌──────────────────┐ ┌────────────────┐  │
│  │ ConversionEngine │ │ BatchConversion  │ │ WavePlan       │  │
│  │ (generator.py)   │ │ Orchestrator     │ │ Consumer       │  │
│  │ 9-phase pipeline │ │ (parallel batch) │ │ (wave bridge)  │  │
│  └──────────────────┘ └──────────────────┘ └────────────────┘  │
├─────────────────────────────────────────────────────────────────┤
│                      Generators Layer                            │
│  ┌────────┐ ┌────────┐ ┌────────┐ ┌────────┐ ┌────────────┐  │
│  │ POM    │ │ Entity │ │ DTO    │ │Service │ │ Repository │  │
│  │ Gen    │ │ Gen    │ │ Gen    │ │ Gen    │ │ Gen        │  │
│  └────────┘ └────────┘ └────────┘ └────────┘ └────────────┘  │
│  ┌────────┐ ┌────────┐ ┌────────┐ ┌────────┐ ┌────────────┐  │
│  │ Config │ │Context │ │ Except │ │ Util   │ │ SQL        │  │
│  │ Gen    │ │ Gen    │ │ Gen    │ │ Gen    │ │ Analyzer   │  │
│  └────────┘ └────────┘ └────────┘ └────────┘ └────────────┘  │
├─────────────────────────────────────────────────────────────────┤
│                     Validation Gates                             │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────────────┐  │
│  │ Gate B.2 │ │ Gate B.8 │ │ Gate C   │ │ Gate D           │  │
│  │ Reviewer │ │ Post-LLM │ │ Type     │ │ Compilation +    │  │
│  │ Agent    │ │ Sanitize │ │ Consist. │ │ Healing          │  │
│  └──────────┘ └──────────┘ └──────────┘ └──────────────────┘  │
├─────────────────────────────────────────────────────────────────┤
│                        Core Layer                                │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────────────┐  │
│  │ Manifest │ │ LLM      │ │ File     │ │ Template         │  │
│  │ Loader   │ │ Client   │ │ Writer   │ │ Renderer         │  │
│  └──────────┘ └──────────┘ └──────────┘ └──────────────────┘  │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────────────┐  │
│  │ Type     │ │ Variable │ │ Pattern  │ │ Self-Learning    │  │
│  │ Mapper   │ │ Registry │ │ Library  │ │ Engine           │  │
│  └──────────┘ └──────────┘ └──────────┘ └──────────────────┘  │
├─────────────────────────────────────────────────────────────────┤
│                     Dialect Plugins                              │
│  ┌──────────┐ ┌──────────┐ ┌──────────────────────────────┐   │
│  │ CICS     │ │ DB2      │ │ DB2 SQL Extractor            │   │
│  │ Plugin   │ │ Plugin   │ │ (parsers/db2_sql_extractor)  │   │
│  └──────────┘ └──────────┘ └──────────────────────────────┘   │
├─────────────────────────────────────────────────────────────────┤
│                     Templates (Jinja2)                           │
│  ┌────────┐ ┌────────┐ ┌────────┐ ┌────────┐ ┌────────────┐  │
│  │ POM    │ │ Entity │ │ DTO    │ │Service │ │ Repository │  │
│  └────────┘ └────────┘ └────────┘ └────────┘ └────────────┘  │
│  ┌────────┐ ┌────────┐ ┌────────┐ ┌────────┐                  │
│  │ Config │ │ Except │ │ Util   │ │ Mapper │                  │
│  └────────┘ └────────┘ └────────┘ └────────┘                  │
└─────────────────────────────────────────────────────────────────┘
```

### 3.1 Cross-artifact enrichment (2026)

| Concern | Source | Module / behavior |
|--------|--------|-------------------|
| **IR semantic tags** | `shared/semantic_tags.py` | After IR load: `enrich_ir_fields_inplace`; EVR `apply_semantic_tags_from_ir` in `generate_services`. |
| **Stage 6.8 consolidation** | `analysis/unified/consolidation_rules.json` | `shared/consolidation_rules.apply_consolidation_rules_to_ir` after inference. |
| **Stage 6.9 duplicate logic** | `analysis/unified/shared_util_candidates.json` | Loaded; clusters logged (advisory — no auto Util codegen). |
| **Planning phase** | `generation.planning_phase` | Optional LLM: `planning/planning_phase.md` + JSON before service generation. |
| **Scaffold dry-run** | `run_conversion(..., dry_run_scaffold=True)` or `POST /scaffold-preview` | `java_scaffold_preview.json` only (FQNs + collisions). |

Gate B Deep Agent may surface **semantic tags** in type-mismatch prompts when the Enhanced Variable Registry exposes them.

---

## 4. Conversion Pipeline Overview

### 4.1 Nine-Phase Pipeline

```
Phase 0: IR Deduplication
    → Collapse duplicate IR fragments and shared copybooks

Phase 1: Maven Structure
    → Generate parent POM + module POMs (main, shared, util)

Phase 2: Exceptions + Utilities
    → Generate exception hierarchy + CobolMath utility

Phase 3: DTOs + Program Contexts
    → Generate ProgramContext DTOs from WORKING-STORAGE
    → Generate BMS DTOs for CICS screen fields
    → Generate shared copybook DTOs

Phase 4: Entities
    → Generate JPA entities from FILE SECTION records
    → Generate SQL entities from DB2 DDL

Phase 5: Services (LLM-powered)
    → Generate business logic services using LLM
    → Gate B.2: Reviewer Agent validation
    → Gate B.8: Guaranteed post-LLM sanitization

Phase 6: Repositories
    → Generate Spring Data JPA repositories
    → Generate SQL repositories from DB2 operations

Phase 7: Configuration
    → Generate application.yml, MainApplication.java
    → Generate JCL batch runners, CICS transaction controllers

Phase 8: Type Consistency (Gate C)
    → Convergence loop ensuring type alignment across all files

Phase 9: Compilation + Healing (Gate D)
    → Maven compile → error analysis → LLM-assisted healing → retry
    → Up to 20 iterations with circuit breaker
```

### 4.2 Wave-Based Batch Conversion

```
Wave Plan (from Analysis Engine)
    → WavePlanConsumer reads wave_plan.json
    → For each wave (dependency order):
        → Extract NOT_STARTED programs
        → BatchConversionOrchestrator converts in parallel
        → Update statuses in wave_plan.json (CONVERTED/FAILED)
    → Analysis Engine dashboard reflects progress
```

---

## 5. External Dependencies

| Dependency | Purpose |
|-----------|---------|
| OpenAI / Azure OpenAI / AWS Bedrock | LLM for business logic generation, healing, review |
| Maven | Compilation validation (Gate D) |
| Jinja2 | Template rendering for structural code |
| tree-sitter | Java AST parsing for sanitization |
| SQLite | Self-learning pattern library storage |
| filelock | Concurrent wave_plan.json access |
| FastAPI + Uvicorn | HTTP server |

---

## 6. Input/Output Summary

### Inputs
- `enriched_manifest.json` — Complete class structure blueprint
- `unified_architecture.json` — Module organization
- `IR.json` (per program) — Intermediate representation (ground truth)
- `program_summary.json` (per program) — Program summaries
- `wave_plan.json` — Dependency-ordered conversion waves
- `generation_config.yaml` — Generation settings

### Outputs
```
{project}_converted/
├── pom.xml                    # Parent POM
├── compilation.log            # Gate D build output
├── testing_report.json        # Test results
├── main-module/               # Business logic
├── shared-module/             # Entities, DTOs, exceptions
└── util-module/               # CobolMath, utilities
```

---

## 7. API Surface Summary

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/` | GET | Engine info |
| `/health` | GET | Health check |
| `/convert` | POST | Convert single program (async job) |
| `/jobs/{job_id}` | GET | Get job status |
| `/jobs` | GET | List all jobs |
| `/jobs/{job_id}/download` | GET | Download converted output |
| `/analyze-artifacts` | POST | Analyze artifact structure |
| `/convert-wave` | POST | Convert single wave |
| `/convert-all-waves` | POST | Convert all waves sequentially |
| `/wave-plan-info` | GET | Get wave plan metadata |
| `/conversion-structure/{job_id}` | GET | Get generated file structure |
| `/learning/status` | GET | Self-learning pattern stats |
| `/learning/maintenance` | POST | Run pattern library maintenance |
| `/learning/extract-patterns` | POST | Extract patterns from history |
| `/dialects` | GET | List available dialect plugins |

---

## 8. Configuration

- `config/generation_config.yaml` — Project settings, package naming, patterns, generation phases
- `config/schema_versions.py` — Artifact schema version constants
- `config/type_mappings.json` — COBOL PIC → Java type mappings
- `.env` — API keys (OPENAI_API_KEY)
