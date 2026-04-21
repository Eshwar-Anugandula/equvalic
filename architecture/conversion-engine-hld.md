# Conversion Engine HLD (High-Level Design)

This is a plain Markdown HLD document for the COBOL Conversion Engine (FastAPI, port `8001`). It consumes the Analysis Engine's artifacts from the shared filesystem and generates a complete, compilable Java 17 + Spring Boot 3.x multi-module Maven project via a gate-based quality pipeline.

## 0) Entry point, runtime start, and deployment shape

**Entry point:** `code-converter-cobol-java/backend_conversion_engine/api/app.py`

The FastAPI `app` object is defined in `api/app.py` and served by Uvicorn.

```bash
pip install -r code-converter-cobol-java/backend_conversion_engine/requirements.txt
cd code-converter-cobol-java/backend_conversion_engine
uvicorn api.app:app --reload --port 8001
```

### 0.1 Startup flow (ASCII)

```text
Developer shell (repo root)
        |
        +--> pip install -r .../requirements.txt
        |
        +--> cd code-converter-cobol-java/backend_conversion_engine
        |
        +--> uvicorn api.app:app --reload --port 8001
                     |
                     v
            FastAPI app mounted (api.app:app)
                     |
                     +--> HTTP server on localhost:8001
                     +--> reload watcher for code changes
```

### 0.2 Bootstrap sequence (what `api/app.py` does at import time)

```text
api/app.py (module load)
  │
  ├─ 1. Workspace-level shared/ module loader (importlib)
  │     Pre-loads: platform_config, file_lock, path_resolver,
  │     artifact_validator, sql_table_inference, semantic_tags,
  │     java_scaffold_preview, consolidation_rules
  │
  ├─ 2. Initialize centralized logging system (setup_logging)
  │     - File: DEBUG level, 50 MB rotation, 30-day retention
  │     - Console: INFO level
  │     - LLM call logging + pipeline flow logging enabled
  │     - Logs dir: backend_conversion_engine/logs/
  │
  ├─ 3. Import core modules (runner, artifacts_preparer)
  │
  ├─ 4. Load PlatformConfig (shared/platform_config)
  │
  ├─ 5. Validate platform_config.json against JSON schema
  │
  ├─ 6. Read CONVERSION_ENGINE_PORT from platform config (default: 8001)
  │
  ├─ 7. Create FastAPI app (title="COBOL Conversion API")
  │
  ├─ 8. Mount frontend static files (if frontend/ dir exists)
  │
  ├─ 9. Load persistent job registry from jobs_registry.json
  │     (marks interrupted jobs from previous runs)
  │
  └─ 10. Clean stale temp directories + register atexit cleanup
```

### 0.3 Runtime interaction with Analysis Engine (ASCII)

```text
Frontend / User
     |
     v
Analysis Engine :8000
     |
     | (optional proxy/orchestration call)
     v
Conversion Engine :8001
     |
     +--> reads analysis artifacts from shared project disk
     +--> generates Java project outputs
```

### 0.4 Single-worker constraint

SSE `_event_queues` and the in-memory batch job registry (`_batch_jobs`) are Python dicts not shared across processes. The API layer must not be deployed with more than one Uvicorn worker until these are migrated to a shared external store (e.g. Redis pub/sub).

---

## 1) System HLD Diagram (ASCII)

```text
┌──────────────────────────────┐
│ Frontend Dashboard / UI      │
│ - Conversion Status (tabbed) │
│   Overview | Conv Report |   │
│   Gate Details | Planning |  │
│   Raw JSON                   │
└───────────────┬──────────────┘
                │ API requests (project conversion / wave actions / artifacts)
                ▼
┌──────────────────────────────┐
│ Analysis Engine API Layer    │
│ (Port 8000)                   │
│ - /conversion-status          │
│ - /conversion-artifacts (NEW) │
│ - /conversion-health-card     │
│ - /retry-program (NEW)        │
│ - /wave-plan/*                │
└───────────────┬──────────────┘
                │ proxied conversion calls
                ▼
┌──────────────────────────────┐
│ Conversion Engine API Layer  │
│ (Port 8001)                   │
│ - /convert /convert-all      │
│ - /wave-plan-info             │
│ - /health /learning/status   │
└───────────────┬──────────────┘
                │
                ▼
┌──────────────────────────────────────────────────────────┐
│ Orchestration Layer                                      │
│ - ConversionEngine (pipeline)                             │
│ - BatchConversionOrchestrator (parallel workers)         │
│ - WavePlanConsumer (dependency-ordered waves)           │
└───────────────┬──────────────────────────────────────────┘
                │
                │ reads/writes (shared mutable file)
                ▼
┌──────────────────────────────┐
│ Wave Plan Coordination         │
│ - `wave_plan.json`            │
│ - file-lock + backoff         │
└───────────────┬──────────────┘
                │
                ▼
┌──────────────────────────────────────────────────────────┐
│ Artifact Loading / Contracts                              │
│ - Per program: `analysis/analysis/batch_<PROGRAM>/…`     │
│   `IR.json`, `program_summary.json`, graphs / AST          │
│ - Unified blueprint: `analysis/unified/`                 │
│   `generation_manifest.json`, `enriched_manifest.json`,   │
│   `unified_architecture.json`, `blueprint.json`, …       │
│ - `wave_plan.json` (mutable, lock)                       │
│ - `generation_config.yaml` (gates, LLM, group_id, …)     │
└───────────────┬──────────────────────────────────────────┘
                │
                ▼
┌──────────────────────────────────────────────────────────┐
│ Conversion Pipeline (Gate A -> Gate B -> Gate C -> Gate D)│
│ Phase 0..9 (deterministic structure + LLM services)     │
│ - Gate A: deterministic templates                          │
│ - Gate B: seed + LLM + reviewer + sanitizers            │
│ - Gate C: type consistency repair (structural passes)  │
│ - Gate D: error collapsing + dependency-aware healing   │
│           + deterministic healers + LLM healing         │
│           + compile stabilization + auto-rollback       │
│ - Gate E: minimal Spring tests + `mvn test` (optional)   │
└───────────────┬──────────────────────────────────────────┘
                │ produces Java
                ▼
┌──────────────────────────────────────────────────────────┐
│ Output (per project / wave repo)                          │
│ Parent `pom.xml` + module POMs                            │
│ Topology (see §2):                                        │
│ - Classic: `shared-module`, `util-module`, `main-module` │
│ - Consolidated single-repo: `{PROGRAM}-module` per COBOL  │
│   + `shared-module`; IR `called_programs` → Maven deps    │
│ Logs: `compilation.log`, `testing_report.json` (Gate E)  │
│ Reports: `conversion_report.json`, `gate_d_feedback.json`│
│          `semantic_equivalence_report.json`               │
│          `planning/planning_phase.json`                   │
│ Pointer: `conversion_output_pointer.json` (§12.4)       │
└──────────────────────────────────────────────────────────┘
```

---

## 2) Directory layout (under `backend_conversion_engine/`)

```text
backend_conversion_engine/
├── api/
│   ├── __init__.py
│   └── app.py                       # Entry point — FastAPI app, all endpoints, job registry
├── config/
│   ├── generation_config.yaml       # Gates, LLM, group_id, templates, quality gates
│   └── type_mappings.json           # COBOL PIC → Java type map
├── core/                            # Pipeline engine + gate implementations
│   ├── runner.py                    # run_conversion() + run_wave_conversion() — pipeline entry points
│   ├── shared_module_generator.py   # Phase A: shared-module generation with ALL programs' IRs
│   ├── generator.py                 # ConversionEngine — orchestrates gates A–E (Phase B in wave mode)
│   ├── gate_0_ir_validator.py       # IR validation before pipeline (PIC, SQL, CALL targets)
│   ├── syntax_validity_gate.py      # Layer 2: post-assembly tree-sitter / lexer syntax gate
│   ├── phase4_entity_validation.py  # Entity type vs SQL cross-check, SQL/FILE dedup, repo param validation
│   ├── gate_a_bridge.py             # Gate A: deterministic template bridge
│   ├── gate_a_spring_audit.py       # Gate A: Spring annotation audit
│   ├── gate_b_deep_agent.py         # Gate B: LLM deep agent
│   ├── gate_b_prompt_enrichment.py  # Gate B: prompt enrichment
│   ├── gate_b_cobolmath_arity_fix.py
│   ├── gate_b_spec_checker_agent.py
│   ├── gate_b_error_normalization.py
│   ├── gate_c/                      # Gate C: type consistency engine
│   │   ├── engine.py                # Main Gate C orchestrator
│   │   ├── type_fixers.py           # Type repair passes
│   │   ├── structural_fixers.py     # Structural repair
│   │   ├── cics_fixers.py           # CICS-specific fixes
│   │   ├── db2_fixers.py            # DB2-specific fixes
│   │   ├── ir_java_type_truth.py    # IR-based type truth
│   │   ├── ir_truth_entity_fixer.py
│   │   ├── cross_service_audit.py
│   │   ├── fast_javac_compiler.py   # In-process javac for quick checks
│   │   └── convergence.py           # Convergence detection
│   ├── gate_d_path.py               # Gate D: semantic healing path
│   ├── gate_d_deep_agent.py         # Gate D: LLM healing agent
│   ├── gate_d_budget.py             # Gate D: LLM budget governor
│   ├── gate_d_llm_governor.py
│   ├── gate_d_feedback.py
│   ├── gate_d_integration.py
│   ├── gate_d_evr_merge.py
│   ├── gate_e_assertion_builder.py  # Gate E: test assertion + behavioral hints from summary
│   ├── wave_plan_consumer.py        # Wave-based conversion orchestrator
│   ├── batch_conversion_orchestrator.py  # Parallel batch conversion
│   ├── consolidated_architecture.py # Consolidated Maven module builder
│   ├── manifest_loader.py           # Manifest ingestion
│   ├── manifest_topology.py         # Topology resolution (classic vs consolidated)
│   ├── artifacts_preparer.py        # Artifact root normalization
│   ├── llm_client.py                # LLM API client + retries
│   ├── template_renderer.py         # Jinja2 template rendering
│   ├── compilation_manager.py       # Maven compilation orchestration
│   ├── maven_compilation_tester.py  # Maven test runner
│   ├── docker_maven.py              # Docker-based Maven execution
│   ├── quality_gates.py             # Quality gate policy + strict mode
│   ├── architecture_lint.py         # Post-gen scanBasePackages audit
│   ├── callee_reference_sanitizer.py # Inter-program CALL repair
│   ├── sanitizers/                  # Post-LLM sanitizers
│   │   └── java_ast_sanitizer.py
│   ├── dialect/                     # Dialect plugin system
│   │   ├── registry.py              # Plugin registry
│   │   ├── plugin.py                # Base plugin interface
│   │   ├── cics_plugin.py
│   │   ├── db2_plugin.py
│   │   ├── ims_plugin.py
│   │   └── jcl_plugin.py
│   ├── self_learning/               # Self-learning system
│   │   ├── integration.py           # System entry point
│   │   ├── data_collector.py
│   │   ├── pattern_extractor.py
│   │   ├── pattern_matcher.py
│   │   ├── pattern_library.py
│   │   ├── adaptive_converter.py
│   │   ├── reinforcement.py
│   │   └── learning_metrics.py
│   ├── planning_phase_agent.py      # Optional pre-gen planning (LLM)
│   ├── deterministic_seed_generator.py  # Seed snippets for Gate B
│   ├── intra_run_learning_cache.py  # Ephemeral intra-run failure cache for Gate B prompts
│   ├── data_flow_tracer.py          # COBOL→Java data flow path validation
│   ├── maven_module_dependency_validator.py  # Inter-module POM dependency validation + auto-fix
│   ├── dependency_resolver.py       # Dependency-aware healing: POM dep check, pkg→module map, type sigs (§26)
│   ├── error_collapser.py           # Error root cause collapsing: group cascading errors by root symbol (§25)
│   ├── snapshot_manager.py          # Disk-based snapshot/rollback for retry (§19)
│   ├── two_phase_generator.py       # Generate → verify → correct
│   ├── reviewer_agent_integration.py
│   ├── business_logic_validator.py / business_logic_detector.py
│   ├── confidence_scorer.py / complexity_tier_classifier.py
│   ├── type_mapper.py / type_mapper_enhanced.py / type_contract.py
│   ├── type_consistency_engine.py / automatic_type_consistency_engine.py
│   ├── variable_registry.py / enhanced_variable_registry.py
│   ├── ir_model_v2.py / java_ir_models.py / java_ir_builder.py
│   ├── ir_deduplication.py / ir_paragraph_fidelity.py
│   ├── java_ast_service.py / java_syntax_validator.py
│   ├── java_structural_repair.py / java_structural_validation.py
│   ├── jpa_spring_data_integration.py
│   ├── cics_code_generator.py / transactional_code_generator.py
│   ├── redefines_code_generator.py
│   ├── exception_mapping.py / failure_taxonomy.py
│   ├── pipeline_context.py / runtime_policy.py
│   ├── semantic_equivalence_validator.py / semantic_validator.py
│   ├── post_compilation_healing_module.py / post_generation_type_consistency.py
│   ├── pre_gate_d_contract_check.py
│   ├── file_writer.py / file_compiler.py  # File I/O + written-class registry lookup
│   └── ...
├── generators/                      # Java file generators (Gate A templates)
│   ├── service_generator.py         # Service class + paragraph→LLM flow
│   ├── entity_generator.py          # JPA entity generation
│   ├── dto_generator.py             # DTO / ProgramContext generation
│   ├── repository_generator.py      # Spring Data repository generation
│   ├── pom_generator.py             # Maven POM generation
│   ├── config_generator.py          # Spring config classes
│   ├── context_generator.py         # Application context
│   ├── exception_generator.py       # Exception classes
│   ├── rowmapper_generator.py       # JDBC RowMapper
│   ├── util_generator.py            # Utility classes (CobolMath, etc.)
│   └── sql_analyzer.py              # SQL analysis for repository gen
├── reviewer_agent/                  # Gate B reviewer agent subsystem
│   ├── core/                        # Review logic
│   ├── error/                       # Error classification
│   ├── feedback/                    # Feedback loops
│   ├── models/                      # Data models
│   ├── performance/                 # Performance tracking
│   ├── pipeline/                    # Review pipeline
│   └── validation/                  # Validation rules
├── templates/                       # Jinja2 templates (Gate A)
│   ├── config/                      # Spring config templates
│   ├── dto/                         # DTO templates
│   ├── entity/                      # Entity templates
│   ├── exception/                   # Exception templates
│   ├── mapper/                      # Mapper templates
│   ├── pom/                         # POM templates
│   ├── repository/                  # Repository templates
│   ├── service/                     # Service templates
│   └── util/                        # Utility templates
├── parsers/
│   └── db2_sql_extractor.py         # DB2 SQL extraction
├── utils/
│   ├── logging_config.py            # Centralized logging (FlowTracker, LLM logging)
│   ├── prompt_builder.py            # LLM prompt assembly (system + user messages)
│   ├── config_loader.py             # generation_config.yaml loader
│   ├── naming_utils.py              # Java naming conventions
│   ├── path_utils.py                # Path resolution
│   ├── type_mapper.py               # Type mapping utilities
│   ├── program_field_contract.py    # Field contract validation
│   └── stage_execution.py           # Stage execution helpers
├── modules/
│   └── testing/                     # Testing module (placeholder)
├── scripts/                         # Utility scripts
│   ├── ingest_artifacts.py
│   ├── check_bms_ir_field_alignment.py
│   ├── quick_fix_generated_code.py
│   └── fix_mainapp_imports.sh
├── tests/                           # Unit + integration tests
├── logs/                            # Runtime logs (rotated)
│   ├── conversion_*.log             # Main conversion logs
│   ├── llm_calls_*.log              # LLM request/response logs
│   ├── flow_*.log                   # Pipeline flow tracking
│   ├── debug_*.log                  # Verbose debug logs
│   └── llm_calls.jsonl              # Structured LLM call logs
├── output/                          # Generated Java project output
├── jobs_registry.json               # Persistent job state (survives restarts)
├── requirements.txt
├── Dockerfile
└── .env
```

---

## 3) API surface (route map)

All endpoints are defined in `api/app.py`. There is no router decomposition — the single module defines all routes.

### 3.1 Core conversion endpoints

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/convert` | Start async conversion job (accepts artifacts_dir, zip upload, or folder upload) |
| GET | `/convert/{job_id}` | Get job status/details |
| GET | `/convert` | List all job IDs |
| GET | `/download/{job_id}` | Download completed output as ZIP |
| GET | `/convert/{job_id}/structure` | Get converted Java project structure (modules, packages, classes) |
| GET | `/convert/{job_id}/conversion-health-card` | Conversion Health Card — developer-facing diagnostics (per-gate status, per-program outcomes, actionable insights) |
| POST | `/scaffold-preview` | Dry-run Java scaffolding: planned FQNs + collision report, no sources |
| POST | `/analyze-artifacts` | Analyze uploaded artifacts (detect IR files, manifests, programs) |

### 3.2 Wave plan endpoints

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/batch/wave/convert` | Convert a specific wave (single wave_id) |
| POST | `/batch/wave/convert-all` | Convert all waves sequentially (dependency-ordered) |
| GET | `/batch/wave/plan` | Read wave plan summary (waves, program counts, statuses) |
| POST | `/retry-program` | Per-program retry with gate-aware strategy (§15) |

