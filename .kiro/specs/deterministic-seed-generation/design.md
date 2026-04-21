# Design Document: Deterministic Seed Generation

**Version:** 1.0
**Date:** March 2026
**Status:** Draft

---

## Overview

This design specifies the architecture for a deterministic template-based code generator (`DeterministicSeedGenerator`) that produces structurally correct Java reference implementations from IR and blueprint data. The module ports CICS and COMPUTE generation logic from the sandbox engine into the main conversion engine, providing the LLM with a known-good starting point instead of generating from scratch.

The feature operates at two gates:
1. **Gate B Seed Injection** — Before `build_prompt()`, the `ServiceGenerator` invokes the `DeterministicSeedGenerator` for paragraphs containing CICS commands or COMPUTE statements. The resulting snippet is injected into the LLM prompt as a `reference_implementation` section.
2. **Gate B.2 Correction Assist** — During compile-error healing, the `GateBDeepAgent` retrieves cached seed snippets from the `Seed_Cache` and appends them to correction prompts for CICS-related methods.

Both gates are controlled by a single config flag at `config['generation']['deterministic_seed']['enabled']`, following the same nested pattern as all other engine feature flags.

---

## Architecture

### Pipeline Integration Points

```
Phase 5 B.1: Service Generation (per-paragraph)
    │
    ├── [NEW] DeterministicSeedGenerator.generate_seed(paragraph)
    │         Produces reference_implementation snippet
    │         Caches snippet in Seed_Cache[java_method_name]
    │
    ├── PromptBuilder.build_prompt(context)
    │   context['reference_implementation'] = snippet
    │   Renders snippet as second-to-last section (before requirements)
    │   Injects top-of-prompt reminder when snippet present
    │
    └── LLM.generate(prompt)
        LLM refines the reference instead of generating from scratch

Phase 5 B.2: Gate B Deep Agent (compile-error loop)
    │
    ├── _find_ir_paragraph(method) → check for CICS commands
    │
    ├── Seed_Cache.get(method_name) → cached reference snippet (keyed by Java method name)
    │
    └── _generate_correction_prompt() appends "KNOWN-GOOD REFERENCE"
        when method is CICS-related and cache hit
```

### Data Flow Diagram

```mermaid
flowchart TD
    subgraph ServiceGenerator["ServiceGenerator.generate_service()"]
        A[Initialize Seed_Cache = {}] --> B[For each paragraph]
        B --> C{Seed enabled?}
        C -->|No| G[build_prompt without seed]
        C -->|Yes| D{Has CICS or COMPUTE?}
        D -->|No| G
        D -->|Yes| E[DeterministicSeedGenerator.generate_seed]
        E --> F{SeedResult.snippet?}
        F -->|None| G
        F -->|Has snippet| H[Cache in Seed_Cache by Java method name]
        H --> FA{SeedResult.status?}
        FA -->|complete| I[Add reference_implementation to context]
        FA -->|partial| IP[Add reference_implementation + partial flag]
        I --> J[build_prompt with seed]
        IP --> J
        G --> K[LLM.generate]
        J --> K
    end

    subgraph GateBDeepAgent["GateBDeepAgent.run()"]
        L[Classify compile error] --> M{Seed enabled?}
        M -->|No| Q[Standard correction prompt]
        M -->|Yes| O{Seed_Cache hit by method name?}
        O -->|Hit| N{Method is CICS-related?}
        N -->|No| Q
        O -->|Miss| Q
        O -->|Hit| P[Append KNOWN-GOOD REFERENCE to correction prompt]
        P --> R[LLM correction call]
        Q --> R
    end

    ServiceGenerator -->|Seed_Cache passed explicitly| GateBDeepAgent
```

### Component Diagram

```
┌─────────────────────────────────────────────────────────────────────┐
│                    ServiceGenerator                                  │
│                                                                     │
│  generate_service()                                                 │
│    ├── self._seed_cache = {}                    # cleared per call  │
│    ├── self._seed_generator = DeterministicSeedGenerator(ir, bp)    │
│    │                                                                │
│    └── for paragraph in paragraphs:                                 │
│          ├── _maybe_generate_seed(paragraph) → snippet              │
│          ├── _seed_cache[java_method_name] = snippet                │
│          ├── context['reference_implementation'] = snippet          │
│          └── prompt_builder.build_prompt(method_def, context, tier) │
│                                                                     │
│  _seed_cache passed to GateBDeepAgent constructor                   │
└─────────────────────────────────────────────────────────────────────┘
         │                              │
         ▼                              ▼
┌─────────────────────┐    ┌──────────────────────────────────────────┐
│ DeterministicSeed   │    │ PromptBuilder                            │
│ Generator           │    │                                          │
│                     │    │ build_prompt():                           │
│ __init__(ir, bp)    │    │   ...existing sections...                │
│ generate_seed(para) │    │   [NEW] _build_reference_impl(ctx)       │
│ _resolve_cics_ctx() │    │   _build_requirements()  ← always last  │
│ _generate_cics()    │    │                                          │
│ _generate_compute() │    │ When reference_implementation present:   │
│ _traverse_ast_node()│    │   inject reminder after evaluate_warning │
└─────────────────────┘    └──────────────────────────────────────────┘
                                        │
                                        ▼
                           ┌──────────────────────────────────────────┐
                           │ GateBDeepAgent                           │
                           │                                          │
                           │ __init__(..., seed_cache: dict)          │
                           │                                          │
                           │ _generate_correction_prompt():           │
                           │   if seed_enabled and is_cics_method:    │
                           │     snippet = seed_cache.get(method_name) │
                           │     if snippet: append to prompt         │
                           └──────────────────────────────────────────┘
```

