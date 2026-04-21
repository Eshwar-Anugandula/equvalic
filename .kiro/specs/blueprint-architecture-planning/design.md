# Design Document: Blueprint Architecture Planning

## Overview

The Blueprint Architecture Planning feature introduces a new pipeline phase ("Phase 4.5" / "Gate A.5") into the main COBOL-to-Java conversion engine that runs after Gate A (GroundTruthRegistry + TypeContract + EnhancedVariableRegistry) but before Gate B (ServiceGenerator). This phase produces a holistic Java blueprint JSON artifact that describes the entire target Java project architecture — entities, services, methods, fields, persistence patterns, and CICS metadata — before any code generation begins.

Currently, the main engine generates each Java artifact in isolation: entities from FILE SECTION records, services from IR paragraphs, repositories from entity definitions. There is no intermediate planning step that reasons about the project as a whole. The sandbox's `JavaDesignAgent` (Stage 4) solves this by producing a deterministic blueprint from IR + EnhancedVariableRegistry, then optionally refining it with an LLM. This design ports that capability into the main engine, closing five critical gaps: (1) no blueprint artifact, (2) no entity consolidation, (3) Gate D lacks blueprint context, (4) no CICS enrichment at design level, (5) no persistence pattern computation.

The blueprint becomes the single source of truth for downstream phases: ServiceGenerator (Gate B) uses it for architecture-aware code generation, and GateDIntegration (Gate D) uses it for architecture-aware compilation healing.

## Architecture

### Current Pipeline (Before)

```mermaid
graph LR
    A[Phase 0<br/>IR Dedup + EVR] --> B[Phase 1-4<br/>Gate A: Maven, Exceptions,<br/>DTOs, Entities]
    B --> C[Phase 5<br/>Gate B: Services<br/>method-by-method isolation]
    C --> D[Phase 6-7<br/>Gate A: Repos, Config]
    D --> E[Phase 8<br/>Gate C: Type Consistency]
    E --> F[Phase 9<br/>Gate D: Compilation Healing<br/>⚠️ No blueprint context]
```

### Proposed Pipeline (After)

```mermaid
graph LR
    A[Phase 0<br/>IR Dedup + EVR] --> B[Phase 1-4<br/>Gate A: Maven, Exceptions,<br/>DTOs, Entities]
    B --> BP["Phase 4.5<br/>Gate A.5: BlueprintPlanner<br/>IR + EVR → Blueprint JSON"]
    BP --> C[Phase 5<br/>Gate B: Services<br/>✅ Blueprint-aware generation]
    C --> D[Phase 6-7<br/>Gate A: Repos, Config]
    D --> E[Phase 8<br/>Gate C: Type Consistency]
    E --> F[Phase 9<br/>Gate D: Compilation Healing<br/>✅ Blueprint-aware healing]

    style BP fill:#2d6a4f,stroke:#1b4332,color:#fff
```

### Blueprint Data Flow

```mermaid
sequenceDiagram
    participant CE as ConversionEngine
    participant EVR as EnhancedVariableRegistry
    participant BP as BlueprintPlanner
    participant SG as ServiceGenerator (Gate B)
    participant GD as GateDIntegration (Gate D)

    Note over CE: Phase 0: Build EVR per program
    CE->>EVR: register_from_ir_program(ir_data)
    EVR-->>CE: finalized EVR (immutable)

    Note over CE: Phase 1-4: Gate A artifacts
    CE->>CE: generate entities, DTOs, repos...

    Note over CE: Phase 4.5: Blueprint Planning
    CE->>BP: plan(ir_data, evr, program_summary)
    BP->>BP: analyze_patterns(ir_data)
    BP->>BP: map_ir_to_blueprint(ir_data, patterns, evr)
    BP->>BP: compute_entity_persistence(blueprint, ir_data)
    BP->>BP: extract_cics_metadata(ir_data, entities)
    BP->>BP: build_file_entity_map(ir_data, entities)
    BP->>BP: attach_business_keys(blueprint, ir_data, evr)
    BP->>BP: enrich_methods_with_cics_operations(blueprint)
    BP->>BP: consolidate_simple_entities(blueprint)
    BP-->>CE: blueprint JSON dict

    Note over CE: Phase 5: Gate B with blueprint
    CE->>SG: generate_service(..., blueprint=blueprint)
    SG->>SG: Use blueprint entities, methods, CICS intent

    Note over CE: Phase 9: Gate D with blueprint
    CE->>GD: GateDIntegration(blueprint=combined_blueprint)
    GD->>GD: Resolve entities via program namespace + shared_entities
```

## Components and Interfaces

### Component 1: BlueprintPlanner

**Purpose**: Pure deterministic mapper that transforms IR + EnhancedVariableRegistry into a holistic Java project blueprint. This is the main engine equivalent of the sandbox's `JavaDesignAgent`, but without LLM refinement (the main engine's ServiceGenerator handles LLM calls in Gate B).

**Location**: `core/blueprint_planner.py` (new file)

**Interface**:
```python
class BlueprintPlanner:
    def __init__(self, config: Dict[str, Any]):
        """
        Args:
            config: Generation config dict (for base_package, group_id, etc.)
        """

    def plan(
        self,
        ir_data: Dict[str, Any],
        variable_registry: EnhancedVariableRegistry,
        program_summary: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Produce a complete Java blueprint from IR + registry.

        Returns:
            Blueprint dict with keys: blueprint_version, artifact_type,
            base_package, entities, enums, config_classes, services,
            batch_jobs, cics_metadata, file_entity_map, registry_metadata,
            control_flow_patterns, consolidation_map
        """
```

