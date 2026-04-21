# Requirements Document

## Introduction

This feature ports the sandbox engine's deterministic template-based CICS and COMPUTE code generation into the main conversion engine as a "ground truth seed" that the LLM refines, rather than generating from scratch. The main engine currently passes CICS metadata as text hints and relies entirely on the LLM to assemble Java code, leading to common failures: wrong finder methods, missing Optional handling, broken variable scoping, and incorrect BigDecimal scale. By providing a structurally correct reference implementation generated deterministically from IR and blueprint data, the LLM can refine known-good code instead of inventing from scratch. The feature has two phases: Gate B seed injection during initial generation, and Gate B.2 correction assist during compile-error healing.

## Glossary

- **Template_Generator**: A new standalone module (`core/deterministic_seed_generator.py`) in the main conversion engine that deterministically generates Java code snippets from IR and blueprint data using template-based logic ported from the sandbox engine.
- **Reference_Implementation**: A deterministically generated Java code snippet produced by the Template_Generator, injected into the LLM prompt as a starting point for refinement.
- **Service_Generator**: The existing `service_generator.py` module responsible for orchestrating per-paragraph Java method generation via LLM calls.
- **Prompt_Builder**: The existing `prompt_builder.py` module responsible for assembling the LLM prompt from context sections.
- **Gate_B_Deep_Agent**: The existing `gate_b_deep_agent.py` module that classifies compile errors and generates targeted correction prompts for the LLM.
- **IR_Data**: The Intermediate Representation JSON produced by the analysis engine, containing control flow, CICS commands, COMPUTE statements, and variable metadata.
- **Blueprint**: The architecture plan JSON containing entity definitions, repository mappings, CICS metadata, and service structure.
- **CICS_Context**: A resolved data structure containing repository name, entity class, finder method, key field, and entity fields for a given CICS command, derived from IR and blueprint data.
- **PIC_Scale**: The number of decimal places for a COBOL variable, authoritatively resolved by the Analysis Engine (IREnricher) and stored as `java_scale` in the IR v2.2 schema. Downstream components (including the Template_Generator) MUST NOT parse PIC clauses directly — they read `java_scale`, `java_precision`, and `rounding_mode` from the IR_Data.
- **Seed_Cache**: A per-program dictionary maintained by Service_Generator that caches Reference_Implementation snippets keyed by paragraph name, enabling Gate_B_Deep_Agent to retrieve cached seeds without re-invoking the Template_Generator.
- **Seed_Config_Flag**: A boolean configuration flag at `config['generation']['deterministic_seed']['enabled']` that controls whether the Template_Generator is invoked during generation and correction flows, following the same nested config pattern as all other engine feature flags.

## Requirements

### Requirement 1: Template Generator Module

**User Story:** As a conversion engine developer, I want a standalone deterministic template generator module in the main engine, so that CICS and COMPUTE code can be generated without LLM involvement.

#### Acceptance Criteria

