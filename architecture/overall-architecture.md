# Overall Architecture (Analysis + Conversion)

This document provides one consolidated architecture view across:

- Frontend / user interaction
- Analysis Engine (`:8000`)
- Target Architecture Preview (middle layer artifact)
- Conversion Engine (`:8001`)
- Shared artifact contracts on disk
- End-to-end runtime sequence

All diagrams are ASCII-only for maximum Markdown viewer compatibility.

## Reference Documents

- [Analysis Engine HLD](./analysis-engine-hld.md)
- [Conversion Engine HLD](./conversion-engine-hld.md)
- [Target Architecture Preview Middle Layer Strategy](./target-architecture-preview-middle-layer-strategy.md)
- [Wave planning vs direct dependency graph](./wave-planning-vs-direct-graph.md)
- [Operational grouping (JCL/CICS) and wave plan strategy](./operational-grouping-wave-plan-strategy.md)

**Recent pipeline additions (2026):** Stage **6.8** (`consolidation_rules.json`) and **6.9** (`shared_util_candidates.json`) run in the analysis background thread after Stage 6.7; conversion consumes consolidation rules for IR semantic tags; **planning phase** (`generation.planning_phase`) and **Java scaffold dry-run** (`POST /scaffold-preview`, `java_scaffold_preview.json`) are documented in [Conversion Engine HLD](./conversion-engine-hld.md).

---

## 1) End-to-end system context (single view)

```text
                        +------------------------------------+
                        | User / Frontend Dashboard          |
                        | - start analysis                   |
                        | - view target preview              |
                        | - trigger conversion               |
                        +-------------------+----------------+
                                            |
                                            | HTTP /api/v1
                                            v
       +------------------------------------+------------------------------------+
       | Analysis Engine (FastAPI :8000)                                         |
       | - project/file/job APIs                                                  |
       | - parse -> IR -> dependency graph -> unified artifacts                   |
       | - builds target_preview.json (middle layer)                              |
       | - optional conversion orchestration/proxy                                |
       +----------------------+----------------------+-----------------------------+
                              |                      |
                              | writes/reads         | optional call
                              v                      v
        +---------------------+------------+   +-------------------------------+
        | Shared Project Artifact Store    |   | Conversion Engine (FastAPI    |
        | (analysis/* + generation config) |   | :8001)                        |
        | - analysis/analysis/batch_*      |   | - /convert /convert-all       |
        | - analysis/unified/*             |   | - wave-plan-driven execution  |
        | - target_preview.json            |   | - Gate A->E + lint + compile  |
        | - wave_plan.json                 |   | - emits Java/Spring/Maven     |
       | - operational_groups.json (opt)  |   |                               |
        | - generation_config.yaml         |   +---------------+---------------+
        +---------------------+------------+                   |
                              |                                | writes
                              | reads for preview              v
                              v                 +-------------------------------+
                 +---------------------------+  | Generated Java Repository      |
                 | Target Preview API        |  | - parent + child pom.xml       |
                 | GET .../target-preview    |  | - shared-module, util/main or  |
                 | returns UI contract JSON  |  |   consolidated {PROGRAM}-module|
                 +---------------------------+  | - src/main/java, src/test/java |
                                                | - compilation.log, test report  |
                                                +-------------------------------+
```

---

## 2) Layered architecture map

```text
LAYER 1: Presentation
  - Frontend dashboard (job control + preview + conversion actions)

LAYER 2: Analysis API + orchestration (:8000)
  - FastAPI routers
  - batch_orchestrator + wave planner
  - target_preview_builder (deterministic middle layer)

LAYER 3: Conversion API + generation orchestration (:8001)
  - FastAPI endpoints
  - WavePlanConsumer / runner
  - Conversion pipeline (Gate A..E, architecture lint)

LAYER 4: Shared artifacts and contracts (filesystem)
  - IR.json + per-program summaries
  - enriched_manifest.json / unified_architecture.json
  - target_preview.json (+ `javaScaffoldDryRun` inside preview JSON)
  - consolidation_rules.json (Stage 6.8) / shared_util_candidates.json (Stage 6.9)
  - wave_plan.json / generation_config.yaml

LAYER 5: Generated runtime deliverable
  - Java 17 + Spring Boot project
  - Maven multi-module topology
  - compile/test reports
```

---

## 3) Analysis Engine internal flow (upstream producer)

```text
POST start analysis
        |
        v
Parse COBOL + metadata ingestion
        |
        v
IR build + enrichment + dependency graph
        |
        v
Unified artifacts (analysis/unified/*)
        |
        +--> Stage 6.x target_preview_builder
        |        |
        |        +--> target_preview.json  (UI-ready, read-only projection)
        |              + javaScaffoldDryRun (planned Java FQNs + collision report)
        |
        +--> Stage 6.7 repo_summary.json (background, optional LLM)
        |
        +--> [same background thread, after 6.7 attempt]
               Stage 6.8 consolidation_rules.json (cross-program PIC / 88 patterns)
               Stage 6.9 shared_util_candidates.json (duplicate procedure logic fingerprints)
```

