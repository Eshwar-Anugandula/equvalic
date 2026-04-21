# Conversion Engine — Low-Level Design (LLD)

**Version:** 5.0  
**Date:** April 11, 2026  
**Engine:** COBOL-to-Java Conversion Engine (Port 8001)  
**Root:** `code-converter-cobol-java/backend_conversion_engine/`  
**Aligned to:** HLD v7.0 Specification

---

## 1. Directory Structure

```
backend_conversion_engine/
├── main.py                              # CLI entry point (--artifacts-dir, --output-dir)
├── api/
│   └── app.py                           # FastAPI app — REST endpoints, batch endpoints, job registry
├── config/
│   ├── generation_config.yaml           # Generation settings, package naming, LLM provider
│   ├── schema_versions.py               # Artifact schema version constants
│   └── type_mappings.json               # COBOL PIC → Java type mappings
├── core/
│   ├── generator.py                     # ConversionEngine — main 9-phase pipeline (~2200 lines)
│   ├── runner.py                        # Programmatic conversion entry point
│   ├── manifest_loader.py               # Loads analysis artifacts
│   ├── llm_client.py                    # Multi-provider LLM client (OpenAI, Azure, Bedrock)
│   ├── file_writer.py                   # Java file writer with tracking
│   ├── template_renderer.py             # Jinja2 template rendering
│   ├── batch_conversion_orchestrator.py # Parallel batch conversion + BLOCKED cascade
│   ├── wave_plan_consumer.py            # Wave plan bridge with FileLock + exponential backoff
│   ├── shared_copybook_detector.py      # Phase 0 shared copybook detection (NEW)
│   ├── blueprint_planner.py             # Phase 4.5 blueprint architecture planning (NEW)
│   ├── ir_deduplication_service.py      # Phase 0 IR deduplication
│   ├── gate_b_cobolmath_arity_fix.py    # Gate B.7 CobolMath arity fix (NEW)
│   ├── deterministic_seed_generator.py  # Gate B seed injection for CICS/COMPUTE paragraphs (NEW)
│   ├── post_compilation_healing_module.py # Gate D deterministic 18+ healer module (~2800 lines) (NEW)
│   ├── maven_module_dependency_validator.py # Inter-module POM dependency validation + auto-fix (NEW)
│   ├── dependency_resolver.py           # Dependency-aware import resolution for Gate D healing (NEW)
│   ├── compilation_manager.py           # Dependency-ordered file-level compilation manager (NEW)
│   ├── file_compiler.py                 # File-level javac wrapper for targeted compilation (NEW)
│   ├── consolidated_architecture.py     # Multi-program Maven architecture builder with dep filtering (NEW)
│   ├── docker_maven.py                  # Docker-based Maven fallback compilation (NEW)
│   ├── gate_d_llm_governor.py           # Gate D 4-phase LLM governor
│   ├── gate_d_integration.py            # Gate D pipeline orchestrator
│   ├── ground_truth_registry.py         # COBOL→Java type ground truth
│   ├── variable_registry.py             # COBOL variable→Java type mappings
│   ├── enhanced_variable_registry.py    # IR-enhanced variable registry
│   ├── dialect/                         # Pluggable dialect plugins
│   │   ├── plugin.py                    # DialectPlugin ABC + DialectCapability flags
│   │   ├── registry.py                  # DialectRegistry with auto-registration
│   │   ├── cics_plugin.py              # CICS dialect plugin
│   │   ├── db2_plugin.py               # DB2 dialect plugin
│   │   ├── jcl_plugin.py              # JCL dialect plugin (NEW)
│   │   └── ims_plugin.py              # IMS placeholder plugin (NEW)
│   ├── gate_c/                          # Type consistency gate (11 files)
│   │   ├── engine.py                    # AutomaticTypeConsistencyEngine — convergence loop
│   │   ├── error_classifier.py          # Maven/javac compilation + error parsing
│   │   ├── type_fixers.py              # BigDecimal, PIC X, registry-based fixes
│   │   ├── structural_fixers.py        # Missing imports, packages, AST garbage
│   │   ├── cics_fixers.py             # CICS-specific repository fixes
│   │   ├── db2_fixers.py              # DB2 SQL type mismatches
│   │   ├── convergence.py             # Multi-iteration convergence + LLM RCA
│   │   ├── compatibility_fixers.py    # Spring, EBCDIC, toString fixes
│   │   └── ...                         # Additional sub-modules
│   ├── sanitizers/                      # AST-based code sanitizers
│   └── self_learning/                   # Pattern library (8 files)
│       ├── pattern_library.py           # SQLite-backed pattern storage
│       ├── pattern_matcher.py           # Cosine similarity matching
│       ├── pattern_extractor.py         # Extract patterns from conversions
│       ├── reinforcement_learner.py     # Reward/penalize patterns
│       ├── adaptive_converter.py        # Apply learned patterns
│       ├── feature_extractor.py         # 32-dim feature extraction
│       ├── similarity_engine.py         # Vector similarity computation
│       └── maintenance.py               # Pattern library cleanup
├── generators/                          # Per-artifact-type generators (12 files)
├── templates/                           # Jinja2 templates per artifact type
├── parsers/
│   └── db2_sql_extractor.py             # DB2 SQL extraction
├── reviewer_agent/                      # Gate B.2 code review agent subsystem
├── modules/
│   └── testing/                         # Test generation and execution
├── utils/                               # Utilities (naming, logging, prompts)
├── scripts/                             # Maintenance scripts
└── tests/                               # Test suite (36 test files, ~414 tests)
    ├── test_pipeline_properties.py      # CP-1, CP-2 property tests
    ├── test_gate_b_properties.py        # CP-3 property tests
    ├── test_gate_c_properties.py        # CP-4, CP-5, CP-6 property tests
    ├── test_gate_d_properties.py        # CP-7, CP-8, CP-9 property tests
    ├── test_wave_cascade_properties.py  # CP-10, CP-13 property tests
    ├── test_shared_copybook_properties.py # CP-16, CP-17 property tests
    ├── test_jcl_properties.py           # CP-18, CP-19 property tests
    ├── test_generator_properties.py     # CP-20 property tests
    ├── test_startup_properties.py       # CP-21 property tests
    ├── test_llm_client_properties.py    # CP-22 property tests
    ├── test_self_learning_properties.py # CP-23 property tests
    ├── test_blueprint_planner_properties.py # CP-24–CP-32 blueprint property tests (NEW)
    ├── test_seed_generator_properties.py    # CP-33–CP-38 seed generator property tests (NEW)
    ├── test_seed_injection_properties.py    # CP-39–CP-40, CP-46, CP-52–CP-53 seed injection property tests (NEW)
    ├── test_prompt_builder_seed_properties.py # CP-41–CP-42 prompt builder seed property tests (NEW)
    ├── test_gate_b_seed_correction_properties.py # CP-43–CP-45, CP-47 Gate B.2 seed correction property tests (NEW)
    ├── test_seed_generator_golden.py    # Golden fixture tests for seed output verification (NEW)
    ├── fixtures/seed_golden/            # Golden fixture data (ir_data.json, blueprint.json, expected_output.java) (NEW)
    ├── test_integration_*.py            # Integration test suites
    └── test_*.py                        # Unit test suites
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
# FastAPI app on port 8001 (single Uvicorn worker)
# Job-based async conversion:
#   POST /convert → creates job_id, spawns background thread
#   GET /jobs/{job_id} → returns status (queued/running/completed/failed)
#   GET /jobs/{job_id}/download → returns zip of generated output
# Batch conversion:
#   POST /batch/convert → starts async batch job with configurable workers
#   GET /batch/{id}/status → polls batch job status
#   POST /batch/{id}/cancel → cancels running batch job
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
        # 2. Validate base_package ≠ "com.company.cobol" → ConfigurationError
        # 3. Initialize ManifestLoader(artifacts_dir)
        # 4. Load 6 required input artifacts (ConfigurationError if missing)
        # 5. Initialize FileWriter(output_dir)
        # 6. Initialize LLMClient (provider dispatch: openai/azure/bedrock)
        # 7. Initialize TemplateRenderer
        # 8. Build GroundTruthRegistry + VariableRegistry from IR data
        # 9. Initialize DialectRegistry (auto-register CICS, DB2, JCL, IMS)
        # 10. Initialize SelfLearningSystem singleton
        # 11. Phase 0: IR Deduplication + SharedCopybookDetector
        # 12. Initialize BlueprintPlanner(config) + self.blueprints dict
```

### 3.2 `generate_all()` — Phase Execution

```python
def generate_all(self):
    # Phase 0: IR Dedup + Shared Copybook Detection (runs in __init__)
    # Phase 1: Maven Project Structure (Gate A)
    self.generate_maven_structure()
    # Phase 2: Exception Hierarchy + Utilities (Gate A)
    self.generate_exceptions()
    self.generate_cobol_math_utility()
    # Dialect Detection: run all registered plugins (enriches IR before Phase 3)
    # Phase 3: DTOs, Contexts, Shared Copybook Classes (Gate A)
    self.generate_program_contexts()
    self.generate_shared_copybook_dtos()
    self.generate_bms_dtos()
    # Phase 4: JPA Entities (Gate A)
    self.generate_entities()
    self.generate_sql_entities()
    # Phase 4.5: Blueprint Architecture Planning (Gate A.5)
    self.generate_blueprints()
    # Phase 5: Services — Gate B (B.1→B.2→B.3→B.7→B.8)
    self.generate_services()
    # Phase 6: Spring Data JPA Repositories (Gate A)
    self.generate_repositories()
    self.generate_sql_repositories()
    # Phase 7: Configuration, Batch Jobs, JCL Runners (Gate A)
    self.generate_configuration()
    # Self-Learning: capture conversion data for pattern learning
    # Phase 8: Type Consistency — Gate C 7-pass structural repair
    self._run_type_consistency_phase()
    # Phase 9: Compilation & Semantic Healing — Gate D
    self._run_compilation_healing_pipeline()
    # Post-pipeline: Testing — Gate E
    self._run_testing_phase()  # → testing_report.json
```