### 3.3 Batch conversion endpoints

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/batch/convert` | Start async batch conversion job (repo_path, max_workers) |
| GET | `/batch/{job_id}/status` | Poll batch job status (progress counters) |
| POST | `/batch/{job_id}/cancel` | Cancel a running batch job |

### 3.4 Self-learning system endpoints

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/learning/status` | Get self-learning system status and metrics |
| POST | `/learning/maintenance` | Run maintenance (prune, decay, snapshot) |
| POST | `/learning/extract-patterns` | Extract new patterns from conversion history |

### 3.5 Infrastructure endpoints

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/` | Serve frontend index.html |
| GET | `/health` | Health check |
| GET | `/dialects` | List registered dialect plugins and capabilities |
| GET | `/api/v1/events/{project_id}` | SSE stream for real-time progress events |

### 3.6 Job lifecycle

```text
POST /convert (or /batch/wave/convert, /batch/convert)
```

### 3.6a Analysis Engine proxy endpoints (Port 8000)

These endpoints are defined in the Analysis Engine router (`cobol_conversion_modular.py`) and proxy or aggregate data from the Conversion Engine:

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/{project_id}/conversion-status` | Dashboard overview (input/output counts, file status, health card) |
| GET | `/{project_id}/conversion-artifacts` | All conversion JSON artifacts for tabbed detail view (§12) |
| GET | `/{project_id}/conversion-health-card` | Health card (proxied, with output dir resolution fix §12.6) |
| POST | `/{project_id}/retry-program` | Per-program retry with gate-aware strategy (§15) |
| POST | `/{project_id}/wave-plan/convert-all` | Proxy to conversion engine convert-all + enrichment + pointer file |

### 3.7 Job lifecycle

```text
POST /convert (or /batch/wave/convert, /batch/convert)
          |
          v
    job_id returned, status="queued"
          |
          v
    background task: status="running"
          |
          +--> success: status="completed", download_url available
          |
          +--> failure: status="failed", error message
          |
          +--> server restart: status="interrupted"
```

Jobs are persisted to `jobs_registry.json` so status survives server restarts. Previously-running jobs are marked `interrupted` on reload.

---

## 4) Artifact-Based Contract (Inputs and Outputs)

Authoritative analysis-side detail: **`architecture/analysis-engine-hld.md`** §10 (per-program artifacts, `analysis/unified/`, wave handoff, Maven/package naming).

### Inputs (from Analysis Engine)

**Per program** (under `analysis/analysis/batch_<PROGRAM>/`):

- `IR.json`: ground truth for codegen; **`metadata.called_programs`** drives **inter-module Maven dependencies** in consolidated mode (callee program → `{Callee}-module` **artifactId**, same casing as wave/program keys).
- `program_summary.json` / `.md`: business context for LLM passes.

**Unified blueprint** (`analysis/unified/`):

- `enriched_manifest.json`: authoritative manifest for conversion. Optional root field **`conversion_contract.maven_topology`**: `"classic"` | `"consolidated"`.
- `generation_manifest.json`: per-class plan produced by analysis; **not read by the conversion engine**.
- `unified_architecture.json`: summary modules and `base_package`.
- **`consolidation_rules.json`** (optional, Analysis Stage **6.8**): cross-program emergent PIC / 88 patterns; conversion applies **`semantic_tag_overrides`** to IR `data_model` fields.
- **`shared_util_candidates.json`** (optional, Analysis Stage **6.9**): duplicate procedure clusters — **advisory only**.

**Scheduling and local config**

- `wave_plan.json`: dependency-ordered waves; entries include `requires_ir`, `conversion_mode`, `execution_env`.
- `generation_config.yaml`: gates, LLM, **`project.group_id`**, templates.

### Output topologies (Conversion Engine)

| Mode | Module layout | Typical use |
|------|----------------|-------------|
| **Classic** | `shared-module`, `util-module`, `main-module` | Aligns with analysis `unified_architecture` when not using per-program dirs. |
| **Consolidated single-repo** | `shared-module` + one `{PROGRAM}-module` per convertible COBOL program | Wave/batch output under a single reactor; `consolidated_architecture.build_consolidated_architecture()` builds module list and deps from **IR callees ∩ scope**. |

### Output artifacts (files)

- Parent and child `pom.xml` (Java 17, Spring Boot 3.x).
- `src/main/java` / `src/test/java` per module; `compilation.log` after Gate D.
- `semantic_equivalence_report.json` — per-program IR coverage analysis (post-Gate D).
- `testing_report.json` when Gate E runs.
- `conversion_report.json` — full pipeline report with per-program outcomes, gate traces, compilation status.

### 4.1 Artifact ingestion and output write path (ASCII)

```text
analysis/analysis/batch_<PROGRAM>/*
analysis/unified/*
wave_plan.json
generation_config.yaml
         |
         v
[Artifact loaders + validators]
         |
         v
[Conversion pipeline (A->E)]
         |
         +--> Java modules + pom.xml
         +--> compilation.log
         +--> testing_report.json (if Gate E enabled)
```

### 4.2 Planning phase, scaffold dry-run, and cross-program rules

| Feature | Config / entry | Behavior |
|--------|----------------|----------|
| **Planning phase** | `generation.planning_phase` in `generation_config.yaml` | Before `generate_services()`, optional LLM writes `planning/planning_phase.md` + JSON appendix. |
| **Java scaffold dry-run** | `run_conversion(..., dry_run_scaffold=True)` or `POST /scaffold-preview` | Writes `java_scaffold_preview.json` only; planned FQNs + collisions; no Java sources. |
| **IR semantic tags** | `shared/semantic_tags.py` + EVR | Inferred tags on load; merged with manifest; Gate B prompts may show tags. |
| **Consolidation (6.8)** | `consolidation_rules.json` | Additional tag merges from repo-wide PIC statistics. |

### Cross-document matrix

| Concern | Analysis Engine (source) | Conversion Engine (consumer) |
|--------|---------------------------|------------------------------|
| COBOL types / IR | IREnricher, `IR.json` | Gates B–D, templates |
| Class placement / packages | `generation_manifest`, `unified_architecture` | Partially used; must converge with `group_id` + topology |
| Maven module graph | Implied by programs + IR callees | `build_consolidated_architecture` + POM generator |
| Wave eligibility | `wave_plan.json` + `requires_ir` / `conversion_mode` | `WavePlanConsumer`, `runner` IR scope |
| Spring scan / JPA roots | Class `package` rows in `enriched_manifest.json` | `derive_scan_base_packages` / `derive_jpa_scan_packages` → `MainApplication` template |
| Post-gen drift (scan vs `@Service`) | — | `architecture_lint` (`generation.quality_gates.architecture_lint`); strict mode fails the run |

---

## 5) Quality Gates, architecture lint, trust model (Gate A–E)

The Conversion Engine is designed as defense-in-depth:

