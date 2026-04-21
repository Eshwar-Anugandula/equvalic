# Conversion Engine — Low-Level Design (LLD)

**Version:** 1.0  
**Date:** March 4, 2026  
**Engine:** COBOL-to-Java Conversion Engine (Port 8001)  
**Root:** `code-converter-cobol-java/backend_conversion_engine/`

---

## 1. Directory Structure

```
backend_conversion_engine/
├── main.py                          # CLI entry point (--artifacts-dir, --output-dir)
├── api/
│   └── app.py                       # FastAPI app with REST endpoints + job registry
├── config/
│   ├── generation_config.yaml       # Generation settings, package naming, patterns
│   ├── schema_versions.py           # Artifact schema version constants
│   └── type_mappings.json           # COBOL PIC → Java type mappings
├── core/                            # Core conversion logic (70+ modules)
│   ├── generator.py                 # ConversionEngine — main 9-phase pipeline
│   ├── runner.py                    # Programmatic conversion entry point
│   ├── manifest_loader.py           # Loads analysis artifacts
│   ├── llm_client.py                # Multi-provider LLM client
│   ├── file_writer.py               # Java file writer with tracking
│   ├── template_renderer.py         # Jinja2 template rendering
│   ├── batch_conversion_orchestrator.py  # Parallel batch conversion
│   ├── wave_plan_consumer.py        # Wave plan bridge to Analysis Engine
│   ├── dialect/                     # Pluggable dialect plugins
│   ├── gate_c/                      # Type consistency gate (11 files)
│   ├── sanitizers/                  # AST-based code sanitizers
│   └── self_learning/               # Pattern library (8 files)
├── generators/                      # Per-artifact-type generators (12 files)
├── templates/                       # Jinja2 templates per artifact type
├── parsers/
│   └── db2_sql_extractor.py         # DB2 SQL extraction
├── reviewer_agent/                  # Code review agent subsystem
│   ├── core/                        # Review orchestration
│   ├── validation/                  # Validation rules
│   ├── feedback/                    # Feedback collection
│   ├── pipeline/                    # Review pipeline
│   ├── models/                      # Review data models
│   ├── error/                       # Error handling
│   └── performance/                 # Performance tracking
├── modules/
│   └── testing/                     # Test generation and execution
├── utils/                           # Utilities (naming, logging, prompts)
├── scripts/                         # Maintenance scripts
└── augmentation_files_to_copy/      # Staged augmentation modules
```

---

## 2. Entry Points

### 2.1 CLI Entry — `main.py`

```python
# Usage: python main.py --artifacts-dir <path> --output-dir <path>
# Supports --artifacts-zip for direct zip input
# Flow:
#   1. Parse CLI args
#   2. If zip: extract to temp dir, find analysis/unified directory
#   3. Normalize artifacts root (find enriched_manifest.json)
#   4. Call run_conversion(artifacts_dir, output_dir, config_path)
```

### 2.2 API Entry — `api/app.py`

```python
# FastAPI app on port 8001
# Job-based async conversion:
#   POST /convert → creates job_id, spawns background thread
#   GET /jobs/{job_id} → returns status (queued/running/completed/failed)
#   GET /jobs/{job_id}/download → returns zip of generated output

# Job registry persisted to jobs_registry.json
# Temp directories cleaned up after 24h
```

### 2.3 Programmatic Entry — `core/runner.py`

```python
def run_conversion(artifacts_dir, output_dir, config_path=None):
    engine = ConversionEngine(artifacts_dir, output_dir, config_path)
    engine.generate_all()
    return engine.writer.get_summary()
```

---

## 3. ConversionEngine — `core/generator.py`

The central orchestrator (~2200 lines). Manages the 9-phase pipeline.

### 3.1 Initialization