### 3.3 base_package Validation

```python
DEFAULT_PACKAGE = 'com.company.cobol'

def _validate_generation_config(self, config: dict) -> None:
    base_package = config.get('base_package', '')
    if not base_package or base_package == DEFAULT_PACKAGE:
        raise ConfigurationError(
            f'base_package is set to the default "{DEFAULT_PACKAGE}". '
            f'Set it to a project-specific value e.g. "com.acme.payroll".'
        )
```

---

## 4. New Component Designs

### 4.1 SharedCopybookDetector — `core/shared_copybook_detector.py`

Detects copybooks referenced by 2+ programs in the current wave using provenance maps from the `CopybookAwarePreprocessor`.

```python
@dataclass
class SharedCopybookResult:
    shared_copybooks: Dict[str, List[str]]  # copybook_name → [program_names]
    annotated_irs: Dict[str, dict]           # program_name → IR with source_copybook

class SharedCopybookDetector:
    def detect(
        self,
        provenance_maps: Dict[str, Dict[str, str]],  # program → {field → copybook}
        ir_programs: Dict[str, dict]
    ) -> SharedCopybookResult:
        # 1. Build copybook → programs index from all provenance maps
        # 2. Identify shared copybooks (referenced by 2+ programs)
        # 3. Deep-copy IR and annotate fields with source_copybook + is_shared_copybook
        # 4. Return SharedCopybookResult
        # If provenance_maps absent: log warning, return empty result
```

Wire-up in `_execute_phase_0()`:
```python
if self.copybook_provenance_maps:
    detector = SharedCopybookDetector()
    result = detector.detect(self.copybook_provenance_maps, self.ir_programs)
    self.shared_copybooks = result.shared_copybooks
    self.ir_programs = result.annotated_irs
else:
    logger.warning("Provenance maps absent — skipping shared copybook detection")
    self.shared_copybooks = {}
```

### 4.2 BlueprintPlanner — `core/blueprint_planner.py`

Deterministic module that transforms IR + EnhancedVariableRegistry into a holistic Java blueprint JSON per program. Runs as Phase 4.5 (Gate A.5) between entity generation and service generation.

**Module-Level Constants (single source of truth — imported everywhere, never redefined):**

```python
BLUEPRINT_SCHEMA_VERSION = "1.0"
CONSOLIDATION_THRESHOLD = 3
EXCLUDED_PARAGRAPH_TYPES = frozenset({'EXIT', 'GOBACK', 'SECTION_TERMINUS', 'DECLARATIVE'})
```

**Class Interface:**

```python
class BlueprintPlanner:
    def __init__(self, config: Dict[str, Any]):
        # Stores generation config for package naming

    def plan(self, ir_data: Dict, evr: EnhancedVariableRegistry,
             program_summary: Dict) -> Dict[str, Any]:
        # 10-step algorithm:
        # 1. Validate EVR (non-None + validate_immutability())
        # 2. detect_artifact_type() → CLI_APP | SPRING_BATCH_JOB | REST_SERVICE
        # 3. _analyze_patterns() → lookups, enums, static_data, batch_loops
        # 4. _map_ir_to_blueprint() → (skeleton, simple_records, consolidation_occurred)
        # 5. _compute_entity_persistence() — 5-step decision chain
        # 6. _build_file_entity_map() — FD, SELECT, CICS sources
        # 7. _attach_business_keys() — RECORD_KEY, ALTERNATE_KEY, CICS_RIDFLD
        # 8. _extract_cics_metadata() + _enrich_methods_with_cics_operations()
        # 9. _rewrite_consolidated_references() + populate consolidation_map
        # 10. Stamp blueprint_version = BLUEPRINT_SCHEMA_VERSION
        # Returns: complete blueprint dict

    def detect_artifact_type(self, ir_data: Dict) -> str:
        # CLI_APP: has DISPLAY/ACCEPT statements
        # SPRING_BATCH_JOB: has batch loop patterns
        # REST_SERVICE: default fallback

    def _map_ir_to_blueprint(self, ir_data, evr, patterns, program_name, config) -> Tuple:
        # Returns 3-tuple: (skeleton, simple_records, consolidation_occurred)
        # Record classification:
        #   shared copybook → own entity (is_shared_copybook=True)
        #   lookup/static_data → config class
        #   simple → simple_records list
        #   complex → complex_records (own entity)
        # Paragraph filtering: exclude types in EXCLUDED_PARAGRAPH_TYPES
        # Method mapping from qualifying paragraphs

    def _consolidate_entities(self, simple_records, ...) -> Tuple:
        # ≥ CONSOLIDATION_THRESHOLD: merge into {PascalCase}WorkingStorage entity
        # < CONSOLIDATION_THRESHOLD: each becomes own entity (is_persistent=False)

    def _compute_entity_persistence(self, blueprint, ir_data) -> None:
        # 5-step first-match-wins chain per entity:
        # 1. FD section match → persistent
        # 2. CICS repository match → persistent
        # 3. INDEXED file match → persistent
        # 4. CICS heuristic (name ends with Record, not Working/Ws) → persistent
        # 5. Default → not persistent
        # WorkingStorage entity: always is_persistent=False (skip chain)

    def _attach_business_keys(self, blueprint, ir_data) -> None:
        # Sources: RECORD KEY, ALTERNATE KEY, CICS RIDFLD
        # Each key: {field, cobol_name, type, is_primary, source}

    def _extract_cics_metadata(self, ir_data) -> Dict:
        # uses_cics=False → {"uses_cics": False}
        # uses_cics=True → repositories, transactional_paragraphs,
        #   linked_services, paragraph_cics_ops, paragraph_cics_details

    def _enrich_methods_with_cics_operations(self, blueprint, ir_data, cics_metadata) -> None:
        # Attaches cics_intent list to methods with CICS file ops
        # Collapses BROWSE patterns (STARTBR/READNEXT/ENDBR)
        # Referential integrity: repository_class → cics_metadata.repositories,
        #   target_entity → blueprint.entities

    def _rewrite_consolidated_references(self, blueprint, simple_records, ...) -> None:
        # Rewrites method required_classes from old record names to WorkingStorage name
        # Populates consolidation_map: {old_name: WorkingStorage_name}

    def _build_file_entity_map(self, blueprint, ir_data) -> Dict:
        # Sources: FD section, SELECT clauses, CICS commands
        # Each entry: {entity, source} where source ∈ {"FD", "SELECT", "CICS", "CICS_REPO"}
```

**Blueprint Output Schema:**

```python
{
    "blueprint_version": "1.0",
    "artifact_type": "CLI_APP" | "SPRING_BATCH_JOB" | "REST_SERVICE",
    "base_package": str,
    "entities": [
        {
            "name": str,
            "fields": [{"name": str, "type": str, "registry_enhanced": bool}],
            "is_persistent": bool,
            "is_shared_copybook": bool,
            "business_keys": [{"field": str, "cobol_name": str, "type": str, "is_primary": bool, "source": str}],
        }
    ],
    "services": [
        {
            "name": str,
            "methods": [
                {
                    "name": str,
                    "mapped_from_paragraph": str,
                    "return_type": str,
                    "parameters": list,
                    "required_classes": list,
                    "cics_intent": list,
                }
            ],
            "registry_enhanced": bool,
        }
    ],
    "cics_metadata": {"uses_cics": bool, ...},
    "file_entity_map": dict,
    "consolidation_map": dict,
    "registry_metadata": dict,
    "enums": list,
    "config_classes": list,
    "batch_jobs": list,
    "control_flow_patterns": dict,
}
```

**Wire-up in `generate_all()`:**

```python
# Phase 4.5: Blueprint Architecture Planning (Gate A.5)
with FlowTracker("Gate A.5", "Phase 4.5 — Blueprint Planning"):
    self.generate_blueprints()
```

**`generate_blueprints()` in `core/generator.py`:**

```python
def generate_blueprints(self):
    for program_name, ir_data in self.ir_files.items():
        try:
            evr = deserialize_and_validate_evr(ir_data)
            if evr is None:
                self.blueprints[program_name] = self._build_minimal_blueprint(...)
                continue
            blueprint = self.blueprint_planner.plan(ir_data, evr, program_summary)
            self.blueprints[program_name] = blueprint
        except Exception as e:
            logger.warning(f"Blueprint planning failed for {program_name}: {e}", exc_info=True)
            self.blueprints[program_name] = self._build_minimal_blueprint(...)
```

**`_build_minimal_blueprint()` in `core/generator.py`:**