1. **Gate A (Deterministic Template Generation)**
   - Uses Jinja2 templates for structural code (POMs, module scaffolding, DTO/entity/repository/config skeletons).
   - No LLM involvement at this gate.
   - Templates in `templates/` (config, dto, entity, exception, mapper, pom, repository, service, util).
   - Generators in `generators/` (service, entity, dto, repository, pom, config, context, exception, rowmapper, util, sql_analyzer).
   - **Phase 1 — Maven dependency validation:** `_run_gate_a_phase1_dependency_resolve()` runs `mvn dependency:resolve` immediately after POM generation. Catches bad groupId / missing parent / version typos before they surface as cryptic classpath errors in Gate D. Configurable via `generation.gate_a.phase1_dependency_resolve` with optional `fail_on_error`.
   - **Phase 2 — Utility class registry:** `gate_a_utility_class_names` list is populated as each utility/exception is generated (CobolMath, BusinessException, CICS exceptions, taxonomy classes). Fed to Gate B.1 prompts so the LLM knows which utility classes actually exist.
   - **Phase 3 — Shared copybook DTO deduplication:** `SharedCopybookDetector` detects copybooks referenced by multiple programs, annotates IR fields with `is_shared_copybook`, and the blueprint planner routes shared copybook entities into `shared_entities` (one canonical DTO, not duplicated per-program).
   - **Phase 3 — BMS DTO cross-validation:** `_cross_validate_bms_fields()` extracts host variable names from SEND MAP / RECEIVE MAP statements in the IR and compares them against BMS DTO fields. Missing fields are auto-added to the DTO and warnings are logged, preventing runtime gaps in REST controllers.
   - **Phase 4 — Entity field type vs SQL usage cross-check:** `phase4_entity_validation.cross_check_entity_types_against_sql()` scans SQL statements for numeric contexts (aggregates, arithmetic comparisons) and upgrades entity fields from `String` to `BigDecimal` when SQL usage implies numeric. Catches type mismatches at generation time instead of Gate D.
   - **Phase 4 — SQL/FILE SECTION entity deduplication:** `phase4_entity_validation.deduplicate_sql_vs_file_entities()` merges SQL entities into FILE SECTION entities when they map to the same table, adding any missing columns from the SQL entity.
   - **Phase 4.5 — PIC-derived blueprint fallback:** When EVR mapping is missing, the blueprint planner now uses `TypeMapper.map_field_type()` to derive Java types from PIC clauses instead of defaulting to `String`. A `PIC S9(9)V99` correctly becomes `BigDecimal`.
   - **Phase 6 — Repository parameter type validation:** `phase4_entity_validation.validate_repository_param_types()` checks custom query method parameter types against entity field types and auto-fixes mismatches after repository generation.
   - **Phase 7 — Component scan coverage audit:** `gate_a_spring_audit.py` walks all generated Java files, checks `@Service`/`@Repository`/`@Component` packages against `scanBasePackages` roots, and logs warnings for uncovered packages.
   - **Phase 7 — Controller DTO name lookup:** Controller generation resolves DTO/context class names from `FileWriter.find_written_class()` (the writer's file registry) instead of reconstructing from naming conventions, preventing stale references when DTOs are renamed or deduplicated in earlier phases.
   - **Phase 7.5 — Maven inter-module dependency validation:** `maven_module_dependency_validator.validate_maven_module_dependencies()` runs after all code is generated and before Gate C. Validates: (a) parent POM `<modules>` list matches actual directories on disk, (b) child POM `<dependency>` entries referencing sibling modules point to modules that actually exist in the reactor, (c) Java import statements across modules are backed by POM dependencies (module A imports class from module B → A's POM must depend on B), (d) no circular module dependencies exist. Auto-fixes missing `<dependency>` entries when `fix_missing_deps` is true (default). Configurable via `generation.maven_validation.enabled`.

2. **Gate B (Logic Generation: Seed + LLM + Reviewer + Sanitizers)**
   - Injects deterministic seed/reference implementations before LLM generation. The `DeterministicSeedGenerator` covers 6 COBOL pattern families:
     - CICS commands (READ/WRITE/REWRITE/DELETE/STARTBR/READNEXT via file→repository resolution)
     - COMPUTE statements (AST-traversal → `CobolMath` call chains with `setScale`/`RoundingMode`)
     - MOVE chains → `ctx.setTarget(ctx.getSource())` setter/getter pairs
     - EVALUATE/WHEN → `switch/case` with string/numeric literal handling
     - PERFORM VARYING → `for` loop with BigDecimal counter, FROM/BY/UNTIL
     - File I/O (READ/WRITE/REWRITE) → `repository.findById()` / `repository.save()` via blueprint file→repository index
   - Each seeded pattern is one fewer LLM hallucination opportunity. Seed coverage is tracked via `SeedTelemetry` (complete/partial/none per paragraph).
   - Runs a Reviewer Agent (`reviewer_agent/`) to validate intent and correct errors in bounded correction loops.
   - Applies post-LLM sanitization steps (syntax/duplication/arities and guaranteed critical sanitizers).
   - Key modules: `gate_b_deep_agent.py`, `gate_b_prompt_enrichment.py`, `gate_b_cobolmath_arity_fix.py`, `gate_b_spec_checker_agent.py`, `deterministic_seed_generator.py`.
   - **B.1 — Entity field types in LLM prompts:** `build_entity_field_catalog()` flattens FILE SECTION + SQL entity field metadata (name, java_name, java_type) and passes it to the LLM prompt. The LLM sees ground-truth entity types instead of guessing.
   - **B.1 — Callee service method signatures:** `build_callee_service_signatures()` maps injected service dependencies to blueprint method signatures (name, return_type, parameters) and passes them to the LLM prompt. Callers see exact callee APIs before generation.
   - **B.2 — Service stub generation for phantom error elimination:** `_ensure_service_stubs_for_gate_b()` writes minimal compilable stub `.java` files for all blueprint service classes before Gate B.2's javac loop runs. This eliminates phantom "cannot find symbol" errors for services that haven't been generated yet.
   - **B.3 — Regex sanitization logging:** Both `_apply_method_naming_enforcement` and `_apply_alter_handling` log at WARNING with class name and full traceback when they fail (not silent).
   - **B.7 → B.8 pipeline:** B.7 (`apply_cobolmath_arity_fixes`) flags CobolMath arity mismatches into a warnings list. B.8 (`guaranteed_post_llm_validation.py`) includes `_fix_intra_class_method_calls` which handles method arity fixes.
   - **B.8 — Fix detail persistence:** `GateB8Result` includes `fix_details` (per-sanitizer: sanitizer name, lines_before, lines_after, lines_delta). Persisted into `gate_b_trace["b8"]["fix_details"]` in the conversion report for systematic LLM prompt improvement analysis.
   - **B.9 — ProgramContext API contract injection (anti-hallucination):** The LLM prompt now includes the COMPLETE ProgramContext field list (no field cap) as an authoritative contract section titled "PROGRAMCONTEXT API CONTRACT". For each field, the prompt shows: COBOL name, Java field name, Java type, and the exact getter/setter signature. This eliminates the primary root cause of "cannot find symbol" compilation errors where the LLM invents methods that don't exist on the DTO. Key design decisions:
     - **No field cap:** Previously capped at 20 fields, which caused the LLM to guess names for overflow fields. Now ALL fields from `program_field_contract.build_program_context_fields()` are listed.
     - **Dynamic forbidden-method generation:** For EOF/flag fields (detected by keywords like `EOF`, `STOP`, `CONTINUE`, `FLAG` in the COBOL name), the prompt auto-generates explicit warnings like `❌ ctx.isWsEofFlag() → DOES NOT EXIST! Use: "Y".equals(ctx.getWsEofFlag())`.
     - **Record-level accessor warnings:** Explicit prohibition of `ctx.getOrderRecord()`, `ctx.setValidOrderRecord()` etc. — COBOL records are flattened into individual fields on the context.
     - **File gateway/handle warnings:** Explicit prohibition of `orderFileGateway`, `xxxFileReader`, `xxxFileWriter`, `ctx.openXxxForInput()` — COBOL files are converted to Spring JPA repositories.
     - **Phantom service field warnings:** Explicit prohibition of `ordvalWorkingStorageRepository` — working storage IS the ProgramContext, not a repository.
     - Implementation: `prompt_builder._build_variable_mapping()` in `utils/prompt_builder.py`.
   - **B.10 — Post-LLM context method hallucination fixer:** `_fix_context_method_hallucinations()` in `service_generator.py` runs as part of `_post_process_llm_code()` after every LLM generation. It builds the set of legitimate getter/setter names from the variable mapping and applies 9 fix passes:
     1. `ctx.isXxx()` boolean helpers → replaced with flag field comparison via fuzzy matching against the variable mapping (e.g. `ctx.isEndOfFile()` → `"Y".equals(ctx.getWsEofFlag())`)
     2. File gateway/handle references (`xxxFileGateway`, `xxxFileReader`) → replaced with TODO comments
     3. `ctx.openXxxForInput/Output()`, `ctx.setXxxFileReader/Writer()` → replaced with TODO comments
     4. Getter called with arguments → swapped to setter (`ctx.getField(value)` → `ctx.setField(value)`)
     5. Setter used as value → swapped to getter (`= ctx.setField()` → `= ctx.getField()`)
     6. Hallucinated method names → fuzzy-matched to closest legitimate name using bigram similarity scoring (0.4 threshold) plus suffix/prefix containment
     7. Date/time expression routing → `ctx.setCurrentDate()`/`ctx.setCurrentTime()`
     8. `BigDecimal.zero` → `BigDecimal.ZERO`
     9. Strict contract enforcement: any remaining `ctx.getXxx()`/`setXxx()` not in the legitimate set is logged as a WARNING for Gate D visibility
   - **Layer 2 — Post-assembly syntax validity gate:** `syntax_validity_gate.validate_and_repair()` runs on the fully assembled Java class file AFTER template rendering and BEFORE writing to disk. This is the critical layer between per-method sanitizers (Layer 1 / Gate B.8) and compilation (Layer 3 / Gate D). Two paths:
     - When tree-sitter is installed: parses the file, counts ERROR nodes, detects orphan methods outside the class body via AST node positions, rescues them back inside the class, re-parses to confirm repair.
     - When tree-sitter is unavailable: falls back to a lexer-aware structural repair (character-by-character state machine that correctly handles braces inside string literals, char literals, single-line comments, and block comments).
     - Both paths balance braces using lexer-aware counting.
     - Result recorded in `gate_b_trace["syntax_gate"]` with status (`pass`/`repaired`/`failed`), error counts before/after, repairs applied, and orphan lines rescued.
     - This layer catches the entire class of "template assembly broke the Java structure" bugs (e.g. methods concatenated onto comment lines, methods placed outside the class body, unbalanced braces) at the source instead of 4 phases later in Gate D.
   - **Gate D → Gate B feedback loop:** `gate_d_feedback.py` builds a feedback payload from Gate D results, persists it as `gate_d_feedback.json`, and the next conversion run loads it via `load_gate_d_feedback_prompt()` and injects it into Gate B.1 and B.2 prompts as "avoid these patterns" instructions.
   - **Intra-run learning cache:** `IntraRunLearningCache` (ephemeral, lives only for the current run) records which prompt approaches failed for specific IR statement-pattern fingerprints. When a later program has a similar paragraph (same statement-type sequence targeting the same field names), the cache provides correction hints injected into the LLM system prompt as "INTRA-RUN LEARNING" blocks. This prevents the same LLM mistake from repeating across programs in the same batch. Distinct from the cross-run `gate_d_feedback.json` mechanism.

3. **Gate C (Type Consistency)**
   - Applies deterministic repair passes and structural AST checks to converge on consistent Java types.
   - Implemented in `core/gate_c/` with specialized fixers: type, structural, CICS, DB2, IR truth, cross-service audit.
   - `fast_javac_compiler.py` provides in-process javac for quick compilation checks.
   - `convergence.py` detects when repair passes have stabilized.
   - **IR PIC-derived type truth:** `ir_java_type_truth.py` merges PIC-derived Java types from all program IRs. `ir_truth_entity_fixer.py` aligns entity field types before the first compile pass. When entity type and service type disagree, the PIC clause wins (source of truth).
   - **Cross-service method signature audit:** `cross_service_audit.py` builds a service API index (class → method → return type), then audits all cross-service calls. Detects both missing methods (method existence check) and return type mismatches (when a caller assigns the result to a variable of a different type than the callee returns).

4. **Gate D (Semantic Healing + Compile Stabilization)**
   - Uses compile-error aware healing to fix missing imports/classes/methods and type mismatches.
   - Re-attempts compilation under bounded limits, then proceeds when stabilized.
   - Key modules: `gate_d_path.py`, `gate_d_deep_agent.py`, `gate_d_budget.py`, `gate_d_llm_governor.py`, `gate_d_feedback.py`, `gate_d_integration.py`, `gate_d_evr_merge.py`.
   - `post_compilation_healing_module.py` and `semantic_logic_healing_llm.py` for post-compile LLM healing.
   - **Error root cause collapsing (§25.1):** `error_collapser.py` groups cascading compilation errors by root symbol before any fix attempt. Reduces LLM calls by 60-70% for cascading error patterns (e.g. 1 missing import → 12 "cannot find symbol" errors collapsed to 1 root cause).
   - **Dependency-aware healing (§26):** `dependency_resolver.py` wraps Maven validator functions to provide POM-dependency-aware import injection, package→module map resolution for ambiguous classes, and type signature extraction from dependent module sources. Integrated into `post_compilation_healing_module.py` with lazy initialization and per-pass cache reset.
   - **Two-phase compilation pipeline:** Phase 1 compiles individual Java files in wave-plan dependency order (leaf nodes first) via `DependencyOrderedCompilationManager` + `FileCompiler`. Every error the healer sees is file-scoped and real (no phantom dependency-ordering errors). Phase 2 runs `mvn compile` for integration validation.
   - **EVR merge conflict detection:** `gate_d_evr_merge.py` detects type conflicts when merging EVRs from multiple programs, logs each conflict with field name, programs, and types, and keeps the first-seen mapping.
   - **Gate D.5 auto-correct:** When `gate_d5.auto_correct` is enabled (default `True`) and a structural completeness FAIL verdict is returned, `checker.run_correction_loop()` feeds the defect list + original IR back to the LLM for targeted correction within the same pipeline run.
   - **Snapshot/rollback on regression:** During the repo-level compile healing loop, the engine snapshots all `.java` files whenever a new best error count is achieved. If the circuit breaker trips and the current state has more errors than the best-so-far, the engine rolls back to the best snapshot via `_restore_java_files()`. This prevents healing from leaving the code in a worse state than it found.

5. **Gate E (Testing / integration checks, when enabled)**
   - Generates `@SpringBootTest` classes for ALL service files in the project (not just the first one) and runs `mvn test` (local or Docker).
   - `gate_e_assertion_builder.py` builds test assertions aligned with post-healing code (terms are only emitted when they appear as substrings of public method names in the final Java file).
   - `testing_orchestrator.py` iterates all service files via `_generate_tests_for_services()`, generates a test class per service, then runs `_execute_maven_test()` once for the full project.
   - Produces `testing_report.json` for end-to-end quality signals.
   - **Behavioral assertion hints from program summary:** `extract_behavioral_assertions()` derives assertion hints from the program summary's business logic description — extracts "returns X" / "produces Y" patterns and status/flag checks, maps them to method names. The test template includes a `serviceBehaviorMatchesProgramSummary()` test method with commented assertion hints documenting expected business outcomes. Configurable via `generation.gate_e.behavioral_assertions` (default: true).
   - **Summary alignment test:** `servicePublicApiReflectsProgramSummaryTerms()` uses reflection to verify that program summary keywords appear in the service's public method names, catching cases where the LLM generated methods that don't match the COBOL program's described behavior.

6. **Semantic Equivalence Validation (post-Gate D, pre-Gate E)**
   - Runs after Gate D compilation healing succeeds, before Gate E testing.
   - `_run_semantic_equivalence_validation()` uses `SemanticEquivalenceValidator` to compare each program's IR paragraph statements against the generated service Java code.
   - **IR-aware statement type detection:** The validator reads the COBOL verb from `statement['stype']` (the analysis engine's canonical field), NOT `statement['type']` (which is an AST node classifier like `"perform_statement"`). Falls back to `type` only for legacy IR compatibility. Normalisation aliases handle IR naming quirks (e.g. `SQL` → `EXEC_SQL`, `GO` → `GO_TO`).
   - **IR-aware target matching:** For each statement type, the validator reads verb-specific payload from `statement['data']`:
     - PERFORM: `data['target']` (paragraph name) + `data['condition']` (UNTIL clause)
     - MOVE: `data['targets']` (list) + `data['source']`
     - READ/WRITE: `data['file']` / `data['record']`
     - SQL: `data['sql_type']` + `data['original_sql']`
     - OPEN/CLOSE: `data['files']` (list)
     - ADD/SUBTRACT/MULTIPLY/DIVIDE: `data['targets']` + `data['operands']`
     - IF: `data['condition']`
     - DISPLAY: `data['items']`
   - **Two-tier matching strategy:** (1) Static regex patterns from `STATEMENT_PATTERNS` dict match common Java idioms per verb type (e.g. `ctx.setXxx(` for MOVE, `repository.find*` for READ). (2) IR-aware matching uses the `data` payload to find specific targets in the Java code (e.g. PERFORM `3000-FINALIZE` → looks for `doFinalize` method call, MOVE to `WS-EOF-FLAG` → looks for `setWsEofFlag`).
   - **Paragraph-to-method name resolution:** `_paragraph_to_method_name()` strips numeric prefixes (e.g. `3000-FINALIZE` → `doFinalize`) and handles Java reserved word avoidance (`finalize` → `doFinalize`), matching the same logic used by `NamingUtils` in the service generator.
   - **Extended verb coverage:** The `StatementType` enum covers 30+ COBOL verbs including GOBACK, GO_TO, INITIALIZE, SEARCH, SORT, MERGE, START, RETURN, ALTER. Unknown verbs are logged at DEBUG level and fall through to `UNKNOWN` (non-fatal).
   - Per-program coverage report: matched/unmatched statements, missing operations, coverage percentage. Programs below 80% coverage are logged as warnings.
   - Writes `semantic_equivalence_report.json` to the output directory.
   - Result is included in `conversion_report.json` under the `semantic_equivalence` key (programs_validated, total_statements, total_matched, overall_coverage_pct, per-program details).
   - Configurable via `generation.semantic_validation.enabled` (default: true).
   - This is the primary mechanism for catching semantic drift — code that compiles and passes type checks but doesn't actually implement the COBOL program's logic.
   - **Data flow tracing:** After statement-level validation, `data_flow_tracer.validate_data_flow()` builds a lightweight data flow graph from the IR (SOURCE → TRANSFORM → SINK per field) and checks that the generated Java has equivalent getter/setter/repository patterns for each complete data path. Catches bugs where code compiles and has the right methods but data doesn't flow through them correctly. Results are included in `semantic_equivalence_report.json` under the `data_flow` key. Configurable via `generation.data_flow_validation.enabled` (default: true).

7. **Architecture lint (post-generation, configurable)**
   - `architecture_lint.py` checks each `MainApplication`'s `scanBasePackages` against `*Service.java` files.
   - Default: warnings only unless **`strict: true`**, then `QualityGateFailure`.

### 5.1 Gate 0 (IR Validation — pre-pipeline)

Runs before Phase 1. `gate_0_ir_validator.py` validates every program IR:
- At least one `procedure_division.paragraphs` or `control_flow.paragraphs` entry (non-empty pipeline).
- `data_model` fields have a PIC clause or explicit type (catches fields that would default to `String` and cause downstream type mismatches).
- `metadata.called_programs` is a list when present (catches malformed CALL target data).
- `metadata` is an object when present.

Raises `ConfigurationError` on failure (configurable via `generation.gate_0.ir_validation`).

### 5.2 Gate execution flow (ASCII)

```text
Gate 0 (IR validation)
   |
   v
Gate A (deterministic templates, Phases 1-4, 6-7)
   |
   v
Gate B (seed + LLM + reviewer + sanitizers, Phase 5)
   |
   +--> Layer 1: Gate B.8 per-method sanitizers (11 regex/deterministic)
   |
   +--> Layer 2: syntax_validity_gate (tree-sitter or lexer fallback)
   |         |
   |         +--> parse errors? -> orphan rescue + brace balance -> re-parse
   |         +--> still errors? -> lexer structural repair -> re-parse
   |         +--> write to disk
   |
   v
Phase 7.5 (Maven inter-module dependency validation)
   |
   v
Gate C (type consistency repair, Phase 8)
   |
   v
Gate D (semantic healing + compile stabilization, Phase 9)
   |         |
   |         +--> Layer 3: javac file-level + mvn repo-level compilation
   |         +--> compile not stable? -> retry bounded healing loops
   |         +--> snapshot/rollback on regression
   |
   v
Semantic Equivalence Validation (post-Gate D)
   |
   +--> IR paragraph coverage < 80%? -> log warnings per program
   +--> Data flow tracing (source -> transform -> sink paths)
   |
   v
Gate E (optional tests: mvn test)
   |
   v
Architecture lint + strict-policy decision
   |
   +--> pass -> mark conversion success
   +--> fail (strict) -> QualityGateFailure / failed status
```

### 5.2.1 Three-layer syntax policy

```text
Layer 1: Gate B.8 (per-method)
   Scope:  individual LLM-generated method bodies
   Tool:   11 regex/deterministic sanitizers
   Catches: unclosed comments, broken ternaries, arity mismatches, scoping

Layer 2: syntax_validity_gate (per-file, post-assembly)
   Scope:  full assembled Java class file, before writing to disk
   Tool:   tree-sitter Java parser (primary) / lexer state machine (fallback)
   Catches: orphan methods outside class body, unbalanced braces,
            concatenated declarations, missing class structure
   Action: parse -> detect errors -> repair -> re-parse -> write

Layer 3: Gate D (per-file + per-repo)
   Scope:  compiled Java against full classpath
   Tool:   javac (file-level) + mvn compile (repo-level)
   Catches: type errors, missing imports, unresolved symbols, Spring wiring
```

### 5.3 Single conversion request lifecycle (ASCII)

```text
POST /convert or /batch/wave/convert-all
          |
          v
request validation + artifact preparation
          |
          v
normalize_artifacts_root (artifacts_preparer.py)
          |
          v
run_conversion (runner.py)
          |
          v
load IR/manifest/wave/config artifacts
          |
          v
run gates 0->A->B->C->D->E
          |
          +--> success: return summary + output paths
          |
          +--> failure: structured error + gate context
```

### 5.3.1 Two-phase wave conversion architecture

In wave/batch mode, the conversion uses a two-phase architecture to prevent shared artifact overwrites when converting multiple programs sequentially into a consolidated Maven repo.

**Problem solved:** When programs are converted one at a time, each scoped `ConversionEngine` regenerates `shared-module/` with only its own IR. The second program's run destroys the first program's ProgramContext DTO, entities, and repositories.

**Solution:** Split into Phase A (shared, once) and Phase B (per-program, sequential).

```text
WavePlanConsumer.convert_wave()
  |
  +--> Phase A: SharedModuleGenerator (ALL programs' IRs loaded)
  |      |
  |      +--> Phase 1: Maven parent POM + ALL child module POMs
  |      +--> Phase 2: Exceptions + CobolMath (shared-module)
  |      +--> Phase 3: ProgramContext DTOs for ALL programs
  |      |              Shared copybook DTOs (deduplicated)
  |      |              BMS DTOs (cross-validated)
  |      +--> Phase 4: JPA entities (FILE SECTION + SQL, deduplicated)
  |      +--> Phase 6: Spring Data repositories for ALL entities
  |      |
  |      +--> Write .shared_module_frozen marker
  |      +--> shared-module/ is now COMPLETE
  |
  +--> Phase B: for each program in wave (sequential)
         |
         +--> run_conversion(program_name=ORDVAL)
         |      |
         |      +--> Detects .shared_module_frozen marker
         |      +--> SKIPS Phases 1, 2, 3, 4, 6 (shared already done)
         |      +--> Phase 4.5: Blueprint planning (program-specific)
         |      +--> Phase 5: Service generation (Gate B, LLM)
         |      +--> Phase 7: Config, Runner/Controller
         |      +--> Phase 7.5: Maven module validation
         |      +--> Phase 8-9: Gate C, Gate D (compilation)
         |      +--> Writes ONLY to ORDVAL-module/
         |
         +--> run_conversion(program_name=ORDINV)
                |
                +--> Same as above, writes ONLY to ORDINV-module/
                +--> shared-module/ untouched
```

**Key files:**
- `core/shared_module_generator.py` — `run_shared_module_generation()`: creates a `ConversionEngine` with ALL programs loaded, runs shared phases, writes freeze marker.
- `core/runner.py` — `run_wave_conversion()`: two-phase entry point (Phase A then Phase B loop).
- `core/generator.py` — `_generate_all_impl()`: checks for `.shared_module_frozen` marker; when frozen, skips Phases 1-4 and 6.
- `core/wave_plan_consumer.py` — `convert_wave()`: calls `run_shared_module_generation()` once before the per-program loop.

**Freeze mechanism:** After Phase A completes, a `.shared_module_frozen` marker file is written to `shared-module/`. Per-program runs check for this marker and skip shared phases. This prevents accidental overwrites even if the engine is called incorrectly.

### 5.4 Gate B deep-dive: what exactly happens

Gate B is the main logic-generation stage for service methods (paragraph-by-paragraph).  
For each COBOL paragraph from `IR.json`, the engine builds a Java method definition and then runs LLM generation with strong constraints and post-checks.

#### Gate B execution path (ASCII)

```text
IR paragraph
   |
   v
build method_def + context
   |
   +--> method_def:
   |      - method name (from paragraph name)
   |      - return type (void)
   |      - ProgramContext parameter (ctx)
   |
   +--> context:
          - ir_statements (ground truth sequence)
          - variable_mapping
          - pruned entities/repositories
          - PERFORM targets + cursor pattern
          - enhanced type constraints (if registry present)
          - blueprint + CICS detail (if available)
          - deterministic seed snippet (if enabled)
          - Gate A artifact/signature context (if available)
   |
   v
PromptBuilder.build_prompt(method_def, context, tier)   -> USER message
PromptBuilder.get_system_prompt()                        -> SYSTEM message
   |
   v
LLMClient.generate(messages=[system, user], temperature~0.2, max_tokens~2000)
   |
   v
clean response -> business-logic validation -> retry/enhance prompt if needed
   |
   v
post-process + Gate B.8 guaranteed sanitizers
   |
   v
method code returned to service class template
```

#### How context is sent to the LLM

The engine sends **two chat messages** per call:

1. **System message** (rules/contract) — built by `PromptBuilder.get_system_prompt()`.
2. **User message** (paragraph-specific context) — built by `PromptBuilder.build_prompt(...)`.

Each paragraph gets its own LLM call, so the user-message context is paragraph-scoped rather than whole-program scoped. That keeps token usage bounded and improves IR fidelity.

#### Retry, validation, and fallback behavior inside Gate B

- **Retry loop:** bounded retries on provider errors / empty response.
- **Business-logic validator:** if critical logic is detected (EVALUATE/COMPUTE), method output is scored; failing output triggers prompt enhancement + regeneration.
- **IR fidelity supplements:** additional prompt blocks can be appended to force missing IR actions back into output.
- **Two-phase path (if enabled):** generate → verify against ground truth/type contracts → corrective pass.
- **Guaranteed sanitization (`Gate B.8`):** always runs post-LLM to enforce critical correctness fixes.
- **Failure fallback:** after max failures, a stub method may be emitted to keep pipeline progress explicit.

#### Key implementation anchors (for code tracing)

- Prompt assembly: `utils/prompt_builder.py`
- Paragraph→LLM flow: `generators/service_generator.py`
- API/provider call + retries/logging: `core/llm_client.py`
- Reviewer agent: `reviewer_agent/`
- Callee reference repair: `core/callee_reference_sanitizer.py`

### 5.5 Inter-program CALL — callee naming (RCA: `MAINPROG` → `BALQUERY`)

| Layer | What goes wrong | Owner |
|-------|------------------|--------|
| **Analysis** | `IR.json` `metadata.called_programs` lists the real callee id. | OK — source of truth. |
| **Conversion Gate B (LLM)** | Near-miss Java ids instead of ids derived from IR. | Conversion |
| **Conversion Gate B (LLM)** | Uses caller WORKING-STORAGE setter names on the callee context while the generated callee DTO exposes LINKAGE-style fields. | Conversion |

**Remediation (implemented):** After each paragraph method is generated, `callee_reference_sanitizer.sanitize_java_for_ir_callees` repairs typos and rewrites setter mismatches. `PromptBuilder` also states exact callee class and variable names. Gate D compile healing remains a backstop.

---

## 6) Dialect plugin system

The engine supports pluggable dialect handlers for COBOL subsystem-specific code generation:

| Plugin | File | Capabilities |
|--------|------|-------------|
| CICS | `core/dialect/cics_plugin.py` | CICS transaction handling, SEND/RECEIVE MAP, LINK/XCTL |
| DB2 | `core/dialect/db2_plugin.py` | DB2 SQL, cursor management, SQLCA handling |
| IMS | `core/dialect/ims_plugin.py` | IMS DL/I calls |
| JCL | `core/dialect/jcl_plugin.py` | JCL job/step orchestration |

Registry: `core/dialect/registry.py` — `GET /dialects` lists all registered plugins.

---

## 7) Self-learning system

The engine includes a self-learning subsystem (`core/self_learning/`) that improves conversion quality over time:

- **Data collector:** Records conversion outcomes (success/failure, gate results, LLM responses).
- **Pattern extractor:** Identifies recurring patterns from conversion history.
- **Pattern matcher:** Matches new programs against known patterns for better seed generation.
- **Adaptive converter:** Adjusts conversion strategy based on learned patterns.
- **Reinforcement:** Feedback loop for pattern quality scoring.

API: `GET /learning/status`, `POST /learning/maintenance`, `POST /learning/extract-patterns`.

---

## 8) Logging and observability

Centralized logging is initialized before any other module imports (`utils/logging_config.py`):

| Log file | Content | Level |
|----------|---------|-------|
| `conversion_*.log` | Main conversion logs | DEBUG |
| `llm_calls_*.log` | LLM request/response details | DEBUG |
| `flow_*.log` | Pipeline flow tracking (FlowTracker) | DEBUG |
| `debug_*.log` | Verbose debug output | DEBUG |
| `llm_calls.jsonl` | Structured LLM call logs for analysis | — |

- File rotation: 50 MB per file, 30-day retention.
- Console: INFO level.
- `FlowTracker` context manager for gate/component-scoped flow events.
- `log_flow_event()` for discrete pipeline events.

---

## 9) Configuration

### 9.1 `generation_config.yaml`

Primary configuration for the conversion pipeline:
- Gate enable/disable flags
- LLM provider, model, temperature, max_tokens
- `project.group_id` (Maven groupId)
- Quality gate settings (`strict`, `strict_require_tests`, `architecture_lint`)
- Template overrides

### 9.2 `type_mappings.json`

COBOL PIC → Java type mapping rules.

### 9.3 Platform config

`platform_config.json` (project root) — shared with Analysis Engine. Provides `conversion_engine.port` and other cross-engine settings. Validated against JSON schema at startup.

### 9.4 Environment

`.env` file in backend root for secrets (LLM API keys, etc.).

---

## 10) Root cause analysis — wave handoff and IR contract (reference: test3, 2026-03)

This section records a concrete failure chain observed when converting a multi-program batch + JCL sample. It ties **symptoms** to **architectural contract gaps** between the Analysis Engine's `wave_plan.json` and the Conversion Engine's per-wave execution path.

### 10.1 Symptoms

| Layer | Observation |
|--------|----------------|
| **Wave 1** | Copybook-named entries marked **BLOCKED**: `PathResolver` expected `analysis/analysis/batch_<NAME>/` but no per-copybook IR tree exists. |
| **Wave 2** | Maven compile failures after generation: SQL repository files missing valid Java `interface` declaration; filename vs public class mismatch on service types. |
| **Wave 3** | Program **not present in loaded IR** → **full multi-program regeneration** into the same consolidated repo → duplicate entities / POM churn. |

### 10.2 Root causes

**RC-A — JCL graph nodes routed through the COBOL IR–scoped wave path:** Wave planner tags nodes as `execution_env: JCL` but `WavePlanConsumer` only skipped `UTILITY`; JCL was sent through the same `PathResolver` + `run_conversion` path. On IR miss, `run_conversion` called `generate_all()` — the dominant failure multiplier.

**RC-B — COPYBOOK nodes scheduled as standalone convertible units:** Copybooks appear as graph nodes with `execution_env: COPYBOOK` but are not skipped. No `batch_<COPYBOOK>/ir` layout exists.

**RC-C — Generator and gate semantics:** Repository templates or post-processing can emit non-compiling Java; service naming can desynchronize file stem vs `public class`.

### 10.3 Wave consumer decision flow (ASCII)

```text
wave_plan entry
    |
    +--> execution_env in {UTILITY, JCL, COPYBOOK} ?
    |         |
    |         +--> yes: SKIP (no standalone COBOL IR wave path)
    |         |
    |         +--> no: continue
    |
    +--> requires_ir == true ?
              |
              +--> IR artifact present?
                      |
                      +--> no: FAIL/BLOCK (no fallback to generate_all)
                      |
                      +--> yes: run scoped conversion for that program
```

---

## 11) Remediation strategy

Work is ordered by **risk reduction first** (stop corrupting the consolidated repo), then **contract clarity**, then **quality hardening**.

### Phase 1 — Stop unsafe fallback (Conversion Engine, highest priority)

| Action | Detail |
|--------|--------|
| **IR miss policy** | When `run_conversion` is invoked with a non-null `program_name` and that name is **not** in `engine.ir_files`, **raise `IrProgramNotFoundError`** before `generate_all()`. |
| **Wave consumer behavior** | On IR miss or missing artifact directory, mark the program **BLOCKED** or **FAILED** with an explicit reason. |
| **Execution env guard** | Centralize `WAVE_SKIP_EXECUTION_ENVS = frozenset({'UTILITY', 'JCL', 'COPYBOOK'})` in `wave_plan_consumer.py`. |

### Phase 2 — Contract alignment (Analysis + Conversion)

| Action | Detail |
|--------|--------|
| **Explicit convertibility flags** | `wave_plan.json` entries include `requires_ir` / `conversion_mode`. |
| **Planner option** | Exclude JCL job nodes from per-program wave conversion. |
| **Copybooks** | Skip standalone copybook wave items or add dedicated artifact path. |

### Phase 3 — Generator and gate hardening

| Action | Detail |
|--------|--------|
| **SQL repositories** | Fix templates so every emitted repository file is a valid Java type. |
| **Service naming** | Enforce file name = public top-level class name. |
| **Orchestration policy** | Wire Gate D compile failure and Gate E test failure to non-success wave/program status (configurable strict mode). |

---

## 12) Code implementation playbook (Phases 1–3)

### Phase 1 (done first)

| Step | File | Change |
|------|------|--------|
| 1.1 | `core/runner.py` | `IrProgramNotFoundError` — raise before `generate_all()` when `program_name` is set and no match in `engine.ir_files`. |
| 1.2 | `core/wave_plan_consumer.py` | Centralize `WAVE_SKIP_EXECUTION_ENVS`; skip JCL/COPYBOOK/UTILITY before PathResolver; exclude from `scope_programs` for `build_consolidated_architecture`. |
| 1.3 | `tests/test_runner_ir_scope.py` | Assert missing `program_name` raises `IrProgramNotFoundError` and `generate_all` is never called. |

### Phase 2 (contract / analysis)

| Step | File | Change |
|------|------|--------|
| 2.1 | `shared/wave_plan_contract.py` + `wave_planner_service.py` | **Implemented:** `wave_plan_program_contract()` in shared package; wave planner merges fields into each program entry; consumer uses `_skip_standalone_cobol_ir_wave()`. |
| 2.2 | `shared/path_resolver.py` | Only if analysis starts emitting copybook-specific artifact roots; otherwise defer. |
| 2.3 | Architecture HLD docs | **Implemented / extended.** |

### Phase 3 (quality)

| Step | File | Change |
|------|------|--------|
| 3.1 | `core/generator.py`, `core/gate_b_deep_agent.py` | **Implemented:** `_normalize_service_public_class_name` before writing services; `_ensure_repository_interface_syntax` for SQL + manifest repositories. |
| 3.2 | `config/generation_config.yaml`, `core/generator.py`, `core/quality_gates.py` | **Implemented:** `generation.quality_gates.strict` + `strict_require_tests`; `generate_all` raises `QualityGateFailure` after final `mvn compile` when strict. |
| 3.3 | Regression tests | `shared/test_wave_plan_contract.py`, `tests/test_wave_plan_skip_contract.py`. |

### Dependency order

Phase **1.1** must land before or with **1.2**. Phases 2–3 are independent of each other after Phase 1 is merged.

---

## 13) Conversion report and observability

`conversion_report.json` is written at repo root after every run (`_write_conversion_report()`). It includes:

- Per-program outcomes: status, LLM call count, Gate B trace (including B.8 fix details, Layer 2 syntax gate status), stub usage, failure taxonomy, quarantine flags.
- `compilation_report`: Phase 1 (file-level) and Phase 2 (repo-level) results with per-program `compilation_status`, `compilation_errors`, `healing_attempts`, `phase1_pass`, `phase2_pass`.
- `maven_module_validation`: inter-module POM dependency validation results (errors, warnings, fixes_applied, circular_dependencies).
- `gate_d_maven_compile_ok`: overall compilation success.
- `semantic_equivalence`: per-program IR coverage analysis (programs_validated, total_statements, total_matched, overall_coverage_pct, per-program paragraph details). Also written as standalone `semantic_equivalence_report.json`. Includes `data_flow` sub-key with per-program source→transform→sink path coverage.
- `gate_d_report`: routing decision, budget, deep agent or legacy path outcome.
- `architecture_lint_messages`: component scan coverage warnings.
- `reactor_compile_probe_result`: clean compile probe outcome.
- `dashboard`: per-program + pipeline metrics (LLM calls, Gate B stubs, Gate D summary).
- `gate_d_feedback.json`: persisted alongside the report for the next run's Gate B prompt enrichment.

---

## 14) Conversion Health Card (developer-facing diagnostics UI)

After conversion completes, the developer can view the **Conversion Health Card** — a single-page diagnostics dashboard that summarizes what every gate attempted, what succeeded, what was auto-fixed, and what still needs manual attention.

**Endpoints:**
- Conversion Engine: `GET /convert/{job_id}/conversion-health-card`
- Analysis Engine (proxy): `GET /api/v1/cobol/{project_id}/conversion-health-card`

**Frontend:** `Frontend2/conversion-health-card.html` + `.js` + `.css`

**Health Card structure:**

```text
+-----------------------------------------------------+
| Conversion Health Card                    healthy    |
|-----------------------------------------------------|
| Programs | Compile | IR Coverage | Tests | LLM | Stubs|
|    5     |  PASS   |    87%      | PASS  |  42 |  0   |
|-----------------------------------------------------|
| GATE-BY-GATE STATUS                                  |
| pass  Gate 0 -- IR Validation        5 program(s)   |
| pass  Gate A -- Code Generation      0 POM errors   |
| pass  Layer 2 -- Syntax Validity     0 parse errors  |
| pass  Gate B -- LLM Service Gen      42 LLM calls   |
| pass  Gate C -- Type Consistency     3 iterations    |
| pass  Gate D -- Compilation          compile=OK     |
| warn  Semantic Equivalence          43/50 (86%)     |
|    +- PROGA: 75% -- missing MOVE WS-BAL             |
| pass  Gate E -- Testing              5 tests, PASS  |
| pass  Architecture Lint             0 violations     |
+-----------------------------------------------------+
```

**Overall status logic:**
- `healthy`: compile OK + semantic coverage ≥ 80% + tests not failed
- `needs_review`: compile OK + semantic coverage ≥ 50%
- `needs_attention`: compile failed or semantic coverage < 50%

**Per-gate drill-down:** Each gate row is expandable. Clicking reveals:
- Gate A: POM errors, warnings, auto-fixes applied
- Gate B: Per-program stub list with stubbed method names
- Gate D: Per-program compilation status, error count, healing attempts
- Semantic: Per-program coverage %, missing operations list, data flow path coverage
- Lint: Specific violation messages

**Data sources:** The card reads `conversion_report.json`, `semantic_equivalence_report.json`, and `testing_report.json` from the conversion output directory.

**UI integration:** The Health Card is displayed in two places:
- **Plan Conversion page** (`plan-conversion.js`): After "Convert All Waves" completes, the "Conversion Result" modal fetches and appends the Health Card below the basic wave summary (converted/failed counts). The developer sees gate-by-gate status with per-program drill-down without leaving the modal.
- **Conversion Status page** (`conversion-status.js`): When `conversion_status.json` contains a `conversion_health_card` key (enriched by `ConversionStatusService.enrich_with_conversion_health_card()` after conversion), the Health Card renders inline above the file table. Per-file entries also gain conversion gate stages (Gate A → Gate B → Gate C → Gate D → Semantic) alongside the existing analysis stages.

---

## 15) Related documents

| Document | Topic |
|----------|--------|
| `architecture/analysis-engine-hld.md` | Analysis Engine: pipeline, artifacts, API surface |
| `architecture/target-architecture-preview-middle-layer-strategy.md` | Preview JSON, routes, acceptance criteria |
| Root `README.md` | Install & start commands |
| `backend_conversion_engine/ARCHITECTURE.md` | Internal architecture notes |
| `backend_conversion_engine/QUICKSTART.md` | Quick start guide |

---

## 16) Key implementation pointers (repo map)

| Area | Location (under `backend_conversion_engine/`) |
|------|---------------------------------------------|
| FastAPI app / entry point | `api/app.py` |
| Pipeline runner | `core/runner.py` → `run_conversion()`, `run_wave_conversion()` |
| Shared module generator (Phase A) | `core/shared_module_generator.py` → `run_shared_module_generation()` |
| Conversion engine (gate orchestrator) | `core/generator.py` (Phase B in wave mode, full pipeline in standalone) |
| Gate 0 (IR validation) | `core/gate_0_ir_validator.py` |
| Gate A (templates) | `core/gate_a_bridge.py`, `generators/`, `templates/` |
| Gate A Phase 1 dep resolve | `core/generator.py` → `_run_gate_a_phase1_dependency_resolve()` |
| Gate A Phase 3 BMS cross-validation | `core/generator.py` → `_cross_validate_bms_fields()` |
| Gate A Phase 4 entity validation | `core/phase4_entity_validation.py` |
| Gate A Phase 7 component scan audit | `core/gate_a_spring_audit.py` |
| Phase 7.5 Maven module validation | `core/maven_module_dependency_validator.py` |
| Gate B (LLM generation) | `core/gate_b_deep_agent.py`, `generators/service_generator.py` |
| Gate B prompt enrichment | `core/gate_b_prompt_enrichment.py` (entity field catalog, callee signatures) |
| Gate B.2 service stubs | `core/generator.py` → `_ensure_service_stubs_for_gate_b()` |
| Layer 2 syntax validity gate | `core/syntax_validity_gate.py` → `validate_and_repair()` |
| Gate B.8 guaranteed sanitizers | `core/guaranteed_post_llm_validation.py` |
| Gate C (type consistency) | `core/gate_c/engine.py` + fixers |
| Gate C IR type truth | `core/gate_c/ir_java_type_truth.py`, `core/gate_c/ir_truth_entity_fixer.py` |
| Gate C cross-service audit | `core/gate_c/cross_service_audit.py` |
| Gate D (compile healing) | `core/gate_d_path.py`, `core/gate_d_deep_agent.py` |
| Gate D error collapsing | `core/error_collapser.py` (§25.1) |
| Gate D dependency-aware healing | `core/dependency_resolver.py` (§26.1) |
| Gate D two-phase compilation | `core/compilation_manager.py`, `core/file_compiler.py` |
| Gate D snapshot/rollback | `core/generator.py` → `_snapshot_java_files()`, `_restore_java_files()` |
| Gate D EVR merge conflicts | `core/gate_d_evr_merge.py` |
| Gate D → Gate B feedback | `core/gate_d_feedback.py` |
| Semantic equivalence validation | `core/semantic_equivalence_validator.py`, `core/generator.py` → `_run_semantic_equivalence_validation()` |
| Data flow tracing | `core/data_flow_tracer.py`, `core/generator.py` → `_run_data_flow_validation()` |
| Intra-run learning cache | `core/intra_run_learning_cache.py` |
| Gate E (testing) | `core/gate_e_assertion_builder.py`, `core/testing_orchestrator.py` |
| Architecture lint | `core/architecture_lint.py` |
| Wave plan consumer | `core/wave_plan_consumer.py` |
| Batch orchestrator | `core/batch_conversion_orchestrator.py` |
| Consolidated architecture | `core/consolidated_architecture.py` |
| Manifest loader | `core/manifest_loader.py`, `core/manifest_topology.py` |
| LLM client | `core/llm_client.py` |
| Prompt builder | `utils/prompt_builder.py` |
| Callee reference sanitizer | `core/callee_reference_sanitizer.py` |
| File writer + class registry | `core/file_writer.py` |
| Blueprint planner (PIC fallback) | `core/blueprint_planner.py` |
| Deterministic seed generator | `core/deterministic_seed_generator.py` (CICS, COMPUTE, MOVE, EVALUATE, PERFORM VARYING, file I/O) |
| Reviewer agent | `reviewer_agent/` |
| Dialect plugins | `core/dialect/` |
| Self-learning | `core/self_learning/` |
| Quality gates | `core/quality_gates.py` |
| Logging | `utils/logging_config.py` |
| Config loader | `utils/config_loader.py` |
| Tests | `tests/` |
| Conversion Health Card (API) | `api/app.py` → `get_conversion_health_card()` |
| Conversion Health Card (UI) | `Frontend2/conversion-health-card.html`, `.js`, `.css` |
| Conversion Health Card (proxy) | `api/routers/cobol_conversion_modular.py` → `GET /{project_id}/conversion-health-card` |

---

## 12) Analysis Engine — Conversion Status Dashboard Tabs (April 2026)

The Analysis Engine's Conversion Status page (`Frontend2/conversion-status.html`) now includes a tabbed interface for viewing all conversion JSON artifacts alongside the existing overview dashboard.

### 12.1 Tab layout

| Tab | Content | Data source |
|-----|---------|-------------|
| **Overview** | Existing dashboard: input/output counts, health card, file status table | `GET /{project_id}/conversion-status` |
| **Conversion Report** | Pipeline summary, runtime policy, program outcomes, dashboard metrics, gate status summary | `conversion_report.json` |
| **Gate Details** | Gate D healing data (iterations, error patterns, fixes), compilation report, semantic equivalence, architecture lint violations | `gate_d_feedback.json` + `conversion_report.json` |
| **Planning** | Conversion goals, assumptions, service notes, risks, non-goals | `planning/planning_phase.json` |
| **Raw JSON** | Dropdown to select any artifact + syntax-highlighted JSON viewer | All 5 artifacts |

### 12.2 New API endpoint

```
GET /api/v1/cobol/{project_id}/conversion-artifacts
```

Returns all conversion JSON artifacts in a single response:

```json
{
  "success": true,
  "project_id": "...",
  "conversion_report": { ... } | null,
  "gate_d_feedback": { ... } | null,
  "planning_phase": { ... } | null,
  "semantic_equivalence": { ... } | null,
  "testing_report": { ... } | null
}
```

### 12.3 Output directory resolution

The artifacts endpoint searches multiple locations to find `conversion_report.json`:

```text
1. Pointer file: project_dir/analysis/conversion_output_pointer.json
   (written by convert-all after enrichment — contains absolute output_dir)

2. Conversion engine output: code-converter-cobol-java/backend_conversion_engine/output/{project_name}/
   (resolved via __file__ relative path from the router)

3. Analysis engine output: backend_engine_cbl_java/output/{project_name}/

4. project_dir/conversion_output/

5. project_dir/ itself
```

Within each candidate base, the search walks subdirectories (sorted reverse for latest-first) and checks `sub/`, `sub/batch/repo/`, `sub/repo/` for `conversion_report.json`. Once found, sibling files (`gate_d_feedback.json`, `planning/planning_phase.json`, `semantic_equivalence_report.json`, `testing_report.json`) are loaded from the same directory.

### 12.4 Output pointer mechanism

When `convert-all` completes, the analysis engine:

1. Extracts `output_dir` from `wave_results[0].output_dir` in the conversion engine response (not top-level — the conversion engine nests it per-wave).
2. Calls `enrich_with_conversion_health_card()` to merge health card data into `conversion_status.json`.
3. Writes `project_dir/analysis/conversion_output_pointer.json` with the absolute output path.

This pointer file enables the artifacts endpoint to find conversion output even though the conversion engine writes to a completely separate directory tree (`code-converter-cobol-java/backend_conversion_engine/output/`) from the analysis engine's project directory.

### 12.5 Frontend implementation

- **Tab switching:** CSS class toggle on `.tab-btn` / `.tab-panel` elements; lazy-loads artifacts on first non-overview tab click.
- **Rendering:** Dedicated render functions per tab (`renderConversionReportTab`, `renderGateDetailsTab`, `renderPlanningTab`).
- **Raw JSON viewer:** Syntax-highlighted JSON with color-coded keys, strings, numbers, booleans, and nulls.
- **Files:** `Frontend2/conversion-status.html` (tab bar + panels), `Frontend2/conversion-status.js` (tab logic + artifact renderers).

### 12.6 Health card endpoint fix (OUTPUT_DIR)

The existing `GET /{project_id}/conversion-health-card` endpoint referenced an undefined `OUTPUT_DIR` module-level variable. Fixed to use `Path(__file__).resolve().parent.parent.parent` (analysis engine root) and derive both the analysis engine output and conversion engine output directories dynamically. The same resolution logic is shared with the new `/conversion-artifacts` endpoint.

---

## 13) New core modules (additions to §2 directory tree, April 2026)

Files added to `core/` since the initial HLD:

| File | Purpose |
|------|---------|
| `blueprint_planner.py` | Phase 4.5 — deterministic IR + EVR → Java project blueprint (no LLM) |
| `architecture_orchestrator.py` | Architecture initialization: Ground Truth Registry + Type Contract per program |
| `ground_truth_registry.py` | Immutable registry of fields, methods, entities, repositories, paragraphs per program |
| `consistency_agent.py` | Cross-program consistency validation |
| `documentation_agent.py` | Documentation generation agent |
| `idiomatic_agent.py` | Idiomatic Java code generation |
| `ir_based_code_reviewer.py` | IR-aware code review for generated Java |
| `ir_comparison_validation.py` | IR comparison and validation utilities |
| `deep_agent_config.py` | Configuration for Gate D deep agent |
| `deep_agent_models.py` | Data models for Gate D deep agent |
| `structural_completeness_checker.py` | Gate D.5 structural completeness validation |
| `spring_annotation_validator.py` | Spring annotation validation (Gate D) |
| `java_compilation_validator.py` | Java compilation validation |
| `reactor_compile_probe.py` | Reactor-level compilation probing |
| `dependency_discovery.py` | External dependency discovery (HTTP-based) |
| `data_serialization_generator.py` | Data serialization code generation |
| `data_serialization_service.py` | Data serialization service |
| `static_data_service.py` | Static data service |
| `testing_orchestrator.py` | Gate E test generation + `mvn test` orchestration |
| `alter_statement_handler.py` | COBOL ALTER statement handling |
| `method_naming_enforcer.py` | Method naming enforcement (Gate B sanitizer) |
| `math_validation_service.py` | CobolMath operation validation |
| `maven_dependency_manager.py` | Maven dependency management |
| `llm_error_resolver_gate_d.py` | Gate D LLM-based error resolution |
| `llm_field_discovery_gate_d.py` | Gate D LLM-based field discovery |
| `variable_registry_integration.py` | Variable registry integration layer |
| `hierarchical_global_context.py` | Hierarchical context management |
| `conversion_task_lifecycle.py` | Task lifecycle management |
| `program_java_selection.py` | Program-to-Java file selection logic |
| `parent_field_validator.py` | Parent field validation |
| `retry_strategy.py` | Retry strategy selector — gate→strategy mapping, before snapshot, error scope guard (§25.3) |
| `retry_orchestrator.py` | Retry orchestrator — full lifecycle, wave plan helpers, concurrency, auto-rollback (§25.2), fix-rate stop conditions (§25.4) |
| `error_collapser.py` | Error root cause collapsing — groups cascading errors by root symbol (§25.1) |
| `dependency_resolver.py` | Dependency-aware healing resolver — POM dep check, package→module map, type signature extraction (§26.1) |
| `snapshot_manager.py` | Disk-based snapshot/rollback for retry (§19.1) |
| `compile_log_parser.py` | Compilation log parsing utilities |
| `shared_copybook_detector.py` | Shared copybook detection for DTO deduplication (Gate A Phase 3) |
| `project_hierarchy_analyzer.py` | Project hierarchy analysis |
| `system_dependency_graph.py` | System-level dependency graph |

---

## 14) Cross-document reference updates

| Concern | Analysis Engine HLD section | Conversion Engine HLD section |
|---------|----------------------------|-------------------------------|
| Conversion artifacts tabs | — | §12 |
| Output pointer mechanism | — | §12.4 |
| Health card endpoint fix | — | §12.6 |
| Blueprint planner | Analysis §6 (unified blueprint) | §5 Gate A Phase 4.5, §13 |
| Architecture orchestrator | — | §13 |
| Ground truth registry | — | §13 |
| Gate D deep agent config | — | §5 Gate D, §13 |
| Testing orchestrator | — | §5 Gate E, §13 |

---

## 15) Per-Program Retry Engine (April 2026)

The platform supports targeted, gate-aware per-program retry with error scope classification, auto-rollback on regression, fix-rate-based stop conditions, and disk-based snapshot management. Instead of re-running the entire `convert_all_waves` flow, a user can retry a single failed program with a strategy tailored to the gate that failed. The retry engine is implemented across `core/retry_strategy.py` (strategy selection, error scope guard, before-snapshot capture) and `core/retry_orchestrator.py` (full lifecycle, wave plan coordination, auto-rollback, SSE events).

### 15.1 Retry strategy selection

| First Failing Gate | Auto Strategy | Pipeline Stages Run | Key Enhancement |
|---|---|---|---|
| Gate A / Gate B (or no report) | `full_pipeline` | A → B → C → D → E | Benefits from existing gate_d_feedback |
| Gate C | `from_gate_b` | B → C → D → E | Type-consistency hints in Gate B prompt |
| Gate D | `from_gate_b_enhanced` | B → C → D → E | gate_d_feedback + IntraRunLearningCache pre-populated from prior errors |
| Gate E | `gate_e_only` | E only | Re-run tests without regenerating service code |
| No data | `full_pipeline` | A → B → C → D → E | Default fallback |
| User override | `method_level` | B → C → D → E | Only failed methods regenerated; working methods frozen from snapshot |

Strategy selection is implemented in `core/retry_strategy.py` (`select_retry_strategy()`). The `RetryStrategy` enum defines five values: `FULL_PIPELINE`, `FROM_GATE_B`, `FROM_GATE_B_ENHANCED`, `GATE_E_ONLY`, `METHOD_LEVEL`. The user can override the auto-detected strategy via the UI dropdown.

Gate name matching is case-insensitive and supports both short (`"gate d"`) and long (`"compilation (gate d)"`) forms via `_GATE_STRATEGY_MAP`.

### 15.2 Error scope guard

`load_before_snapshot()` in `retry_strategy.py` classifies each error's family and determines whether the error set is class-level or method-local. This drives whether method-level freeze is safe.

| Error Families | Scope | Behavior |
|---|---|---|
| IMPORT_POISON, Missing Package, Missing Import | `class_level` | All methods regenerated (freeze is counterproductive) |
| CONTRACT_MISMATCH, TYPE_DRIFT, CONSTRUCTOR, ARITHMETIC | `method_local` | Only failed methods regenerated, working methods frozen |
| Mixed (class + method families) | `class_level` | Class-level takes precedence |
| Unknown families | `class_level` | Default to class-level for safety |
| No errors | `none` | No errors to scope |

Error classification uses `_classify_error_type()` which pattern-matches error messages to families. The scope is stored in the before-snapshot dict as `error_scope` and consumed by `_write_method_scope_file()`.

### 15.3 Before-snapshot capture (3-tier error source)

`load_before_snapshot()` captures pre-retry metrics from multiple report sources with fallback:

1. `compilation_report.programs.<NAME>.errors` — structured error list (primary)
2. `gate_d.result.final_error_count` + `iteration_telemetry` — Gate D deep agent telemetry
3. `dashboard.per_program.<NAME>.gate_d.final_error_count` — dashboard telemetry

If no structured errors are available but an error count exists, `gate_d_feedback.json` error patterns are parsed (filtering Maven boilerplate) to extract error type breakdown.

Snapshot fields: `gate_failed`, `compilation_error_count`, `semantic_coverage_pct`, `test_pass_count`, `error_types` (family→count map), `error_scope`.

### 15.4 Retry lifecycle (ASCII)

```text
User clicks "Retry" in Diagnostic Panel
    │
    ▼
Frontend: POST /api/v1/cobol/{project_id}/retry-program
    │       {program_name, strategy?}
    ▼
Analysis Engine proxy (cobol_conversion_modular.py)
    │  Resolves wave_plan_path, artifacts_base_dir, output_dir
    │  from project registry + conversion_output_pointer.json
    ▼
Conversion Engine: POST /retry-program
    │
    ├─ 1.  Verify .shared_module_frozen marker (FrozenMarkerMissing if absent)
    ├─ 2.  Concurrency guard: reject if IN_FLIGHT / IN_PROGRESS (ConcurrencyConflict)
    ├─ 2b. Check diminishing returns: fix_rate < 10% for last 2 retries → DiminishingReturnsWarning
    ├─ 3.  Capture before snapshot (load_before_snapshot → metrics + error_scope)
    ├─ 3b. Create disk snapshot via SnapshotManager (§19) for rollback
    ├─ 4.  Select strategy (auto-detect from gate_failed or user override)
    ├─ 5.  Set wave plan status → IN_FLIGHT (locked write)
    ├─ 6.  Emit SSE retry_start event
    ├─ 7.  Execute pipeline (_run_pipeline):
    │       ├─ Load gate_d_feedback.json (for strategies including Gate B)
    │       ├─ Pre-populate IntraRunLearningCache (for enhanced/method_level)
    │       ├─ Write retry_method_scope.json (for method_level strategy)
    │       ├─ Write retry_error_context.json (prior errors for Gate B prompts)
    │       ├─ Write retry_config_overrides.json (higher Gate D budget: max_iterations=6)
    │       ├─ Rebuild consolidated architecture from existing output
    │       └─ run_conversion(program_name=X) — Phase A skipped (shared module frozen)
    ├─ 8.  Capture after snapshot (same load_before_snapshot on post-retry state)
    ├─ 9.  Update wave plan status → CONVERTED / FAILED (locked write)
    ├─ 10. Append retry history entry (with fix_rate: (before-after)/before)
    ├─ 11. Regression detection: if error_count_after > error_count_before
    │       └─ Auto-rollback via SnapshotManager.restore_snapshot()
    │          Restore wave plan status to pre-retry value
    ├─ 12. Emit SSE retry_complete event
    └─ 13. Return RetryResult with before/after comparison
    │
    ▼
Analysis Engine: re-enrich conversion_status.json
    │
    ▼
Frontend: show comparison card + toast notification
```

### 15.5 RetryResult dataclass

```python
@dataclass
class RetryResult:
    success: bool
    program_name: str
    strategy_used: str                  # RetryStrategy enum value
    gate_results: Dict[str, str]        # gate_name → "pass"/"fail"/"skip"
    compilation_status: Optional[bool]
    error_count_before: int
    error_count_after: int
    errors: List[str]
    comparison: Dict[str, Any]          # {before: {...}, after: {...}}
    retry_count: int = 0
    regression_detected: bool = False   # True when retry increased errors
    rollback_available: bool = False
    latest_snapshot_id: Optional[str] = None
    auto_rolled_back: bool = False      # True when auto-rollback was performed
    rollback_reason: Optional[str] = None
```

### 15.6 Auto-rollback on regression

When `error_count_after > error_count_before` and `error_count_before > 0`:

1. `SnapshotManager.restore_snapshot(program_name, snapshot_id)` restores the pre-retry module directory and reports
2. Wave plan status is restored to the pre-retry value (not marked FAILED with regressed count)
3. `auto_rolled_back = True` and `rollback_reason` set on `RetryResult`
4. If `restore_snapshot()` fails, `auto_rolled_back` stays False and `regression_detected` is True (user can manually rollback)

### 15.7 Fix-rate-based stop conditions

`_check_diminishing_returns()` uses fix-rate history from the wave plan instead of only checking retry count:

- Fix rate = `(errors_before - errors_after) / errors_before` when `errors_before > 0`
- When fix rate < 10% for the last 2 consecutive retry attempts → `DiminishingReturnsWarning` raised
- Fix rate history is persisted in wave plan retry history entries
- Regression (negative fix rate) is recorded as 0%
- Fewer than 2 retry entries with recorded fix_rate → skip the check

### 15.8 Method-level retry (METHOD_LEVEL strategy)

When `strategy == METHOD_LEVEL`:

1. `_write_method_scope_file()` writes `retry_method_scope.json` to the output directory
2. If `error_scope == "class_level"` → `failed_methods` is empty (regenerate all methods)
3. If `error_scope == "method_local"` → `failed_methods` populated from:
   - `gate_d.manual_review_methods` (primary source)
   - `dashboard.per_program.<NAME>.gate_b.stubbed_methods` (fallback)
4. `ServiceGenerator` reads this file to skip LLM calls for frozen paragraphs and inject method bodies from the snapshot

### 15.9 Pipeline execution per strategy

`_run_pipeline()` handles strategy-specific behavior:

| Strategy | Gate D feedback | Learning cache | Method scope | Error context | Config overrides | Pipeline call |
|---|---|---|---|---|---|---|
| `full_pipeline` | Y | — | — | Y | Y | A → B → C → D → E |
| `from_gate_b` | Y | — | — | Y | Y | B → C → D → E |
| `from_gate_b_enhanced` | Y | Y | — | Y | Y | B → C → D → E |
| `method_level` | Y | Y | Y | Y | Y | B → C → D → E |
| `gate_e_only` | — | — | — | — | — | E only |

Phase A is always skipped (shared module is frozen). `run_conversion()` is called with `program_name` to scope to a single program.

### 15.10 Retry enhancement files written before pipeline

| File | Written by | Purpose |
|------|-----------|---------|
| `retry_error_context.json` | `_write_retry_error_context()` | Prior compilation errors for Gate B prompt injection |
| `retry_config_overrides.json` | `_write_retry_config_overrides()` | Higher Gate D budget (`max_iterations=6`) |
| `retry_method_scope.json` | `_write_method_scope_file()` | Failed method list + scope for method-level freeze |

### 15.11 Files

| File | Purpose |
|------|---------|
| `core/retry_strategy.py` | `RetryStrategy` enum, `StrategySelection`, `select_retry_strategy()`, `load_before_snapshot()`, `_classify_error_type()`, error scope guard |
| `core/retry_orchestrator.py` | `RetryOrchestrator` (full lifecycle, wave plan helpers, auto-rollback, fix-rate tracking, SSE events), `RetryResult`, `DiminishingReturnsWarning`, `FrozenMarkerMissing`, `ConcurrencyConflict` |
| `core/snapshot_manager.py` | `SnapshotManager` — disk-based snapshot/rollback (§19) |

### 15.12 API endpoints

| Engine | Method | Path | Purpose |
|--------|--------|------|---------|
| Conversion (:8001) | POST | `/retry-program` | Execute per-program retry with strategy |
| Conversion (:8001) | POST | `/rollback-program` | Restore a program from a snapshot (§19.5) |
| Conversion (:8001) | GET | `/snapshots/{program_name}` | List snapshot history (§19.5) |
| Analysis (:8000) | POST | `/api/v1/cobol/{project_id}/retry-program` | Proxy — resolves paths, forwards, re-enriches |
| Analysis (:8000) | POST | `/api/v1/cobol/{project_id}/rollback-program` | Proxy rollback + re-enrich (§19.5) |
| Analysis (:8000) | GET | `/api/v1/cobol/{project_id}/snapshots/{program_name}` | Proxy snapshot listing (§19.5) |

### 15.13 Concurrency and safety

- `FrozenMarkerMissing`: rejects retry if `.shared_module_frozen` marker not present
- `ConcurrencyConflict`: rejects if program status is IN_FLIGHT or IN_PROGRESS
- `DiminishingReturnsWarning`: raised when fix rate < 10% for last 2 retries
- FileLock: same locked read/write pattern as WavePlanConsumer for wave plan access
- History: each retry appended to `conversion_statuses[program].history` with `action: "retry"`, `strategy`, `error_count_before`, `error_count_after`, and computed `fix_rate`
- Auto-rollback: on regression, snapshot is restored and wave plan status reverted atomically

### 15.14 Frontend UI

- Retry button in diagnostic detail panel with auto-detected strategy label
- Strategy override dropdown (full_pipeline, from_gate_b, from_gate_b_enhanced, gate_e_only, method_level)
- Spinner + disabled state during retry
- Before/after comparison card showing delta for: gate_failed, compilation errors, semantic coverage, tests passed
- Error type breakdown chips (from `gate_d.result.iteration_telemetry`)
- Auto-rollback notification: "Auto-rolled back" message when regression detected
- Regression card: "Rollback to Previous" / "Keep Current" buttons when `regression_detected` and not auto-rolled-back
- Snapshot timeline in diagnostic panel (all snapshots with relative timestamp, error count, gate status, "Restore this version" button)
- Batch retry all failed button
- Conversion history timeline (retry history from wave plan)
- Toast notifications for success/failure/auto-rollback

---

## 16) Diagnostic Drilldown Feature (April 2026)

The Conversion Status Dashboard's file detail panel was enriched with a rich diagnostic drill-down view. When a user clicks a failed/partial file, the panel shows collapsible accordion sections with gate-level failure details, compilation errors with Java-to-COBOL traceability, semantic gaps, healing telemetry, and per-paragraph coverage.

### 16.1 Backend enrichment

`ConversionStatusService.enrich_with_conversion_health_card()` now adds a `diagnostics` object to each file entry containing:

- `gate_failed` — first failing gate name
- `compilation_errors` — structured list with java_file, line, column, message, cobol_paragraph
- `semantic_gaps` — overall coverage %, missing operations, warning count
- `healing_telemetry` — iterations, initial/final errors, oscillation, error families, manual review methods
- `paragraph_breakdown` — per-paragraph coverage with color coding (green/yellow/red)
- `test_summary` — tests run, failures, errors, Maven output snippet

### 16.2 Maven error parsing

`_parse_maven_error_lines()` regex-parses `[ERROR] /path/File.java:[line,col] message` lines and merges `symbol:` / `location:` continuation lines into the parent error's message. This was also fixed in `gate_d_deep_agent.py`'s `_parse_maven_output()` to enable correct error classification (IMPORT_POISON vs OTHER).

### 16.3 Java-to-COBOL traceability

`_map_error_to_cobol_paragraph()` reverse-maps Java method names from compilation errors to COBOL paragraph names using the naming convention (strip numeric prefix, camelCase, reserved word avoidance).

### 16.4 Frontend sections

| Section | Content | Default State |
|---------|---------|---------------|
| Gate Pipeline | Pass/fail indicators per gate | Expanded |
| Compilation Errors | File:line, message, COBOL paragraph trace badge | Expanded if Gate D failed |
| Semantic Gaps | Coverage bar, missing operations grouped by paragraph | Collapsed |
| Healing Attempts | Iterations, error delta, oscillation, error families | Collapsed |
| Paragraph Breakdown | Color-coded table (green 100%, yellow 50-99%, red <50%) | Collapsed |
| Test Summary | Tests run/failed/errors, Maven output snippet | Expanded if Gate E failed |

---

## 17) Gate D healing improvements (April 2026)

### 17.1 Maven error continuation line merging

`_parse_maven_output()` in `gate_d_deep_agent.py` now merges `[ERROR]   symbol:` and `[ERROR]   location:` continuation lines into the preceding error's `message` field. This enables `classify_error()` to see the full context (e.g. `"cannot find symbol; symbol: class DataAccessResourceFailureException; location: class ..."`) and correctly classify as `IMPORT_POISON` instead of `OTHER`.

### 17.2 Spring DAO exception import map

`_JDK_IMPORT_MAP` in `post_compilation_healing_module.py` was extended with common Spring DAO exceptions:

| Class | Import |
|-------|--------|
| `DataAccessException` | `org.springframework.dao.DataAccessException` |
| `DataAccessResourceFailureException` | `org.springframework.dao.DataAccessResourceFailureException` |
| `DataIntegrityViolationException` | `org.springframework.dao.DataIntegrityViolationException` |
| `DuplicateKeyException` | `org.springframework.dao.DuplicateKeyException` |
| `EmptyResultDataAccessException` | `org.springframework.dao.EmptyResultDataAccessException` |
| `IncorrectResultSizeDataAccessException` | `org.springframework.dao.IncorrectResultSizeDataAccessException` |

### 17.3 Output counts recomputation

`enrich_with_conversion_health_card()` now recomputes `output_counts` (successful/partial/failed) from the enriched file statuses after updating individual file entries. This fixes the mismatch where the overview showed "100% Success" but the file table showed a partial file.

---

## 18) Cross-document reference updates (April 2026 additions)

| Concern | Analysis Engine HLD section | Conversion Engine HLD section |
|---------|----------------------------|-------------------------------|
| Per-program retry | Analysis §8.3 (proxy), §17 (frontend) | §15 |
| Diagnostic drilldown | Analysis §17 (frontend tabs) | §16 |
| Gate D Maven parsing fix | — | §17.1 |
| Spring DAO import map | — | §17.2 |
| Output counts recomputation | — | §17.3 |
| Retry strategy selector | — | §15.1, §15.2, §15.3 |
| Retry orchestrator | — | §15.4, §15.5, §15.6 |
| Auto-rollback on regression | — | §15.6 |
| Fix-rate stop conditions | — | §15.7 |
| Method-level retry | — | §15.8 |
| Error scope guard | — | §15.2 |
| Comparison card UI | Analysis §17 (frontend) | §15.14 |

---

## 19) Retry Snapshot & Rollback (April 2026)

Disk-based snapshot-and-rollback mechanism for the per-program retry flow. Before each retry, the system captures a full snapshot of the program's generated files and reports. After retry, if regression is detected (error count increased), the user can rollback to the previous version.

### 19.1 SnapshotManager (`core/snapshot_manager.py`)

Standalone module with zero dependencies on RetryOrchestrator.

| Method | Description |
|--------|-------------|
| `create_snapshot(program_name, before_metrics)` | Copies `{PROGRAM}-module/` + reports into `.snapshots/{program}/{id}/`, writes `snapshot_manifest.json`, prunes old snapshots |
| `restore_snapshot(program_name, snapshot_id)` | Snapshots current state first (regressed version recoverable), then restores module dir + reports from snapshot |
| `list_snapshots(program_name)` | Returns manifest list sorted newest-first |
| `get_latest_snapshot_id(program_name)` | Returns most recent snapshot ID or None |

Directory layout:
```
output/{project}/{timestamp}/batch/repo/
├── {PROGRAM}-module/          ← live program module
├── .snapshots/
│   └── {PROGRAM}/
│       ├── 2026-04-04T20-30-00Z/
│       │   ├── module/        ← copy of {PROGRAM}-module/
│       │   ├── reports/       ← conversion_report.json, gate_d_feedback.json, etc.
│       │   └── snapshot_manifest.json
│       └── ...
```

### 19.2 Snapshot manifest schema

```json
{
  "snapshot_id": "2026-04-04T20-30-00Z",
  "program_name": "ORDINV",
  "created_at": "2026-04-04T20:30:00+00:00",
  "compilation_error_count": 6,
  "gate_failed": "Gate D",
  "semantic_coverage_pct": 95.3,
  "test_pass_count": 0,
  "is_active": false
}
```

### 19.3 RetryOrchestrator integration

`execute_retry()` now creates a snapshot between step 3 (before metrics) and step 7 (pipeline execution). `RetryResult` has two new fields:

| Field | Type | Description |
|-------|------|-------------|
| `rollback_available` | `bool` | True when a pre-retry snapshot was created |
| `latest_snapshot_id` | `Optional[str]` | The snapshot ID created before this retry |

### 19.4 Snapshot retention

Configurable via `SNAPSHOT_RETENTION_LIMIT` env var (default: 3). After each snapshot creation, oldest snapshots exceeding the limit are pruned.

### 19.5 API endpoints

**Conversion Engine (port 8001):**

| Method | Path | Description |
|--------|------|-------------|
| POST | `/rollback-program` | Restore a program from a snapshot. Concurrency guard (409 if IN_FLIGHT). Updates wave plan status. Emits SSE `rollback_complete` event. |
| GET | `/snapshots/{program_name}` | List snapshot history for a program (newest-first). |

**Analysis Engine (port 8000) — proxy:**

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/cobol/{project_id}/rollback-program` | Proxy to conversion engine. Re-enriches `conversion_status.json` after rollback. |
| GET | `/api/v1/cobol/{project_id}/snapshots/{program_name}` | Proxy snapshot listing. |

### 19.6 Frontend rollback controls

When `regression_detected` is true in the comparison card:
- "⏪ Rollback to Previous" button — calls rollback API, refreshes dashboard
- "✅ Keep Current" button — dismisses rollback option

Snapshot timeline in the diagnostic panel shows all snapshots with:
- Relative timestamp, error count, gate status
- "Active" badge on the currently deployed version
- "Restore this version" button on non-active snapshots

### 19.7 New files

| File | Layer |
|------|-------|
| `core/snapshot_manager.py` | Conversion Engine |
| `services/conversion_engine_client.py` (methods added) | Analysis Engine |

---

## 20) Improvement Roadmap Implementations (April 2026)

16 improvements from `architecture/IMPROVEMENT_ROADMAP_RETRY_AND_UI.md` implemented across both engines.

### 20.1 Engine improvements

| # | Feature | File(s) | Status |
|---|---------|---------|--------|
| §1.1 | Method-level retry | `core/retry_strategy.py` (METHOD_LEVEL enum), `core/retry_orchestrator.py` (`_write_method_scope_file`) | Done — §15.8 |
| §1.2 | Pre-inject compilation errors into LLM prompt | `core/retry_orchestrator.py` (`_write_retry_error_context`), `utils/prompt_builder.py` (`_build_prior_compilation_errors_section`), `core/runner.py` (sets `CONVERSION_OUTPUT_DIR` env var) | Done — §15.10 |
| §1.3 | Higher Gate D budget for retries | `core/retry_orchestrator.py` (`_write_retry_config_overrides`), `core/gate_d_budget.py` (reads overrides from `CONVERSION_OUTPUT_DIR`) | Done — §15.10 |
| §1.4 | Extended static import map | `core/post_compilation_healing_module.py` (`_JDK_IMPORT_MAP` — 26 new entries: Spring Web/Data/Security, Jakarta Validation, Apache Commons, Java Util extras) | Done — §17.2 |
| §1.5 | Retry history & diminishing returns | `core/retry_orchestrator.py` (`_check_diminishing_returns`, `DiminishingReturnsWarning`) | Done — §15.7 |
| §1.6 | Regression detection + auto-rollback | `core/retry_orchestrator.py` (`regression_detected`, `auto_rolled_back` fields on `RetryResult`) | Done — §15.6 |

### 20.2 UI improvements

| # | Feature | File(s) | Status |
|---|---------|---------|--------|
| §2.1 | Real-time conversion progress panel | `Frontend2/plan-conversion.html` (progress section), `Frontend2/plan-conversion.js` (`_showConversionProgressPanel`, `_hideConversionProgressPanel`) | Done |
| §2.2 | Error-to-COBOL source context | `Frontend2/conversion-status.js` (`renderErrorSourceContext`, `toggleErrorSourceContext`) | Done |
| §2.4 | Paragraph heatmap | `Frontend2/conversion-status.js` (`renderParagraphHeatmap`), `Frontend2/conversion-status.html` (CSS) | Done |
| §2.7 | Actionable error messages | `services/conversion_status_service.py` (`_explain_compilation_error`, `_get_error_explanation_patterns`), `Frontend2/conversion-status.js` (explanation display) | Done |
| §2.8 | Batch retry all failed | `Frontend2/conversion-status.js` (`renderBatchRetryButton`, `handleBatchRetry`) | Done |
| §2.9 | Export diagnostic report | `Frontend2/conversion-status.js` (`exportDiagnosticReport`), `Frontend2/conversion-status.html` (Export button) | Done |
| §2.10 | Conversion history timeline | `Frontend2/conversion-status.js` (`renderRetryHistorySection`), `services/conversion_status_service.py` (retry history from wave plan) | Done |

### 20.3 Dashboard consistency fixes

| Fix | Description | File |
|-----|-------------|------|
| Gate D error count | Uses `len(errors)` fallback when `compilation_errors` counter is stale | `services/conversion_status_service.py` |
| Breakdown recomputation | Per-category breakdown (COBOL Batch/CICS/JCL) recomputed after health card enrichment | `services/conversion_status_service.py` |
| Retry success status | `comp_status == "PASS"` branch sets file back to "success" after successful retry | `services/conversion_status_service.py` |
| Dashboard refresh after retry | `handleRetryClick` calls `loadConversionStatus()` in `finally` block | `Frontend2/conversion-status.js` |
| Artifacts cache reset | `artifactsData = null; artifactsLoaded = false` on every `loadConversionStatus()` call | `Frontend2/conversion-status.js` |
| Active tab re-fetch | If user is on a non-overview tab, artifacts re-fetch immediately after status reload | `Frontend2/conversion-status.js` |
| Duplicate modal fix | Removed duplicate `conversion-result-modal` div in `plan-conversion.html` | `Frontend2/plan-conversion.html` |
| Comparison card error types | Before/after error type breakdown chips (from `gate_d.result.iteration_telemetry`) | `core/retry_strategy.py`, `Frontend2/conversion-status.js` |

---

## 21) Cross-document reference updates (April 2026 — Snapshot & Roadmap)

| Concern | Analysis Engine HLD section | Conversion Engine HLD section |
|---------|----------------------------|-------------------------------|
| Snapshot & Rollback | Analysis §8.3 (proxy), §17 (frontend) | §19 |
| SnapshotManager | — | §19.1 |
| Rollback API | Analysis proxy endpoints | §19.5 |
| Rollback UI | Analysis §17 (frontend) | §19.6 |
| Improvement Roadmap (engine) | — | §20.1 |
| Improvement Roadmap (UI) | Analysis §17 (frontend) | §20.2 |
| Dashboard consistency fixes | Analysis §17 | §20.3 |

---

## 22) Error Data Consistency Fix (April 2026)

### 22.1 Problem: Gate D errors not in compilation_report.programs

The conversion engine writes error data to two separate locations in `conversion_report.json`:
- `compilation_report.programs.<NAME>` — populated by `compilation_manager.py` (file-level compilation)
- `gate_d.result` — populated by the deep agent after healing iterations

When Gate D's deep agent runs (the primary path), it writes `final_error_count` and `iteration_telemetry` to `gate_d.result`, but `compilation_report.programs.<NAME>.errors` stays empty (`[]`) and `compilation_errors` stays `0`. This caused all downstream consumers to show 0 errors.

### 22.2 Fix: `_sync_gate_d_errors_to_compilation_report()`

New method in `core/generator.py` that runs in the `finally` block of `generate_all()`, right before `_write_conversion_report()`. It copies `gate_d.result.final_error_count` into `compilation_report.programs.<NAME>.compilation_errors` when the existing count is 0 but Gate D has data.

### 22.3 Analysis engine fallback chain

`_parse_compilation_errors()` in `conversion_status_service.py` now has a 3-tier fallback:

1. `compilation_report.programs.<NAME>.errors` — structured error list (primary)
2. Maven output parsing from `gate_e.test_result.output` — extracts `[ERROR]` lines
3. `gate_d.result.final_error_count` + `gate_d_feedback.error_patterns` — extracts error messages from feedback patterns, filtering Maven boilerplate

### 22.4 Frontend error display

| Location | What shows | Source |
|----------|-----------|--------|
| File table badge | `4 errors` (red pill) | `max(compilation_errors.length, healing_telemetry.final_error_count)` |
| Detail panel header | `❌ 4 compilation errors` + category labels | Same count + `healing_telemetry.error_families` keys (no counts) |
| Gate Pipeline row | `4 error(s), 1 healing attempt(s)` | `compilation_report.programs.<NAME>.compilation_errors` (now synced) |
| Compilation Errors accordion | Individual error cards with messages | `diagnostics.compilation_errors` list |
| Healing telemetry section | `Initial: 4, Final: 4, Oscillation: Yes` | `diagnostics.healing_telemetry` |

Error categories (OTHER, CONTRACT_MISMATCH, TYPE_DRIFT) are shown as labels only — they represent unique error patterns, not individual error counts, so they don't sum to the total.

---

## 23) Dashboard Error Count & Expand Panel (April 2026)

### 23.1 Error count badge in file table

When a file has status `partial` or `failed`, a red badge shows the error count next to the status: `⚠️ Partial 4 errors`. Uses `getErrorCountBadge()` in `conversion-status.js`.

### 23.2 Error summary in detail panel header

When clicking a partial/failed file, the detail panel header shows:
- Total error count: `❌ 4 compilation errors`
- Error category labels: `OTHER  CONTRACT_MISMATCH` (no counts, just names)

Uses `getErrorSummaryBlock()` in `conversion-status.js`.

### 23.3 Expandable detail panel

The file detail slide-out panel (500px default) now has an expand button (⛶) next to the close button. Clicking it toggles the panel to 85% viewport width for better readability of diagnostic data. CSS class `.detail-panel.expanded` in `conversion-status.html`.

---

## 24) Cross-document reference updates (April 2026 — Error Consistency)

| Concern | Analysis Engine HLD section | Conversion Engine HLD section |
|---------|----------------------------|-------------------------------|
| Gate D error sync | — | §22.1, §22.2 |
| Error fallback chain | Analysis §17 (enrichment) | §22.3 |
| Error count badge | Analysis §17 (frontend) | §23.1 |
| Error summary header | Analysis §17 (frontend) | §23.2 |
| Expandable detail panel | Analysis §17 (frontend) | §23.3 |
| `.gitignore` updates | — | §24 (output dirs, .DS_Store, target/) |

---

## 25) Repair Engine V3 (April 2026)

Four improvements to the retry/healing pipeline based on the Retry Strategy V2 design review and manager feedback. Spec: `.kiro/specs/repair-engine-v3/`.

### 25.1 Error Root Cause Collapsing

`core/error_collapser.py` — `ErrorCollapser` groups cascading compilation errors by their root symbol before any fix attempt. A single missing import can cause 12+ "cannot find symbol" errors; collapsing identifies the root cause so the system fixes 1 error instead of 12.

```text
Raw errors (14)
    │
    ▼
ErrorCollapser.collapse(errors)
    │
    ├─ Extract root_symbol from each error message
    ├─ Group by root_symbol → ErrorGroup(primary, derivatives[])
    ├─ Sort by derivative count (descending)
    │
    ▼
Collapsed root causes (4)
    │
    ▼
Fix primary causes → recompile → re-collapse remaining
```

Integration point: `gate_d_deep_agent.py` invokes the collapser in the observe phase before passing errors to the plan phase. Logs collapse ratio (e.g. "Collapsed 14 errors into 4 root causes").

Round-trip property: collapsing then extracting all primary + derivative errors produces a set equal to the original error list (no errors lost or duplicated).

### 25.2 Auto-Rollback on Regression

When the `RetryOrchestrator` detects that post-retry error count exceeds pre-retry error count and a snapshot exists, it automatically invokes `SnapshotManager.restore_snapshot()` with the pre-retry snapshot ID.

`RetryResult` has two new fields:
- `auto_rolled_back: bool` (default False)
- `rollback_reason: Optional[str]` (default None)

Behavior:
- Auto-rollback triggers when `error_count_after > error_count_before` and `error_count_before > 0`
- Wave plan status is restored to pre-retry status (not marked FAILED with regressed count)
- If `restore_snapshot()` fails, `auto_rolled_back` stays False and `regression_detected` is True (user can manually rollback)
- Skipped when pre-retry error count is zero

### 25.3 Error Scope Guard

`retry_strategy.py` → `load_before_snapshot()` now classifies each error's Error_Family and determines whether the error set is class-level or method-local.

| Error Families | Scope | Behavior |
|---|---|---|
| All IMPORT_POISON or "package does not exist" | `class_level` | All methods regenerated (freeze is counterproductive) |
| All CONTRACT_MISMATCH, TYPE_DRIFT, CONSTRUCTOR, ARITHMETIC | `method_local` | Only failed methods regenerated, working methods frozen |
| Mixed | `class_level` | Class-level takes precedence |
| Empty | `none` | No errors to scope |

`retry_orchestrator.py` writes `retry_method_scope.json` with `scope` and `failed_methods` fields. When scope is `class_level`, `failed_methods` is empty (regenerate all).

### 25.4 Improved Stop Conditions

Fix-rate-based stop logic replaces the previous retry-count-only check.

- Fix rate = `(errors_before - errors_after) / errors_before` when `errors_before > 0`
- When fix rate < 10% for two consecutive retry attempts → `DiminishingReturnsWarning` raised
- Fix rate history persisted in wave plan retry history entries
- Regression (negative fix rate) recorded as 0%
- Fewer than 2 retry attempts → skip fix-rate check

`_check_diminishing_returns()` in `retry_orchestrator.py` uses fix rate history instead of only checking retry count.

### 25.5 New/modified files

| File | Change |
|------|--------|
| `core/error_collapser.py` | NEW — ErrorCollapser, ErrorGroup, collapse summary |
| `core/retry_orchestrator.py` | Auto-rollback logic, fix-rate tracking, scope guard integration |
| `core/retry_strategy.py` | Error scope classification, fix-rate fields in before snapshot |

---

## 26) Dependency-Aware Healing (April 2026)

Integrates the Maven dependency-graph infrastructure from `maven_module_dependency_validator.py` into the post-compilation healing pipeline. Spec: `.kiro/specs/dependency-aware-healing/`.

### 26.1 DependencyResolver (`core/dependency_resolver.py`)

NEW module that wraps Maven validator functions and exposes them to `PostCompilationHealingModule` for dependency-aware healing decisions. Three capabilities:

1. **POM-dependency-aware import injection** — before injecting an import, verifies the target module is a declared POM dependency and auto-adds it if missing via `_add_dependency_to_pom`.
2. **Package→module map resolution** — uses `_build_package_to_module_map` to resolve ambiguous class names instead of brute-force `rglob` scan. Priority heuristic tiebreaker: domain > repository > model > other > service.
3. **Dependency-aware type inference** — scans dependent module source files for real type signatures (field declarations, method return types) instead of relying solely on `enhanced_registry`.

All caches (POM deps, package map, type signatures) are scoped to a single healing pass and cleared via `reset()`.

### 26.2 Integration into PostCompilationHealingModule

```text
PostCompilationHealingModule
    │
    ├─ __init__: accepts optional project_root, group_id
    ├─ _get_resolver(project_path): lazy init DependencyResolver
    │
    ├─ heal_compilation_errors / heal_parsed_errors:
    │     resolver = _get_resolver(project_path)
    │     if resolver: resolver.reset()  ← clear caches per pass
    │
    ├─ _heal_missing_import (enhanced):
    │     1. Try DependencyResolver.resolve_import() → map-based resolution
    │     2. If found: ensure_pom_dependency() → verify/add POM dep
    │     3. If POM dep fails: skip import, log WARNING
    │     4. Fallback: existing _discover_import_in_project scan
    │
    └─ _heal_type_mismatch (enhanced):
          1. Try DependencyResolver.extract_type_signature()
          2. If found: use real type from dependent module source
          3. Fallback: existing enhanced_registry + regex inference
```

Fully backward-compatible: when `project_root` is not provided or no parent `pom.xml` exists, the healing module operates exactly as before.

### 26.3 Data models

| Dataclass | Purpose |
|-----------|---------|
| `TypeSignature` | Parsed type from Java source (class, member, kind, type_str, module) |
| `ImportResolution` | Resolution result (fqn, source_module, resolution_path, pom_dependency_added) |
| `DependencyResolverState` | Per-pass cached state (pom_deps_cache, pkg_module_map, type_sig_cache) |

### 26.4 Architecture diagram update

```text
Gate D Pipeline (updated)
    │
    ├─ ErrorCollapser (§25.1)
    │     Collapse cascading errors → root causes
    │
    ├─ PostCompilationHealingModule
    │     │
    │     ├─ DependencyResolver (§26.1)
    │     │     ├─ POM dep check/add → _add_dependency_to_pom
    │     │     ├─ Package→module map → resolve ambiguous classes
    │     │     └─ Type signature scan → real types from dep modules
    │     │
    │     ├─ 18+ deterministic healers (existing)
    │     │     Import injection, type casting, duplicate removal,
    │     │     brace balance, expression repair, etc.
    │     │
    │     └─ Fallback: file-system scan (_discover_import_in_project)
    │
    ├─ Gate D Deep Agent (LLM healing)
    │     Observe → Plan → Act loop with budget governor
    │
    └─ Snapshot/rollback on regression (§19, §25.2)
```

### 26.5 Test coverage

69 tests across 6 test files:
- 8 property-based tests (Hypothesis, 100 examples each) covering all 8 design correctness properties
- 61 unit tests covering POM caching, import resolution, type signatures, edge cases, logging verification

### 26.6 New/modified files

| File | Change |
|------|--------|
| `core/dependency_resolver.py` | NEW — DependencyResolver, data models, all resolution logic |
| `core/post_compilation_healing_module.py` | MODIFIED — lazy resolver init, enhanced _heal_missing_import, enhanced _heal_type_mismatch, pass-boundary reset |
| `tests/test_dependency_resolver_properties.py` | NEW — 8 Hypothesis property tests |
| `tests/test_dependency_resolver_pom.py` | NEW — POM caching + ensure_pom_dependency unit tests |
| `tests/test_dependency_resolver_resolve_import.py` | NEW — resolve_import + package map unit tests |
| `tests/test_dependency_resolver_type_signatures.py` | NEW — type signature scanning unit tests |
| `tests/test_dependency_resolver_edge_cases.py` | NEW — edge case unit tests (no POM, backward compat, lazy init) |
| `tests/test_dependency_resolver_logging.py` | NEW — logging verification unit tests |

---

## 27) Updated directory tree additions (April 2026 — Repair Engine V3 + Dependency-Aware Healing)

Files added to `core/` since §13:

| File | Purpose |
|------|---------|
| `error_collapser.py` | Error root cause collapsing — groups cascading errors by root symbol (§25.1) |
| `dependency_resolver.py` | Dependency-aware healing resolver — POM dep check, package→module map, type signature extraction (§26.1) |
| `snapshot_manager.py` | Disk-based snapshot/rollback for retry (§19.1, §15.6) |
| `retry_strategy.py` | Retry strategy selector — gate→strategy mapping, error scope guard, before-snapshot capture (§15.1–§15.3) |
| `retry_orchestrator.py` | Retry orchestrator — full lifecycle, wave plan helpers, auto-rollback, fix-rate stop conditions (§15.4–§15.13) |
| `compile_log_parser.py` | Compilation log parsing utilities |
| `shared_copybook_detector.py` | Shared copybook detection for DTO deduplication (Gate A Phase 3) |
| `project_hierarchy_analyzer.py` | Project hierarchy analysis |
| `system_dependency_graph.py` | System-level dependency graph |

---

## 28) Updated Gate D execution flow (ASCII, April 2026)

```text
Gate D entry (heal_compilation_errors / heal_parsed_errors)
    │
    ├─ 1. DependencyResolver lazy init (if project_root + parent pom.xml)
    │     └─ resolver.reset() — clear per-pass caches
    │
    ├─ 2. ErrorCollapser.collapse(raw_errors)
    │     └─ 14 errors → 4 root causes (log collapse ratio)
    │
    ├─ 3. For each root cause (sorted by derivative count):
    │     │
    │     ├─ _heal_missing_import (enhanced):
    │     │     ├─ DependencyResolver.resolve_import() → map-based
    │     │     │     ├─ Unique match → inject import
    │     │     │     ├─ Ambiguous → POM-dep preferred → priority heuristic
    │     │     │     └─ No match → fallback to rglob scan
    │     │     ├─ DependencyResolver.ensure_pom_dependency()
    │     │     │     ├─ Same module → skip check
    │     │     │     ├─ Dep exists → proceed
    │     │     │     ├─ Dep missing → _add_dependency_to_pom → update cache
    │     │     │     └─ Add failed → skip import, log WARNING
    │     │     └─ _inject_import() if resolved
    │     │
    │     ├─ _heal_type_mismatch (enhanced):
    │     │     ├─ DependencyResolver.extract_type_signature()
    │     │     │     └─ Scan POM-dep module sources for real type
    │     │     └─ Fallback: enhanced_registry + regex inference
    │     │
    │     └─ 16 other deterministic healers (unchanged)
    │
    ├─ 4. Recompile → re-collapse remaining errors
    │
    ├─ 5. Gate D Deep Agent (LLM healing if deterministic healers insufficient)
    │
    └─ 6. Snapshot best state / rollback on regression
```

---

## 29) Cross-document reference updates (April 2026 — Repair Engine V3 + Dependency-Aware Healing)

| Concern | Analysis Engine HLD section | Conversion Engine HLD section |
|---------|----------------------------|-------------------------------|
| Error root cause collapsing | — | §25.1 |
| Auto-rollback on regression | — | §25.2 |
| Error scope guard | — | §25.3 |
| Improved stop conditions | — | §25.4 |
| DependencyResolver | — | §26.1 |
| Dependency-aware healing integration | — | §26.2 |
| Updated Gate D flow | — | §28 |
| Spec: repair-engine-v3 | — | `.kiro/specs/repair-engine-v3/` |
| Spec: dependency-aware-healing | — | `.kiro/specs/dependency-aware-healing/` |


## 30) Retry Engine V2 — Consolidated Architecture (April 2026)

This section provides a unified architectural view of the retry engine as implemented. It consolidates §15 (Per-Program Retry), §19 (Snapshot & Rollback), and §25 (Repair Engine V3) into a single reference with diagrams. Full detail: [`architecture/retryv2_architecture.md`](./retryv2_architecture.md).

### 30.1 System Context

```text
┌─────────────────────────────────────────────────────────────────────────────┐
│                         RETRY ENGINE — SYSTEM CONTEXT                        │
│                                                                             │
│  ┌──────────┐    POST /retry-program     ┌────────────────────────────────┐ │
│  │ Frontend │ ──────────────────────────▶ │  Conversion API (:8001)        │ │
│  │ Dashboard│ ◀────── SSE events ──────── │  api/app.py                    │ │
│  └──────────┘    RetryResult JSON        └──────────┬─────────────────────┘ │
│                                                      │                      │
│                                                      ▼                      │
│                                           ┌──────────────────────┐          │
│                                           │  RetryOrchestrator   │          │
│                                           │  (single program)    │          │
│                                           └─────────┬────────────┘          │
│                                                     │                       │
│                          ┌──────────────────────────┼──────────────────┐    │
│                          ▼                          ▼                  ▼    │
│               ┌──────────────────┐    ┌──────────────────┐  ┌────────────┐ │
│               │ ConversionEngine │    │ SnapshotManager  │  │ wave_plan  │ │
│               │ (scoped to 1     │    │ (create/restore/ │  │ .json      │ │
│               │  program's IR)   │    │  method extract) │  │ (FileLock) │ │
│               └────────┬─────────┘    └──────────────────┘  └────────────┘ │
│                        │                                                    │
│           ┌────────────┼────────────┐                                       │
│           ▼            ▼            ▼                                       │
│    ┌────────────┐ ┌─────────┐ ┌─────────┐                                 │
│    │ Service    │ │ Gate C  │ │ Gate D  │                                 │
│    │ Generator  │ │ Type    │ │ Compile │                                 │
│    │ (freeze or │ │ Check   │ │ + Heal  │                                 │
│    │  regen)    │ │         │ │         │                                 │
│    └────────────┘ └─────────┘ └─────────┘                                 │
└─────────────────────────────────────────────────────────────────────────────┘
```

### 30.2 Retry Lifecycle

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│                     RETRY LIFECYCLE (execute_retry)                           │
│                                                                              │
│  STEP 1: PRECONDITION CHECKS                                                │
│  ┌───────────────────────────────────────────────────────────────────────┐   │
│  │  is_shared_module_frozen()?  ── NO ──▶ HTTP 409                      │   │
│  │  program status IN_FLIGHT?   ── YES ─▶ HTTP 409                      │   │
│  │  fix_rate < 10% last 2?      ── YES ─▶ HTTP 422                      │   │
│  └───────────────────────────────────────────────────────────────────────┘   │
│       │                                                                      │
│       ▼                                                                      │
│  STEP 2: CAPTURE STATE + SELECT STRATEGY                                     │
│  ┌───────────────────────────────────────────────────────────────────────┐   │
│  │  before = load_before_snapshot(program)                               │   │
│  │     → gate_failed, compilation_error_count, error_types,              │   │
│  │       error_scope, semantic_coverage_pct, test_pass_count             │   │
│  │  snapshot_id = SnapshotManager.create_snapshot(program)               │   │
│  │  strategy = select_retry_strategy(program)                            │   │
│  └───────────────────────────────────────────────────────────────────────┘   │
│       │                                                                      │
│       ▼                                                                      │
│  STEP 3: LOCK + NOTIFY                                                       │
│  ┌───────────────────────────────────────────────────────────────────────┐   │
│  │  _set_program_status(program, "IN_FLIGHT")  ◄── FileLock             │   │
│  │  _emit_event({ event_type: "retry_start" })                          │   │
│  └───────────────────────────────────────────────────────────────────────┘   │
│       │                                                                      │
│       ▼                                                                      │
│  STEP 4: EXECUTE PIPELINE                                                    │
│  ┌───────────────────────────────────────────────────────────────────────┐   │
│  │  _run_pipeline(program, strategy)                                     │   │
│  │     → write retry artifacts (error context, config overrides, scope)  │   │
│  │     → run_conversion(program_name=X)  ◄── single-program scope       │   │
│  │     → ServiceGenerator freezes or regenerates per method              │   │
│  │     → Gate B → C → D → E                                             │   │
│  └───────────────────────────────────────────────────────────────────────┘   │
│       │                                                                      │
│       ▼                                                                      │
│  STEP 5: COMPARE + AUTO-ROLLBACK                                             │
│  ┌───────────────────────────────────────────────────────────────────────┐   │
│  │  err_before vs err_after                                              │   │
│  │     ├── err_after > err_before → restore snapshot, revert status      │   │
│  │     └── err_after <= err_before → keep result                         │   │
│  └───────────────────────────────────────────────────────────────────────┘   │
│       │                                                                      │
│       ▼                                                                      │
│  STEP 6: RECORD + RETURN                                                     │
│  ┌───────────────────────────────────────────────────────────────────────┐   │
│  │  _append_retry_history(program, strategy, fix_rate)                   │   │
│  │  _emit_event({ event_type: "retry_complete" })                        │   │
│  │  return RetryResult                                                   │   │
│  └───────────────────────────────────────────────────────────────────────┘   │
└──────────────────────────────────────────────────────────────────────────────┘
```

### 30.3 Strategy Selection

```text
  conversion_report.json → gate_failed
       │
       ├── Gate A/B ──▶ FULL_PIPELINE  (re-run A→E, all methods)
       ├── Gate C   ──▶ FROM_GATE_B    (B→E, all methods, type hints)
       ├── Gate D   ──▶ FROM_GATE_B_ENHANCED (B→E, feedback + learning cache)
       ├── Gate E   ──▶ GATE_E_ONLY    (tests only, no regen)
       └── Override ──▶ METHOD_LEVEL   (freeze working methods, regen failed only)
```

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


### 30.4 Method-Level Freeze Architecture

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│                    METHOD-LEVEL FREEZE FLOW                                   │
│                                                                              │
│  A: SCOPE DETERMINATION (RetryOrchestrator)                                  │
│  ┌───────────────────────────────────────────────────────────────────────┐   │
│  │  load_before_snapshot() classifies error_scope:                       │   │
│  │                                                                       │   │
│  │  CLASS-LEVEL errors:              METHOD-LOCAL errors:                │   │
│  │  • IMPORT_POISON                  • CONTRACT_MISMATCH                │   │
│  │  • Missing Package                • TYPE_DRIFT                       │   │
│  │  • Missing Import                 • CONSTRUCTOR / ARITHMETIC         │   │
│  │  → ALL methods regenerated        → ONLY failed methods regenerated  │   │
│  │                                                                       │   │
│  │  _write_method_scope_file() → retry_method_scope.json:               │   │
│  │  { scope: "method_local", failed_methods: ["checkInventory", ...] }  │   │
│  └───────────────────────────────────────────────────────────────────────┘   │
│       │                                                                      │
│       ▼                                                                      │
│  B: FROZEN CACHE BUILD (ServiceGenerator)                                    │
│  ┌───────────────────────────────────────────────────────────────────────┐   │
│  │  _load_retry_method_scope() → validates program_name, returns scope  │   │
│  │  _build_frozen_method_cache() → SnapshotManager extracts methods     │   │
│  │     from {Program}Service.java via brace-counting parser             │   │
│  │     → Dict[method_name, full_method_body_string]                     │   │
│  └───────────────────────────────────────────────────────────────────────┘   │
│       │                                                                      │
│       ▼                                                                      │
│  C: PER-PARAGRAPH DECISION LOOP                                             │
│  ┌───────────────────────────────────────────────────────────────────────┐   │
│  │  ORDINV: 10 paragraphs/methods                                        │   │
│  │                                                                       │   │
│  │  initProgram      ── NOT in failed_methods ──▶ FROZEN ✅  (no LLM)   │   │
│  │  validateOrder    ── NOT in failed_methods ──▶ FROZEN ✅  (no LLM)   │   │
│  │  checkInventory   ── IN failed_methods     ──▶ REGEN  🔄  (LLM)     │   │
│  │  updateInventory  ── IN failed_methods     ──▶ REGEN  🔄  (LLM)     │   │
│  │  insertOrder      ── NOT in failed_methods ──▶ FROZEN ✅  (no LLM)   │   │
│  │  insertBackorder  ── NOT in failed_methods ──▶ FROZEN ✅  (no LLM)   │   │
│  │  writeUpdated     ── NOT in failed_methods ──▶ FROZEN ✅  (no LLM)   │   │
│  │  handleError      ── NOT in failed_methods ──▶ FROZEN ✅  (no LLM)   │   │
│  │  closeFiles       ── NOT in failed_methods ──▶ FROZEN ✅  (no LLM)   │   │
│  │  mainLoop         ── NOT in failed_methods ──▶ FROZEN ✅  (no LLM)   │   │
│  │                                                                       │   │
│  │  Result: 8 frozen + 2 regenerated = ~$0.20 cost, 0% regression risk  │   │
│  │                                                                       │   │
│  │  Fallback: if frozen method not in snapshot → LLM regen (logged)     │   │
│  └───────────────────────────────────────────────────────────────────────┘   │
│       │                                                                      │
│       ▼                                                                      │
│  D: AUDIT TRACE → method_freeze_trace.json                                   │
│     { frozen_methods: [...], regenerated_methods: [...], total_methods: 10 } │
└──────────────────────────────────────────────────────────────────────────────┘
```

### 30.5 Auto-Rollback Decision

```text
  After pipeline completes:

  err_before vs err_after
       │
       ├── err_after > err_before (REGRESSION)
       │      → SnapshotManager.restore_snapshot()
       │      → revert wave_plan status to pre-retry
       │      → auto_rolled_back = True
       │      → rollback_reason = "Regression: 4 → 34 errors"
       │
       └── err_after <= err_before (IMPROVEMENT or SAME)
              → set status = CONVERTED or FAILED
              → snapshot kept for manual rollback
              → rollback_available = True

  Guarantee: retries never leave the program in a worse state.
```

### 30.6 Snapshot Manager

```text
  output_dir/
  ├── ordinv-module/                     ◄── live program module
  │   └── src/main/java/...
  ├── snapshots/                         ◄── snapshot storage
  │   └── ORDINV/
  │       ├── snap_20260406_143022_a1b2/
  │       │   ├── manifest.json          ◄── timestamp + before_metrics
  │       │   ├── src/                   ◄── full copy of module src/
  │       │   └── reports/               ◄── compilation.log, etc.
  │       └── (up to retention_limit snapshots, default 3)
  └── active_snapshot_ORDINV.json        ◄── pointer to latest snapshot

  Operations:
  • create_snapshot()  → copytree src + reports, write manifest, prune old
  • restore_snapshot() → rm live src, copytree from snapshot, restore reports
  • read_all_methods_from_snapshot() → parse Java, extract method bodies
```

### 30.7 Concurrency Model

```text
  wave_plan.json is the single source of truth for program status.
  All access serialized via FileLock (backoff: 1s → 2s → 4s → RuntimeError).

  Status transitions:
  FAILED/CONVERTED → IN_FLIGHT → CONVERTED/FAILED
                                → {previous status} (auto-rollback)

  Concurrent retry on same program → HTTP 409 ConcurrencyConflict
  Concurrent retries on different programs → allowed
```

### 30.8 End-to-End Sequence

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
   │                  │                     │ 1. preconditions   │                   │                  │
   │                  │                     │ 2. before snapshot │                   │                  │
   │                  │                     │──────────────────────────────────────────────────────────▶│
   │                  │                     │◀──────────────────────────────────────────────────────────│
   │                  │                     │ 3. select strategy │                   │                  │
   │  SSE: retry_     │                     │    set IN_FLIGHT   │                   │                  │
   │  start           │◀───────────────────│    write artifacts │                   │                  │
   │◀─────────────────│                     │                    │                   │                  │
   │                  │                     │ 4. run_conversion()│                   │                  │
   │                  │                     │───────────────────▶│                   │                  │
   │                  │                     │                    │ generate_all()    │                  │
   │                  │                     │                    │──────────────────▶│                  │
   │                  │                     │                    │                   │ read scope file  │
   │                  │                     │                    │                   │ build frozen     │
   │                  │                     │                    │                   │ cache            │
   │                  │                     │                    │                   │─────────────────▶│
   │                  │                     │                    │                   │◀─────────────────│
   │                  │                     │                    │                   │ per method:      │
   │                  │                     │                    │                   │ frozen → reuse   │
   │                  │                     │                    │                   │ failed → LLM     │
   │                  │                     │                    │◀─────────────────│                  │
   │                  │                     │                    │ Gate C → D → E    │                  │
   │                  │                     │◀──────────────────│ return summary    │                  │
   │                  │                     │                    │                   │                  │
   │                  │                     │ 5. compare errors  │                   │                  │
   │                  │                     │    regression?     │                   │                  │
   │                  │                     │    YES → restore   │                   │                  │
   │                  │                     │──────────────────────────────────────────────────────────▶│
   │                  │                     │    NO → keep       │                   │                  │
   │                  │                     │◀──────────────────────────────────────────────────────────│
   │                  │                     │ 6. update wave_plan│                   │                  │
   │  SSE: retry_     │                     │    append history  │                   │                  │
   │  complete         │◀───────────────────│                    │                   │                  │
   │◀─────────────────│                     │                    │                   │                  │
   │  200 OK          │  RetryResult        │                    │                   │                  │
   │◀─────────────────│◀───────────────────│                    │                   │                  │
```

### 30.9 Retry File Artifacts

```text
  WRITTEN by retry engine:
  ├── retry_error_context.json         prior errors for Gate B prompt
  ├── retry_config_overrides.json      higher Gate D budget (max_iterations: 3→6)
  ├── retry_method_scope.json          failed methods list (METHOD_LEVEL only)
  ├── method_freeze_trace.json         freeze audit log
  ├── active_snapshot_{PROGRAM}.json   pointer to latest snapshot
  └── snapshots/{PROGRAM}/snap_{id}/   manifest + src + reports

  READ by retry engine:
  ├── wave_plan.json                   status, history, retry count
  ├── conversion_report.json           gate_failed, errors, telemetry
  ├── gate_d_feedback.json             error patterns for prompts
  ├── semantic_equivalence_report.json coverage metrics
  └── testing_report.json              test pass/fail counts
```

### 30.10 Component Ownership

| Module | Responsibility |
|--------|---------------|
| `api/app.py` | `POST /retry-program` endpoint, HTTP error mapping, async delegation |
| `core/retry_orchestrator.py` | Full retry lifecycle, wave plan locking, auto-rollback, SSE events, history tracking |
| `core/retry_strategy.py` | Strategy enum, auto-detect from gate_failed, before-snapshot capture, error scope classification |
| `core/snapshot_manager.py` | Create/restore/list/prune snapshots, Java method extraction for freeze |
| `core/runner.py` | `run_conversion()` single-program scoped execution |
| `generators/service_generator.py` | Method scope file reading, frozen cache build, per-paragraph freeze/regen loop, freeze trace |
| `core/error_collapser.py` | Error root cause collapsing (§25.1) |

### 30.11 Cross-references

| Topic | Section |
|-------|---------|
| Per-program retry (full detail) | §15 |
| Snapshot & rollback mechanism | §19 |
| Repair Engine V3 improvements | §25 |
| Dependency-aware healing | §26 |
| Updated Gate D flow | §28 |
| Standalone retry architecture doc | [`architecture/retryv2_architecture.md`](./retryv2_architecture.md) |
| V2 design proposal | [`architecture/RETRY_STRATEGY_V2_DESIGN.md`](./RETRY_STRATEGY_V2_DESIGN.md) |
| Improvement roadmap | [`architecture/IMPROVEMENT_ROADMAP_RETRY_AND_UI.md`](./IMPROVEMENT_ROADMAP_RETRY_AND_UI.md) |