---

## Components and Interfaces

### Component 1: DeterministicSeedGenerator

**Module:** `core/deterministic_seed_generator.py`

**Constructor:**
```python
class DeterministicSeedGenerator:
    def __init__(self, ir_data: dict, blueprint: dict):
        """
        Args:
            ir_data: Raw IR dict from ManifestLoader (control_flow, data_division, etc.)
            blueprint: Raw blueprint dict (entities, repositories, cics_metadata)
        """
        self._ir_data = ir_data
        self._blueprint = blueprint
        self._entity_map = self._build_entity_map()
        self._repo_map = self._build_repo_map()
```

**Public API:**
```python
def generate_seed(self, paragraph: dict) -> SeedResult:
    """Generate a reference implementation for a paragraph.
    
    Inspects paragraph statements for CICS commands and COMPUTE statements.
    Returns a SeedResult containing the snippet, status, and telemetry data.
    
    Args:
        paragraph: A single paragraph dict from ir_data['control_flow']['paragraphs']
                   with keys: name, statements
    
    Returns:
        SeedResult with:
          - snippet: Java code string or None if no seedable content
          - status: "complete" | "partial" | "none"
          - cics_command_types, compute_count, skipped_compute_count for telemetry
    
    Snippet assembly rule:
        - When both cics_snippet and compute_snippet are present:
              snippet = cics_snippet + '\n\n' + compute_snippet
          (CICS always precedes COMPUTE in combined output)
        - When only one is present:
              snippet = whichever is non-None
        - When neither is present:
              snippet = None, status = "none"
    
    Status derivation rule:
        - "complete": snippet is non-None AND all CicsContext fields resolved
          (is_complete=True on every CicsContext) AND no COMPUTE statements
          were skipped (skipped_compute_count == 0)
        - "partial":  snippet is non-None but at least one CicsContext has
          is_complete=False OR skipped_compute_count > 0
        - "none":     snippet is None
    """
```

**Key Internal Methods:**

| Method | Purpose |
|--------|---------|
| `_resolve_cics_context(cics_cmd: dict) -> dict` | Resolves repo_field, entity_type, finder_method, ridfld_getter from IR + blueprint for one CICS command. Returns partial context with None for unresolved fields. **Implementation Note:** When constructing `findByXxx` strings, this method MUST use the normalized camelCase Java field names from the Blueprint (e.g., `findByCustId`), NOT the raw COBOL variable names (e.g., `findByCUST_ID`). Spring Data JPA is strict about method naming — a mismatch causes application startup failure at Phase 8/9. |
| `_generate_cics_snippet(paragraph: dict) -> Optional[str]` | Generates JPA code for all CICS commands in a paragraph. Iterates commands, resolves context per-command, emits Java lines. |
| `_generate_compute_snippet(paragraph: dict) -> Optional[str]` | Generates CobolMath wrapper code for all COMPUTE statements in a paragraph. Traverses `_ast_node` trees. |
| `_traverse_ast_node(node: dict) -> str` | Recursively traverses the ANTLR expression tree dict to produce a CobolMath call chain with correct operator precedence. |
| `_resolve_variable_getter(cobol_name: str) -> str` | Maps a COBOL variable name to its Java getter expression using IR variable definitions. |
| `_get_scale_and_rounding(target_var: str) -> tuple[int, str]` | Reads `java_scale` and `rounding_mode` from IR for a COMPUTE target variable. Defaults to (0, "DOWN") if absent. |
| `_find_repository_for_file(file_name: str) -> Optional[str]` | Searches blueprint repositories for a CICS FILE reference. |
| `_find_entity_for_file(file_name: str) -> Optional[dict]` | Searches blueprint entities for a CICS FILE reference. |
| `_build_entity_map() -> dict` | Pre-builds a lookup from entity names to entity dicts from blueprint. |
| `_build_repo_map() -> dict` | Pre-builds a lookup from file names to repository field names from blueprint. |

**CICS Command Support Matrix:**