```python
def _build_minimal_blueprint(self, program_name, ir_data) -> Dict:
    # Structurally valid blueprint with:
    # - blueprint_version = BLUEPRINT_SCHEMA_VERSION
    # - artifact_type = "CLI_APP"
    # - entities = []
    # - One service with methods from qualifying paragraphs (EXCLUDED_PARAGRAPH_TYPES filtered)
    # - cics_metadata = {"uses_cics": False}
    # - consolidation_map = {}
```

**`_merge_blueprints_for_gate_d()` in `core/generator.py`:**

```python
def _merge_blueprints_for_gate_d(self) -> Dict:
    # Returns combined blueprint:
    # {
    #   "programs": {program_name: full_blueprint, ...},
    #   "shared_entities": {name: entity, ...},  # first-occurrence-wins dedup
    #   "total_programs": int,
    #   "total_entities": int,
    #   "total_methods": int,
    # }
    # Minimal_Fallback_Blueprints included — never skip a program
```

**`_resolve_entity_catalog()` in `core/gate_d_integration.py`:**

```python
def _resolve_entity_catalog(self, combined_blueprint, program_name) -> List[Dict]:
    # 1. Get program-local entities from programs[program_name]["entities"]
    # 2. Merge shared_entities whose names are NOT in program-local list
    # 3. Program-local always wins — no duplicates
    # 4. Returns empty list when program_name absent
```

### 4.3 Gate B.7 — CobolMath Arity Fix — `core/gate_b_cobolmath_arity_fix.py`

Detects CobolMath method calls with wrong argument count using balanced-parenthesis scanning. Flags mismatches via logging only — never modifies code.

```python
COBOLMATH_METHODS = {
    'CobolMath.add': 2, 'CobolMath.subtract': 2, 'CobolMath.multiply': 2,
    'CobolMath.divide': 2, 'CobolMath.addRounded': 2, 'CobolMath.divideRounded': 2,
}

def apply_cobolmath_arity_fixes(code: str) -> str:
    # For each method in COBOLMATH_METHODS:
    #   1. Find method call via regex
    #   2. Use find_balanced_parentheses() from gate_c.engine to find closing paren
    #   3. Count top-level args via _count_top_level_args()
    #   4. If actual ≠ expected: log warning "B.7 arity mismatch: ... flagged for B.8"
    # Returns code UNMODIFIED — flags only

def _count_top_level_args(args_str: str) -> int:
    # Count comma-separated arguments at depth 0
    # Handles nested parentheses correctly
```

Wire-up in Phase 5 service generation:
```python
blueprint = self.blueprints.get(program_name)                       # Phase 4.5 output
service_code = self.service_gen.generate_service(                   # B.1
    ..., blueprint=blueprint                                        # Blueprint enriches LLM prompt
)
service_code = self.reviewer_agent.validate(service_code)           # B.2
service_code = self._apply_regex_sanitization(service_code)         # B.3
service_code = apply_cobolmath_arity_fixes(service_code)            # B.7
service_code = self.guaranteed_validation.validate(service_code)    # B.8
```

### 4.4 JCL Dialect Plugin — `core/dialect/jcl_plugin.py`

Implements the `DialectPlugin` interface for JCL-to-Spring Batch conversion with a handwritten 5-phase parser.

```python
class JclDialectPlugin(DialectPlugin):
    capabilities = DETECT | PARSE | BLUEPRINT | TEMPLATE
    # No GATE_C_FIX or GATE_D_HINT — JCL conversion is deterministic
```

**Data Models:**

```python
@dataclass
class JclDD:
    dd_name: str
    dsn: Optional[str]
    disp: Optional[str]       # "SHR" | "(NEW,CATLG)" etc.
    sysout: Optional[str]     # Non-automatable → TODO marker
    space: Optional[str]      # Non-automatable → TODO marker

@dataclass
class JclStep:
    step_name: str
    pgm: Optional[str]
    proc: Optional[str]
    dd_statements: List[JclDD]
    cond: Optional[str]
    parm: Optional[str]

@dataclass
class JclJob:
    job_name: str
    job_class: str
    steps: List[JclStep]
    symbolic_vars: Dict[str, str]
```

**Parser Phases:**

| Phase | Function | Input → Output |
|-------|----------|---------------|
| 1 | `_phase1_classify()` | Raw JCL source → `List[_ClassifiedLine]` |
| 2 | `_phase2_assemble()` | Classified lines → `List[_AssembledStatement]` |
| 3 | `_phase3_parse_operands()` | Assembled statements → statements with parsed KEY=VALUE operands |
| 4 | `_phase4_resolve_procs()` | Statements + PROC library → statements with symbolic substitution |
| 5 | `_phase5_semantic_analysis()` | Statements + wave_plan → statements with resolved Java class names |

**Artifact Generation:**

```python
def generate_artifacts(self, ir_program, output_dir, base_package, wave_plan=None):
    # 1. Enforce wave_type == "JCL_CONVERSION" (raise error otherwise)
    # 2. Extract JCL jobs from IR or raw source
    # 3. For each job:
    #    a. Generate {Job}JobConfiguration.java (@Configuration + @EnableBatchProcessing)
    #    b. Generate Step beans for each EXEC PGM= step
    #    c. Generate FlatFileItemReader/Writer beans for DD statements
    #    d. Generate flow conditions from COND= parameters
    #    e. Generate application.yml fragment for PARM= values
    #    f. Generate TODO markers for non-automatable constructs
    # Returns: list of generated file paths
```

**Line Classification Regex Patterns:**

| Pattern | Line Type |
|---------|-----------|
| `^//\w+ +JOB` | JOB card |
| `^//\w+ +EXEC` | EXEC statement |
| `^//\w+ +DD` | DD statement |
| `^// +IF` | IF conditional |
| `^// +INCLUDE` | INCLUDE member |
| `^//*` | Comment |

### 4.5 IMS Dialect Plugin — `core/dialect/ims_plugin.py`

Placeholder plugin registered with `capabilities = DialectCapability(0)` and `detect()` returning `False`. The DialectRegistry never calls any plugin methods on it.

```python
class ImsDialectPlugin(DialectPlugin):
    capabilities = DialectCapability(0)
    def detect(self, cobol_source: str) -> DialectDetectionResult:
        return DialectDetectionResult(detected=False)
```

### 4.6 AWS Bedrock Provider — `core/llm_client.py`

Added `bedrock` provider branch in `_call_llm()` using `boto3.client('bedrock-runtime')`.

```python
def _call_llm(self, prompt, ...):
    if self.provider == 'bedrock':
        return self._call_llm_bedrock(prompt, self.model_id)
    elif self.provider in ('openai', 'azure'):
        return self._call_llm_openai_azure(prompt, ...)
    else:
        raise ConfigurationError(f'Unknown LLM provider: {self.provider}')

def _call_llm_bedrock(self, prompt: str, model_id: str) -> str:
    # 1. Create boto3 bedrock-runtime client
    # 2. Build Messages API format body with prompt, max_tokens, temperature
    # 3. Call invoke_model() with modelId, body, contentType, accept
    # 4. Parse response JSON for completion text
    # 5. Record token usage via _record_usage()
    # 6. Retry up to 3× with backoff [1, 2, 4] seconds on timeout/empty
    # 7. Raise LLMProviderError after all retries exhausted
```

**Required Environment Variables:**

| Variable | Purpose |
|----------|---------|
| `AWS_ACCESS_KEY_ID` | AWS credentials for Bedrock API access |
| `AWS_SECRET_ACCESS_KEY` | AWS credentials for Bedrock API access |
| `AWS_DEFAULT_REGION` | AWS region where Bedrock is enabled |

### 4.7 File-Lock with Exponential Backoff — `core/wave_plan_consumer.py`

Both load and save paths use the same lock file (`{path}.lock`) for mutual exclusion.

```python
LOCK_BACKOFF_DELAYS = [1, 2, 4]  # seconds — HLD v7.0 spec

def _load_wave_plan_locked(self, path: str) -> dict:
    lock = FileLock(f'{path}.lock')
    for delay in LOCK_BACKOFF_DELAYS:
        try:
            with lock.acquire(timeout=delay):
                with open(path, 'r') as f:
                    return json.load(f)
        except Timeout:
            logger.warning(f'Lock timeout {delay}s, retrying...')
            time.sleep(delay)
    raise RuntimeError(
        'wave_plan.json lock failed after 3 attempts (1s/2s/4s). '
        'Check for stale locks or abnormally slow concurrent processes.'
    )

def _save_wave_plan_locked(self, path: str, data: dict) -> None:
    # Same pattern as _load_wave_plan_locked but with json.dump write
```

### 4.8 BLOCKED Cascade — `core/batch_conversion_orchestrator.py`

Recursive transitive cascade when a program fails Stop-Ship validation.

```python
def _cascade_blocked_status(self, failed_program: str, wave_plan: dict) -> None:
    for wave in wave_plan.get('waves', []):
        for program in wave.get('programs', []):
            if failed_program in program.get('dependencies', []):
                if program['status'] == 'NOT_STARTED':
                    program['status'] = 'BLOCKED'
                    program['blocked_reason'] = (
                        f'Dependency {failed_program} failed stop-ship validation'
                    )
                    # Recurse: cascade to this program's own dependents
                    self._cascade_blocked_status(program['name'], wave_plan)
```

### 4.9 DeterministicSeedGenerator — `core/deterministic_seed_generator.py`

Produces structurally correct Java reference implementations from IR and Blueprint data for CICS commands (14 supported) and COMPUTE statements (ANTLR AST traversal). Operates without LLM involvement.