**Responsibilities**:
- Detect artifact type (CLI_APP, SPRING_BATCH_JOB, REST_SERVICE) from IR I/O patterns
- Analyze COBOL patterns (lookups, enums, static data, batch loops, EVALUATE strategies)
- Map IR records to Java entities using EnhancedVariableRegistry field types
- Consolidate simple level-01 records into a single WorkingStorageContext class (anti-Component-Anti-Pattern), excluding shared copybook records
- Exclude records flagged as `is_shared_copybook` from consolidation — these map directly to their shared-module DTO representation
- Filter non-generatable paragraphs (EXIT, GOBACK, SECTION_TERMINUS, declaratives) before method mapping
- Map qualifying IR paragraphs to Java service methods with registry-enhanced constraints
- Extract and normalize CICS metadata (repositories, transactional paragraphs, linked services, maps)
- Compute entity persistence (JPA/JDBC/none) from FD section, CICS files, INDEXED files
- Build deterministic file→entity mapping from FD section and CICS commands
- Attach business keys to persistent entities from RECORD KEY, ALTERNATE KEY, CICS RIDFLD
- Enrich methods with CICS operation semantics (cics_intent: repository, operation, key)
- Rewrite phantom required_classes after consolidation
- Return consolidation_map alongside blueprint for EVR ownership translation by downstream consumers

### Component 2: ConversionEngine Integration

**Purpose**: Orchestrate BlueprintPlanner as Phase 4.5 in the existing pipeline and pass the blueprint to downstream consumers.

**Interface changes to `core/generator.py`**:
```python
class ConversionEngine:
    # New instance variable
    self.blueprints: Dict[str, Dict[str, Any]] = {}  # program_name → blueprint

    # New methods
    def generate_blueprints(self):
        """Phase 4.5: Generate blueprint for each program with full error isolation."""

    def _merge_blueprints_for_gate_d(self) -> Dict[str, Any]:
        """Merge per-program blueprints into Gate D's program-namespaced structure."""

    # Modified: generate_services() passes blueprint to ServiceGenerator
    # Modified: _run_compilation_healing_pipeline() passes combined blueprint to Gate D
```

### Component 3: ServiceGenerator Blueprint Integration

**Purpose**: Consume blueprint data to provide architecture-aware context to LLM code generation.

**Interface changes to `generators/service_generator.py`**:
```python
class ServiceGenerator:
    def generate_service(
        self,
        program_name: str,
        program_summary: dict,
        ir_data: dict,
        package: str,
        # ... existing params ...
        blueprint: Optional[Dict[str, Any]] = None,  # NEW
    ) -> str:
        """Generate service with optional blueprint context."""
```

When `blueprint` is None, existing prompt construction is completely unchanged.

### Component 4: GateDIntegration Blueprint Integration

**Purpose**: Consume the program-namespaced combined blueprint for architecture-aware compilation healing.

**Interface** (`core/gate_d_integration.py` — requires a targeted update to entity resolution):
```python
class GateDIntegration:
    def __init__(self, enhanced_registry=None, ir_program=None, llm_client=None,
                 blueprint=None, templates=None):
        # blueprint is now a combined multi-program namespaced dict, not a
        # single-program blueprint. Existing single-program consumption logic
        # must be updated to resolve entities via the namespaced lookup:
        #   combined_blueprint["programs"][program_name]["entities"]
        # with fallback to:
        #   combined_blueprint["shared_entities"]
```

⚠️ **Required change to GateDIntegration**: The combined blueprint uses a program-namespaced structure (`programs[name]`) rather than a flat entities list. Gate D's existing entity catalog builder — which previously expected `blueprint["entities"]` directly — must be updated to call a new helper `_resolve_entity_catalog(combined_blueprint, program_name)` that checks the program namespace first and falls back to `shared_entities`. This is a targeted change to Gate D's internal consumption, not to its constructor signature.

**Entity resolution helper** (new private method in GateDIntegration):
```python
def _resolve_entity_catalog(
    self,
    combined_blueprint: Dict[str, Any],
    program_name: str,
) -> List[Dict[str, Any]]:
    """
    Resolve the entity list for a specific program from the combined blueprint.
    Checks program namespace first, then merges in shared_entities.
    """
    program_bp = combined_blueprint.get("programs", {}).get(program_name, {})
    program_entities = program_bp.get("entities", [])
    shared = combined_blueprint.get("shared_entities", {})
    # Add shared entities not already present by name
    program_names = {e["name"] for e in program_entities}
    merged = program_entities + [
        e for e in shared.values() if e["name"] not in program_names
    ]
    return merged
```

**Combined Blueprint Merge Strategy**:

Gate D operates across all programs in a wave. The combined blueprint uses program-namespaced structure to prevent entity collisions:

```python
combined_blueprint = {
    "programs": {
        "PRG1": { ...full blueprint for PRG1... },
        "PRG2": { ...full blueprint for PRG2... },
    },
    "shared_entities": {
        "CopybookRecord": { ...shared entity... },
    },
    "total_programs": int,
    "total_entities": int,
    "total_methods": int,
}
```

**Merge rules**:
1. Each program's full blueprint is stored under `programs[program_name]` — no flat merge
2. Entities with `is_shared_copybook=True` are deduplicated into `shared_entities` (first occurrence wins; shapes are guaranteed identical by Phase 0 shared copybook detection)
3. Gate D resolves entity references via `_resolve_entity_catalog()`: check `programs[program_name]["entities"]` first, then merge in `shared_entities`
4. If Program A and Program B both define `CustomerRecord` with different field sets, they remain isolated under their respective program namespaces — no corruption

## Data Models

### Blueprint Schema

