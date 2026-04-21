# Analysis Engine — Low-Level Design (LLD)

**Version:** 2.0  
**Date:** March 13, 2026  
**Engine:** COBOL Analysis Engine (Port 8000)  
**Root:** `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/`

---

## 1. Directory Structure

```
backend_engine_cbl_java/
├── main.py                          # FastAPI app entry point, lifespan management
├── api/
│   ├── models/
│   │   ├── schemas.py               # Pydantic request/response models
│   │   └── job_schemas.py           # Async job schemas
│   ├── routers/
│   │   ├── projects.py              # Project CRUD endpoints
│   │   ├── auth.py                  # Session-based authentication
│   │   ├── analysis_jobs.py         # Async analysis job management
│   │   └── cobol_conversion_modular.py  # Primary router (50+ endpoints)
│   └── services/                    # API-level service wrappers
├── config/
│   ├── config.yaml                  # Main configuration
│   ├── config_loader.py             # YAML config loader with env overrides
│   └── type_mappings.json           # COBOL → Java type mappings
├── core/                            # Core analysis logic (40+ modules)
├── helpers/                         # COBOL AST extraction helpers
├── llm_config/                      # LLM provider abstraction
├── modules/                         # High-level module interfaces
│   ├── analysis/                    # Parse → IR → Summary pipeline
│   ├── batch/                       # Repository-level batch analysis
│   ├── generation/                  # Java code generation (legacy, archived)
│   ├── ingestion/                   # Project file ingestion
│   └── testing/                     # Test generation module
├── parsers/                         # COBOL parser implementations
├── services/                        # Business services (30+ files)
├── shared/                          # Shared models, exceptions, interfaces
└── utils/                           # Logging, observability, helpers

# Shared IR Schema (repository root)
ir-schema/
├── pyproject.toml                   # Package metadata (pip install -e .)
├── ir_schema/
│   ├── __init__.py
│   ├── models.py                    # Canonical IR model classes (IRField, IRFieldGroup, IRRecord, etc.)
│   ├── version.py                   # IR_SCHEMA_VERSION = "2.1", MIN_SUPPORTED_VERSION = "2.1"
│   └── validators.py               # validate_ir(), validate_type_resolution_fields()
└── tests/
    ├── test_validators.py
    └── test_type_resolution_properties.py
```

---

## 2. Entry Point — `main.py`

```python
# Lifespan sequence:
async def lifespan(app):
    # 1. Setup logging (single file: logs/conversion.log)
    # 2. Display LLM info (provider, model, endpoint)
    # 3. Check Docker health (for ANTLR parser container)
    # 4. Scan existing projects into projects_db
    # 5. Start ConversionEngineManager subprocess
    # 6. Register atexit cleanup handler
    yield
    # 7. Stop ConversionEngineManager
```

FastAPI app mounts:
- `cobol_conversion_modular` router at `/api/v1/cobol`
- `projects` router at `/api/v1/projects`
- `auth` router at `/api/v1/auth`
- `analysis_jobs` router at `/api/v1/analysis`
- Static files for Frontend2 SPA

---

## 3. API Layer Detail

### 3.1 `cobol_conversion_modular.py` — Primary Router