**Data Models:**

```python
@dataclass
class CicsContext:
    repo_field: Optional[str]       # e.g., "customerRepository"
    entity_type: Optional[str]      # e.g., "CustomerRecord"
    finder_method: str              # e.g., "findByCustId" (default: "findById")
    ridfld_getter: Optional[str]    # e.g., "ctx.getWsCustId()"
    into_var: Optional[str]         # e.g., "customerRecord"
    from_var: Optional[str]         # e.g., "customerRecord"
    file_name: str                  # e.g., "CUSTFILE"
    command_type: str               # e.g., "READ"
    is_complete: bool               # True if all required fields resolved

@dataclass
class SeedResult:
    paragraph_name: str
    snippet: Optional[str]          # Combined Java code snippet
    cics_snippet: Optional[str]     # CICS-only portion
    compute_snippet: Optional[str]  # COMPUTE-only portion
    status: str                     # "complete", "partial", "none"
    unresolved_fields: list
    cics_command_types: list        # e.g., ["READ", "WRITE"]
    compute_count: int
    skipped_compute_count: int      # COMPUTE statements skipped (no _ast_node)

@dataclass
class SeedTelemetry:
    total_paragraphs: int = 0
    paragraphs_with_complete_seed: int = 0
    paragraphs_with_partial_seed: int = 0
    paragraphs_with_no_seed: int = 0
    failed_paragraphs: list = field(default_factory=list)

    @property
    def coverage_ratio(self) -> float:
        if self.total_paragraphs == 0:
            return 0.0
        return (self.paragraphs_with_complete_seed +
                self.paragraphs_with_partial_seed) / self.total_paragraphs
```

**Class Interface:**

```python
class DeterministicSeedGenerator:
    def __init__(self, ir_data: dict, blueprint: dict):
        self._ir_data = ir_data
        self._blueprint = blueprint
        self._entity_map = self._build_entity_map()
        self._repo_map = self._build_repo_map()

    def generate_seed(self, paragraph: dict) -> SeedResult:
        # Inspects paragraph statements for CICS commands and COMPUTE statements.
        # Snippet assembly: CICS always precedes COMPUTE in combined output.
        # Status: "complete" (all resolved), "partial" (some unresolved), "none" (no seedable content)

    def _resolve_cics_context(self, cics_cmd: dict) -> CicsContext:
        # Resolves repo_field, entity_type, finder_method, ridfld_getter from IR + blueprint.
        # Uses normalized camelCase Java field names from Blueprint for findByXxx strings.
        # Returns partial context with None for unresolved fields.

    def _generate_cics_snippet(self, paragraph: dict) -> Optional[str]:
        # Generates JPA code for all CICS commands in a paragraph.

    def _generate_compute_snippet(self, paragraph: dict) -> Optional[str]:
        # Generates CobolMath wrapper code for all COMPUTE statements.

    def _traverse_ast_node(self, node: dict) -> str:
        # Recursively traverses _ast_node dict to produce CobolMath call chain.
        # + -> CobolMath.add, - -> CobolMath.subtract, * -> CobolMath.multiply, / -> CobolMath.divide
        # setScale applied at ROOT expression only, not per-operation.

    def _resolve_variable_getter(self, cobol_name: str) -> str:
        # Maps COBOL variable name to Java getter using IR variable definitions.

    def _get_scale_and_rounding(self, target_var: str) -> tuple:
        # Reads java_scale and rounding_mode from IR. Defaults to (0, "DOWN").
```

**CICS Command Support Matrix (14 commands):**

| CICS Command | JPA Translation |
|-------------|----------------|
| READ | `repo.findByXxx(key)` with Optional handling |
| WRITE | `repo.save(entity)` |
| REWRITE | `repo.findByXxx(key)` then update then `repo.save()` |
| DELETE | `repo.findByXxx(key)` then `repo.delete()` |
| SEND / RECEIVE | Terminal I/O comment + logger |
| LINK / XCTL | `this.linkedService.execute(commarea)` |
| SYNCPOINT | Comment (Spring @Transactional) |
| ROLLBACK | `throw new CobolCicsGenericException(...)` |
| RETURN | `return;` with optional TRANSID capture |
| STARTBR / READNEXT / ENDBR | Browse cursor comments (JPA query lifecycle) |

### 4.10 ServiceGenerator Seed Integration — `generators/service_generator.py`

**Changes to `generate_service()`:**

```python
def generate_service(self, ...):
    # [NEW] Clear seed cache at start of each program
    self._seed_cache = {}

    # [NEW] Initialize seed generator if enabled
    seed_enabled = self.config.get('generation', {}).get(
        'deterministic_seed', {}).get('enabled', False)
    seed_generator = None
    if seed_enabled:
        seed_generator = DeterministicSeedGenerator(ir_data, blueprint)

    seed_telemetry = SeedTelemetry() if seed_enabled else None

    for paragraph in paragraphs:
        method_code = self._generate_method_from_paragraph(
            paragraph, ..., seed_generator=seed_generator,
            seed_telemetry=seed_telemetry
        )

    # [NEW] Emit summary log after paragraph loop
    if seed_telemetry:
        logger.info("Seed coverage for %s: %.1f%% ...", program_name, ...)
```

**Changes to `_generate_method_from_paragraph()`:**

```python
def _generate_method_from_paragraph(self, ..., seed_generator=None, seed_telemetry=None):
    if seed_generator is not None:
        result = seed_generator.generate_seed(paragraph)
        # Update telemetry counters
        if result.snippet:
            java_method_name = method_def.get('name', paragraph.get('name', 'UNKNOWN'))
            self._seed_cache[java_method_name] = result.snippet
            context['reference_implementation'] = result.snippet
            if result.status == 'partial':
                context['reference_implementation_partial'] = True
    # ... existing prompt building and LLM call ...
```

**Seed_Cache:** Keyed by Java method name (from Blueprint), not raw COBOL paragraph name. Passed explicitly to `GateBDeepAgent` constructor. Cleared per `generate_service()` call.

### 4.11 PromptBuilder Seed Integration — `utils/prompt_builder.py`

**Changes to `build_prompt()`:**

```python
def build_prompt(self, method_def, context, tier, ...):
    # ... existing prompt_parts assembly ...

    # [NEW] Reference implementation (second-to-last, before requirements)
    ref_impl = context.get('reference_implementation', '')
    is_partial = context.get('reference_implementation_partial', False)
    if ref_impl and ref_impl.strip():
        prompt_parts.append(self._build_reference_implementation(ref_impl, is_partial))

    # Requirements / verification checklist (always last)
    prompt_parts.append(self._build_requirements(program_context_type))

    # [NEW] Top-of-prompt reminder when reference_implementation present
    if ref_impl and ref_impl.strip():
        reminder = "[SYSTEM NOTE: A structurally correct reference implementation ...]"
        prompt_parts.insert(0, reminder)

    return '\n\n'.join([p for p in prompt_parts if p])
```

**New method `_build_reference_implementation()`:**
- Complete seed: "## REFERENCE IMPLEMENTATION" header with instructions to preserve repo calls, entity types, finder methods, BigDecimal scale/rounding
- Partial seed: "## REFERENCE IMPLEMENTATION (PARTIAL)" header with TODO instructions for unresolved sections

### 4.12 GateBDeepAgent Seed Integration — `core/gate_b_deep_agent.py`

**Constructor change:**

```python
def __init__(self, config, llm_client, enhanced_registry, blueprint,
             ir_data, classpath, compile_fn, tier,
             seed_cache: Optional[dict] = None):
    # ... existing init ...
    self._seed_cache = seed_cache or {}
    self._seed_enabled = config.get('generation', {}).get(
        'deterministic_seed', {}).get('enabled', False)
```

**Changes to `_generate_correction_prompt()`:**

```python
def _generate_correction_prompt(self, method, error_type, error):
    base_prompt = ...  # existing dispatch
    # [NEW] Append seed reference for CICS-related methods
    if self._seed_enabled:
        seed_ref = self._get_seed_reference(method)
        if seed_ref:
            base_prompt += seed_ref
    return base_prompt
```

**New method `_get_seed_reference()`:**

```python
def _get_seed_reference(self, method: str) -> Optional[str]:
    # 1. Direct cache lookup by Java method name
    snippet = self._seed_cache.get(method)
    if not snippet:
        return None
    # 2. Verify method is CICS-related via _find_ir_paragraph()
    paragraph = self._find_ir_paragraph(method)
    if paragraph is None:
        logger.warning("Seed cache hit for method '%s' but CICS verification failed", method)
        return None
    has_cics = any(
        s.get('stmt_type') == 'EXEC_CICS' or
        'cics_context' in s.get('metadata', {})
        for s in paragraph.get('statements', [])
    )
    if not has_cics:
        return None
    return "\n\n## KNOWN-GOOD REFERENCE\n\n```java\n" + snippet + "\n```"
```

### 4.13 Gate E — Testing Phase — `core/generator.py`

`_run_testing_phase()` is the final step in `generate_all()`, running after Gate D under the `FlowTracker("Post-Pipeline", "Testing")` context.

