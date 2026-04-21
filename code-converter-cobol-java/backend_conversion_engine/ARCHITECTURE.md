## High-Level Architecture

```text
        +----------------------+
        |      main.py         |
        | (CLI / orchestrator) |
        +----------+-----------+
                   |
                   v
        +----------------------+
        |    Core Layer        |
        | - generator.py       |
        | - llm_client.py      |
        | - file_writer.py     |
        | - manifest_loader.py |
        | - semantic_validator |
        | - business_logic_*   |
        +----------+-----------+
                   |
        +----------+-----------+
        |    Generators Layer  |
        | - config_generator   |
        | - context_generator  |
        | - dto/entity/...     |
        | - sql_analyzer       |
        +----------+-----------+
                   |
        +----------+-----------+
        |    Templates Layer   |
        | (Jinja2 templates)   |
        | - templates/{service,|
        |   repository,...}    |
        +----------+-----------+
                   |
        +----------+-----------+
        |    Utils Layer       |
        | - prompt_builder     |
        | - naming_utils       |
        | - schema/type mapper |
        +----------------------+
```

### Flow Summary

- `main.py` starts the CLI or orchestration flow, loading CLI arguments, configurations, and manifests.
- The **core layer** controls manifest loading, validation (semantic and business logic), interaction with the LLM client, and file writing.
- **Generator modules** implement the creation of DTOs, entities, services, repositories, config files, and other artifacts, often relying on prompt builders, naming utilities, and schema mapping helpers.
- **Templates** under `templates/` provide Jinja2-based source artifacts for Java packages such as `service`, `repository`, `dto`, and others.
- **Utility helpers** provide naming conventions, schema validation, prompt construction, and type mapping services used across the generator and core logic.

### Cross-engine artifacts (2026)

- **Semantic tags** — `shared/semantic_tags.py`: optional field-level hints merged into IR after load; EVR can surface tags in Gate B prompts.
- **Analysis Stage 6.8** — `unified/consolidation_rules.json` loaded by `ManifestLoader.load_consolidation_rules()`; applied via `shared/consolidation_rules.py` to program IR.
- **Analysis Stage 6.9** — `unified/shared_util_candidates.json` via `load_shared_util_candidates()` (advisory logging).
- **Planning phase** — optional pre–Phase 5 LLM step (`generation.planning_phase`) writes `planning/planning_phase.md` + JSON under the output tree.
- **Layout contract** — at end of `generate_all`, `shared/layout_contract.py` emits **`resolved_layout.json`** at the Maven repo root (`layout_binding: canonical`). Analysis `target_preview.json` embeds `meta.layout_contract` (`advisory`) for the same schema family (`layout_contract_version`).
- **Java scaffold dry-run** — `run_conversion(..., dry_run_scaffold=True)` or REST `scaffold-preview` produces `java_scaffold_preview.json` (names/collisions only, no full generation).

### Research Architecture Integration (Fully Ported)

All gaps from the research architecture have been incorporated:

1. **IR Deduplication (Phase 0)** — `core/ir_deduplication_service.py`
2. **Pluggable Dialect Architecture** — `core/dialect/` package (plugin, registry, CICS plugin, DB2 plugin) + `parsers/db2_sql_extractor.py`
3. **Gate B.2: Reviewer Agent** — `core/reviewer_agent_integration.py`, correction cycles, validation manager
4. **Gate B.8: Guaranteed Post-LLM Validation** — `core/guaranteed_post_llm_validation.py` (5 critical sanitizers, never skipped)
5. **Tree-sitter AST Sanitizer** — `core/java_ast_service.py` + `core/sanitizers/java_ast_sanitizer.py` (lazy edit strategy, BigDecimal unwrapping, method enforcement)
6. **Gate C (three related layers)** — (a) IR normalization before codegen: `core/type_consistency_engine.py`; (b) **Phase 8 light pass**: `run_post_generation_type_consistency` (small deterministic edits on disk); (c) **full engine**: `core/gate_c/` → `AutomaticTypeConsistencyEngine.ensure_compilation_success()` (fast javac loop + convergence + final Maven). By default, Phase 8 runs only (b); (c) runs inside `GateDIntegration` during Gate D. Set `generation.gate_c.full_engine_in_phase8: true` to also run (c) after Phase 8. `generation.gate_c.max_fix_iterations` and `maven_preference` (inherits `generation.compilation.maven_preference`) configure the full engine. **Gate C vs Gate D** responsibilities: see `core/gate_c/README.md`.
7. **Gate D: Compilation + Healing** — Full pipeline with LLM governor, field discovery, error resolver, configurable iterations, circuit breaker, dialect hints
8. **Self-Learning Pattern Recognition** — `core/self_learning/` package (8 files): SQLite-backed pattern library, cosine similarity matching, reinforcement learning, adaptive converter
9. **Phase 9: Testing Orchestration** — `modules/testing/services/*`, math validation, test generation + execution
10. **Batch & Wave-Aware Conversion** — `core/batch_conversion_orchestrator.py`, wave plan consumer, dependency graph, REST API