1. THE Template_Generator SHALL be implemented as a standalone module at `core/deterministic_seed_generator.py` with no import dependencies on the sandbox codebase.
2. THE Template_Generator SHALL accept IR_Data (raw dict) and Blueprint (raw dict) as constructor parameters, matching the dict format used by ManifestLoader.
3. WHEN a paragraph contains one or more CICS commands, THE Template_Generator SHALL produce a syntactically valid Java code snippet implementing JPA operations for that paragraph.
4. THE Template_Generator SHALL support deterministic code generation for the following CICS command types: READ, WRITE, REWRITE, DELETE, SEND, RECEIVE, LINK, XCTL, SYNCPOINT, ROLLBACK, RETURN, STARTBR, READNEXT, and ENDBR.
5. WHEN a paragraph contains one or more COMPUTE statements, THE Template_Generator SHALL produce a Java code snippet using CobolMath wrapper calls (CobolMath.add, CobolMath.subtract, CobolMath.multiply, CobolMath.divide) with scale and rounding mode derived from the authoritatively resolved `java_scale` and `rounding_mode` fields in the IR_Data.
6. THE Template_Generator SHALL implement a `_resolve_cics_context()` method that resolves repository name, entity class, finder method, key field, and entity fields from IR_Data and Blueprint for a given CICS command.
7. WHEN `_resolve_cics_context()` cannot resolve a required field (repository, entity, or key), THE Template_Generator SHALL return a partial CICS_Context with the unresolved fields set to None rather than raising an exception.
8. THE Template_Generator SHALL retrieve the scale and rounding mode for COMPUTE target variables directly from the `java_scale` and `rounding_mode` fields in the IR_Data (or the Phase 0 EVR), NOT by parsing the PIC clause. The Template_Generator SHALL NOT contain any PIC clause parsing logic.
9. WHEN the `java_scale` field is absent or null for a COMPUTE target variable in the IR_Data, THE Template_Generator SHALL default to a scale of 0 and rounding mode of DOWN.
10. THE Template_Generator SHALL produce identical output for identical IR_Data and Blueprint inputs (deterministic behavior).
11. BEFORE implementation begins, a path mapping table SHALL be produced documenting the CICS command, variable definition, COMPUTE expression tree, and repository/entity key paths in both sandbox IR and main engine IR. The Template_Generator SHALL use only main engine IR paths. A golden fixture test SHALL verify that the Template_Generator produces the expected output for a captured main engine IR sample. The golden fixture files SHALL reside in `tests/fixtures/seed_golden/`, the test SHALL be in `tests/test_seed_generator_golden.py`, and the test SHALL run in CI so that any divergence from a golden fixture is a build failure, not a warning.

### Requirement 2: Gate B Seed Injection

**User Story:** As a conversion engine developer, I want the Template_Generator output injected into the LLM prompt before method generation, so that the LLM refines a known-good reference instead of generating from scratch.

#### Acceptance Criteria

1. WHEN the Seed_Config_Flag is enabled and a paragraph contains CICS commands, THE Service_Generator SHALL invoke the Template_Generator before calling `build_prompt()` and pass the resulting snippet as a `reference_implementation` field in the prompt context.
2. WHEN the Seed_Config_Flag is enabled and a paragraph contains COMPUTE statements, THE Service_Generator SHALL invoke the Template_Generator before calling `build_prompt()` and pass the resulting snippet as a `reference_implementation` field in the prompt context.
3. WHEN the Seed_Config_Flag is disabled, THE Service_Generator SHALL skip Template_Generator invocation and generate methods using the existing LLM-only flow.
4. WHEN the Template_Generator returns an empty or None snippet for a paragraph, THE Service_Generator SHALL proceed with the existing LLM-only flow without injecting a reference_implementation.
5. THE Prompt_Builder SHALL render the `reference_implementation` field as a dedicated prompt section titled "REFERENCE IMPLEMENTATION — use this as your starting point, refine as needed".
6. THE Prompt_Builder SHALL place the reference implementation section as the last content section in the prompt, immediately before the output format requirements/verification checklist, so that it is the final directive the LLM reads before generating code. Implementation note: to mitigate "lost in the middle" syndrome on large prompts, the Prompt_Builder SHOULD also inject a one-line reminder near the top of the prompt (e.g., `[SYSTEM NOTE: A structurally correct reference implementation is provided at the bottom of this prompt. You must use it as your starting point.]`) when a reference_implementation is present.
7. WHEN the `reference_implementation` field is absent or empty in the context, THE Prompt_Builder SHALL omit the reference implementation section entirely from the prompt.

### Requirement 3: Gate B.2 Correction Assist

**User Story:** As a conversion engine developer, I want the Gate B Deep Agent to use the Template_Generator to produce known-good reference snippets during compile-error correction, so that the LLM has correct code to reference when fixing CICS-related errors.

#### Acceptance Criteria