| CICS Command | JPA Translation | Key Resolution |
|-------------|----------------|----------------|
| READ | `repo.findByXxx(key)` → Optional handling | RIDFLD → entity getter |
| WRITE | `repo.save(entity)` | FROM → entity parameter |
| REWRITE | `repo.findByXxx(key)` → update → `repo.save()` | RIDFLD → entity getter |
| DELETE | `repo.findByXxx(key)` → `repo.delete()` | RIDFLD → entity getter |
| SEND | Terminal I/O comment + logger | MAP parameter |
| RECEIVE | Terminal I/O comment + logger | MAP parameter |
| LINK | `this.linkedService.execute(commarea)` | PROGRAM → service name |
| XCTL | `this.linkedService.execute(commarea)` + return | PROGRAM → service name |
| SYNCPOINT | Comment (Spring @Transactional) | — |
| ROLLBACK | `throw new CobolCicsGenericException(0, 0, "CICS ROLLBACK requested")` | — |
| RETURN | `return;` with optional TRANSID capture | TRANSID, COMMAREA |
| STARTBR | Browse cursor open comment | FILE → repo |
| READNEXT | Browse iteration comment | FILE → repo + entity |
| ENDBR | Browse cursor close (no-op in JPA) | — |

**COMPUTE AST Node Traversal:**

The `_traverse_ast_node` method handles the `_ast_node` dict structure (serialized ANTLR parse tree):

```python
def _traverse_ast_node(self, node: dict) -> str:
    """Traverse _ast_node to produce CobolMath call chain.
    
    Node structure:
        {"type": "binary_op", "op": "+", "left": {...}, "right": {...}}
        {"type": "identifier", "name": "WS-AMOUNT"}
        {"type": "literal", "value": "100"}
        {"type": "unary_minus", "operand": {...}}
    
    Operator mapping:
        + → CobolMath.add(left, right)
        - → CobolMath.subtract(left, right)
        * → CobolMath.multiply(left, right)
        / → CobolMath.divide(left, right, scale, roundingMode)
    """
```

This ensures correct operator precedence: `A + B * C` parses as `CobolMath.add(A, CobolMath.multiply(B, C))` because the AST already encodes precedence in its tree structure.

**Implementation Note — setScale at root only:** In Java's BigDecimal (and the CobolMath wrappers), `add()`, `subtract()`, and `multiply()` do NOT take scale/roundingMode arguments. Only `divide()` requires them to prevent non-terminating decimal expansions. The `setScale(scale, RoundingMode.XXX)` call MUST be applied to the ROOT of the evaluated AST expression (the final assignment), NOT injected into every `CobolMath.add()` or `CobolMath.multiply()` call. Correct: `CobolMath.add(A, B).setScale(scale, RoundingMode.DOWN)`. Incorrect: `CobolMath.add(A, B, scale, mode)`.

### Component 2: ServiceGenerator Integration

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
    
    # [NEW] Initialize telemetry for this program
    seed_telemetry = SeedTelemetry() if seed_enabled else None
    
    # ... existing paragraph loop ...
    for paragraph in paragraphs:
        method_code = self._generate_method_from_paragraph(
            paragraph, ..., seed_generator=seed_generator,
            seed_telemetry=seed_telemetry
        )
    
    # [NEW] Emit summary log after paragraph loop completes
    if seed_telemetry:
        logger.info(
            "Seed coverage for %s: %.1f%% (%d complete, %d partial, %d none of %d total). "
            "Failed: %s",
            program_name,
            seed_telemetry.coverage_ratio * 100,
            seed_telemetry.paragraphs_with_complete_seed,
            seed_telemetry.paragraphs_with_partial_seed,
            seed_telemetry.paragraphs_with_no_seed,
            seed_telemetry.total_paragraphs,
            seed_telemetry.failed_paragraphs or "none",
        )
```

**Changes to `_generate_method_from_paragraph()`:**

```python
def _generate_method_from_paragraph(self, ..., seed_generator=None, seed_telemetry=None):
    # ... existing context building ...
    
    # [NEW] Generate seed if generator available
    if seed_generator is not None:
        result = seed_generator.generate_seed(paragraph)
        
        # [NEW] Update telemetry counters from SeedResult
        if seed_telemetry is not None:
            seed_telemetry.total_paragraphs += 1
            if result.status == 'complete':
                seed_telemetry.paragraphs_with_complete_seed += 1
            elif result.status == 'partial':
                seed_telemetry.paragraphs_with_partial_seed += 1
            else:
                seed_telemetry.paragraphs_with_no_seed += 1
                if result.unresolved_fields:
                    seed_telemetry.failed_paragraphs.append(
                        (result.paragraph_name, result.unresolved_fields)
                    )
        
        if result.snippet:
            # Cache by Java method name (from Blueprint) — NOT raw COBOL paragraph name.
            # This avoids the procedure_division vs control_flow paragraph name mismatch:
            # GateBDeepAgent already knows the Java method name it is fixing, so keying
            # by method name makes the cache lookup O(1) and foolproof.
            java_method_name = method_def.get('name', paragraph.get('name', 'UNKNOWN'))
            self._seed_cache[java_method_name] = result.snippet
            
            # Log per-paragraph seed status (Req 7 AC 1)
            logger.info(
                "Seed for paragraph '%s': status=%s, cics=%s, compute_count=%d",
                result.paragraph_name, result.status,
                result.cics_command_types, result.compute_count,
            )
            
            if result.status == 'complete':
                context['reference_implementation'] = result.snippet
            elif result.status == 'partial':
                context['reference_implementation'] = result.snippet
                context['reference_implementation_partial'] = True
    
    # ... existing prompt building and LLM call ...