1. **IR Deduplication (Phase 0)**  
   - Runs after manifest loading using `augmentation_files_to_copy/priority_1_critical/modules_generation_services/ir_deduplication_service.py`.
   - Collapses duplicate COBOL IR fragments and shared copybooks before generation begins.

2. **Gate B.2: Reviewer Agent (Phase 3 enhancement)**  
   - Introduces `reviewer_agent` validators from `augmentation_files_to_copy/priority_2_reviewer_agent/reviewer_agent_module/`.
   - `core/reviewer_agent_integration.py` and `core/java_code_generator_reviewer_patch.py` orchestrate compilation, intent, registry, and import validators for each generated business-logic artifact.

3. **Gate C: Type Consistency (Phase 7)**  
   - Adds `core/type_consistency_engine.py` which wraps a lightweight, rule-based normalization so every COBOL field keeps a single Java type before generation begins.
   - Uses `core/type_mapper.py` to derive canonical Java types from each field’s PIC/usage metadata and rewrites the IR field definitions for consistency across the downstream generators.

4. **Gate D: Compilation + Healing (Phase 8)**  
   - Adds a Maven-driven Gate D pipeline orchestrated by `core/java_compilation_validator.py`, `core/maven_dependency_manager.py`, and `core/post_compilation_healing_module.py`.  
   - Performs a lightweight static validation first, then executes `mvn compile` inside the generated output, writes `compilation.log`, and loops (default 3 attempts) between compiler runs and healing (missing imports/packages, type fixes) until Maven succeeds or the gate fails.  
   - Healing suggestions can consume Reviewer Agent feedback (via `core/reviewer_agent_integration.py`) and append stub packages/imports as needed before re-running the compiler.  

5. **Phase 9 / Gate E: Testing Orchestration**  
   - `core/testing_orchestrator.py` now generates lightweight Spring Boot test classes (`<Service>Test`) that assert each `@Service` bean is autowired, and it copies them under `src/test/java` before running `mvn test`.  
   - The orchestrator respects `generation.testing` config (enabled/timeout), captures Maven output, and records tests run/failures/errors so the final summary can report test coverage.

5. **Phase 9: Testing Orchestration**  
   - Integrates `modules_testing/services/*` along with `services/cobol_unit_test_generation_service.py` and `math_validation_service.py` from `augmentation_files_to_copy/priority_3_testing/`.
   - Generates and executes service/unit tests, applying validators from Rajesh’s testing stack.

### Implementation Roadmap

1. **Stage Rajesh files inside `augmentation_files_to_copy/`** to keep the source layout intact for review and incremental adaptation.
2. **Update `main.py` (and `core/generator.py`) to sequence new phases** using existing phase transitions as anchors.
3. **Integrate IR Deduplication** so each manifest load flows through the dedup service before any generation occurs.
4. **Wire the Reviewer Agent gate** through `core/reviewer_agent_integration.py` and patch service generators to reintroduce corrected code.
5. **Execute the Type Consistency Engine** once generation completes but before writing, ensuring type alignment via enhanced registries.
6. **Run Compilation + Healing** between generation and testing, using Maven tooling to catch and heal compilation issues.
7. **Trigger Rajesh’s Testing Orchestrator** after compilation passes to validate services/entities/repos via auto-generated tests.
8. **Document configuration and verification steps** (e.g., CLI flags, manifest entries, `mvn compile && mvn test` flows) in `QUICKSTART.md`/`README.md`.
9. **Capture success metrics** (compilation success, healing recovery, test coverage, type consistency) to verify the effectiveness of the augmentation.

Let me know if you want me to begin with the IR deduplication integration or tackle another gate first.