1. WHEN the Seed_Config_Flag is enabled and the failing method is CICS-related and the Seed_Cache contains a reference snippet for the method's source paragraph, THE Gate_B_Deep_Agent SHALL include the reference snippet in the correction prompt for any compile error classification, not only WRONG_ENTITY_GETTER and TYPE_MISMATCH.
2. WHEN a reference snippet is available, THE Gate_B_Deep_Agent SHALL include the reference snippet in the correction prompt generated by `_generate_correction_prompt()` with the label "KNOWN-GOOD REFERENCE — use this as the correct implementation".
3. WHEN the Seed_Cache does not contain a reference snippet for the failing method's paragraph, THE Gate_B_Deep_Agent SHALL fall back to the existing correction prompt without a reference snippet.
4. THE Gate_B_Deep_Agent SHALL determine whether a method is CICS-related by checking whether the method's source paragraph in IR_Data contains CICS commands.
5. THE Service_Generator SHALL cache each Reference_Implementation snippet produced by the Template_Generator in a per-program Seed_Cache (keyed by paragraph name) so that Gate_B_Deep_Agent can retrieve it without re-invoking the Template_Generator.

### Requirement 4: Configuration Gating

**User Story:** As a conversion engine operator, I want the deterministic seed feature controlled by a configuration flag, so that the feature can be toggled on or off without code changes.

#### Acceptance Criteria

1. THE Service_Generator SHALL read the `deterministic_seed_enabled` flag from the generation configuration at path `config.get('generation', {}).get('deterministic_seed', {}).get('enabled', False)`, consistent with the existing feature flag pattern used by all other engine features (gate_b_agent, gate_d, idiomatic_agent, etc.).
2. WHEN the `deterministic_seed` section or `enabled` key is absent from the configuration, THE Service_Generator SHALL default to disabled (False).
3. THE Gate_B_Deep_Agent SHALL read the same flag via `config.get('generation', {}).get('deterministic_seed', {}).get('enabled', False)` to control correction assist behavior.
4. WHEN the `deterministic_seed` section or `enabled` key is absent from the configuration, THE Gate_B_Deep_Agent SHALL default to disabled (False).

### Requirement 5: CICS Context Resolution Correctness

**User Story:** As a conversion engine developer, I want the CICS context resolution to correctly map CICS file references to JPA repositories and entities, so that the generated reference code uses the correct data access patterns.

#### Acceptance Criteria

1. WHEN a CICS READ command references a file name, THE Template_Generator SHALL resolve the corresponding JPA repository and entity from the Blueprint's entity and repository definitions.
2. WHEN a CICS command specifies a key field via the RIDFLD option, THE Template_Generator SHALL resolve the key field to the corresponding entity getter method using the IR_Data variable definitions.
3. WHEN multiple CICS commands in a single paragraph reference different files, THE Template_Generator SHALL resolve each command's context independently.
4. WHEN a CICS READ command uses the INTO option, THE Template_Generator SHALL generate code that maps the result entity fields to the target COBOL record's Java equivalent.
5. FOR ALL valid IR_Data and Blueprint inputs containing CICS commands, generating a reference snippet and then generating again from the same inputs SHALL produce an identical snippet (round-trip determinism).

### Requirement 6: COMPUTE Expression Translation Correctness

**User Story:** As a conversion engine developer, I want COMPUTE expressions translated to BigDecimal arithmetic with correct scale, so that the generated reference code preserves COBOL numeric precision.

#### Acceptance Criteria