```python
Blueprint = {
    "blueprint_version": str,          # Schema version, e.g. "1.0" — for detecting format changes
    "artifact_type": str,              # "CLI_APP" | "SPRING_BATCH_JOB" | "REST_SERVICE"
    "base_package": str,               # e.g. "com.company.programname"
    "entities": [EntityDef],
    "enums": [EnumDef],
    "config_classes": [ConfigClassDef],
    "services": [ServiceDef],
    "batch_jobs": [BatchJobDef],
    "cics_metadata": CicsMetadata,
    "file_entity_map": Dict[str, FileEntityMapping],
    "registry_metadata": RegistryMetadata,
    "control_flow_patterns": ControlFlowPatterns,
    "consolidation_map": Dict[str, str],  # old_record_name → consolidated_entity_name (empty if no consolidation)
}

EntityDef = {
    "name": str,                       # PascalCase, e.g. "ProductRecord"
    "mapped_from_record": str,         # COBOL record name
    "fields": [FieldDef],
    "boolean_methods": [BooleanMethodDef],  # from level-88 conditions
    "virtual_views": [VirtualViewDef],      # from RENAMES
    "is_persistent": bool,             # computed by persistence engine
    "business_keys": [BusinessKeyDef], # computed from RECORD KEY / RIDFLD
    "registry_enhanced": bool,
    "is_shared_copybook": bool,        # True if record carries is_shared_copybook flag; excluded from consolidation
}

FieldDef = {
    "name": str,           # camelCase Java field name
    "type": str,           # Java type from EVR (String, int, BigDecimal, etc.)
    "cobol_name": str,     # original COBOL field name
    "cobol_type": str,     # PIC clause info
    "access_pattern": str, # "getter_setter" | "read_only" | "computed"
}

ServiceDef = {
    "name": str,                    # e.g. "ProgramNameService"
    "methods": [MethodDef],
    "registry_enhanced": bool,
}

MethodDef = {
    "name": str,                        # camelCase method name
    "mapped_from_paragraph": str,       # COBOL paragraph name
    "return_type": str,
    "parameters": [ParamDef],
    "required_classes": [str],          # entity/DTO classes this method needs
    "cics_intent": [CicsIntentDef],     # CICS operation semantics (optional)
    "role": Optional[str],              # "ITEM_PROCESSOR" for batch
}

CicsMetadata = {
    "uses_cics": bool,
    "repositories": [CicsRepoDef],
    "transactional_paragraphs": [str],
    "linked_services": [LinkedServiceDef],
    "maps_used": [str],
    "paragraph_cics_ops": Dict[str, List[str]],
    "paragraph_cics_details": Dict[str, List[CicsCommandDetail]],
    "cics_files_accessed": [str],
    "total_cics_commands": int,
}

CicsIntentDef = {
    "operation": str,           # "READ" | "WRITE" | "REWRITE" | "DELETE" | "BROWSE"
    "target_file": str,         # CICS file name
    "target_entity": str,       # Java entity class name
    "key_field": Optional[str], # camelCase key field
    "key_type": str,            # Java type of key
    "result_wrapper": Optional[str],  # "Optional" | "List" | None
    "into_variable": Optional[str],
    "from_variable": Optional[str],
    "spring_operation": str,    # "findByProdCode" | "save" | "deleteById" etc.
    "repository_field": str,    # camelCase repository field name
    "repository_class": str,    # Repository class name
}

BusinessKeyDef = {
    "field": str,           # camelCase field name
    "cobol_name": str,      # original COBOL name
    "type": str,            # Java type
    "source": str,          # "RECORD_KEY" | "ALTERNATE_KEY" | "CICS_RIDFLD" | "FIELD_HEURISTIC"
    "is_primary": bool,
}

FileEntityMapping = {
    "entity": str,      # Java entity class name
    "record": str,      # COBOL record name
    "source": str,      # "FD" | "SELECT" | "CICS" | "CICS_REPO"
}

RegistryMetadata = {
    "total_field_mappings": int,
    "type_validation_errors": int,
    "enhanced_method_constraints": int,
    "registry_version": str,
}
```

**Validation Rules**:
- `blueprint_version` must be present and non-empty on every blueprint
- `artifact_type` must be one of: `CLI_APP`, `SPRING_BATCH_JOB`, `REST_SERVICE`
- Every entity must have a non-empty `name` and `mapped_from_record`
- Every field must have `name` and `type`; when EVR has no mapping for a field, type defaults to `"String"`
- `is_persistent` must be computed (not left as None)
- `business_keys` must be present on all persistent entities (may be empty list)
- `cics_metadata.uses_cics` must be boolean
- All method `required_classes` must reference actual entity/DTO names in the blueprint (post-consolidation rewrite)

## Key Functions with Formal Specifications

### Function 1: `BlueprintPlanner.plan()`

```python
def plan(
    self,
    ir_data: Dict[str, Any],
    variable_registry: EnhancedVariableRegistry,
    program_summary: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
```

**Preconditions:**
- `ir_data` is a valid IR dict with at least `program_name`, `data_model`, `control_flow`, `metadata` keys
- `variable_registry` is non-None, finalized (immutable), with `field_type_mappings` populated
- `variable_registry.validate_immutability()` does not raise

**Postconditions:**
- Returns a valid Blueprint dict conforming to the Blueprint Schema above
- `blueprint["blueprint_version"]` is set to the current schema version string
- `blueprint["entities"]` contains one entry per complex IR record, plus optionally one consolidated WorkingStorageContext
- `blueprint["services"]` contains at least one service; methods are mapped only from generatable paragraphs (EXIT, GOBACK, SECTION_TERMINUS, and declarative paragraphs are excluded)
- `blueprint["cics_metadata"]["uses_cics"]` is boolean
- Every entity has `is_persistent` set to a boolean value
- Every persistent entity has a `business_keys` list (possibly empty)
- No phantom class names remain in any method's `required_classes` after consolidation rewrite
- `blueprint["consolidation_map"]` maps every consolidated record name to the new WorkingStorage entity name (empty dict if no consolidation occurred); downstream consumers use this map to translate EVR ownership references

**Loop Invariants:**
- During entity consolidation: all processed records are either in `simple_records` or `complex_records`, never both
- During method mapping: each qualifying paragraph maps to exactly one method in exactly one service

### Function 2: `BlueprintPlanner._analyze_patterns()`

```python
def _analyze_patterns(self, ir_data: Dict[str, Any]) -> Dict[str, Any]:
```

**Preconditions:**
- `ir_data` contains `data_model.records` (list) and `control_flow.paragraphs` (list)

**Postconditions:**
- Returns dict with keys: `lookups` (set), `enums` (set), `static_data` (set), `batch_loops` (dict), `evaluate_strategies` (list)
- `lookups` contains only record names referenced by SEARCH verbs
- `enums` contains only field names with 2+ level-88 conditions
- `batch_loops` maps driver paragraph → target paragraph for PERFORM...UNTIL patterns