```

### Component 3: PromptBuilder Integration

**Changes to `build_prompt()`:**

The reference implementation section is inserted as the second-to-last section, immediately before `_build_requirements()`:

```python
def build_prompt(self, method_def, context, tier, ...):
    # ... existing prompt_parts assembly ...
    
    # [NEW] Reference implementation (second-to-last, before requirements)
    ref_impl = context.get('reference_implementation', '')
    is_partial = context.get('reference_implementation_partial', False)
    if ref_impl and ref_impl.strip():
        prompt_parts.append(self._build_reference_implementation(ref_impl, is_partial=is_partial))
    
    # Requirements / verification checklist (always last)
    prompt_parts.append(self._build_requirements(program_context_type))
    
    # [NEW] Inject top-of-prompt reminder when reference_implementation present
    # Prepend at index 0 unconditionally — always the first thing the LLM reads.
    # Do NOT use a hardcoded index like insert(1) because prompt_parts[0] varies
    # (evaluate_warning is only present for paragraphs with EVALUATE patterns).
    if ref_impl and ref_impl.strip():
        reminder = "[SYSTEM NOTE: A structurally correct reference implementation is provided at the bottom of this prompt. You must use it as your starting point.]"
        prompt_parts.insert(0, reminder)
    
    return '\n\n'.join([p for p in prompt_parts if p])
```

**New method:**
```python
def _build_reference_implementation(self, snippet: str, is_partial: bool = False) -> str:
    if is_partial:
        return (
            "## REFERENCE IMPLEMENTATION (PARTIAL) — Note: Some JPA repositories/entities could not be resolved\n\n"
            "The following code was generated deterministically from the IR and blueprint.\n"
            "Some CICS context fields could not be resolved — you MUST determine the correct\n"
            "repository, entity type, or finder method for the TODO-marked sections.\n"
            "Preserve the overall structure and BigDecimal scale/rounding.\n\n"
            f"```java\n{snippet}\n```"
        )
    return (
        "## REFERENCE IMPLEMENTATION — use this as your starting point, refine as needed\n\n"
        "The following code was generated deterministically from the IR and blueprint.\n"
        "It is structurally correct for CICS/COMPUTE operations. Refine it to match\n"
        "the full method context, but preserve the repository calls, entity types,\n"
        "finder methods, and BigDecimal scale/rounding.\n\n"
        f"```java\n{snippet}\n```"
    )
```

### Component 4: GateBDeepAgent Integration

**Constructor change:**
```python
def __init__(self, config, llm_client, enhanced_registry, blueprint,
             ir_data, classpath, compile_fn, tier,
             seed_cache: Optional[dict] = None):  # [NEW]
    # ... existing init ...
    self._seed_cache = seed_cache or {}
    self._seed_enabled = config.get('generation', {}).get(
        'deterministic_seed', {}).get('enabled', False)
```

**Changes to `_generate_correction_prompt()`:**

```python
def _generate_correction_prompt(self, method, error_type, error):
    # Get base correction prompt from type-specific method
    if error_type == GateBErrorType.WRONG_ENTITY_GETTER:
        base_prompt = self._prompt_wrong_entity_getter(method, error)
    # ... existing dispatch ...
    
    # [NEW] Append seed reference for CICS-related methods
    if self._seed_enabled:
        seed_ref = self._get_seed_reference(method)
        if seed_ref:
            base_prompt += seed_ref
    
    return base_prompt
```

**Existing method (specification for seed integration):**
```python
def _find_ir_paragraph(self, method_name: str) -> Optional[dict]:
    """Map a Java method name back to its source IR paragraph.
    
    Resolution strategy:
        1. Query self._blueprint['services'][0]['methods'] to find the method
           entry matching method_name.
        2. Extract the 'cobol_paragraph_name' field from the method entry.
        3. Search ir_data['procedure_division']['paragraphs'] for a paragraph
           whose 'name' matches the cobol_paragraph_name.
    
    Note: With the Seed_Cache keyed by Java method name (Issue 1 fix),
    this method is only needed for CICS-relatedness verification in
    _get_seed_reference(), NOT for cache lookup itself.
    
    Returns:
        Paragraph dict if found, None otherwise.
    """