```python
class ConversionEngine:
    def __init__(self, artifacts_dir, output_dir, config_path=None):
        # 1. Load generation_config.yaml (with env var overrides)
        # 2. Initialize ManifestLoader(artifacts_dir)
        # 3. Load enriched_manifest.json → self.manifest
        # 4. Load unified_architecture.json → self.architecture
        # 5. Load IR files → self.ir_files (dict: program_name → IR data)
        # 6. Load program summaries → self.summaries
        # 7. Load optional artifacts (CICS, BMS, batch schedule, DB2 DDL, JCL)
        # 8. Initialize FileWriter(output_dir)
        # 9. Initialize LLMClient
        # 10. Initialize TemplateRenderer
        # 11. Build GroundTruthRegistry from IR data
        # 12. Build VariableRegistry from manifest fields
        # 13. Initialize TypeMapper
```

### 3.2 `generate_all()` — Phase Execution

```python
def generate_all(self):
    # Phase 0: IR Deduplication (if enabled)
    if self._should_run_ir_deduplication():
        self._run_ir_deduplication()

    # Phase 1: Maven Structure
    self.generate_maven_structure()

    # Phase 2: Exceptions + Utilities
    self.generate_exceptions()
    self.generate_cobol_math_utility()

    # Phase 3: DTOs + Contexts
    self.generate_program_contexts()
    self.generate_bms_dtos()
    self.generate_shared_copybook_dtos()

    # Phase 4: Entities
    self.generate_entities()
    self.generate_sql_entities()

    # Phase 5: Configuration
    self.generate_configuration()

    # Phase 6: Services (LLM-powered)
    self.generate_services()
    # → Includes Gate B.2 (Reviewer Agent) per service
    # → Includes Gate B.8 (Guaranteed Post-LLM Validation)

    # Phase 7: Repositories
    self.generate_repositories()
    self.generate_sql_repositories()

    # Phase 8: Type Consistency (Gate C)
    if self._should_run_type_consistency_phase():
        self._run_type_consistency_phase()

    # Phase 9: Compilation + Healing (Gate D)
    self._run_compilation_healing_pipeline()

    # Phase 10: Testing (Gate E)
    self._run_testing_phase()
```

---

## 4. Generators Layer Detail

### 4.1 POM Generator (`generators/pom_generator.py`)

```python
# Generates Maven multi-module project structure:
# - Parent POM with Spring Boot 3.2.1 parent
# - main-module/pom.xml (depends on shared + util)
# - shared-module/pom.xml (JPA, validation)
# - util-module/pom.xml (standalone)
# Uses Jinja2 templates from templates/pom/
```

### 4.2 Entity Generator (`generators/entity_generator.py`)

```python
# Generates JPA entities from:
# - FILE SECTION records in IR → @Entity classes
# - DB2 DDL table definitions → SQL entities
# Maps COBOL PIC clauses to Java types:
#   PIC 9(n) → int/long, PIC 9(n)V9(m) → BigDecimal
#   PIC X(n) → String, PIC S9(n) COMP-3 → BigDecimal
# Handles REDEFINES via RedefinesCodeGenerator
# Generates @Column annotations with length/precision
```

### 4.3 DTO Generator (`generators/dto_generator.py`)

```python
# Generates ProgramContext DTOs from WORKING-STORAGE:
# - One DTO per COBOL program
# - Fields mapped from WORKING-STORAGE variables
# - Nested group structures → inner classes or flat fields
# - 88-level conditions → boolean methods
```

### 4.4 Service Generator (`generators/service_generator.py`)

```python
# LLM-powered business logic generation:
# 1. Build prompt from IR (PROCEDURE DIVISION paragraphs)
# 2. Include program summary for context
# 3. Include entity/DTO definitions for type awareness
# 4. Call LLM with tiered prompts (cost-optimized)
# 5. Post-process: Gate B.8 sanitization
# 6. Optional: Gate B.2 Reviewer Agent validation
# 7. Apply method naming enforcement
# 8. Apply ALTER statement handling
```

### 4.5 Repository Generator (`generators/repository_generator.py`)