### Function 3: `BlueprintPlanner._consolidate_entities()`

```python
def _consolidate_entities(
    self,
    simple_records: List[Dict],
    variable_registry: EnhancedVariableRegistry,
    program_name: str,
) -> Tuple[Dict[str, Any], Dict[str, str]]:
```

**Preconditions:**
- `len(simple_records) >= CONSOLIDATION_THRESHOLD` (3)
- Each record in `simple_records` is a level-01 record with a single field and no children
- No record in `simple_records` has `metadata.is_shared_copybook == True` (shared copybooks are excluded before consolidation)
- `variable_registry` is finalized

**Postconditions:**
- Returns a tuple of: (consolidated entity dict, consolidation_map)
- Consolidated entity has name `{PascalCase(program_name)}WorkingStorage`
- Entity contains all fields from all simple records, each with type from registry
- Entity has `is_persistent = False` (working storage is never persistent)
- No duplicate field names in the consolidated entity
- `consolidation_map` is `{old_record_name: consolidated_entity_name}` for every record that was merged

**Non-consolidation path** (when `len(simple_records) < CONSOLIDATION_THRESHOLD`):
- Each simple record is processed individually via `create_entity_from_record()` into its own entity with `is_persistent = False`
- `consolidation_map` is empty (`{}`)

### Function 4: `BlueprintPlanner._compute_entity_persistence()`

```python
def _compute_entity_persistence(
    self,
    skeleton: Dict[str, Any],
    ir_data: Dict[str, Any],
) -> None:
```

**Preconditions:**
- `skeleton["entities"]` is populated
- `ir_data` contains `metadata`, `io.files`, `data_model.records`

**Postconditions:**
- Every entity in `skeleton["entities"]` has `is_persistent` set to `True` or `False`
- Persistence decision chain (first match wins):
  1. Entity's record originates from FD section → persistent
  2. Entity is mapped to a CICS file in cics_metadata.repositories → persistent
  3. Entity's record is associated with an INDEXED file → persistent
  4. CICS program with file ops + entity name ends with 'Record' (excluding WorkingStorage/Ws*) → persistent
  5. Otherwise → not persistent

### Function 5: `BlueprintPlanner._extract_cics_metadata()`

```python
def _extract_cics_metadata(
    self,
    ir_data: Dict[str, Any],
    entities: List[Dict[str, Any]],
) -> Dict[str, Any]:
```

**Preconditions:**
- `ir_data["metadata"]` exists
- `entities` is the list of already-mapped entity dicts

**Postconditions:**
- If `metadata.uses_cics` is False, returns `{"uses_cics": False}`
- If CICS is used, returns complete CicsMetadata with:
  - `repositories`: one per CICS file matched to an entity (scored fuzzy matching)
  - `transactional_paragraphs`: paragraphs containing SYNCPOINT commands
  - `linked_services`: programs referenced by LINK/XCTL commands
  - `paragraph_cics_ops`: paragraph → list of CICS command types
  - `paragraph_cics_details`: paragraph → list of full command details (type + parameters)

### Function 6: `BlueprintPlanner._enrich_methods_with_cics_operations()`

```python
def _enrich_methods_with_cics_operations(
    self,
    skeleton: Dict[str, Any],
) -> None:
```

**Preconditions:**
- `skeleton["cics_metadata"]["uses_cics"]` is True
- `skeleton["services"]` and `skeleton["entities"]` are populated
- `skeleton["cics_metadata"]["paragraph_cics_details"]` maps paragraphs to command details

**Postconditions:**
- Methods whose paragraphs perform CICS file operations (READ/WRITE/REWRITE/DELETE) have `cics_intent` list attached
- Each `cics_intent` entry specifies: repository_class, repository_field, spring_operation, target_entity, key_field
- BROWSE patterns (STARTBR/READNEXT/ENDBR) are collapsed into a single browse intent with filtered query
- Methods without CICS file operations are unchanged

## Algorithmic Pseudocode

### Main Blueprint Planning Algorithm

```python
ALGORITHM plan(ir_data, variable_registry, program_summary)
INPUT: ir_data (IR dict), variable_registry (finalized EVR), program_summary (optional)
OUTPUT: blueprint (Dict)

BEGIN
    # Validate preconditions
    ASSERT variable_registry is not None
    variable_registry.validate_immutability()

    program_name = ir_data["program_name"]
    base_package = generate_package_name(program_name, config)

    # Step 1: Detect artifact type from I/O patterns
    artifact_type = detect_artifact_type(ir_data)

    # Step 2: Analyze COBOL patterns (lookups, enums, batch loops, etc.)
    patterns = analyze_patterns(ir_data)

    # Step 3: Map IR to blueprint skeleton (deterministic, no LLM).
    # map_ir_to_blueprint returns the skeleton AND the consolidation context
    # so that Steps 4-9 in this scope have access to simple_records and
    # consolidation_occurred without requiring those variables to be re-derived.
    skeleton, simple_records, consolidation_occurred = map_ir_to_blueprint(
        ir_data, artifact_type, base_package, patterns, variable_registry
    )

    # Step 4: Compute persistence for each entity
    compute_entity_persistence(skeleton, ir_data)

    # Step 5: Build file→entity mapping
    skeleton["file_entity_map"] = build_file_entity_map(
        ir_data, skeleton["entities"], skeleton["cics_metadata"]
    )

    # Step 6: Attach business keys to persistent entities
    attach_business_keys(skeleton, ir_data, variable_registry)

    # Step 7: Enrich methods with CICS operation semantics
    enrich_methods_with_cics_operations(skeleton)

    # Step 8: Rewrite phantom required_classes after consolidation.
    # simple_records is now in scope (returned from map_ir_to_blueprint).
    rewrite_consolidated_references(skeleton, simple_records, program_name)

    # Step 9: Populate consolidation_map for downstream EVR ownership translation.
    # consolidation_occurred is now in scope (returned from map_ir_to_blueprint).
    # Gate B.1 prompt builder uses this map to resolve stale EVR ownership references
    # to the merged WorkingStorage entity name rather than the original record name.
    IF consolidation_occurred THEN
        consolidated_entity_name = f"{pascal_case(program_name)}WorkingStorage"
        skeleton["consolidation_map"] = {
            record.name: consolidated_entity_name
            FOR record IN simple_records
        }
    ELSE
        skeleton["consolidation_map"] = {}

    # Step 10: Stamp schema version
    skeleton["blueprint_version"] = BLUEPRINT_SCHEMA_VERSION  # e.g. "1.0"

    RETURN skeleton
END
```