```

**New method:**
```python
def _get_seed_reference(self, method: str) -> Optional[str]:
    """Get cached seed reference for a CICS-related method.
    
    The Seed_Cache is keyed by Java method name (resolved from Blueprint
    during ServiceGenerator paragraph iteration). Since GateBDeepAgent
    already knows the Java method name it is fixing, the lookup is direct
    — no need to reverse-map through _find_ir_paragraph() for cache access.
    
    CICS-relatedness is still checked via _find_ir_paragraph() to avoid
    injecting seed references for non-CICS methods that happen to share
    a name with a cached entry.
    """
    # Direct cache lookup by Java method name
    snippet = self._seed_cache.get(method)
    if not snippet:
        return None
    
    # Verify method is CICS-related before injecting reference.
    # Confirmed field: stmt['stmt_type'] == 'EXEC_CICS' (IRStatementType enum value).
    # CICS context is at stmt['metadata']['cics_context'].
    paragraph = self._find_ir_paragraph(method)
    if paragraph is not None:
        statements = paragraph.get('statements', [])
        has_cics = any(
            s.get('stmt_type') == 'EXEC_CICS' or
            'cics_context' in s.get('metadata', {})
            for s in statements
        )
        if not has_cics:
            return None
    # If _find_ir_paragraph returns None, do NOT trust the cache.
    # A name collision (different program, overloaded naming) could cause
    # a non-CICS method to receive a CICS seed reference it should not have.
    if paragraph is None:
        logger.warning(
            "Seed cache hit for method '%s' but CICS verification failed: "
            "_find_ir_paragraph() returned None. Skipping seed injection.",
            method,
        )
        return None
    
    return (
        "\n\n## KNOWN-GOOD REFERENCE — use this as the correct implementation\n\n"
        f"```java\n{snippet}\n```"
    )
```

---

## IR Path Mapping Table

This table documents the exact IR paths used by the sandbox engine vs. the main engine. The `DeterministicSeedGenerator` MUST use only main engine paths.

| Data Element | Sandbox IR Path | Main Engine IR Path | Notes |
|-------------|----------------|-------------------|-------|
| CICS commands list | `ir_program['metadata']['cics_commands']` | `ir_data['control_flow']['paragraphs'][i]['statements']` (statements with CICS type) | Sandbox has flat metadata list; main engine has CICS as statement types within paragraphs |
| CICS command type | `cmd['commandType']` | `stmt['stmt_type'] == 'EXEC_CICS'` (from `IRStatementType.EXEC_CICS` enum); CICS command name at `stmt['metadata']['cics_context']['command']` | **Verified** against `ir_schema/models.py` and `ir_parser.py`. The `stmt_type` field (not `type`) holds the enum value. The specific CICS command (READ, WRITE, etc.) is in the `cics_context` metadata dict. |
| CICS parameters | `cmd['parameters']` (dict with FILE, RIDFLD, INTO, FROM, etc.) | `stmt['metadata']['cics_context']` contains `command`, `resp_field`, `resp2_field`, `resp_checks`; CICS options (FILE, RIDFLD, INTO, FROM) are extracted during parsing and stored in the statement's metadata or the cics_context dict | **Verified** — parameters are parsed by `ir_parser.parse_exec_cics()` and stored in `IRCicsContext.to_dict()` |
| CICS paragraph name | `cmd['paragraphName']` | Implicit — statement is within the paragraph | No separate paragraphName field needed |
| Control flow paragraphs | N/A (uses metadata) | `ir_data['control_flow']['paragraphs']` | Each has `name` and `statements` |
| Procedure division paragraphs | N/A | `ir_data['procedure_division']['paragraphs']` | Used by GateBDeepAgent._find_ir_paragraph() |
| Variable definitions | `ir_program['data_division']['working_storage']` | `ir_data['data_division']['working_storage']` | Same structure |
| Variable java_scale | Not used (parses PIC) | `variable['java_scale']` | IR v2.2+ from Authoritative Type Resolution |
| Variable rounding_mode | Not used (infers from ROUNDED) | `variable['rounding_mode']` | IR v2.2+ from Authoritative Type Resolution |
| Variable java_precision | Not used | `variable['java_precision']` | IR v2.2+ |
| COMPUTE statements | In paragraph statements | `stmt['stmt_type'] == 'COMPUTE'` within paragraph statements | **Verified** — same `IRStatementType` enum serialised via `stmt_type` field as CICS. `IRComputeStatement` sets `stmt_type=IRStatementType.COMPUTE`. |
| COMPUTE _ast_node | Not used (regex on description) | `stmt['_ast_node']` | Serialized ANTLR expression tree dict |
| COMPUTE _raw_cobol | Used for regex parsing | `stmt['_raw_cobol']` | NOT used by new module — _ast_node only |
| Blueprint entities | `self.blueprint['entities']` | `blueprint['entities']` | Same structure |
| Blueprint repositories | `self.blueprint['repositories']` | `blueprint['repositories']` | Same structure |
| Blueprint CICS metadata | `self.blueprint['cics_metadata']` | `blueprint['cics_metadata']` | Same structure |
| Entity alternate keys | `entity['alternate_keys']` or derived from fields | `entity['alternate_keys']` | Used for finder method derivation |

**Critical Differences:**
1. Sandbox reads CICS from a flat `metadata.cics_commands` list with explicit `paragraphName`. Main engine has CICS commands as statement types within paragraph statement arrays — no separate metadata list.
2. Sandbox parses PIC clauses for scale. Main engine reads `java_scale`/`rounding_mode` from IR (Authoritative Type Resolution).
3. Sandbox uses regex on `_raw_cobol` for COMPUTE. Main engine traverses `_ast_node` (ANTLR tree).
4. GateBDeepAgent uses `procedure_division.paragraphs` (not `control_flow.paragraphs`). **Resolution:** The Seed_Cache is keyed by Java method name (from Blueprint), not raw COBOL paragraph name. ServiceGenerator resolves the method name during paragraph iteration; GateBDeepAgent looks up by the method name it is already fixing. This eliminates the paragraph name mismatch entirely — no normalisation step needed.

---

## Data Models

### CicsContext

```python
@dataclass
class CicsContext:
    """Resolved CICS context for one command."""
    repo_field: Optional[str]       # e.g., "customerRepository"
    entity_type: Optional[str]      # e.g., "CustomerRecord"
    finder_method: str              # e.g., "findByCustId" (default: "findById")
    ridfld_getter: Optional[str]    # e.g., "ctx.getWsCustId()"
    into_var: Optional[str]         # e.g., "customerRecord"
    from_var: Optional[str]         # e.g., "customerRecord"
    file_name: str                  # e.g., "CUSTFILE"
    command_type: str               # e.g., "READ"
    is_complete: bool               # True if all required fields resolved