This is the largest file (~3800 lines) containing all conversion-related endpoints:

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/convert` | POST | Start single-program conversion |
| `/batch-convert` | POST | Start batch/repository conversion |
| `/parse` | POST | Parse COBOL to AST only |
| `/{project_id}/ast` | GET | Retrieve AST JSON |
| `/{project_id}/ast/html` | GET | Retrieve AST as HTML visualization |
| `/{project_id}/status/{task_id}` | GET | Get conversion task status |
| `/{project_id}/status/latest` | GET | Get latest conversion status |
| `/{project_id}/conversion-status` | GET | Get overall conversion status |
| `/{project_id}/dna` | GET | Get Project DNA (metrics, risk, ROI) |
| `/{project_id}/risk-assessment` | GET | Get risk assessment report |
| `/{project_id}/validation-framework` | GET | Get Equivalic validation results |
| `/{project_id}/converted-code` | GET | Get converted Java code (single) |
| `/{project_id}/all-converted-code` | GET | Get all converted Java files |
| `/{project_id}/issues/analyze` | POST | Analyze code issues |
| `/{project_id}/issues` | GET | Get issues analysis results |
| `/{project_id}/refine` | POST | Refine converted code |
| `/{project_id}/tests/generate` | POST | Generate test cases |
| `/{project_id}/tests/status` | GET | Get test generation status |
| `/{project_id}/tests/files` | GET | Get generated test files |
| `/{project_id}/script/analyze` | POST | Analyze JCL/CICS scripts |
| `/{project_id}/script/analysis` | GET | Get script analysis results |
| `/{project_id}/statistics` | GET | Get analysis statistics |
| `/{project_id}/wiki/dashboard` | GET | Wiki dashboard data |
| `/{project_id}/wiki/architecture` | GET | Wiki architecture view |
| `/{project_id}/wiki/file/{file_name}` | GET | Wiki file detail |
| `/{project_id}/wiki/download` | GET | Download wiki artifacts |
| `/{project_id}/blocks/analyze` | POST | Analyze COBOL blocks |
| `/{project_id}/summary` | POST/GET | Generate/get program summary |
| `/{project_id}/ir` | GET | Get IR JSON |
| `/{project_id}/blueprint` | GET | Get enriched manifest |
| `/{project_id}/wave-plan/generate` | POST | Generate wave plan |
| `/{project_id}/wave-plan` | GET | Get wave plan |
| `/{project_id}/wave-plan/status` | PUT | Update program status |
| `/{project_id}/wave-plan/move` | PUT | Move program between waves |
| `/{project_id}/wave-plan/dashboard` | GET | Wave plan dashboard metrics |
| `/{project_id}/conversion-engine/health` | GET | Conversion engine health |
| `/{project_id}/conversion-engine/convert-wave` | POST | Convert single wave |
| `/{project_id}/conversion-engine/convert-all` | POST | Convert all waves |
| `/{project_id}/conversion-engine/job/{job_id}` | GET | Get conversion job status |
| `/{project_id}/conversion-engine/jobs` | GET | List conversion jobs |
| `/{project_id}/pipeline/run` | POST | Run full pipeline |
| `/{project_id}/pipeline/status` | GET | Get pipeline status |

### 3.2 `analysis_jobs.py` — Async Job Router

Manages long-running analysis jobs with background threads:

```python
# Job lifecycle:
# POST /analysis/start → creates job_id, spawns thread
# GET /analysis/{job_id}/status → returns PENDING/RUNNING/COMPLETED/FAILED
# GET /analysis/{job_id}/result → returns analysis artifacts
```

### 3.3 `auth.py` — Authentication

Simple session-based auth with JSON credential store:
- `POST /auth/login` → validates credentials, returns session_id
- Session validation via `X-Session-Id` header

---

## 4. Core Layer Detail

### 4.1 IR Builder Pipeline

```python
class IRBuilder:
    def build_from_ast(ast_path, conversion_id, output_dir, project_name):
        # 1. Load AST JSON
        # 2. Extract IDENTIFICATION DIVISION → program metadata
        # 3. Extract DATA DIVISION → field definitions, WORKING-STORAGE, FILE SECTION
        # 4. Extract PROCEDURE DIVISION → paragraphs, sections, PERFORM chains
        # 5. Build dependency graph from CALL/COPY/PERFORM statements
        # 6. Extract SQL statements (EXEC SQL blocks)
        # 7. Detect CICS commands (EXEC CICS blocks)
        # 8. Write IR.json + dependency_graph.json
        # 9. IREnricher.enrich_ir_with_sql() → SQL metadata + complexity metrics
        #    → _run_type_resolution() → resolve_types/redefines/occurs
        #    → stamp ir_schema_version = IR_SCHEMA_VERSION ("2.1")
        # 10. Write enriched IR.json (final)
```

Key IR model fields (`ir-schema/ir_schema/models.py` — shared package):
- `program_id`, `program_name`, `classification` (BATCH/CICS/ONLINE)
- `ir_schema_version` — schema version stamp (v2.0+, e.g. "2.1")
- `data_division`: `working_storage_fields[]`, `file_section_records[]`, `linkage_section[]`
- `procedure_division`: `paragraphs[]`, `sections[]`, `perform_chains[]`
- `sql_statements[]`: extracted EXEC SQL blocks with parsed operations
- `cics_commands[]`: extracted EXEC CICS blocks
- `dependencies`: `called_programs[]`, `copied_copybooks[]`, `referenced_files[]`
- Type resolution fields on each IRField: `java_type`, `resolution_source`, `resolution_confidence`, `java_precision`, `java_scale`, `rounding_mode`
- REDEFINES fields: `redefines_target`, `redefines_interpretations`
- OCCURS fields: `occurs_max`, `occurs_depending_on`

### 4.2 SQL Processing

```
SQL Extractor (core/sql_extractor.py)
    → Extracts EXEC SQL blocks from COBOL source
    → Identifies SELECT, INSERT, UPDATE, DELETE, DECLARE CURSOR

