# Integration Plan: Research Branch → New Codebase
**Created:** March 3, 2026  
**Scope:** Port all missing research branch components into `backend_conversion_engine/`  
**Approach:** 5 phases, each independently testable, ordered by dependency chain

---

## Current State

The new codebase (`backend_conversion_engine/`) has a working pipeline:
```
Artifacts → ManifestLoader → ArchitectureOrchestrator (Gate A)
  → Foundation (Maven, Exceptions, Utils, Contexts)
  → Shared DTOs (Copybooks, BMS)
  → Entities (Gate B.1)
  → Configuration
  → Services (Gate B.2, LLM-assisted via TwoPhaseGenerator)
  → Repositories (Gate B.1)
  → Type Consistency (Phase 7)
  → Compilation & Healing (Gate C)
  → Testing (Gate D — currently just test orchestrator)
```

The research branch (`backend_engine_cbl_java/`) has a richer pipeline with:
- Typed IR model + COBOL→IR builder
- LLM blueprint designer (JavaDesignAgent)
- LLM code generator with COBOL-specific gates (B.8.1, B.8.2)
- Full Gate D (8 components: error families, oscillation detection, LLM governor, field discovery)
- COBOL-specific generators (CICS, REDEFINES, ALTER, JPA, Transactional)
- Batch conversion orchestrator
- Hierarchical project analyzer
- Pipeline contracts

---

## Phase 1: Wire Staged Files (Already Copied, Not Integrated)
**Effort:** Low — files exist in `augmentation_files_to_copy/`, just need placement + import fixes  
**Risk:** Low — these were already designed for this codebase  
**Prerequisite:** None

### 1A. Verify Priority 1 files already in `core/`

These files from `augmentation_files_to_copy/priority_1_critical/` appear to ALREADY be in `backend_conversion_engine/core/`:

| Staged File | Active File | Status |
|---|---|---|
| `enhanced_variable_registry.py` | `core/enhanced_variable_registry.py` | ✅ Already active |
| `variable_registry.py` | `core/variable_registry.py` | ✅ Already active |
| `variable_registry_integration.py` | `core/variable_registry_integration.py` | ✅ Already active |
| `type_mapper.py` | `core/type_mapper.py` | ✅ Already active |
| `type_mapper_enhanced.py` | `core/type_mapper_enhanced.py` | ✅ Already active |
| `java_syntax_validator.py` | `core/java_syntax_validator.py` | ✅ Already active |
| `java_compilation_validator.py` | `core/java_compilation_validator.py` | ✅ Already active |
| `maven_dependency_manager.py` | `core/maven_dependency_manager.py` | ✅ Already active |
| `post_compilation_healing_module.py` | `core/post_compilation_healing_module.py` | ✅ Already active |
| `automatic_type_consistency_engine.py` | `core/automatic_type_consistency_engine.py` | ✅ Already active |
| `java_code_generator_reviewer_patch.py` | `core/java_code_generator_reviewer_patch.py` | ✅ Already active |
| `reviewer_agent_integration.py` | `core/reviewer_agent_integration.py` | ✅ Already active |

**Missing from Priority 1 (need to copy to `core/`):**

| Staged File | Target | Action |
|---|---|---|
| `priority_1_critical/core/java_structural_validation.py` | `core/java_structural_validation.py` | Copy + fix imports |
| `priority_1_critical/core/parent_field_validator.py` | `core/parent_field_validator.py` | Copy + fix imports |
| `priority_1_critical/core/spring_annotation_validator.py` | `core/spring_annotation_validator.py` | Copy + fix imports |
| `priority_1_critical/core/ir_comparison_validation.py` | `core/ir_comparison_validation.py` | Copy + fix imports |
| `priority_1_critical/modules_generation_services/validation_service.py` | `core/validation_service.py` | Copy + fix imports |

### 1B. Wire Reviewer Agent Module

The `reviewer_agent/` directory already exists in `backend_conversion_engine/` with the full module structure. Verify it's properly imported and wired:

**Action items:**
1. Verify `reviewer_agent/` module has all files from `augmentation_files_to_copy/priority_2_reviewer_agent/`
2. Verify `core/reviewer_agent_integration.py` properly imports from `reviewer_agent/`
3. Verify `generator.py` `_run_reviewer_agent_on_service()` is calling the integration layer
4. Test: run a conversion and check reviewer agent logs appear

### 1C. Wire Testing Pipeline

**Action items:**
1. Check if `core/testing_orchestrator.py` is the active version or needs replacement from `priority_3_testing/`
2. Verify `generator.py` `_run_testing_phase()` is calling the testing orchestrator
3. Copy `priority_3_testing/modules_testing/services/` files if not already present

### 1D. Wire Optional Supplementary Files

**Action items:**
1. Copy `optional_supplementary/ir_based_code_reviewer.py` → `core/ir_based_code_reviewer.py`
2. Copy `optional_supplementary/java_ir_builder.py` → `core/java_ir_builder.py`
3. Copy `optional_supplementary/java_ir_models.py` → `core/java_ir_models.py`
4. Copy `optional_supplementary/java_ir_conversion.py` → `core/java_ir_conversion.py`
5. Copy `optional_supplementary/data_serialization_generator.py` → `core/data_serialization_generator.py`
6. Fix imports in all copied files

---

## Phase 2: Port COBOL-Specific Generators
**Effort:** Medium — self-contained modules, minimal dependencies  
**Risk:** Medium — need to integrate with existing `generators/` and `generator.py`  
**Prerequisite:** Phase 1 complete

### 2A. Port `alter_statement_handler.py`

**Source:** `research/core/alter_statement_handler.py`  
**Target:** `backend_conversion_engine/core/alter_statement_handler.py`