```python
# Generates Spring Data JPA repositories:
# - One repository per entity
# - Custom query methods from SQL analysis
# - @Query annotations for complex DB2 queries
# - Validates entity existence before generation
```

### 4.6 Other Generators

| Generator | File | Output |
|-----------|------|--------|
| `ConfigGenerator` | `config_generator.py` | application.yml, MainApplication.java |
| `ContextGenerator` | `context_generator.py` | ProgramContext DTOs |
| `ExceptionGenerator` | `exception_generator.py` | Exception hierarchy classes |
| `UtilGenerator` | `util_generator.py` | CobolMath.java utility |
| `RowMapperGenerator` | `rowmapper_generator.py` | JDBC RowMapper classes |
| `SQLAnalyzer` | `sql_analyzer.py` | SQL operation analysis for repositories |

---

## 5. Validation Gates Detail

### 5.1 Gate B.2 — Reviewer Agent

```
reviewer_agent/
├── core/           # ReviewOrchestrator — coordinates review pipeline
├── validation/     # Rule-based validators (compilation, intent, imports, registry)
├── feedback/       # Collects and applies review feedback
├── pipeline/       # Multi-stage review pipeline
├── models/         # ReviewResult, ReviewFeedback data models
├── error/          # Review error handling
└── performance/    # Review metrics tracking
```

```python
# Per-service review cycle:
# 1. Compile check (static analysis)
# 2. Intent validation (does Java match COBOL intent?)
# 3. Import validation (all imports resolvable?)
# 4. Registry validation (types match ground truth?)
# 5. If issues found → generate correction prompt → re-generate
# 6. Max 3 correction cycles
```

### 5.2 Gate B.8 — Guaranteed Post-LLM Validation

```python
class GuaranteedPostLLMValidation:
    # 5 critical sanitizers that NEVER get skipped:
    # 1. BigDecimal unwrapping (no raw double/float for money)
    # 2. Method signature enforcement (match IR paragraph names)
    # 3. Import cleanup (remove unused, add missing)
    # 4. Annotation validation (@Service, @Autowired, @Transactional)
    # 5. Package declaration fix
```

### 5.3 Gate C — Type Consistency Engine

```
core/gate_c/
├── type_consistency_orchestrator.py   # Convergence loop controller
├── type_analyzer.py                   # Analyzes type usage across files
├── type_fixer.py                      # Applies type corrections
├── db2_type_fixer.py                  # DB2-specific type fixes
├── oscillation_detector.py            # Detects fix/revert cycles
├── convergence_checker.py             # Checks if types are stable
└── ... (11 files total)
```

```python
# Convergence loop:
# 1. Scan all generated Java files for type declarations
# 2. Compare against IR ground truth types
# 3. Fix mismatches (field types, method return types, parameter types)
# 4. Check for oscillation (type A→B→A cycles)
# 5. Repeat until convergence or max iterations (default 5)
```

### 5.4 Gate D — Compilation + Healing

```python
# Pipeline:
# 1. Static validation (java_structural_validation.py)
# 2. Maven compile (mvn compile)
# 3. Parse compilation errors from output
# 4. LLM Error Resolver → generates fix suggestions
# 5. LLM Field Discovery → finds missing field definitions
# 6. Apply fixes (imports, type corrections, missing methods)
# 7. Post-healing cleanup (structural repair)
# 8. Retry compilation
# 9. Circuit breaker: max 20 iterations, abort if error count increases 3x
```

Key Gate D components:
| Component | File | Purpose |
|-----------|------|---------|
| `GateDIntegration` | `gate_d_integration.py` | Pipeline orchestrator |
| `GateDLLMGovernor` | `gate_d_llm_governor.py` | LLM call budget management |
| `LLMErrorResolver` | `llm_error_resolver_gate_d.py` | Error → fix suggestion |
| `LLMFieldDiscovery` | `llm_field_discovery_gate_d.py` | Missing field detection |
| `PostCompilationHealing` | `post_compilation_healing_module.py` | Apply healing fixes |
| `JavaCompilationValidator` | `java_compilation_validator.py` | Maven compile wrapper |
| `MavenDependencyManager` | `maven_dependency_manager.py` | POM dependency management |