SQL GLot Enricher (core/sql_glot_enricher.py)
    → Parses SQL using sqlglot library
    → Extracts table names, column references, join conditions
    → Maps host variables to COBOL fields

SQL IR Builder (core/sql_ir_builder.py)
    → Builds structured SQL IR with table/column metadata
    → Feeds into entity and repository generation
```

### 4.3 Complexity Analysis

```python
class EquivalicComplexityScore:
    # Computes per-program complexity using:
    # - LOC count
    # - Cyclomatic complexity (PERFORM/IF/EVALUATE nesting)
    # - SQL complexity (joins, subqueries, cursors)
    # - CICS command count
    # - External dependency count
    # - Data structure complexity (REDEFINES, OCCURS)
    # Returns T-shirt size: AUTOMATED | STANDARD | COMPLEX | CRITICAL_RISK
```

### 4.4 Blueprint Aggregation

```python
class BlueprintAggregator:
    # Combines per-program analysis into project-level artifacts:
    # 1. enriched_manifest.json — complete class structure for all programs
    # 2. unified_architecture.json — module organization, package structure
    # 3. generation_manifest.json — generation instructions per artifact type
```

### 4.5 Variable Registry

```python
class VariableRegistry:
    # Tracks all COBOL variables across programs:
    # - PIC clause → Java type mapping
    # - REDEFINES chains
    # - 88-level condition names
    # - Group/elementary field hierarchy
    # Used by IR enrichment and type consistency checks
    #
    # v2.0: The IREnricher's authoritative type resolution now populates
    # java_type, resolution_source, and resolution_confidence directly
    # on each IRField. The Variable Registry's static PIC→Java mappings
    # serve as a reference; the IREnricher is the runtime authority.