```python
def _run_testing_phase(self):
    testing_cfg = self.config.get('generation', {}).get('testing', {})
    if not testing_cfg.get('enabled', True):
        return  # disabled via config

    service_files = self._gather_service_files()  # collects *Service.java from writer.files_written
    if not service_files:
        return  # no services to test

    self.testing_report = self.testing_orchestrator.run_tests(
        self.writer.output_dir, service_files
    )
    # Write testing_report.json to output directory
    report_path = self.writer.output_dir / "testing_report.json"
    report_path.write_text(json.dumps(self.testing_report, indent=2, default=str))
```

**Dependencies:**
- `TestingOrchestrator` initialized from `config['generation']['testing']` during `ConversionEngine.__init__()`
- `_gather_service_files()` filters `writer.files_written` for paths ending in `Service.java`

### 4.14 Stop-Ship Validation — `core/batch_conversion_orchestrator.py`

**`StopShipReason` enum:**

```python
class StopShipReason(str, Enum):
    DAO_MISSING = "dao_missing"
    REPOSITORY_MISSING = "repository_missing"
    CRITICAL_COMPILATION_ERROR = "critical_compilation_error"
    SECURITY_VIOLATION = "security_violation"        # reserved — no check yet
    DATA_INTEGRITY_RISK = "data_integrity_risk"      # reserved — no check yet
    UNSUPPORTED_FEATURE = "unsupported_feature"
    PARSE_FAILURE = "parse_failure"
```

**`_check_stop_ship_issues(java_code_dir, gate_c_result, generation_result)`:**

| Check | Scan Target | Pattern | StopShipReason |
|-------|-------------|---------|----------------|
| Missing Repository | `*Service.java` files | `@Autowired` + `Repository` injection with no matching `*Repository.java` on disk | `REPOSITORY_MISSING` |
| Critical Compilation | `gate_c_result['compilation_errors']` | Regex: `cannot find symbol.*(Repository\|Service\|Entity)`, `package .* does not exist` | `CRITICAL_COMPILATION_ERROR` |
| Incomplete DAO | All `*.java` files | String match: `TODO: Add repository`, `TODO: Implement DAO` | `DAO_MISSING` |
| Unsupported Feature | `generation_result['warnings']` | Regex: `unsupported.*statement`, `cannot convert.*feature`, `skipped.*not supported` | `UNSUPPORTED_FEATURE` |

Issues are deduplicated by `(reason, file, details[:100])` tuple before returning.

**`_execute_stop_ship_cascade(batch_result, wave_plan, repo_path)`:**

1. Identifies circular dependency programs from `SystemGraph.conversion_order` → sets them to `SKIPPED`
2. For each `STOP_SHIP` program: marks as `FAILED` in wave plan, records `stop_ship_reason`
3. Calls `_cascade_blocked_status()` recursively for each failed/circular program
4. Saves mutated wave plan to disk

**`GateBResult.stop_ship` (independent signal):**

Set to `True` when `len(stubbed_methods) >= stub_budget` (default 3) in `GateBDeepAgent.run()`. Logged at Gate B.2 but does not feed into `_check_stop_ship_issues()`.

---

## 5. Existing Component Details

### 5.1 Gate C — AutomaticTypeConsistencyEngine — `core/gate_c/engine.py`

Main entry point: `ensure_compilation_success(java_project_path, ir_program)`

**Execution Flow:**
1. Build enhanced registry from IR
2. PIC X enforcement (registry-based)
3. Registry-based type fixes
4. Self-contained compatibility fixes
5. EBCDIC & defensive programming fixes
6. toString method generation
7. Structural issue fixes (imports, packages, AST garbage)
8. Pre-loop BigDecimal sanitizer
9. Initial compilation (fast javac if available)
10. Multi-iteration convergence loop (max 20 iterations):
    - Apply convergence phase fixes
    - LLM root cause analysis on stagnation
    - Oscillation detection (two-cycle error state, repeated fix fingerprint)
    - Rollback-on-regression to best known snapshot
    - Per-iteration telemetry
11. Post-healing import sanitizer
12. BigDecimal double-wrapping sanitizer
13. Final Maven validation (authoritative)

**Sub-Modules:**

| Module | File | Purpose |
|--------|------|---------|
| error_classifier | `error_classifier.py` | Maven/javac compilation, error parsing, classification |
| type_fixers | `type_fixers.py` | BigDecimal-to-String, PIC X enforcement, registry fixes |
| structural_fixers | `structural_fixers.py` | Missing imports, packages, classes, DAO stubs, AST garbage |
| cics_fixers | `cics_fixers.py` | CICS-specific repository error fixes |
| db2_fixers | `db2_fixers.py` | DB2 SQL type mismatches, SQLCA/SQLCODE mapping |
| convergence | `convergence.py` | Multi-iteration convergence strategy + LLM RCA |
| compatibility_fixers | `compatibility_fixers.py` | Spring, EBCDIC, toString, defensive programming |
| _method_library | via `__getattr__` | Fallback for remaining fix methods |

### 5.2 Gate D — GateDLLMGovernor — `core/gate_d_llm_governor.py`

Controls LLM usage across 4 phases with persistent session tracking.

```python
class LLMTriggerPhase(Enum):
    DETERMINISTIC_ONLY = "deterministic_only"   # Iterations 1-2
    SELECTIVE_LLM = "selective_llm"             # Iterations 3-4
    FINAL_REFACTORING = "final_refactoring"     # Iteration 5
    MANUAL_REVIEW = "manual_review"             # Abort — same fix twice

class GateDLLMGovernor:
    def __init__(self, max_iterations=5, max_llm_attempts_per_error=2,
                 persistence_file=None):
        # Loads persistent data from JSON if file exists
        # Initializes complexity patterns and deterministic patterns

    def should_trigger_llm(self, iteration, error_message, error_type,
                           file_path, line_number, code_context) -> Tuple[bool, str]:
        # 1. Determine phase from iteration number
        # 2. DETERMINISTIC_ONLY: check if deterministic fix available
        # 3. SELECTIVE_LLM: assess error complexity, trigger for COMPLEX/CRITICAL
        # 4. FINAL_REFACTORING: always trigger
        # 5. MANUAL_REVIEW: check abort conditions, flag for human review
        # 6. Check persistent attempts to prevent repeated token consumption

    def record_llm_usage(self, iteration, error_message, file_path,
                         fix_applied, success, llm_response):
        # Records usage with fix hash for same-fix detection
        # Saves to persistent JSON file

    def _flag_for_manual_review(self, error_message, file_path, reason):
        # Creates ManualReviewFlag and appends to manual_review_flags list
```

**Key Data Classes:**

```python
@dataclass
class LLMUsageRecord:
    iteration: int
    error_hash: str
    error_message: str
    file_path: str
    fix_applied: str
    fix_hash: str
    success: bool
    timestamp: str
    token_estimate: int

@dataclass
class ManualReviewFlag:
    file_path: str
    error_message: str
    reason: str
    timestamp: str
    iteration: int
    attempts: int
```

### 5.3 PostCompilationHealingModule — `core/post_compilation_healing_module.py`

Deterministic, registry-aware, blueprint-aware compilation error healer (~2800 lines). Classifies errors via ordered regex patterns and dispatches to 18+ specialized healer methods.

**Data Models:**

```python
class ErrorType(Enum):
    # Variable/Method Issues
    DUPLICATE_VARIABLE = "duplicate_variable"
    CANNOT_FIND_SYMBOL_VARIABLE = "cannot_find_symbol_variable"
    CANNOT_FIND_SYMBOL_METHOD = "cannot_find_symbol_method"
    CANNOT_FIND_SYMBOL_CLASS = "cannot_find_symbol_class"
    # Type Issues
    INCOMPATIBLE_TYPES = "incompatible_types"
    METHOD_NOT_APPLICABLE = "method_not_applicable"
    CONSTRUCTOR_ERROR = "constructor_error"
    # Structural Issues (fixes ~30% of failures)
    MISSING_PACKAGE = "missing_package"
    MISSING_IMPORT = "missing_import"
    STRUCTURAL_ISSUE = "structural_issue"
    # Syntax/Logic
    SYNTAX_ERROR_SEMICOLON = "syntax_error_semicolon"
    EXPRESSION_ERROR = "expression_error"
    UNREACHABLE_STATEMENT = "unreachable_statement"
    MISSING_RETURN_STATEMENT = "missing_return_statement"
    # Static context
    NON_STATIC_CONTEXT = "non_static_context"
    UNKNOWN = "unknown"

@dataclass
class HealingAction:
    action_type: str
    file_path: str
    line_number: int
    description: str
    success: bool = False
    original_code: str = ""
    fixed_code: str = ""

@dataclass
class HealingResult:
    success: bool
    message: str
    actions: List[HealingAction]
```

**Class Interface:**

```python
class PostCompilationHealingModule:
    def __init__(self, enhanced_registry=None, ir_program=None, blueprint=None):
        # Stores registry, IR, blueprint for context-aware healing
        # Initializes ordered regex patterns for error classification
        # ⚠️ Pattern order matters: specific patterns before catch-all

    def heal_compilation_errors(self, project_path, reviewer_feedback=None,
                                 blueprint=None) -> HealingResult:
        # Main entry point — reads compilation.log, classifies errors, dispatches healers
        # Accepts optional reviewer_feedback and blueprint override

    def heal_parsed_errors(self, errors, project_path, reviewer_feedback=None,
                            blueprint=None) -> HealingResult:
        # Alternative entry point — accepts pre-parsed error list

    def _classify_error(self, message) -> ErrorType:
        # Ordered regex matching — specific patterns before catch-all
        # MISSING_PACKAGE > MISSING_IMPORT > INCOMPATIBLE_TYPES > variable > method
        # > CONSTRUCTOR_ERROR > METHOD_NOT_APPLICABLE > CANNOT_FIND_SYMBOL_CLASS (catch-all)

    def _parse_maven_errors(self, log_content) -> List[Dict]:
        # Extracts file, line, column, message from Maven/javac error output
```