```

### SeedResult

```python
@dataclass
class SeedResult:
    """Result of seed generation for one paragraph."""
    paragraph_name: str
    snippet: Optional[str]          # Combined Java code snippet
    cics_snippet: Optional[str]     # CICS-only portion
    compute_snippet: Optional[str]  # COMPUTE-only portion
    status: str                     # "complete", "partial", "none"
    unresolved_fields: list         # List of fields that couldn't be resolved
    cics_command_types: list        # e.g., ["READ", "WRITE"]
    compute_count: int              # Number of COMPUTE statements processed
    skipped_compute_count: int      # COMPUTE statements skipped (no _ast_node)
```

### SeedTelemetry

```python
@dataclass
class SeedTelemetry:
    """Per-program telemetry counters."""
    total_paragraphs: int = 0
    paragraphs_with_complete_seed: int = 0
    paragraphs_with_partial_seed: int = 0
    paragraphs_with_no_seed: int = 0
    failed_paragraphs: list = field(default_factory=list)  # [(name, reason)]
    
    @property
    def coverage_ratio(self) -> float:
        if self.total_paragraphs == 0:
            return 0.0
        return (self.paragraphs_with_complete_seed + 
                self.paragraphs_with_partial_seed) / self.total_paragraphs
```

### Seed_Cache Structure

```python
# Type: Dict[str, str]
# Key: Java method name from Blueprint (e.g., "processCustomer")
#      NOT the raw COBOL paragraph name (e.g., "PROCESS-CUSTOMER")
#      This avoids the procedure_division vs control_flow paragraph
#      name mismatch and makes GateBDeepAgent lookups O(1).
# Value: Java code snippet string
#
# Lifecycle:
#   1. Cleared at start of generate_service()
#   2. Populated during paragraph iteration
#   3. Passed to GateBDeepAgent constructor
#   4. Read-only during Gate B correction loop
#   5. Garbage collected when generate_service() returns
```

### Configuration Schema

```python
# In config dict:
{
    "generation": {
        "deterministic_seed": {
            "enabled": False  # Default: disabled
        },
        # ... existing flags ...
        "gate_b_agent": {"enabled": True},
        "gate_d": {"enabled": True},
        "idiomatic_agent": {"enabled": True}
    }
}
```

---

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Deterministic output (idempotence)

*For any* valid IR_Data and Blueprint input pair, calling `generate_seed(paragraph)` twice with the same inputs SHALL produce byte-identical output strings.

**Validates: Requirements 1.10, 5.5, 6.5**

### Property 2: CICS paragraphs produce non-empty snippets

*For any* paragraph containing at least one CICS command with a resolvable file reference in the blueprint, `generate_seed()` SHALL return a `SeedResult` whose `snippet` field is non-None and non-empty and contains JPA repository operation patterns (e.g., `.findBy`, `.save(`, `.delete(`).

**Validates: Requirements 1.3**

### Property 3: COMPUTE AST traversal produces correct CobolMath chains

*For any* valid `_ast_node` expression tree with arithmetic operators (+, -, *, /), `_traverse_ast_node()` SHALL produce a string containing the corresponding CobolMath wrapper calls (CobolMath.add, CobolMath.subtract, CobolMath.multiply, CobolMath.divide) with nesting that respects the tree structure (i.e., operator precedence is preserved by the AST, not by left-to-right evaluation).

**Validates: Requirements 6.1, 6.4, 8.2**

### Property 4: COMPUTE scale application from IR

*For any* COMPUTE statement whose target variable has `java_scale > 0` in the IR_Data, the generated snippet SHALL contain `setScale({java_scale},` with the exact scale value from the IR, and the rounding mode SHALL match the IR's `rounding_mode` field.

**Validates: Requirements 1.5, 6.2**

### Property 5: COMPUTE variable resolution

*For any* COMPUTE `_ast_node` containing identifier nodes that reference COBOL variables present in the IR variable mapping, the generated snippet SHALL contain the Java getter form of each referenced variable (not the raw COBOL name).

**Validates: Requirements 6.3**

### Property 6: Partial CICS context on missing blueprint data

*For any* CICS command where the blueprint does not contain a matching repository or entity for the referenced file, `_resolve_cics_context()` SHALL return a CicsContext with `repo_field=None` and/or `entity_type=None` (as appropriate) without raising an exception.

**Validates: Requirements 1.7**

### Property 7: Seed injection when enabled

*For any* paragraph containing CICS commands or COMPUTE statements (with valid `_ast_node`), when the `deterministic_seed.enabled` config flag is True and `generate_seed()` returns a non-None snippet, the context dict passed to `build_prompt()` SHALL contain a `reference_implementation` key with the snippet value.

**Validates: Requirements 2.1, 2.2**

### Property 8: No seed injection when disabled or snippet is None

*For any* paragraph, when the `deterministic_seed.enabled` config flag is False OR when `generate_seed()` returns a `SeedResult` with `snippet=None` (i.e., `status='none'`), the context dict passed to `build_prompt()` SHALL NOT contain a `reference_implementation` key (or it shall be empty/None).

**Validates: Requirements 2.3, 2.4**

### Property 9: Prompt section ordering

*For any* context dict containing a non-empty `reference_implementation`, the rendered prompt string SHALL contain the reference implementation section title ("REFERENCE IMPLEMENTATION") AFTER all other content sections AND BEFORE the requirements/verification checklist section. Additionally, a system note reminder SHALL appear near the top of the prompt.

**Validates: Requirements 2.5, 2.6**

### Property 10: Prompt omission when no seed

*For any* context dict where `reference_implementation` is absent, empty, or None, the rendered prompt string SHALL NOT contain the string "REFERENCE IMPLEMENTATION".

**Validates: Requirements 2.7**

### Property 11: Gate D correction includes seed for CICS methods

*For any* CICS-related method (paragraph contains CICS commands) where the Seed_Cache contains a snippet for that paragraph and the seed config flag is enabled, the correction prompt returned by `_generate_correction_prompt()` SHALL contain the cached snippet and the label "KNOWN-GOOD REFERENCE".

**Validates: Requirements 3.1, 3.2**

### Property 12: Gate D fallback on cache miss

*For any* method where the Seed_Cache does NOT contain a snippet for the method's source paragraph (or the method is not CICS-related, or the seed flag is disabled), the correction prompt SHALL NOT contain the string "KNOWN-GOOD REFERENCE".

**Validates: Requirements 3.3, 9.3**

### Property 13: CICS-related detection accuracy

*For any* method name that maps to an IR paragraph, the CICS-related check SHALL return True if and only if the paragraph's statements contain at least one CICS-type statement.

**Validates: Requirements 3.4**

### Property 14: Seed caching completeness

*For any* paragraph where `generate_seed()` returns a non-None snippet, the Seed_Cache SHALL contain an entry keyed by the paragraph's Java method name (from Blueprint) with the snippet as value, after the paragraph has been processed.

**Validates: Requirements 3.5**

### Property 15: Config flag consistency

*For any* config dict, both `ServiceGenerator` and `GateBDeepAgent` SHALL read the same boolean value from `config.get('generation', {}).get('deterministic_seed', {}).get('enabled', False)`. When the `deterministic_seed` section or `enabled` key is absent, both SHALL default to False.

**Validates: Requirements 4.1, 4.2, 4.3, 4.4**

### Property 16: CICS file-to-repository resolution

*For any* CICS READ command referencing a file name that has a corresponding repository in the blueprint, `_resolve_cics_context()` SHALL return a CicsContext with a non-None `repo_field` and non-None `entity_type`.

**Validates: Requirements 5.1**

### Property 17: CICS RIDFLD-to-getter resolution

*For any* CICS command with a RIDFLD parameter that maps to a variable defined in the IR_Data, `_resolve_cics_context()` SHALL return a CicsContext with a non-None `ridfld_getter`.

**Validates: Requirements 5.2**

### Property 18: Independent multi-command resolution

*For any* paragraph containing N CICS commands (N ≥ 2) referencing K distinct file names (K ≥ 2), the generated snippet SHALL contain K distinct repository references, one per unique file.

**Validates: Requirements 5.3**

### Property 19: CICS INTO variable mapping

*For any* CICS READ command with an INTO parameter that maps to a known variable, the generated snippet SHALL reference the INTO variable's Java equivalent in the result-mapping code.

**Validates: Requirements 5.4**

### Property 20: Telemetry counter invariant

*For any* set of paragraphs processed by `generate_service()`, the telemetry counters SHALL satisfy: `paragraphs_with_complete_seed + paragraphs_with_partial_seed + paragraphs_with_no_seed == total_paragraphs`.

**Validates: Requirements 7.2**

### Property 21: Seed cache cleared per program

*For any* sequence of two `generate_service()` calls, the Seed_Cache at the start of the second call SHALL be empty (no entries from the first call persist).

**Validates: Requirements 9.1**

---

## Error Handling

### DeterministicSeedGenerator Errors

| Error Condition | Handling Strategy |
|----------------|-------------------|
| Blueprint missing entities/repositories | Return partial CicsContext with None fields; log WARNING |
| CICS file name not found in blueprint | Return CicsContext with `repo_field=None`, `entity_type=None`; snippet includes TODO comment |
| RIDFLD variable not in IR variable mapping | Return CicsContext with `ridfld_getter=None`; snippet uses placeholder |
| `_ast_node` absent/null on COMPUTE statement | Skip that COMPUTE statement; log WARNING; return None for compute portion if all skipped |
| `_ast_node` malformed (missing type/op/left/right) | Skip that COMPUTE statement; log WARNING with statement index |
| `java_scale` absent/null on COMPUTE target | Default to scale=0, rounding_mode=DOWN |
| IR_Data missing `control_flow` or `paragraphs` | Return None for all paragraphs; log ERROR |
| Blueprint is None | Disable CICS generation (all CICS contexts unresolved); COMPUTE still works |
| Exception during seed generation for one paragraph | Catch, log ERROR, return `SeedResult(paragraph_name=para_name, snippet=None, status="none", unresolved_fields=[], cics_command_types=[], compute_count=0, skipped_compute_count=0)` for that paragraph; continue with next |

### ServiceGenerator Error Handling

| Error Condition | Handling Strategy |
|----------------|-------------------|
| DeterministicSeedGenerator constructor fails | Log ERROR; set `seed_generator = None`; proceed without seeds |
| `generate_seed()` raises unexpected exception | Cannot happen — `generate_seed()` catches internally and returns `SeedResult(status='none')`. If the caller's own code fails, catch, log ERROR, proceed without seed. |
| Seed_Cache key collision (shouldn't happen — paragraph names are unique) | Last write wins (dict semantics) |

### GateBDeepAgent Error Handling

| Error Condition | Handling Strategy |
|----------------|-------------------|
| `_find_ir_paragraph()` returns a paragraph but no `stmt_type == 'EXEC_CICS'` statements found | Return None silently — method is genuinely non-CICS; no seed reference appended; no log entry |
| `_find_ir_paragraph()` returns None after a Seed_Cache hit | Return None and log WARNING: "Seed cache hit for method '%s' but CICS verification failed: _find_ir_paragraph() returned None. Skipping seed injection." — a cache hit with no locatable paragraph indicates a name collision or stale cache entry |
| Seed_Cache is None (not passed) | Treat as empty cache; no seed references |
| Seed_Cache lookup returns None | Standard correction prompt without reference |

---

## Testing Strategy

### Property-Based Testing

**Library:** `hypothesis` (Python) — already used in the project's existing property tests.

**Configuration:** Each property test runs a minimum of 100 iterations via `@settings(max_examples=100)`.

**Tag format:** Each test is tagged with a comment: `# Feature: deterministic-seed-generation, Property {N}: {title}`

**Test file:** `tests/test_seed_generator_properties.py`

Each correctness property (Properties 1–21) maps to exactly one property-based test. The generators produce:
- Random IR_Data dicts with varying paragraph structures, CICS command types, COMPUTE statements with `_ast_node` trees, and variable definitions with `java_scale`/`rounding_mode`.
- Random Blueprint dicts with varying entity/repository configurations.
- Random config dicts with varying `deterministic_seed.enabled` states.
- Random Seed_Cache dicts for Gate D tests.

Key generators:
- `ir_paragraph_with_cics(command_types)` — generates a paragraph dict with CICS statements
- `ir_paragraph_with_compute(ast_nodes)` — generates a paragraph dict with COMPUTE statements and `_ast_node` trees
- `valid_ast_node(depth)` — generates random expression tree dicts with binary_op, identifier, and literal nodes
- `blueprint_with_entities(file_names)` — generates a blueprint with entities and repositories matching given file names
- `config_with_seed_flag(enabled)` — generates a config dict with the seed flag set

### Unit Testing (Examples and Edge Cases)

**Test file:** `tests/test_seed_generator_golden.py`

Golden fixture tests verify exact output against captured samples:
- Fixture directory: `tests/fixtures/seed_golden/`
- Each fixture contains: `ir_data.json`, `blueprint.json`, `expected_output.java`
- Test loads fixture, runs `generate_seed()`, asserts output matches expected
- **CI enforcement:** Golden fixture tests are mandatory in CI. Any divergence from a fixture is a build failure. Fixtures are updated only via deliberate PR with reviewer sign-off.

**Edge case tests** (in `tests/test_seed_generator_properties.py` or separate):
- COMPUTE with absent `_ast_node` → returns None for compute portion (Req 8.3)
- All COMPUTEs in paragraph missing `_ast_node` → compute snippet is None (Req 8.4)
- `java_scale` absent → defaults to scale=0, rounding_mode=DOWN (Req 1.9)
- Config missing `deterministic_seed` section → defaults to False (Req 4.2, 4.4)

### Integration Testing

- End-to-end test: `ServiceGenerator.generate_service()` with seed enabled, verify prompt contains reference implementation section
- Gate B correction test: `GateBDeepAgent` with populated Seed_Cache, verify correction prompt contains KNOWN-GOOD REFERENCE for CICS methods
- Seed_Cache lifecycle test: two sequential `generate_service()` calls, verify no cross-contamination