```

---

## 5. Services Layer Detail# 4.6 IREnricher — Authoritative Type Resolution (v2.0)

The IREnricher runs three resolution passes after SQL enrichment and before writing the final IR.json. All three are invoked by `_run_type_resolution()`.

#### 4.6.1 `resolve_types(ir_program: dict) -> dict`

Iterates all records → structures → elementary fields and calls `_resolve_field_type()` on each.

Resolution priority:

| Priority | Source | COBOL Clause | Java Type | Confidence |
|----------|--------|-------------|-----------|------------|
| 1 | `usage_clause` | COMP-3 / COMPUTATIONAL-3 | `BigDecimal` (precision/scale from PIC, rounding=HALF_UP) | 1.0 |
| 2 | `usage_clause` | COMP / COMP-4 / COMP-5 | `Integer` (≤9 digits) or `Long` (>9 digits) | 1.0 |
| 3 | `usage_clause` | COMP-2 / COMPUTATIONAL-2 | `Double` (WARNING logged — floating-point drift) | 0.8 |
| 4 | `pic_clause` | PIC with V (implicit decimal) | `BigDecimal` (precision=total_digits, scale=digits_after_v) | 1.0 |
| 5 | `pic_clause` | PIC X | `String` | 1.0 |
| 6 | `pic_clause` | PIC 9 / S9 (no V) | `Integer` (≤9 digits) or `Long` (>9 digits) | 1.0 |
| 7 | `naming_heuristic` | No PIC, no USAGE | `String` (fallback) | 0.7 |

PIC clause parsing (`_parse_pic_clause`) expands `9(n)` notation and tracks digits before/after V.

#### 4.6.2 `resolve_redefines(ir_program: dict) -> dict`

For each field/group with a `redefines` clause:

1. Builds a name→node lookup for the record
2. Detects circular REDEFINES chains via visited-set traversal:
   - On cycle: logs WARNING, sets `resolution_confidence = 0.0` for all fields in the cycle
3. For non-circular fields:
   - Sets `redefines_target` = name of redefined field
   - Builds `redefines_interpretations` list:
     - Group nodes: one entry per distinct PIC layout among children
     - Elementary fields: one entry from the field itself
     - Each entry: `{ interpretation_name, java_type, field_layout }`
     - `interpretation_name` = PascalCase `As{FieldName}` (e.g. `AsDateField`)

#### 4.6.3 `resolve_occurs(ir_program: dict) -> dict`

For each field/group with OCCURS:

| OCCURS Type | Fields Set | Confidence |
|-------------|-----------|------------|
| Variable (`occurs_depending` present) | `occurs_max` = max value, `occurs_depending_on` = controlling field name | 1.0 (or 0.5 if controlling field not found in record) |
| Fixed (`occurs` present, no `occurs_depending`) | `occurs_max` = count, `occurs_depending_on` = None | unchanged |

Missing controlling field triggers a WARNING log.

### 4.7 IR Schema Validation (v2.0)

The `ir-schema/ir_schema/validators.py` module provides validation functions imported by both engines.

#### `validate_ir(ir_dict)`

Top-level validator. Checks:
- Required fields: `program_name`, `ir_schema_version`, `data_model`
- All `data_model.records` entries are dicts
- Delegates to `validate_type_resolution_fields()` and `validate_error_handling_fields()`

#### `validate_type_resolution_fields(ir_dict)`

Iterates all fields in all records and enforces 9 rules:

| Rule | Constraint |
|------|-----------|
| 1 | `resolution_confidence` ∈ [0.0, 1.0] |
| 2 | `resolution_source` ∈ {`pic_clause`, `usage_clause`, `naming_heuristic`, `manual`, `""`} |
| 3 | `java_precision` requires `java_type == "BigDecimal"` |
| 4 | `java_scale` requires `java_precision` |
| 5 | `java_scale ≤ java_precision` (when both set) |
| 6 | `rounding_mode` ∈ valid Java RoundingMode values (or None) |
| 7 | `occurs_depending_on` requires `occurs_max` |
| 8 | `occurs_max ≥ 1` (when set) |
| 9 | `redefines_interpretations` entries must have keys: `interpretation_name`, `java_type`, `field_layout` |

#### `validate_error_handling_fields(ir_dict)` (v2.2+)

Version-gated: only runs when `ir_schema_version >= 2.2`. Validates `sql_context`, `cics_context`, and `error_handlers` on statements.

---

## 5. Services Layer Detail

### 5.1 WavePlannerService

```python
class WavePlannerService:
    def generate_wave_plan(project_id, project_dir):
        # 1. Load dependency graph
        # 2. Load per-program Equivalic metrics
        # 3. Build forward/reverse adjacency lists
        # 4. Tarjan's SCC algorithm → detect circular dependencies
        # 5. Build condensation DAG
        # 6. BFS layering → dependency-ordered layers
        # 7. Sub-group by T-shirt size within each layer
        # 8. Slice oversized waves (max 20 programs, 5000 LOC)
        # 9. Compute per-wave metrics (effort, LLM cost, testing, risk)
        # 10. Persist wave_plan.json with filelock

    def get_dashboard_metrics(project_dir):
        # Per-wave: total, converted, failed, blocked, skipped counts
        # Overall: progress percentage, estimated remaining effort

    def update_program_status(project_dir, program_name, new_status):
        # Locked read-modify-write on wave_plan.json

    def move_program_wave(project_dir, program_name, target_wave_id):
        # Locked read-modify-write, validates dependency constraints
```

### 5.2 ConversionEngineManager

```python
class ConversionEngineManager:
    def __init__(base_url, port):
        # Resolves conversion engine directory from workspace layout
        # Candidates: workspace_root/code-converter-cobol-java/backend_conversion_engine/

    def start():
        # 1. Find engine directory
        # 2. Kill stale process on port (netstat + taskkill on Windows)
        # 3. Build PYTHONPATH with engine dir + augmentation dirs
        # 4. Spawn subprocess: python -m uvicorn api.app:app --port 8001
        # 5. Wait for health check (up to 45s, polling every 2s)

    def stop():
        # 1. Send SIGTERM (or terminate() on Windows)
        # 2. Wait 10s for graceful shutdown
        # 3. Force kill if still running

    def is_healthy():
        # GET http://localhost:8001/health → check response
```

### 5.3 ConversionEngineClient

```python
class ConversionEngineClient:
    async def health_check():
        # GET /health

    async def convert_wave(project_id, wave_id, wave_plan_path, artifacts_dir, output_dir):
        # POST /convert-wave with resolved paths

    async def convert_all_waves(project_id, wave_plan_path, artifacts_dir, output_dir):
        # POST /convert-all-waves, polls job status until complete

    async def convert_program(program_name, artifacts_dir, output_dir, config_path):
        # POST /convert with per-program artifacts

    async def get_job_status(job_id):
        # GET /jobs/{job_id}

    @staticmethod
    def resolve_paths(project_dir):
        # Resolves artifacts_dir, wave_plan_path, output_dir from project layout