### Entity Consolidation Algorithm

```python
ALGORITHM map_ir_to_blueprint(ir_data, artifact_type, base_package, patterns, variable_registry)
INPUT: ir_data, artifact_type, base_package, patterns, variable_registry
OUTPUT: (skeleton: Dict, simple_records: List, consolidation_occurred: bool)

BEGIN
    records = ir_data["data_model"]["records"]
    entities = []
    simple_records = []
    complex_records = []
    seen_record_names = set()

    # Phase 0.5: Build shared copybook exclusion set
    shared_copybook_names = {rec.name.upper() FOR rec IN records
                             IF rec.metadata.get("is_shared_copybook", False)}

    # Phase 1: Classify records
    FOR each record IN records DO
        INVARIANT: every record is classified into exactly one of:
                   shared, simple, complex, config, or skipped

        IF record.level != 1 THEN CONTINUE
        IF record.name IN seen_record_names THEN CONTINUE
        seen_record_names.add(record.name)

        # Shared copybooks bypass consolidation — map directly to shared-module DTOs
        IF record.name.upper() IN shared_copybook_names THEN
            entity = create_entity_from_record(record, patterns, variable_registry)
            entity["is_shared_copybook"] = True
            entities.append(entity)
            CONTINUE

        IF record.name IN patterns["lookups"] OR record.name IN patterns["static_data"] THEN
            config_classes.append(create_config_class(record))
            CONTINUE

        IF is_simple_record(record, patterns) THEN
            simple_records.append(record)
        ELSE
            complex_records.append(record)
    END FOR

    # Phase 2: Consolidation decision
    CONSOLIDATION_THRESHOLD = 3
    consolidation_occurred = False
    IF len(simple_records) >= CONSOLIDATION_THRESHOLD THEN
        consolidated = create_consolidated_entity(simple_records, variable_registry, program_name)
        entities.append(consolidated)
        consolidation_occurred = True
    ELSE
        # Below threshold: each simple record becomes its own entity with is_persistent=False
        FOR each record IN simple_records DO
            entities.append(create_entity_from_record(record, patterns, variable_registry))
        END FOR

    # Phase 3: Process complex records (parallelizable)
    FOR each record IN complex_records DO
        entity = process_complex_record(record, patterns, variable_registry)
        IF entity THEN entities.append(entity)
    END FOR

    # Phase 4: Map qualifying paragraphs to service methods.
    # Non-generatable paragraphs (EXIT, GOBACK, SECTION_TERMINUS, declaratives)
    # are explicitly excluded — mapping them produces empty stub methods that
    # cannot be meaningfully generated by Gate B's LLM.
    EXCLUDED_PARAGRAPH_TYPES = {"EXIT", "GOBACK", "SECTION_TERMINUS", "DECLARATIVE"}

    service = {"name": f"{pascal_case(program_name)}Service", "methods": []}
    FOR each paragraph IN ir_data["control_flow"]["paragraphs"] DO
        IF paragraph.type IN EXCLUDED_PARAGRAPH_TYPES THEN CONTINUE
        method = map_method_from_registry(paragraph.name, variable_registry, patterns)
        service["methods"].append(method)
    END FOR

    skeleton = {
        "artifact_type": artifact_type,
        "base_package": base_package,
        "entities": entities,
        "services": [service],
        "cics_metadata": extract_cics_metadata(ir_data, entities),
        "registry_metadata": build_registry_metadata(variable_registry),
    }

    RETURN (skeleton, simple_records, consolidation_occurred)
END
```

### Persistence Computation Algorithm

```python
ALGORITHM compute_entity_persistence(skeleton, ir_data)
INPUT: skeleton (with entities populated), ir_data
OUTPUT: None (mutates skeleton["entities"] in place)

BEGIN
    # Pre-compute lookup sets
    fd_record_names = {rec.name.upper() FOR rec IN ir_data["data_model"]["records"]
                       IF rec.metadata.section starts with "FD-"}

    cics_repo_entities = {repo.entity_name FOR repo IN skeleton["cics_metadata"]["repositories"]}

    indexed_record_names = compute_indexed_records(ir_data)

    uses_cics = ir_data["metadata"].get("uses_cics", False)
    cics_has_file_ops = uses_cics AND any CICS command is READ/WRITE/REWRITE/DELETE

    FOR each entity IN skeleton["entities"] DO
        INVARIANT: all previously processed entities have is_persistent set

        rec_name = entity["mapped_from_record"].upper()
        persistent = False

        # Decision chain (first match wins)
        IF rec_name IN fd_record_names THEN
            persistent = True
        ELIF entity["name"] IN cics_repo_entities THEN
            persistent = True
        ELIF rec_name IN indexed_record_names THEN
            persistent = True
        ELIF cics_has_file_ops AND entity["name"].endswith("Record")
             AND NOT entity["name"].startswith("Working")
             AND NOT entity["name"].startswith("Ws") THEN
            persistent = True

        entity["is_persistent"] = persistent
    END FOR
END
```

## Example Usage

### Phase 4.5 Integration in ConversionEngine