---

## 6. Core Components Detail

### 6.1 ManifestLoader (`core/manifest_loader.py`)

```python
class ManifestLoader:
    def __init__(self, artifacts_dir):
        # Resolves paths to unified/ and analysis/ directories

    def load_enriched_manifest(self) -> dict:
        # Loads enriched_manifest.json from unified/
        # Contains: classes[], packages, module assignments

    def load_unified_architecture(self) -> dict:
        # Loads unified_architecture.json
        # Contains: modules[], dependencies, package structure

    def load_ir_files(self) -> dict:
        # Scans analysis/batch_{PROGRAM}/ir/IR.json for each program
        # Returns dict: program_name → IR data
        # Applies IR deduplication if enabled

    def load_program_summaries(self) -> dict:
        # Scans analysis/batch_{PROGRAM}/summary/*_summary.json
        # Returns dict: program_name → summary data

    # Also loads: CICS resources, BMS maps, batch schedule,
    #             DB2 DDL, classification report, project DNA, JCL metadata,
    #             consolidation_rules.json (Stage 6.8), shared_util_candidates.json (Stage 6.9)
```

### 6.2 LLM Client (`core/llm_client.py`)

```python
class LLMClient:
    # Multi-provider LLM client supporting:
    # - OpenAI (direct API)
    # - Azure OpenAI
    # - AWS Bedrock
    #
    # Features:
    # - Tiered prompts (simple → complex based on program complexity)
    # - Token counting and cost tracking
    # - Retry with exponential backoff
    # - Response validation (JSON extraction, code block extraction)
    # - Call logging to llm_calls.jsonl
```

### 6.3 FileWriter (`core/file_writer.py`)

```python
class FileWriter:
    # Manages all file output:
    # - Creates directory structure
    # - Writes Java files with proper encoding
    # - Tracks files written (count, paths, sizes)
    # - Provides summary statistics
```

### 6.4 TemplateRenderer (`core/template_renderer.py`)

```python
class TemplateRenderer:
    # Jinja2 template engine:
    # - Loads templates from templates/ directory
    # - Provides custom filters (camelCase, PascalCase, etc.)
    # - Renders with context (manifest data, config, IR data)
```

### 6.5 GroundTruthRegistry (`core/ground_truth_registry.py`)

```python
class GroundTruthRegistry:
    # Single source of truth for type information:
    # - Maps COBOL field names → Java types
    # - Maps program names → class names
    # - Maps paragraph names → method names
    # - Used by all generators and validation gates
```

### 6.6 VariableRegistry (`core/variable_registry.py`)

```python
class VariableRegistry:
    # Tracks all COBOL variables and their Java mappings:
    # - PIC clause → Java type
    # - REDEFINES chains
    # - 88-level conditions → boolean methods
    # - Group/elementary hierarchy
    # - OCCURS (arrays) → List<T> mappings
```

---

## 7. Batch Conversion Orchestrator

```python
class BatchConversionOrchestrator:
    def __init__(self, config: BatchConfig):
        # config: max_parallel, timeout, stop_ship_checks, etc.

    def convert_repository(self, repo_path, output_dir, artifacts_dir, config_path):
        # 1. Scan repository for COBOL programs
        # 2. Check stop-ship conditions (missing IR, invalid manifest)
        # 3. For each program (parallel via ThreadPoolExecutor):
        #    a. Create per-program artifacts directory
        #    b. Run ConversionEngine.generate_all()
        #    c. Collect ProgramConversionResult
        # 4. Generate batch report (markdown)
        # 5. Return BatchConversionResult

    def _convert_single_program(self, program_path, artifacts_dir, output_dir, config_path):
        # Isolated conversion with error handling
        # Returns ProgramConversionResult with status, duration, errors

class ConversionStatus(Enum):
    SUCCESS = "success"
    PARTIAL = "partial"       # Generated but with warnings
    FAILED = "failed"
    SKIPPED = "skipped"       # Stop-ship condition met

class StopShipReason(Enum):
    MISSING_IR = "missing_ir"
    INVALID_MANIFEST = "invalid_manifest"
    DEPENDENCY_FAILED = "dependency_failed"
```