```

### 5.4 ProjectDnaService

```python
class ProjectDnaService:
    def generate_project_dna(project_id, project_dir):
        # Produces comprehensive project analysis:
        # - Hero metrics (total programs, LOC, complexity distribution)
        # - System anatomy (program types, execution environments)
        # - Dependency graph visualization data
        # - Business impact assessment
        # - Financial impact (cost savings, ROI calculation)
        # - Modernization readiness score
        # - Risk mitigation analysis
        # - Migration roadmap with wave recommendations
```

### 5.5 Other Services

| Service | File | Purpose |
|---------|------|---------|
| `CobolParserService` | `cobol_parser_service.py` | Orchestrates COBOL parsing via selected parser |
| `CobolSummaryService` | `cobol_summary_service.py` | LLM-augmented program summarization |
| `RiskAssessmentService` | `risk_assessment_service.py` | Per-program and project-level risk scoring |
| `SQLAnalysisService` | `sql_analysis_service.py` | SQL statement analysis and DB2 dialect handling |
| `BMSParser` | `bms_parser.py` | BMS map file parsing for CICS screen definitions |
| `BMSFieldResolver` | `bms_field_resolver.py` | Resolves BMS fields to COBOL variable mappings |
| `BMSProgramLinker` | `bms_program_linker.py` | Links BMS maps to COBOL programs |
| `CICSCSDParser` | `cics_csd_parser.py` | Parses CICS CSD definitions |
| `JCLMetadataExtractor` | `jcl_metadata_extractor.py` | Extracts JCL job metadata, DD statements |
| `DB2DDLParser` | `db2_ddl_parser.py` | Parses DB2 DDL for table/column definitions |
| `BatchScheduleExtractor` | `batch_schedule_extractor.py` | Extracts batch job scheduling metadata |
| `ConversionStatusService` | `conversion_status_service.py` | Tracks conversion progress per project |

---

## 6. Modules Layer Detail

### 6.1 Analysis Module

```python
class AnalysisModule:
    def analyze_cobol(cobol_code, file_name, conversion_id, output_dir, project_name):
        # Full pipeline: Parse → IR → Dependency Graph → Summary
        # Delegates to AnalysisOrchestrator

    def parse_cobol_to_ast(cobol_code, file_name, conversion_id, output_dir):
        # Parse only, returns AST

    def build_ir_from_ast(ast_path, conversion_id, output_dir, project_name):
        # IR from existing AST

    def summarize_program(ir_path, dep_graph_path, cobol_code, ...):
        # Summary from existing IR
```

### 6.2 Batch Module

```python
class BatchModule:
    def convert_repository(repo_path, project_id, output_dir):
        # 1. Discover all COBOL/JCL/BMS/Copybook files
        # 2. Classify files (BATCH, CICS, ONLINE, UTILITY, JCL, COPYBOOK)
        # 3. Analyze each COBOL program (parallel)
        # 4. Generate unified architecture
        # 5. Generate enriched manifest
        # 6. Generate Project DNA
        # 7. Generate wave plan

    def analyze_repository(repo_path, project_id, output_dir):
        # Analysis only (no conversion trigger)

    def discover_files(repo_path):
        # Recursive file discovery with extension filtering
```

---

## 7. Parser Subsystem

```
parsers/
├── base_parser.py                    # Abstract parser interface
├── antlr_proleap_parser_wrapper.py   # ANTLR ProLeap (Docker-based)
├── tree_sitter_parser_wrapper.py     # Tree-sitter (native)
├── antlr_ast_normalizer.py           # AST normalization for consistency
└── Antler-proleap_parser/            # Docker image + grammar files
    tree_sitter_cobol/                # Tree-sitter grammar + bindings
```

Parser selection via `config.yaml`:
```yaml
parser:
  active: "antlr_proleap"  # or "tree_sitter"