Key outputs consumed later by conversion:

- `analysis/analysis/batch_<PROGRAM>/IR.json`
- `analysis/unified/enriched_manifest.json`
- `analysis/unified/unified_architecture.json`
- `analysis/unified/consolidation_rules.json` (optional; Stage 6.8 — merged into IR `semantic_tags` in conversion)
- `analysis/unified/shared_util_candidates.json` (optional; Stage 6.9 — advisory; logged in conversion)
- `wave_plan.json`
- `generation_config.yaml`

---

## 4) Preview architecture middle layer (between analysis and convert)

```text
Unified analysis artifacts
        |
        v
target_preview_builder
        |
        +--> target_preview.json
                - projected endpoints
                - batch visibility (non-online/disabled from HTTP)
                - folderStructure
                - not_projected (transparency rows)
                - warnings
        |
        v
GET /api/v1/cobol/{project_id}/target-preview
        |
        +--> { success, target_preview } or 404
```

Purpose:

- Gives "to-be architecture" visibility before conversion
- Does not generate Java code
- Does not mutate COBOL source

### 4.1 Delivery Preview overlay (wave-level, planning UI)

In addition to global `target_preview.json`, the wave plan now carries per-wave delivery context:

```text
wave_plan.json
   |
   +--> waves[i].delivery_preview
           - jcl_bundles[]
           - cics_bundles[]
           - dependency_graph:
               nodes[]
               edges[]
               incoming_from_other_waves[]
               outgoing_to_other_waves[]
```

Use this for wave screen explainability (what JCL/CICS units are in each wave and how wave-local dependencies connect), not as a replacement for architectural route/folder projection.

---

## 5) Conversion Engine internal flow (downstream consumer)

```text
POST /convert or /convert-all (:8001)
          |
          v
load + validate artifact contract
  (IR, manifest, wave plan, config)
          |
          v
IR enrichment: semantic_tags (incl. consolidation_rules.json if present)
          |
          v
Planning phase (optional): LLM Markdown + JSON intent under output_dir/planning/
          |
          v
Gate A: deterministic templates/scaffolding
          |
          v
Gate B: LLM logic generation per paragraph
  - system + user prompt messages
  - retry/validation/sanitizers
          |
          v
Gate C: type consistency repairs
          |
          v
Gate D: semantic healing + compile stabilization
          |
          v
Gate E: optional test generation + mvn test
          |
          v
Architecture lint + strict policy
          |
          +--> success => generated repo + reports
          +--> fail    => structured error/status
```

---

## 6) Cross-engine contract and ownership

```text
Analysis Engine owns (producer truth):
  - COBOL parsing, IR extraction, dependency graph
  - unified manifests and wave planning metadata
  - target preview projection artifact

Conversion Engine owns (consumer/execution truth):
  - module topology realization for generation run
  - Java code generation, compile/test healing loops
  - final buildability status and quality gates
```

Integration principle:

- Analysis artifacts are the handoff contract.
- Conversion executes within that contract and reports generation quality.
- Preview is independent read-only visibility, not generation.

---

## 7) Full runtime sequence (user journey)

```text
User/Frontend             Analysis :8000                Conversion :8001            Artifact Store
     |                          |                             |                           |
     |-- start analysis ------->|                             |                           |
     |                          |-- parse/IR/unified -------->| (none)                    |
     |                          |-- write target_preview.json --------------------------->|
     |                          |                             |                           |
     |-- GET target-preview --->|-- read target_preview.json --------------------------->|
     |<-- preview JSON ---------|                             |                           |
     |                          |                             |                           |
     |-- trigger conversion ---->| (optional proxy/orchestration) ----->|                |
     |                          |                             |-- read IR/manifest/waves->|
     |                          |                             |-- run Gate A..E           |
     |                          |                             |-- write Java repo/logs -->|
     |<-- conversion status/result (direct or proxied) ------|                           |
```

---

## 8) Runtime startup references

Analysis Engine:

```bash
pip install -r Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/requirements.txt
python Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/main.py
```

Conversion Engine:

```bash
pip install -r code-converter-cobol-java/backend_conversion_engine/requirements.txt
cd code-converter-cobol-java/backend_conversion_engine
uvicorn api.app:app --reload --port 8001
```

---

## 9) Related detailed docs

- [Analysis Engine HLD](./analysis-engine-hld.md)
- [Conversion Engine HLD](./conversion-engine-hld.md)
- [Target Architecture Preview Middle Layer Strategy](./target-architecture-preview-middle-layer-strategy.md)
- [Wave planning vs direct dependency graph](./wave-planning-vs-direct-graph.md)
- [Operational grouping (JCL/CICS) and wave plan strategy](./operational-grouping-wave-plan-strategy.md)