```python
# In ConversionEngine.__init__():
from core.blueprint_planner import BlueprintPlanner
self.blueprint_planner = BlueprintPlanner(self.config)
self.blueprints: Dict[str, Dict[str, Any]] = {}

# In ConversionEngine.generate_all(), after Phase 4 and before Phase 5:
# ── Phase 4.5: Blueprint Planning (Gate A.5) ──
with FlowTracker("Gate A.5", "Phase 4.5 — Blueprint Planning"):
    logger.info("\n📋 Phase 4.5: Blueprint Architecture Planning")
    self.generate_blueprints()


def generate_blueprints(self):
    """
    Build a blueprint for each program. Each program is fully isolated:
    a failure in one program logs a warning with stack trace and produces
    a minimal fallback blueprint — it never halts planning for other programs.
    """
    for program_name, ir_data in self.ir_files.items():
        try:
            # Deserialize and validate EVR
            evr = None
            evr_data = ir_data.get(EVR_KEY)
            if evr_data:
                evr = EnhancedVariableRegistry.from_dict(evr_data)
                evr.validate_immutability()  # Detect corrupt or partial serialization

            if evr is None:
                logger.warning(
                    f"  ⚠ No EVR available for {program_name} — "
                    f"blueprint will be generated with no registry enrichment. "
                    f"All field types will default to 'String'."
                )
                # Do NOT skip — produce a minimal unenriched blueprint so
                # downstream phases (Gate B, Gate D) still receive architecture context.
                blueprint = self._build_minimal_blueprint(program_name, ir_data)
                self.blueprints[program_name] = blueprint
                continue

            program_summary = self.program_summaries.get(program_name, {})
            blueprint = self.blueprint_planner.plan(ir_data, evr, program_summary)
            self.blueprints[program_name] = blueprint
            logger.info(
                f"  ✓ Blueprint for {program_name}: "
                f"{len(blueprint['entities'])} entities, "
                f"{len(blueprint['services'][0]['methods'])} methods, "
                f"persistent={sum(1 for e in blueprint['entities'] if e.get('is_persistent'))}"
            )

        except Exception as e:
            # Full stack trace is mandatory — distinguishes code bugs from data issues.
            logger.warning(
                f"  ⚠ Blueprint planning failed for {program_name}: {e} — "
                f"generating minimal fallback blueprint.",
                exc_info=True
            )
            # Fallback: minimal blueprint so downstream phases are not blocked.
            self.blueprints[program_name] = self._build_minimal_blueprint(
                program_name, ir_data
            )


def _build_minimal_blueprint(
    self, program_name: str, ir_data: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Produce a safe minimal blueprint when EVR is absent or plan() fails.
    Contains no entities, one service with unenriched methods from paragraphs,
    and empty CICS metadata. Downstream phases treat this as degraded mode.
    """
    from utils.naming_utils import pascal_case
    EXCLUDED_PARAGRAPH_TYPES = {"EXIT", "GOBACK", "SECTION_TERMINUS", "DECLARATIVE"}
    paragraphs = ir_data.get("control_flow", {}).get("paragraphs", [])
    methods = [
        {"name": p["name"], "mapped_from_paragraph": p["name"],
         "return_type": "void", "parameters": [], "required_classes": [],
         "cics_intent": []}
        for p in paragraphs if p.get("type") not in EXCLUDED_PARAGRAPH_TYPES
    ]
    return {
        "blueprint_version": BLUEPRINT_SCHEMA_VERSION,
        "artifact_type": "CLI_APP",
        "base_package": f"com.company.{program_name.lower()}",
        "entities": [],
        "enums": [],
        "config_classes": [],
        "services": [{"name": f"{pascal_case(program_name)}Service",
                      "methods": methods, "registry_enhanced": False}],
        "batch_jobs": [],
        "cics_metadata": {"uses_cics": False},
        "file_entity_map": {},
        "registry_metadata": {"total_field_mappings": 0, "type_validation_errors": 0,
                               "enhanced_method_constraints": 0, "registry_version": ""},
        "control_flow_patterns": {},
        "consolidation_map": {},
    }
```

### ServiceGenerator Consuming Blueprint

```python
# In ConversionEngine.generate_services(), pass blueprint:
blueprint = self.blueprints.get(program_name)

service_code = self.service_gen.generate_service(
    program_name, program_summary, ir_data, package,
    entities=all_entities,
    repositories=all_repositories,
    # ... existing params ...
    blueprint=blueprint,  # NEW: architecture context; None triggers existing path
)
```

### Gate D Consuming Blueprint (Program-Namespaced Merge)

```python
# In ConversionEngine._run_compilation_healing_pipeline():
combined_blueprint = self._merge_blueprints_for_gate_d()

self.gate_d = GateDIntegration(
    enhanced_registry=enhanced_reg,
    llm_client=self.llm,
    blueprint=combined_blueprint,  # NOW POPULATED — namespaced structure
)


def _merge_blueprints_for_gate_d(self) -> Dict[str, Any]:
    """
    Merge per-program blueprints into a single Gate D blueprint using
    program-namespaced structure to prevent entity/field collisions.

    Merge rules:
    - Each program's full blueprint is stored under programs[program_name] — no flat merge
    - Entities with is_shared_copybook=True are deduplicated into shared_entities
      (first occurrence wins; shapes guaranteed identical by shared copybook detection)
    - Gate D resolves entity references via _resolve_entity_catalog():
      check programs[program_name]["entities"] first, then fall back to shared_entities
    - Two programs with identically-named but differently-shaped entities remain
      isolated in their own namespaces — no field corruption
    """
    combined = {
        "programs": {},
        "shared_entities": {},
        "total_programs": 0,
        "total_entities": 0,
        "total_methods": 0,
    }
    for program_name, blueprint in self.blueprints.items():
        combined["programs"][program_name] = blueprint
        combined["total_programs"] += 1
        combined["total_entities"] += len(blueprint.get("entities", []))
        combined["total_methods"] += sum(
            len(s.get("methods", [])) for s in blueprint.get("services", [])
        )
        # Deduplicate shared copybook entities into the shared namespace
        for entity in blueprint.get("entities", []):
            if entity.get("is_shared_copybook"):
                name = entity["name"]
                if name not in combined["shared_entities"]:
                    combined["shared_entities"][name] = entity
    return combined
```

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Entity Completeness

*For any* valid IR containing level-01 records that are not in the lookups or static_data pattern sets, every such record must be represented in `blueprint.entities` either directly as its own entity or via consolidation into the WorkingStorage entity.