```

---

## 8. LLM Configuration

```
llm_config/
├── __init__.py          # Exports get_llm()
├── llm_config.yaml      # Model definitions per provider
├── llm_factory.py       # Creates LLM client based on provider
├── config_loader.py     # Loads and merges LLM config
└── logging_wrapper.py   # LLM call logging/observability
```

Supported providers:
- OpenAI (direct API)
- Azure OpenAI
- AWS Bedrock

Usage: `from llm_config import get_llm` → returns configured LangChain-compatible client.

---

## 9. Artifact Output Structure

```
output/{project_name}/
├── analysis/
│   ├── analysis/
│   │   └── batch_{PROGRAM_NAME}/
│   │       ├── ast/
│   │       │   └── {PROGRAM}_ast.json
│   │       ├── ir/
│   │       │   └── IR.json
│   │       ├── summary/
│   │       │   └── {PROGRAM}_summary.json
│   │       └── dependency_graph/
│   │           └── dependency_graph.json
│   ├── unified/
│   │   ├── enriched_manifest.json
│   │   ├── unified_architecture.json
│   │   ├── generation_manifest.json
│   │   ├── target_preview.json              # + javaScaffoldDryRun (Analysis API)
│   │   ├── consolidation_rules.json         # Stage 6.8 (optional)
│   │   ├── shared_util_candidates.json      # Stage 6.9 (optional)
│   │   └── repo_summary.json                # Stage 6.7 bg (optional)
│   ├── classification_report.json
│   ├── project_dna.json
│   └── wave_plan.json
├── sources/
│   └── *.cbl, *.cpy, *.jcl, *.bms
└── conversion_output/              # Generated by Conversion Engine
```

### 9.1 IR.json Type Resolution Fields (v2.0)

Each elementary field in `data_model.records[].structure` now includes:

```json
{
  "type": "field",
  "name": "WS-AMOUNT",
  "pic": "S9(7)V99",
  "usage": "COMP-3",
  "java_type": "BigDecimal",
  "java_precision": 9,
  "java_scale": 2,
  "rounding_mode": "HALF_UP",
  "resolution_source": "usage_clause",
  "resolution_confidence": 1.0,
  "redefines_target": null,
  "redefines_interpretations": [],
  "occurs_max": null,
  "occurs_depending_on": null
}
```

The top-level IR.json also includes `"ir_schema_version": "2.1"` for downstream version validation.

---

## 10. Error Handling Strategy

| Scenario | Handling |
|----------|----------|
| Parser failure (Docker down) | Falls back to tree-sitter if configured; returns error with parser details |
| LLM call failure | Retries with exponential backoff (3 attempts); falls back to rule-based summarizer |
| File not found | Returns 404 with descriptive path information |
| Conversion Engine unreachable | Returns 503; ConversionEngineManager attempts restart |
| Wave plan lock contention | Retries with exponential backoff (3 attempts, 10s timeout) |
| Invalid COBOL syntax | Parser returns partial AST with warnings; IR builder handles gracefully |

---

## 11. Logging Architecture

```
logs/
├── conversion.log              # Main application log (daily rotation)
├── main_application_all.log    # All-level log (daily rotation)
├── main_application_detailed.log  # Detailed debug log
├── main_application_errors.log    # Errors only
└── main_application_structured.jsonl  # Structured JSON log for observability
```

Logging layers:
- `SystemLogger` — structured component-level logging
- `EnhancedLogger` — enriched with event types and metadata
- `CleanConsoleOutput` — formatted console output (no spam)
- `ConversionTraceLogger` — per-conversion trace logging


---

## 12. Changelog

### v2.0 (March 13, 2026)

- Updated §1 Directory Structure — added `ir-schema/` shared package reference
- Updated §4.1 IR Builder Pipeline — added IREnricher type resolution step (#9-10), ir_schema_version stamping, and type resolution fields to IR model field list; changed model reference from `ir_model_v2.py` to `ir-schema/ir_schema/models.py`
- Updated §4.5 Variable Registry — noted that IREnricher is now the runtime authority for type resolution
- Added §4.6 IREnricher — Authoritative Type Resolution — documents `resolve_types()`, `resolve_redefines()`, `resolve_occurs()` with full resolution priority tables, circular chain detection, and confidence scoring
- Added §4.7 IR Schema Validation — documents `validate_ir()`, `validate_type_resolution_fields()` (9 rules), and `validate_error_handling_fields()` (version-gated)
- Updated §9 Artifact Output Structure — added §9.1 with IR.json type resolution field example and ir_schema_version stamp

### v1.0 (March 4, 2026)

- Initial release

---

*Document version: 2.0 — March 13, 2026*