---

## 8. WavePlanConsumer

```python
class WavePlanConsumer:
    def __init__(self, wave_plan_path, artifacts_base_dir, output_base_dir, config_path):
        # Bridge between Analysis Engine's wave plan and Conversion Engine

    def load_wave_plan(self) -> dict:
        # Load and validate wave_plan.json

    def get_wave_programs(self, wave_id, status_filter="NOT_STARTED") -> list:
        # Get programs for a wave, filtered by conversion status

    def convert_wave(self, wave_id) -> dict:
        # 1. Get NOT_STARTED programs for wave
        # 2. For each program:
        #    a. Locate artifacts directory (analysis/batch_{program}/)
        #    b. Run conversion via BatchConversionOrchestrator
        #    c. Update status in wave_plan.json (CONVERTED/FAILED)
        # 3. Return wave conversion summary

    def convert_all_waves(self) -> dict:
        # Iterate waves in order, convert each
        # Respects dependency ordering

    def _update_status(self, program_name, status, error_message=None):
        # Read-modify-write on wave_plan.json
        # Updates conversion_statuses.{program}.status

    def _save_wave_plan(self):
        # Write wave_plan.json (currently raw file write)
```

---

## 9. Self-Learning Engine

```
core/self_learning/
├── pattern_library.py          # SQLite-backed pattern storage
├── pattern_matcher.py          # Cosine similarity matching
├── pattern_extractor.py        # Extract patterns from successful conversions
├── reinforcement_learner.py    # Reward/penalize patterns based on outcomes
├── adaptive_converter.py       # Apply learned patterns to new conversions
├── feature_extractor.py        # Extract features from COBOL/Java pairs
├── similarity_engine.py        # Vector similarity computation
└── maintenance.py              # Pattern library cleanup and optimization
```

```python
# Learning cycle:
# 1. After successful conversion: extract COBOL→Java pattern
# 2. Store in SQLite with features (complexity, SQL ops, CICS commands)
# 3. On new conversion: find similar patterns via cosine similarity
# 4. Inject matched patterns into LLM prompt as examples
# 5. After compilation: reinforce (reward success, penalize failure)
```

---

## 10. Dialect Plugin Architecture

```
core/dialect/
├── dialect_plugin.py           # Abstract plugin interface
├── dialect_registry.py         # Plugin registration and lookup
├── cics_dialect_plugin.py      # CICS command → Spring MVC mapping
└── db2_dialect_plugin.py       # DB2 SQL → Spring Data JPA mapping
```

```python
class DialectPlugin(ABC):
    @abstractmethod
    def get_dialect_name(self) -> str: ...
    @abstractmethod
    def transform_ir(self, ir_data: dict) -> dict: ...
    @abstractmethod
    def get_additional_imports(self) -> list: ...
    @abstractmethod
    def get_additional_dependencies(self) -> list: ...
```

---

## 11. Template Structure

```
templates/
├── pom/
│   ├── parent_pom.xml.j2
│   ├── main_module_pom.xml.j2
│   ├── shared_module_pom.xml.j2
│   └── util_module_pom.xml.j2
├── entity/
│   └── entity.java.j2
├── dto/
│   ├── program_context.java.j2
│   └── bms_dto.java.j2
├── service/
│   └── service.java.j2
├── repository/
│   └── repository.java.j2
├── config/
│   ├── application_yml.j2
│   └── main_application.java.j2
├── exception/
│   └── exception.java.j2
├── mapper/
│   └── row_mapper.java.j2
└── util/
    └── cobol_math.java.j2
```