1. WHEN a COMPUTE statement contains arithmetic operators (+, -, *, /), THE Template_Generator SHALL translate the expression to equivalent CobolMath wrapper calls (CobolMath.add, CobolMath.subtract, CobolMath.multiply, CobolMath.divide) to align with the Gate B.1 prompt rules. The Idiomatic Agent (Gate B.5, T1 Transformation) will convert these to fluent BigDecimal chains later.
2. WHEN a COMPUTE target variable has decimal places, THE Template_Generator SHALL apply `setScale()` with the correct scale derived from the authoritatively resolved `java_scale` and `rounding_mode` fields in the IR_Data, NOT from PIC clause parsing.
3. WHEN a COMPUTE expression references COBOL variables, THE Template_Generator SHALL resolve each variable to its Java getter via the IR_Data variable mapping.
4. THE Template_Generator SHALL traverse the `_ast_node` (the ANTLR expression tree provided in the IR for each COMPUTE statement) to construct the arithmetic call chain, rather than using regex or string splitting on the `_raw_cobol` string. This ensures correct operator precedence for expressions like `A + B * C` → `CobolMath.add(A, CobolMath.multiply(B, C))`.
5. FOR ALL valid COMPUTE statements with authoritatively resolved `java_scale` fields, generating a reference snippet and then generating again from the same inputs SHALL produce an identical snippet (round-trip determinism).

### Requirement 7: Telemetry and Observability

**User Story:** As a conversion engine operator, I want telemetry on deterministic seed usage, so that I can measure whether the feature improves output quality in production.

#### Acceptance Criteria

1. THE Service_Generator SHALL log at INFO level for each paragraph whether a Reference_Implementation was generated (complete, partial, or none), including the paragraph name and CICS command types or COMPUTE statement count.
2. THE Service_Generator SHALL track per-program counters for: total paragraphs processed, paragraphs with complete seed, paragraphs with partial seed (unresolved CICS_Context fields), and paragraphs with no seed.
3. THE Gate_B_Deep_Agent SHALL log at INFO level when a Seed_Cache reference snippet is included in a correction prompt, including the paragraph name and error classification.
4. WHEN a program's generation completes, THE Service_Generator SHALL emit a summary log entry containing the seed coverage ratio (paragraphs with seed / total paragraphs) and the list of paragraphs where seed generation failed with reasons.

### Requirement 8: COMPUTE Expression Tree Availability and Fallback

**User Story:** As a conversion engine developer, I want the Template_Generator to handle missing COMPUTE expression trees gracefully, so that programs without serialised AST nodes still get partial seed coverage.

#### Acceptance Criteria

1. BEFORE implementation begins, an audit SHALL verify whether the analysis engine serialises the COMPUTE expression tree into IR.json in a JSON-representable format (nested dict) and whether the `_ast_node` field is guaranteed to be present for all COMPUTE statements in main engine IR.
2. WHEN the `_ast_node` field is present and contains a valid expression tree dict for a COMPUTE statement, THE Template_Generator SHALL traverse it to construct the CobolMath call chain with correct operator precedence.
3. WHEN the `_ast_node` field is absent or null for a COMPUTE statement, THE Template_Generator SHALL skip COMPUTE seed generation for that statement and log a WARNING with the paragraph name and statement index. The Template_Generator SHALL NOT fall back to regex or string parsing of `_raw_cobol`.
4. WHEN all COMPUTE statements in a paragraph have absent `_ast_node` fields, THE Template_Generator SHALL return None for the COMPUTE portion of the seed, allowing the LLM to generate COMPUTE code without a reference.

### Requirement 9: Seed Cache Lifecycle

**User Story:** As a conversion engine developer, I want the Seed_Cache lifecycle explicitly managed, so that cached seeds from one program do not leak into another program's Gate B.2 corrections.

#### Acceptance Criteria

1. THE Seed_Cache SHALL be cleared at the start of each `generate_service()` call, ensuring no stale entries from a previous program persist.
2. THE Seed_Cache SHALL be passed explicitly to Gate_B_Deep_Agent as a constructor parameter or method argument — not accessed via a shared mutable global reference.
3. WHEN Gate_B_Deep_Agent looks up a paragraph name that is not present in the Seed_Cache (e.g., from a previous wave iteration), THE Gate_B_Deep_Agent SHALL treat it as a cache miss and fall back to the existing correction prompt without a reference snippet.