**Validates: Requirements 2.1**

### Property 2: Field Type Fidelity

*For any* field in any blueprint entity, when the EVR contains a mapping for the field's COBOL name, the field type must equal the EVR domain type. When the EVR has no mapping, the field type must be `"String"` and `registry_enhanced` must be `False` on the owning entity.

**Validates: Requirements 2.2, 2.3, 18.2, 18.3**

### Property 3: Consolidation Threshold

*For any* IR where the number of simple records is >= 3, exactly one entity with name ending in "WorkingStorage" must exist containing all simple record fields. *For any* IR where the number of simple records is < 3, no WorkingStorage entity exists and each simple record maps to its own entity with `is_persistent = False`.

**Validates: Requirements 3.1, 3.2, 3.3**

### Property 4: No Phantom Classes

*For any* method in any service in the blueprint, every class name in `required_classes` must reference an entity that exists in `blueprint["entities"]` (after consolidation rewrite).

**Validates: Requirements 10.1, 10.2**

### Property 5: Persistence Determinism

*For any* entity in the blueprint, `is_persistent` is a boolean value. The persistence decision is deterministic: calling the persistence computation twice on the same IR input produces identical results.

**Validates: Requirements 6.1, 6.7, 6.8**

### Property 6: Business Key Coverage

*For any* entity in the blueprint where `is_persistent == True`, the entity must have a `business_keys` attribute that is a list (may be empty). Each business key must have `field`, `cobol_name`, `type`, and `is_primary` attributes set.

**Validates: Requirements 7.1, 7.5**

### Property 7: CICS Metadata Consistency

*For any* IR where `metadata.uses_cics` is `True`, the blueprint's `cics_metadata.uses_cics` must be `True` and `cics_metadata.repositories` must be a list. *For any* IR where `uses_cics` is `False`, `cics_metadata` must equal `{"uses_cics": False}`.

**Validates: Requirements 8.1, 8.2**

### Property 8: Method-Paragraph Bijection (Generatable Only)

*For any* IR paragraph with type not in `{EXIT, GOBACK, SECTION_TERMINUS, DECLARATIVE}`, exactly one method must exist in the blueprint's services with `mapped_from_paragraph` equal to the paragraph name. *For any* paragraph in the excluded set, no method entry is produced.

**Validates: Requirements 5.1, 5.2, 5.3**

### Property 9: CICS Intent Referential Integrity

*For any* method with a `cics_intent` list, every intent entry's `repository_class` must reference a repository in `cics_metadata.repositories`, and every intent entry's `target_entity` must reference an entity in `blueprint.entities`.

**Validates: Requirements 9.3, 9.4**

### Property 10: File Entity Map Referential Integrity

*For any* entry in `blueprint.file_entity_map`, the `entity` value must reference an entity in `blueprint.entities`, and the `source` value must be one of `{"FD", "SELECT", "CICS", "CICS_REPO"}`.

**Validates: Requirements 17.2, 17.3**

### Property 11: Zero-Registry Fallback

*For any* IR where the EVR's `field_type_mappings` is empty, `plan()` must return a structurally complete blueprint (all required keys present, no exceptions raised) where every field in every entity has `type = "String"` and `registry_enhanced = False`.

**Validates: Requirements 18.1, 18.2, 18.3**

### Property 12: Shared Copybook Exclusion

*For any* IR record where `metadata.is_shared_copybook == True`, the record must map directly to its own entity with `is_shared_copybook = True` and must never be included in the simple_records list for consolidation. No shared copybook field ever appears inside a WorkingStorage consolidated entity.

**Validates: Requirements 4.1, 4.2, 4.3**

### Property 13: Consolidation Map Consistency

*For any* blueprint where consolidation occurred, every key in `consolidation_map` must correspond to a simple record that was consolidated, and every value must be the name of the WorkingStorage entity in `blueprint.entities`. When no consolidation occurred, `consolidation_map` must be an empty dict.

**Validates: Requirements 10.3, 10.4, 11.1, 11.3**

### Property 14: Gate D Blueprint Namespace Isolation

*For any* set of per-program blueprints merged into a combined blueprint, each program's full blueprint must be stored under `programs[program_name]`. *For any* two programs with identically-named entities, the entities must remain in separate program namespaces without collision. Shared copybook entities must be deduplicated into `shared_entities` using first-occurrence-wins. `_resolve_entity_catalog()` must check the program namespace first, then merge in `shared_entities` without duplicating names already present in the program's entity list.

**Validates: Requirements 15.1, 15.2, 15.3, 15.4, 15.5, 15.6**

### Property 15: Blueprint Version Presence

*For any* blueprint returned by `plan()` or `_build_minimal_blueprint()`, `blueprint["blueprint_version"]` must be a non-empty string equal to `BLUEPRINT_SCHEMA_VERSION`.

**Validates: Requirements 16.1, 16.2, 16.3**

## Error Handling

### Error Scenario 1: Missing or Invalid EnhancedVariableRegistry

**Condition**: EVR is absent from `ir_data[EVR_KEY]`, or deserialization fails, or `validate_immutability()` raises
**Response**: Log warning with full stack trace (`exc_info=True`). Call `_build_minimal_blueprint()` to produce an unenriched but structurally valid blueprint. Store it in `self.blueprints[program_name]`. Do NOT raise — the for loop continues to the next program.
**Recovery**: Gate B.1 receives a minimal blueprint with unenriched methods. Gate D receives the minimal blueprint in its namespace slot. Both proceed in degraded mode without blocking the pipeline.

### Error Scenario 2: Empty IR Data Model

**Condition**: `ir_data["data_model"]["records"]` is empty (no COBOL records)
**Response**: `plan()` returns a minimal blueprint with empty entities list, one service with methods from qualifying paragraphs
**Recovery**: Downstream phases handle empty entity lists gracefully (no entities to generate)

### Error Scenario 3: CICS Command Normalization Failure