---

## 12. API Endpoints Detail — `api/app.py`

### 12.1 Job-Based Conversion

```python
@app.post("/convert")
async def convert(artifacts_dir, output_dir, config_path=None):
    # 1. Create job_id (UUID)
    # 2. Prepare artifacts (copy/extract to temp dir)
    # 3. Register job in jobs_registry.json (status: "queued")
    # 4. Spawn background thread: _run_job(job_id, ...)
    # 5. Return {"job_id": ..., "status": "queued"}

async def _run_job(job_id, artifacts_dir, output_dir, config_path):
    # 1. Update status → "running"
    # 2. Call run_conversion(artifacts_dir, output_dir, config_path)
    # 3. Zip output directory
    # 4. Update status → "completed" with summary
    # 5. On error: status → "failed" with error message
```

### 12.2 Wave Conversion

```python
@app.post("/convert-wave")
async def convert_wave(wave_plan_path, wave_id, artifacts_dir, output_dir):
    # 1. Create WavePlanConsumer
    # 2. Call consumer.convert_wave(wave_id)
    # 3. Return wave conversion summary

@app.post("/convert-all-waves")
async def convert_all_waves(wave_plan_path, artifacts_dir, output_dir):
    # 1. Create job_id
    # 2. Spawn background: WavePlanConsumer.convert_all_waves()
    # 3. Return {"job_id": ..., "status": "queued"}
```

### 12.3 Artifact Analysis

```python
@app.post("/analyze-artifacts")
async def analyze_artifacts(artifacts_dir):
    # Returns detailed analysis of artifact structure:
    # - Which artifacts exist
    # - Per-program IR/summary availability
    # - Manifest validation results
    # - Recommended conversion approach
```

---

## 13. Configuration Detail — `generation_config.yaml`

```yaml
project:
  name: "cobol-conversion"
  group_id: "com.company.cobol"
  version: "1.0.0-SNAPSHOT"
  schema_version: "1.0"

java:
  version: 17

spring_boot:
  version: "3.2.1"

packages:
  base_package: "com.company.cobol"
  shared_package: "com.company.cobol.shared"
  entity_package: "${shared_package}.model"
  dto_package: "${shared_package}.dto"
  repository_package: "${shared_package}.repository"
  exception_package: "${shared_package}.exception"

modules:
  main_module: "main-module"
  shared_module: "shared-module"
  util_module: "util-module"

patterns:
  primary_key_patterns: [id, number, key, code, no, num]
  amount_patterns: [amount, balance, total, price, cost, fee]
  date_patterns: [date, dt, dob, opened, closed, created]
  flag_patterns: [flag, ind, sw, indicator, switch, is_, has_]
```

---

## 14. Error Handling Strategy

| Scenario | Handling |
|----------|----------|
| Missing IR file | Program marked SKIPPED with StopShipReason.MISSING_IR |
| LLM call failure | Retry 3x with backoff; fall back to template-only generation |
| Maven compilation failure | Gate D healing loop (up to 20 iterations) |
| Healing oscillation | Circuit breaker aborts after 3x error increase |
| Invalid manifest | BatchConversionOrchestrator skips program |
| Wave plan lock contention | Retry with exponential backoff |
| Template rendering error | Log error, skip artifact, continue pipeline |

---

## 15. Logging Architecture

```
logs/
├── conversion_{date}.log       # Main conversion log
├── debug_{date}.log            # Debug-level details
├── flow_{date}.log             # Pipeline flow tracking
├── llm_calls_{date}.log        # LLM call details (prompts, responses)
└── llm_calls.jsonl             # Structured LLM call log
```

Logging levels:
- `conversion` — Phase transitions, file generation, gate results
- `debug` — Detailed processing steps, intermediate data
- `flow` — Pipeline flow markers for tracing
- `llm_calls` — Full LLM prompts and responses for debugging