**Specialized Healers (18+):**

| Healer | Method | Mechanism |
|--------|--------|-----------|
| Missing Variable | `_heal_missing_variable()` | Registry → Blueprint → context inference → declaration injection at method start |
| Missing Package | `_heal_missing_package()` | Module detection → `_guess_missing_class_from_imports()` → `_create_stub_class()` |
| Missing Import | `_heal_missing_import()` | 90+ JDK/Spring import map → project-wide `_discover_import_in_project()` → `_inject_import()` |
| Type Mismatch | `_heal_type_mismatch()` | Dispatches to BigDecimal↔Integer, toBigDecimal, conditional, int↔String sub-healers |
| Missing Method | `_heal_missing_method()` | Blueprint lookup → `_find_method_alias_on_receiver()` → `_infer_receiver_type()` |
| Method Not Applicable | `_heal_method_not_applicable()` | Arity correction, overload resolution, argument type coercion |
| Constructor Error | `_heal_constructor_error()` | `_find_constructors_in_project()` → argument adaptation |
| Duplicate Variable | `_heal_duplicate_variable()` | Scope-aware duplicate removal |
| Missing Return | `_heal_missing_return()` | Return type inference → `_get_java_default_for_type()` |
| Missing Semicolon | `_heal_missing_semicolon()` | `_is_semicolon_fix_candidate()` validation → line-level repair |
| Malformed Expression | `_heal_malformed_expression()` | Statement repair, identifier injection, EOF handling |
| Unreachable Statement | `_heal_unreachable_statement()` | Dead code removal |
| Non-Static Context | `_heal_non_static_context()` | Static→instance method call rewriting |
| Field Shadow | `_heal_field_shadow()` | `_find_field_owning_method()` across class hierarchy |
| Brace Imbalance | `_heal_brace_imbalance()` | Depth-tracked brace repair |
| Expression Error | `_heal_expression_error()` | `_find_field_owning_method()`, AST-level repair |
| Reviewer Agent | `_apply_reviewer_agent_fixes()` | 6 helper methods for reviewer feedback integration |
| Unknown Error | `_heal_unknown_error()` | Fallback heuristic repair |

**Blueprint-Aware Healing:**

```python
def _get_variable_type_from_blueprint(self, var_name) -> Optional[str]:
    # Searches blueprint entities for field matching var_name
    # Returns Java type from blueprint field definition

def _get_method_signature_from_blueprint(self, method_name) -> Optional[Dict]:
    # Searches blueprint services for method matching method_name
    # Returns {name, return_type, parameters, mapped_from_paragraph}

def _find_method_alias_on_receiver(self, project_path, receiver_type,
                                     method_name, line_num) -> Optional[str]:
    # Finds class file → extracts public methods → fuzzy match via _normalize_method_stem()
```

**Wire-up in `generator.py`:**

```python
# In __init__:
self.healing_module = PostCompilationHealingModule()

# In _run_compilation_healing_pipeline():
# PostCompilationHealingModule is used by GateDIntegration internally
# and also available as fallback via _run_maven_compile_with_healing()
```

### 5.4 Docker Maven Fallback — `core/docker_maven.py`

Provides Maven compilation via Docker when Maven is not on the host PATH.

```python
MAVEN_DOCKER_IMAGE = "maven:3.9.6-eclipse-temurin-17"

def check_maven_available() -> Tuple[str, bool]:
    # Returns (mode, available) where mode is "local", "docker", or "none"
    # Checks local Maven first, then Docker fallback

def compile_with_docker(project_path, timeout_seconds=180, extra_maven_args=None) -> Dict:
    # Volume mounts: project → /workspace, ~/.m2 → /root/.m2
    # Runs: mvn compile -T 1C -DskipTests=true -fae
    # Windows path conversion: C:\Users\... → /c/Users/...
    # Returns: {success, errors, stdout, stderr, raw_log}
    # Writes compilation.log to project directory
```

### 5.5 Gate B.2 — Reviewer Agent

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

Per-service review cycle (up to 3 correction loops):
1. Compile check (static analysis)
2. Intent validation (Java matches COBOL intent)
3. Import validation (all imports resolvable)
4. Registry validation (types match ground truth)
5. If issues found → generate correction prompt → re-generate

### 5.6 Gate B.8 — Guaranteed Post-LLM Validation

5 critical sanitizers that always run after LLM generation:
1. `_fix_invalid_bigdecimal_constructors` — no raw double/float for money
2. `_fix_undeclared_cics_repository_vars` — CICS repository variable fixes
3. `_fix_undeclared_logic_variables` — undeclared variable resolution
4. `_fix_intra_class_method_calls` — internal method call fixes
5. `_fix_duplicate_cics_repository_blocks` — duplicate block removal

### 5.7 Self-Learning System — `core/self_learning/`

| File | Purpose |
|------|---------|
| `pattern_library.py` | SQLite-backed storage with 4 tables (patterns, pattern_usage, conversion_data, learning_metrics) |
| `pattern_matcher.py` | Cosine similarity matching with 32-dim feature vectors |
| `pattern_extractor.py` | Extract patterns from successful conversions |
| `reinforcement_learner.py` | Reward/penalize patterns based on compilation outcomes |
| `adaptive_converter.py` | Apply learned patterns to new conversions |
| `feature_extractor.py` | Extract 32-dim feature vectors from COBOL AST |
| `similarity_engine.py` | Vector similarity computation |
| `maintenance.py` | Pattern library cleanup and optimization |

**Pattern Lifecycle States:**

| State | Confidence | Searchable | Transition Criteria |
|-------|-----------|------------|-------------------|
| CANDIDATE | 0.5 | No | Initial state |
| VALIDATED | ≥ 0.8 | Yes | ≥ 3 distinct source programs, confidence ≥ 0.8 |
| ACTIVE | ≥ 0.8 | Yes | ≥ 5 distinct source programs, ≥ 10 uses |
| DEPRECATED | < 0.4 | No | Confidence drops below 0.4 |

SQLite error handling: all PatternLibrary methods catch `sqlite3.Error`, log a warning, and continue without blocking the pipeline.

### 5.8 Phase 5.5 — Idiomatic Refactoring Agent — `core/idiomatic_agent.py`

Runs inside `generate_services()` after Gate B.8 and before the service file is written. Applies deterministic AST-level transforms (zero LLM calls) to make generated Java more idiomatic. Skipped when self-learning bypass is active.

```python
class IdiomaticAgent:
    def __init__(self, config: dict, ast_service, compile_fn, tier: ComplexityTier):
        # config: generation.idiomatic_agent section
        # compile_fn: compilation validator for rollback-on-break
        # tier: complexity tier from Phase 0 (controls which transforms are allowed)

    def refactor(self, source: str, classpath: str) -> IdiomaticRefactoringResult:
        # Applies each enabled transform in order (T1-T7)
        # Each transform is applied independently; compilation-breaking transforms are rolled back
        # Returns: IdiomaticRefactoringResult(source, applied_transforms, methods_transformed, methods_skipped)
```

7 registered transforms:

| ID | Class | Transform | Description |
|----|-------|-----------|-------------|
| T1 | `T1CobolMathToBigDecimal` | CobolMath → BigDecimal | Replaces `CobolMath.add/subtract/multiply/divide` chains with direct `BigDecimal` arithmetic |
| T2 | `T2EvaluateToSwitch` | EVALUATE → switch | Converts cascading if-else chains into Java `switch` expressions |
| T3 | `T3StringFlagToBoolean` | String flag → boolean | Replaces `"Y"/"N"` string flag comparisons with `boolean` fields |
| T4 | `T4CtxToLocalVar` | Context → local var | Inlines single-use `ProgramContext` field accesses into local variables |
| T5 | `T5FlagPerformToWhile` | Flag PERFORM → while | Converts flag-controlled `do/while` loops into idiomatic `while` loops |
| T6 | `T6OptionalChaining` | Optional chaining | Wraps nullable dereference chains in `Optional.ofNullable()` |
| T7 | `T7TransactionalScope` | @Transactional scope | Adds `@Transactional` annotations to methods with multiple repository calls |

Each transform class implements `applies_to(node) -> bool` and `transform(source, classpath, ast_service) -> str`.

The agent is complexity-tier-aware: `_get_allowed_transforms()` returns a subset of T1-T7 based on the program's complexity tier. Higher tiers enable more aggressive transforms.

**Config flag:** `config['generation']['idiomatic_agent']['enabled']` (default: False).

---

## 6. Dialect Plugin Architecture — `core/dialect/`

### 6.1 Plugin Interface — `plugin.py`