**Steps:**
1. Copy file from research branch
2. Fix imports: `from .advanced_ir_models import ...` → remove or adapt (new codebase doesn't have `advanced_ir_models.py`)
3. The handler is self-contained (uses only standard lib + IR data)
4. Wire into `service_generator.py`: after LLM generates method body, check for ALTER patterns and apply handler
5. Add config flag in `generation_config.yaml`: `alter_statement_handling: { enabled: true, default_strategy: "auto" }`

**Integration point in `generator.py`:**
```python
# In generate_services(), after service code is generated:
if self.alter_handler and alter_patterns_detected:
    service_code = self.alter_handler.process(service_code, ir_data)
```

### 2B. Port `redefines_code_generator.py`

**Source:** `research/core/redefines_code_generator.py`  
**Target:** `backend_conversion_engine/core/redefines_code_generator.py`

**Dependencies to resolve:**
- `from .advanced_ir_models import RedefinesIR, RedefinesGroup, RedefinedField, UnionType, AccessPattern, UnionAccessType, MemoryLayout`
- `from .ir_model_v2 import IRField, IRFieldType`

**Steps:**
1. Copy file from research branch
2. Port the required dataclasses from `advanced_ir_models.py` — create `core/advanced_ir_models.py` with just the REDEFINES-related models
3. Port `IRField` and `IRFieldType` from `ir_model_v2.py` — create `core/ir_model_v2.py` with just these types (this also serves Phase 4)
4. Wire into `generator.py` `generate_entities()`: detect REDEFINES in IR data, generate union-type classes
5. Add REDEFINES detection in `ManifestLoader` or IR processing

**Integration point in `generator.py`:**
```python
# In generate_entities(), after standard entity generation:
redefines_groups = self._detect_redefines(ir_data)
if redefines_groups:
    self.redefines_gen.generate_union_classes(redefines_groups, package)
```

### 2C. Port `cics_code_generator.py`

**Source:** `research/core/cics_code_generator.py`  
**Target:** `backend_conversion_engine/core/cics_code_generator.py`

**Steps:**
1. Copy file from research branch
2. Fix imports (depends on `advanced_ir_models.py` for CICS IR types — add to the models file from 2B)
3. Wire into `generator.py`: the new codebase already loads `self.cics_resources` and has `_generate_cics_transaction_controller()` — extend this to also generate CICS exception classes and message service
4. Add CICS exception generation to `generate_exceptions()` phase
5. Add CICS service generation to `generate_services()` phase

**Integration point in `generator.py`:**
```python
# In generate_exceptions():
if self.cics_resources:
    self.cics_gen.generate_exception_hierarchy(package)
    self.cics_gen.generate_response_codes(package)

# In generate_services():
if self.cics_resources and program_has_cics:
    cics_service_code = self.cics_gen.generate_cics_service(ir_data, cics_commands)
```

### 2D. Port `jpa_spring_data_integration.py`

**Source:** `research/core/jpa_spring_data_integration.py`  
**Target:** `backend_conversion_engine/core/jpa_spring_data_integration.py`

**Steps:**
1. Copy file from research branch
2. Fix imports: depends on `advanced_ir_models.py` (SqlIR, HostVariable) and `ir_model_v2.py` (IRField, IRFieldType)
3. Wire into `entity_generator.py`: enhance entity generation with full JPA annotations, validation constraints, relationship mapping
4. Wire into `repository_generator.py`: enhance repository generation with derived query methods

### 2E. Port `semantic_logic_healing_llm.py`

**Source:** `research/core/semantic_logic_healing_llm.py`  
**Target:** `backend_conversion_engine/core/semantic_logic_healing_llm.py`

**Steps:**
1. Copy file from research branch
2. Fix imports (uses LLM client — adapt to use `core/llm_client.py`)
3. Wire into `_run_compilation_healing_pipeline()` in `generator.py`: after deterministic healing, apply LLM semantic healing for remaining COMPUTE-related errors

### 2F. Port `method_naming_enforcer.py`

**Source:** `research/core/method_naming_enforcer.py`  
**Target:** `backend_conversion_engine/core/method_naming_enforcer.py`

**Steps:**
1. Copy file (self-contained, no external dependencies)
2. Wire into `service_generator.py`: apply naming enforcement after method generation
3. Wire into `two_phase_generator.py`: apply naming enforcement in Phase 1

---

## Phase 3: Port Full Gate D Pipeline
**Effort:** High — 5 interconnected components  
**Risk:** Medium — research branch's `cobol_conversion_service.py` already imports `GateDIntegration`  
**Prerequisite:** Phase 1 complete

### 3A. Port `gate_d_integration.py` (Orchestrator)

**Source:** `research/core/gate_d_integration.py`  
**Target:** `backend_conversion_engine/core/gate_d_integration.py`

**Note:** The new codebase's `cobol_conversion_service.py` (in research services/) already imports this. We need to make it work with the new codebase's `generator.py` pipeline.

**Steps:**
1. Copy file from research branch
2. Fix imports to reference new codebase paths
3. The 8 sub-components need to be available (3B-3E below)
4. Wire into `generator.py` `_run_compilation_healing_pipeline()`: replace the current basic healing with full Gate D

**Integration point in `generator.py`:**
```python
# Replace _run_compilation_healing_pipeline() internals:
def _run_compilation_healing_pipeline(self):
    if self.gate_d:
        result = self.gate_d.run_full_pipeline(
            java_files=self._collect_java_files(),
            ir_files=self.ir_files,
            compilation_cfg=self._get_compilation_config()
        )
    else:
        # Fallback to current basic healing
        self._run_maven_compile_with_healing(compilation_cfg)
```

### 3B. Port `gate_d_llm_governor.py`

**Source:** `research/core/gate_d_llm_governor.py`  
**Target:** `backend_conversion_engine/core/gate_d_llm_governor.py`

**Steps:**
1. Copy file (mostly self-contained — uses standard lib + logging)
2. Fix any LLM client imports to use `core/llm_client.py`
3. Configure persistent storage path in `generation_config.yaml`

### 3C. Port `llm_error_resolver_gate_d.py`

**Source:** `research/core/llm_error_resolver_gate_d.py`  
**Target:** `backend_conversion_engine/core/llm_error_resolver_gate_d.py`

**Steps:**
1. Copy file
2. Fix imports: needs `enhanced_variable_registry` (already in core), `ir_model_v2` (from Phase 2B), LLM client
3. Wire into `gate_d_integration.py` as sub-component

### 3D. Port `llm_field_discovery_gate_d.py`

**Source:** `research/core/llm_field_discovery_gate_d.py`  
**Target:** `backend_conversion_engine/core/llm_field_discovery_gate_d.py`

**Steps:**
1. Copy file
2. Fix imports: needs `enhanced_variable_registry`, LLM client
3. Wire into `gate_d_integration.py` as sub-component

### 3E. Port `transactional_code_generator.py`

**Source:** `research/core/transactional_code_generator.py`  
**Target:** `backend_conversion_engine/core/transactional_code_generator.py`

**Steps:**
1. Copy file (self-contained — uses only standard lib: tempfile, shutil, pathlib)
2. Wire into `gate_d_integration.py` for atomic code writes during healing
3. Optionally wire into `file_writer.py` for all code generation

---

## Phase 4: Port IR Model & Pipeline Contracts
**Effort:** High — foundational change affecting many components  
**Risk:** High — changes data structures flowing through the entire pipeline  
**Prerequisite:** Phases 1-3 complete (pipeline works without typed IR)

### 4A. Port `ir_model_v2.py` (Full Typed IR Model)

**Source:** `research/core/ir_model_v2.py`  
**Target:** `backend_conversion_engine/core/ir_model_v2.py`

**Note:** Phase 2B already creates a minimal version. This step expands it to the full model.

**Steps:**
1. Copy full file from research branch
2. No external dependencies (uses only standard lib + dataclasses)
3. Create adapter layer: `core/ir_adapter.py` that converts current dict-based IR to typed `IRProgram` objects
4. Gradually migrate components to use typed IR instead of dicts

**Adapter pattern (non-breaking):**
```python
# core/ir_adapter.py
def dict_to_ir_program(ir_dict: dict) -> IRProgram:
    """Convert legacy dict IR to typed IRProgram"""
    ...

def ir_program_to_dict(ir_program: IRProgram) -> dict:
    """Convert typed IRProgram back to dict for backward compatibility"""
    ...
```

### 4B. Port `advanced_ir_models.py`

**Source:** `research/core/advanced_ir_models.py`  
**Target:** `backend_conversion_engine/core/advanced_ir_models.py`

**Note:** Phase 2B already creates a minimal version. This step expands it.

**Steps:**
1. Copy full file from research branch
2. Fix imports to reference local `ir_model_v2.py`

### 4C. Port `pipeline_contracts.py`

**Source:** `research/modules/pipeline_contracts.py`  
**Target:** `backend_conversion_engine/core/pipeline_contracts.py`

**Steps:**
1. Copy file
2. Fix imports
3. Add contract validation calls at stage boundaries in `generator.py`:
   - After `generate_program_contexts()` → validate analysis stage output
   - After `generate_services()` → validate generation stage output
   - After `_run_compilation_healing_pipeline()` → validate testing stage output

### 4D. Port `dependency_graph_utils.py`

**Source:** `research/core/dependency_graph_utils.py`  
**Target:** `backend_conversion_engine/core/dependency_graph_utils.py`

**Steps:**
1. Copy file (self-contained)
2. Wire into `ManifestLoader` or `generator.py` init: after loading IR files, prune dependency graph

---

## Phase 5: Port Batch & Hierarchical Conversion
**Effort:** High — new orchestration layer on top of existing pipeline  
**Risk:** Medium — additive, doesn't change existing single-program flow  
**Prerequisite:** Phases 1-4 complete

### 5A. Port `project_hierarchy_analyzer.py`

**Source:** `research/core/project_hierarchy_analyzer.py`  
**Target:** `backend_conversion_engine/core/project_hierarchy_analyzer.py`

**Steps:**
1. Copy file (mostly self-contained — uses standard lib + regex)
2. Fix imports
3. Create CLI entry point or API endpoint for project analysis

### 5B. Port `hierarchical_global_context.py`

**Source:** `research/core/hierarchical_global_context.py`  
**Target:** `backend_conversion_engine/core/hierarchical_global_context.py`

**Steps:**
1. Copy file
2. Fix imports: depends on `project_hierarchy_analyzer.py` (5A) and `variable_registry.py` (already in core)

### 5C. Port `batch_conversion_orchestrator.py`

**Source:** `research/core/batch_conversion_orchestrator.py`  
**Target:** `backend_conversion_engine/core/batch_conversion_orchestrator.py`

**Steps:**
1. Copy file
2. Fix imports: depends on `system_dependency_graph.py` — need to port this too
3. Adapt to use `ConversionEngine` from `generator.py` as the per-program converter
4. Add batch conversion API endpoint in `api/app.py`
5. Add CLI entry point for batch conversion

### 5D. Port `system_dependency_graph.py`

**Source:** `research/core/system_dependency_graph.py`  
**Target:** `backend_conversion_engine/core/system_dependency_graph.py`

**Steps:**
1. Copy file
2. Fix imports
3. Wire into batch orchestrator (5C)

### 5E. Port Hierarchical Conversion Service

**Source:** `research/services/hierarchical_project_conversion_service.py`  
**Target:** `backend_conversion_engine/services/hierarchical_project_conversion_service.py` (new directory)

**Steps:**
1. Create `backend_conversion_engine/services/` directory
2. Copy file
3. Fix imports to reference new codebase components
4. Wire into API and CLI

---

## Phase Summary

| Phase | Components | Files to Port | Effort | Dependencies |
|---|---|---|---|---|
| 1 | Wire staged files | ~5 new copies + verification | Low | None |
| 2 | COBOL-specific generators | 6 files + `advanced_ir_models.py` stub | Medium | Phase 1 |
| 3 | Full Gate D pipeline | 5 files | High | Phase 1 |
| 4 | IR model + contracts | 4 files + adapter | High | Phases 1-3 |
| 5 | Batch + hierarchical | 5 files + service | High | Phases 1-4 |

**Total files to port:** ~25 files from research branch  
**Total files to wire:** ~5 files from `augmentation_files_to_copy/`  
**Estimated total effort:** 3-5 days for an experienced developer

---

## Config Changes Needed

Add to `config/generation_config.yaml`:
```yaml
generation:
  # Existing...
  
  # Phase 2 additions
  alter_statement_handling:
    enabled: true
    default_strategy: "auto"  # auto, state_machine, flag_based, strategy_pattern
  
  redefines_handling:
    enabled: true
    validation_strategy: "runtime_check"  # none, runtime_check, discriminator, bounds_check
  
  cics_generation:
    enabled: true
    generate_exception_hierarchy: true
    generate_message_service: true
  
  jpa_enhancement:
    enabled: true
    generate_validation_annotations: true
    generate_relationship_annotations: true
  
  semantic_healing:
    enabled: true
    compute_healing: true
  
  method_naming:
    enforce_camel_case: true
    enforce_boolean_prefix: true
  
  # Phase 3 additions
  gate_d:
    enabled: true
    max_iterations: 5
    llm_governor:
      enabled: true
      deterministic_iterations: 2
      selective_llm_iterations: 2
      final_refactoring_iteration: 5
      persistent_storage: true
      storage_path: "logs/gate_d_governor.json"
    field_discovery:
      enabled: true
    error_resolver:
      enabled: true
      trigger_after_iteration: 2
    transactional_writes:
      enabled: true
  
  # Phase 5 additions
  batch_conversion:
    enabled: false  # Enable when ready
    max_workers: 4
    shared_cache: true
    stop_ship_blocking: true
  
  hierarchical_analysis:
    enabled: false  # Enable when ready
    layer_classification: true
    cross_file_context: true
```

---

## Execution Order

Start with Phase 1 (wire staged files) — this is the fastest win and unblocks everything else. Then proceed through Phases 2-5 in order. Each phase can be tested independently before moving to the next.

Want me to start executing Phase 1?