**Condition**: CICS commands are in an unexpected format
**Response**: Log warning, return empty CICS metadata `{"uses_cics": False}` — degrade gracefully
**Recovery**: Service generation proceeds without CICS enrichment; CICS handling falls back to code-generation-level logic

### Error Scenario 4: Registry Field Lookup Miss

**Condition**: `variable_registry.get_field_mapping_flexible(field_name)` returns None for a COBOL field
**Response**: Use fallback type `"String"` for the field, log warning. Set `registry_enhanced = False` on the owning entity.
**Recovery**: Gate C (Type Consistency) and Gate D (Compilation Healing) can fix type mismatches downstream

### Error Scenario 5: Duplicate Record Names in IR

**Condition**: Multiple records with the same name appear in `ir_data["data_model"]["records"]`
**Response**: Track `seen_record_names` set; skip duplicates after the first occurrence
**Recovery**: First occurrence wins; no duplicate entities in blueprint

### Error Scenario 6: plan() Raises Unexpectedly

**Condition**: Any unhandled exception inside `plan()` during `generate_blueprints()`
**Response**: `generate_blueprints()` catches the exception, logs warning with `exc_info=True`, calls `_build_minimal_blueprint()` for the failed program, and continues the loop. No program failure can halt Phase 4.5 for other programs.
**Recovery**: Failed program receives minimal fallback blueprint. The warning log with stack trace distinguishes code bugs from data issues.

## Testing Strategy

### Unit Testing Approach

- Test `BlueprintPlanner.plan()` with synthetic IR data covering: CLI_APP, SPRING_BATCH_JOB, REST_SERVICE artifact types
- Test entity consolidation with exactly 2 simple records (below threshold — each becomes its own entity) and 4 simple records (above threshold — consolidated into WorkingStorage)
- Test persistence computation with all 4 decision chain paths (FD, CICS repo, INDEXED, CICS heuristic)
- Test CICS metadata extraction with programs that have READ/WRITE/LINK/XCTL/SYNCPOINT commands
- Test business key attachment from RECORD KEY, ALTERNATE KEY, CICS RIDFLD, and field heuristic
- Test phantom class rewriting after consolidation
- Test graceful degradation when EVR has 0 field mappings — verify all fields default to "String" and blueprint is structurally valid
- Test paragraph filtering — verify EXIT, GOBACK, SECTION_TERMINUS, and declarative paragraphs produce no method entries
- Test `_build_minimal_blueprint()` — verify it returns a structurally complete blueprint with correct `blueprint_version`

### Property-Based Testing Approach

**Property Test Library**: hypothesis (Python)

- **Property 1**: For any valid IR with N level-01 records, the blueprint contains at most N entities (consolidation can only reduce count)
- **Property 2**: For any blueprint, every method's required_classes references only entities that exist in the blueprint
- **Property 3**: For any IR with uses_cics=True, the blueprint's cics_metadata.uses_cics is True
- **Property 4**: Persistence computation is idempotent — calling it twice produces the same result
- **Property 5**: Entity field types are always valid Java types (String, int, long, BigDecimal, boolean, etc.)
- **Property 6**: Shared copybook records are never consolidated — if a record has `is_shared_copybook=True`, it always appears as its own entity with `is_shared_copybook=True` in the blueprint, never inside a WorkingStorage entity
- **Property 7**: The consolidation_map is consistent — every key in consolidation_map corresponds to a simple record that was consolidated, and every value is the name of the WorkingStorage entity in blueprint.entities
- **Property 8**: Gate D combined blueprint namespace isolation — for any two programs with identically-named entities, the entities remain in separate program namespaces and are never merged into a single entry
- **Property 9**: For any IR containing paragraphs of type EXIT or GOBACK, the blueprint's service methods contain no entry with mapped_from_paragraph matching those paragraph names

### Integration Testing Approach

- End-to-end test: Load real IR artifacts → run BlueprintPlanner → verify blueprint feeds correctly into ServiceGenerator
- Verify Gate D receives combined blueprint and `_resolve_entity_catalog()` correctly merges program entities with shared_entities
- Verify the "⚠️ No blueprint provided" warning disappears from Gate D logs when combined blueprint is supplied
- Verify `generate_blueprints()` continues processing remaining programs when one program fails (error isolation test)
- Verify `_build_minimal_blueprint()` output is accepted by ServiceGenerator and Gate D without exceptions

## Performance Considerations

- BlueprintPlanner is purely deterministic (no LLM calls) — performance is bounded by IR size, not model latency. Actual execution time should be profiled against representative IR samples before committing to a specific SLA.
- Complex record processing can be parallelized with ThreadPoolExecutor (as in sandbox)
- Blueprint is computed once per program and cached in `self.blueprints` dict — no recomputation
- CICS metadata extraction iterates commands once; entity matching uses pre-computed lookup dicts

## Security Considerations

- Blueprint contains no secrets or credentials — only structural metadata
- COBOL field names and program names are sanitized through existing `sanitize_class_name()` / `sanitize_field_name()` utilities before inclusion in blueprint
- Blueprint JSON is held in memory only; not persisted to disk unless explicitly requested for debugging

## Dependencies

- `core/enhanced_variable_registry.py` — EnhancedVariableRegistry (existing, no changes)
- `core/architecture_orchestrator.py` — ArchitectureOrchestrator (existing, no changes)
- `core/generator.py` — ConversionEngine (modified: add Phase 4.5 orchestration, `generate_blueprints()`, `_build_minimal_blueprint()`, `_merge_blueprints_for_gate_d()`)
- `generators/service_generator.py` — ServiceGenerator (modified: accept optional `blueprint` parameter)
- `core/gate_d_integration.py` — GateDIntegration (modified: update entity catalog builder to consume program-namespaced combined blueprint via `_resolve_entity_catalog()`)
- `core/shared_copybook_detector.py` — SharedCopybookDetector (existing, provides `is_shared_copybook` flag on IR records; BlueprintPlanner reads this flag to exclude shared copybooks from consolidation)
- `utils/naming_utils.py` — NamingUtils, sanitize_class_name, sanitize_field_name (existing)
- No new external dependencies required