```python
class DialectCapability(IntFlag):
    DETECT = 1
    PARSE = 2
    ENRICH_IR = 4
    BLUEPRINT = 8
    TEMPLATE = 16
    GATE_C_FIX = 32
    GATE_D_HINT = 64

class DialectPlugin(ABC):
    @property
    def name(self) -> str: ...
    @property
    def display_name(self) -> str: ...
    @property
    def capabilities(self) -> DialectCapability: ...
    def has_capability(self, cap: DialectCapability) -> bool: ...
    def detect(self, cobol_source: str) -> DialectDetectionResult: ...
    # Optional methods gated by capabilities:
    def parse(self, cobol_source, program_name, **kwargs): ...
    def enrich_ir(self, ir_data, parsed, program_name): ...
    def enrich_blueprint(self, blueprint, parsed): ...
    def generate_artifacts(self, ir_program, output_dir, base_package, **kwargs): ...
    def get_gate_c_fixers(self) -> List[Callable]: ...
    def get_gate_d_hints(self, errors) -> List[str]: ...
```

### 6.2 Registry — `registry.py`

```python
class DialectRegistry:
    def register(self, plugin: DialectPlugin) -> None: ...
    def detect(self, cobol_source: str) -> List[DialectDetectionResult]: ...
    def detected_plugins(self, cobol_source: str) -> List[DialectPlugin]: ...
    def active_plugins(self, ir_program: dict) -> List[DialectPlugin]: ...
    @property
    def all_plugins(self) -> List[DialectPlugin]: ...

def get_default_registry() -> DialectRegistry:
    # Auto-registers: CICS, DB2, JCL, IMS (placeholder)

def _auto_register_builtins(registry: DialectRegistry) -> None:
    # try/except ImportError for each plugin — graceful degradation
```

### 6.3 DB2 Plugin — Two-Tier Parsing

| Tier | Mechanism | Availability |
|------|-----------|-------------|
| Regex extraction | Always runs — extracts embedded SQL via regex | Always |
| SQLGlot enrichment | In-process **sqlglot** (pip) — AST-based SQL analysis | Optional (`pip install sqlglot`) |

**Host Variable Type Mapping (naming heuristics):**

| Pattern | Java Type |
|---------|-----------|
| `*-AMT`, `*-BAL`, `*-RATE`, `*-PRICE` | BigDecimal |
| `*-CNT`, `*-NUM`, `*-NBR`, `*-ID`, `*-CODE` | Long |
| `*-DATE`, `*-DT` | LocalDate |
| `*-TIME`, `*-TM`, `*-TIMESTAMP` | LocalDateTime |
| Default | String |

---

## 7. API Endpoints Detail — `api/app.py`

### 7.1 Batch Conversion Endpoints (NEW)

```python
class BatchConvertRequest(BaseModel):
    repo_path: str
    output_dir: str
    max_workers: int = 4  # 1-16

@app.post("/batch/convert")
async def batch_convert(request: BatchConvertRequest) -> BatchConvertResponse:
    # 1. Create job_id (UUID)
    # 2. Register in _batch_jobs dict (status: "queued")
    # 3. Spawn background task: _run_batch_job()
    # 4. Return {job_id, status: "queued"}

@app.get("/batch/{job_id}/status")
async def batch_status(job_id: str) -> BatchStatusResponse:
    # Returns: status, progress, programs_converted, programs_failed, etc.

@app.post("/batch/{job_id}/cancel")
async def batch_cancel(job_id: str) -> BatchCancelResponse:
    # Sets cancel flag on batch job, returns confirmation
```

### 7.2 Complete Endpoint Table

| Method | Endpoint | Purpose | Status |
|--------|----------|---------|--------|
| GET | `/` | Engine info | ✅ |
| GET | `/health` | Health check | ✅ |
| POST | `/convert` | Single program conversion (async) | ✅ |
| GET | `/jobs/{job_id}` | Job status | ✅ |
| GET | `/jobs` | List all jobs | ✅ |
| GET | `/jobs/{job_id}/download` | Download converted output | ✅ |
| POST | `/analyze-artifacts` | Analyze artifact structure | ✅ |
| POST | `/convert-wave` | Convert single wave | ✅ |
| POST | `/convert-all-waves` | Convert all waves | ✅ |
| GET | `/wave-plan-info` | Wave plan metadata | ✅ |
| GET | `/conversion-structure/{job_id}` | Generated file structure | ✅ |
| GET | `/learning/status` | Self-learning stats | ✅ |
| POST | `/learning/maintenance` | Pattern library maintenance | ✅ |
| POST | `/learning/extract-patterns` | Extract patterns from history | ✅ |
| GET | `/dialects` | List dialect plugins | ✅ |
| POST | `/batch/convert` | Start async batch job | ✅ |
| GET | `/batch/{id}/status` | Poll batch status | ✅ |
| POST | `/batch/{id}/cancel` | Cancel batch job | ✅ |

---

## 8. Data Models

### 8.1 Input Data Contract

```python
@dataclass
class ConversionInputs:
    enriched_manifest:    Dict[str, Any]   # enriched_manifest.json
    unified_architecture: Dict[str, Any]   # unified_architecture.json
    ir_programs:          Dict[str, dict]  # IR.json per program
    program_summaries:    Dict[str, dict]  # program_summary.json per program
    wave_plan:            Dict[str, Any]   # wave_plan.json
    generation_config:    Dict[str, Any]   # generation_config.yaml
```

### 8.2 Wave Plan Structure

```python
@dataclass
class WaveProgram:
    name:                  str
    status:                str   # NOT_STARTED | CONVERTED | FAILED | BLOCKED
    circular_dependencies: bool = False
    dependencies:          List[str] = field(default_factory=list)
    blocked_reason:        Optional[str] = None
    stop_ship_reason:      Optional[str] = None

@dataclass
class Wave:
    wave_id:   str
    wave_type: str   # "COBOL_CONVERSION" | "JCL_CONVERSION"
    programs:  List[WaveProgram]
```

### 8.3 JCL Parse Model

```python
@dataclass
class JclDD:
    dd_name: str
    dsn: Optional[str]
    disp: Optional[str]
    sysout: Optional[str]
    space: Optional[str]

@dataclass
class JclStep:
    step_name: str
    pgm: Optional[str]
    proc: Optional[str]
    dd_statements: List[JclDD]
    cond: Optional[str]
    parm: Optional[str]

@dataclass
class JclJob:
    job_name: str
    job_class: str
    steps: List[JclStep]
    symbolic_vars: Dict[str, str]
```

### 8.4 SharedCopybookResult

```python
@dataclass
class SharedCopybookResult:
    shared_copybooks: Dict[str, List[str]]  # copybook_name → [program_names]
    annotated_irs: Dict[str, dict]           # program_name → IR with annotations
```

### 8.5 Gate D Governor Models

```python
@dataclass
class LLMUsageRecord:
    iteration: int
    error_hash: str
    error_message: str
    file_path: str
    fix_applied: str
    fix_hash: str
    success: bool
    timestamp: str
    token_estimate: int

@dataclass
class ConvergenceMetrics:
    iteration: int
    error_count: int
    errors_fixed: int
    errors_introduced: int
    convergence_score: float
    phase: str

@dataclass
class ManualReviewFlag:
    file_path: str
    error_message: str
    reason: str
    timestamp: str
    iteration: int
    attempts: int
```

---

## 9. Configuration Detail — `generation_config.yaml`

```yaml
project:
  name: "cobol-conversion"
  group_id: "com.acme.payroll"        # MUST NOT be "com.company.cobol"
  version: "1.0.0-SNAPSHOT"

java:
  version: 17

spring_boot:
  version: "3.2.1"

packages:
  base_package: "com.acme.payroll"    # MUST NOT be "com.company.cobol"
  shared_package: "${base_package}.shared"
  entity_package: "${shared_package}.model"
  dto_package: "${shared_package}.dto"
  repository_package: "${shared_package}.repository"
  exception_package: "${shared_package}.exception"

modules:
  main_module: "main-module"
  shared_module: "shared-module"
  util_module: "util-module"

llm:
  provider: "openai"                  # openai | azure | bedrock
  model: "gpt-4"
  model_id: "anthropic.claude-v2"     # Bedrock only
  temperature: 0.1
  max_tokens: 4096

patterns:
  primary_key_patterns: [id, number, key, code, no, num]
  amount_patterns: [amount, balance, total, price, cost, fee]
  date_patterns: [date, dt, dob, opened, closed, created]
  flag_patterns: [flag, ind, sw, indicator, switch, is_, has_]
```

---

## 10. Error Handling Strategy

### 10.1 Required Layers (halt on failure)

| Layer | Error Type | Handling |
|-------|-----------|----------|
| LLM API | Timeout / empty response | Retry 3× with backoff [1,2,4]s → `LLMProviderError` |
| Maven compile | Compilation failure | Gate C convergence (20 iterations) → Gate D healing |
| File I/O | Read/write failure | Surface error immediately, halt pipeline |
| Data contract | Missing artifact | `ConfigurationError` at startup |
| File-lock | Lock exhausted | `RuntimeError` after 3 attempts |
| Config validation | Invalid base_package | `ConfigurationError` at startup |

### 10.2 Optional Layers (degrade gracefully)

| Layer | Error Type | Handling |
|-------|-----------|----------|
| Self-learning | SQLite error | Log warning, continue without patterns |
| SQLGlot enrichment | `sqlglot` not installed | Log warning, regex-only extraction |
| Gate B.7 arity | Detection failure | Log warning, continue to B.8 |
| Gate B.3 regex | Sanitization failure | Silent fail, logged only |
| JCL parse | Statement parse failure | Log error, TODO marker, continue |

---

## 11. Logging Architecture

```
logs/
├── conversion_{date}.log       # Main conversion log
├── debug_{date}.log            # Debug-level details
├── flow_{date}.log             # Pipeline flow tracking (FlowTracker)
├── llm_calls_{date}.log        # LLM call details (prompts, responses)
└── llm_calls.jsonl             # Structured LLM call log
```

| Logger | Level | Content |
|--------|-------|---------|
| conversion | INFO | Phase transitions, file generation, gate results |
| debug | DEBUG | Detailed processing steps, intermediate data |
| flow | INFO | Pipeline flow markers via FlowTracker context manager |
| llm_calls | INFO | Full LLM prompts and responses |

---

## 12. Template Structure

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

## 13. Changelog from LLD v3.0 to v4.0

| Change | Description |
|--------|-------------|
| `core/deterministic_seed_generator.py` | NEW -- DeterministicSeedGenerator: CICS->JPA (14 commands) and COMPUTE->CobolMath reference implementations from IR+Blueprint |
| `generators/service_generator.py` | UPDATED -- Seed injection: `_seed_cache` lifecycle, `DeterministicSeedGenerator` init, `SeedTelemetry` counters, `reference_implementation` context key |
| `utils/prompt_builder.py` | UPDATED -- `_build_reference_implementation()` section, top-of-prompt reminder, partial seed handling |
| `core/gate_b_deep_agent.py` | UPDATED -- `seed_cache` constructor param, `_get_seed_reference()` for KNOWN-GOOD REFERENCE in correction prompts |
| Directory structure | UPDATED -- Added `deterministic_seed_generator.py` to core/, 5 new test files, `fixtures/seed_golden/` directory |
| Test suite | EXPANDED -- 36 test files, ~414 tests (added 4 property test files + 1 golden fixture test file) |
| §5.8 Phase 5.5 Idiomatic Agent | NEW -- Documents `IdiomaticAgent` class, 7 deterministic AST transforms (T1-T7), complexity-tier-aware transform selection, rollback-on-break behavior |
| §4.13 Gate E Testing Phase | NEW -- Documents `_run_testing_phase()` implementation: TestingOrchestrator delegation, service file gathering, testing_report.json output |
| §4.14 Stop-Ship Validation | NEW -- Documents `StopShipReason` enum (7 values), `_check_stop_ship_issues()` 4-check table, `_execute_stop_ship_cascade()` flow, `GateBResult.stop_ship` independent signal |

---

## 14. Changelog from LLD v2.0 to v3.0

| Change | Description |
|--------|-------------|
| `core/post_compilation_healing_module.py` | NEW — PostCompilationHealingModule: 18+ specialized deterministic healers with registry/blueprint awareness (~2800 lines) |
| `core/docker_maven.py` | NEW — Docker-based Maven fallback compilation via `maven:3.9.6-eclipse-temurin-17` with Windows path conversion |
| `core/generator.py` | UPDATED — `_run_compilation_healing_pipeline()` now orchestrates 6-step flow: static validation → Spring annotation fix → structural filter → semantic healing → full Gate D → fallback |
| `core/gate_d_integration.py` | UPDATED — Two-tier architecture: PostCompilationHealingModule (Tier 1) + LLM-assisted GateDIntegration (Tier 2) |
| Directory structure | UPDATED — Added `post_compilation_healing_module.py` and `docker_maven.py` to core/ |
| Section numbering | UPDATED — Renumbered §5.3–§5.7 to accommodate new PostCompilationHealingModule and Docker Maven sections |
| Test suite | UPDATED — 32 test files |

---

## 15. Changelog from LLD v1.0 to v2.0

| Change | Description |
|--------|-------------|
| `core/blueprint_planner.py` | NEW — BlueprintPlanner: 10-step deterministic IR+EVR→blueprint with entity consolidation, persistence chain, CICS enrichment |
| `core/generator.py` | UPDATED — Phase 4.5 orchestration: `generate_blueprints()`, `_build_minimal_blueprint()`, `_merge_blueprints_for_gate_d()`, `self.blueprints` dict, blueprint passed to `generate_service()` |
| `generators/service_generator.py` | UPDATED — `generate_service()` accepts optional `blueprint` parameter; stores `_blueprint` and `_consolidation_map` for LLM prompt enrichment |
| `core/gate_d_integration.py` | UPDATED — `_resolve_entity_catalog()` resolves program-local + shared entities with namespace isolation |
| `tests/test_blueprint_planner_properties.py` | NEW — 15 property tests (9 mandatory + 6 deterministic) for blueprint correctness (CP-24 through CP-32) |
| `core/shared_copybook_detector.py` | NEW — SharedCopybookDetector + SharedCopybookResult |
| `core/gate_b_cobolmath_arity_fix.py` | NEW — Gate B.7 balanced-paren arity detection |
| `core/dialect/jcl_plugin.py` | NEW — JCL dialect plugin with 5-phase parser |
| `core/dialect/ims_plugin.py` | NEW — IMS placeholder plugin |
| `core/llm_client.py` | UPDATED — Added `_call_llm_bedrock()` with boto3 |
| `core/wave_plan_consumer.py` | UPDATED — FileLock + exponential backoff [1,2,4]s |
| `core/batch_conversion_orchestrator.py` | UPDATED — `_cascade_blocked_status()` recursive cascade |
| `core/generator.py` | UPDATED — `_validate_generation_config()` base_package check |
| `core/dialect/registry.py` | UPDATED — Auto-registers JCL + IMS plugins |
| `api/app.py` | UPDATED — Added `/batch/convert`, `/batch/{id}/status`, `/batch/{id}/cancel` |
| `tests/` | EXPANDED — 32 test files including 32 correctness property tests |

---

## Changelog from LLD v4.0 to v5.0

| Change | File(s) | Description |
|--------|---------|-------------|
| Gate B.1.1 Context Alignment Validator | `core/generator.py` | NEW — `_validate_context_type_alignment()` deterministic regex scan rejects foreign `*ProgramContext` types after B.1 LLM generation; auto-coerces via `_coerce_service_program_context_type` |
| Gate B.2 Foreign Context Pre-flight | `core/gate_b_deep_agent.py` | NEW — `_validate_foreign_context_types()` + `_regenerate_with_type_constraint()` in GateBDeepAgent.run(); one-shot LLM regeneration on violation before compile loop; debug logging on clean/skip paths |
| Gate B.2 ProgramContext File Pre-flight | `core/gate_b_deep_agent.py` | NEW — `_ensure_program_context_files_exist()` generates missing ProgramContext DTOs in shared-module before Maven compile |
| Prompt Rule 14 | `utils/prompt_builder.py` | NEW — ProgramContext type ownership rule in system prompt header; `_build_context_ownership_constraint()` dynamic constraint section per-prompt |
| Wave Runner Module Install | `core/wave_plan_consumer.py` | NEW — `_install_module_to_local_m2()` runs `mvn install -pl {program}-module -am` after each successful conversion; uses `resolve_maven_command()` for cross-platform Maven discovery |
| Maven Reactor Classpath | `core/maven_reactor_utils.py` | UPDATED — `classpath_build_maven_args()` accepts optional `current_program_module` parameter; fallback prefers program modules over shared-module |
| Scoped Maven Compile | `core/generator.py`, `core/gate_d_deep_agent.py` | UPDATED — `_scoped_maven_compile_args()` and `GateDTools._scoped_compile_args()` use `-pl {program}-module -am` (not hardcoded `shared-module`) |
| Parent POM Scoping | `core/generator.py` | UPDATED — `_generate_program_module_pom_only()` discovers ALL `*-module` directories with `pom.xml` on disk; module POM dependencies filtered to scoped parent POM modules |
| Consolidated Architecture Filtering | `core/consolidated_architecture.py` | UPDATED — `build_consolidated_architecture()` accepts `output_dir` parameter; filters callee dependencies where callee module has no source code |
| Gate D Dependency Guard | `core/generator.py` | NEW — `_validate_pom_deps_resolvable()` runs `mvn dependency:resolve -pl {program}-module -am` before heal loop; uses `resolve_maven_command()` |
| Gate D LLM Ledger Override | `core/gate_d_deep_agent.py` | UPDATED — SELECTIVE_LLM and FINAL_REFACTORING phases permit LLM re-attempts when 3+ errors of same family remain; diagnostic logging in SELECTIVE_LLM branch |
| Gate D Deep Agent Scoped Compile | `core/gate_d_deep_agent.py` | UPDATED — `GateDTools` accepts `consolidated_program_name`; `compile_module()` uses scoped `-pl` args |
| Dependency Resolver Guard | `core/dependency_resolver.py` | UPDATED — `ensure_pom_dependency()` checks `_module_has_source()` before adding POM dependencies |
| Maven Module Validator | `core/maven_module_dependency_validator.py` | UPDATED — Step 2 removes non-reactor dependencies; Step 3 skips adding deps on modules without source; `_module_has_source()` and `_remove_dependency_from_pom()` added |
| Post-Compilation Healing | `core/post_compilation_healing_module.py` | UPDATED — `_heal_missing_import()` generates missing ProgramContext DTOs on-the-fly; `_heal_dependency_resolution()` removes deps on unconverted modules; `_remove_dependency_from_pom()` added |
| Gate E Reactor Invocation | `core/testing_orchestrator.py` | UPDATED — `_execute_maven_test()` uses `resolve_maven_reactor_invocation()` for correct cwd and `-pl ... -am` args |
