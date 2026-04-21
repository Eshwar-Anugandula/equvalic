# Analysis Engine Output → Conversion Engine Mapping

**Date:** March 13, 2026  
**Analysis engine:** Upgraded to handle CICS, BMS, and JCL in addition to COBOL.  
**Reference artifacts:** `/Users/raghav/Downloads/code_wiki_artifacts_01bf14b7-bb8b-4877-897e-ca6bba6696ac`

This document describes the **latest analysis engine output layout** and how it maps to the **conversion engine** (what is consumed today vs what is new and how to use it).

---

## 1. Analysis Engine Output Layout (Current)

```
artifacts_root/
├── conversion_status.json          # Conversion run status
├── project_dna.json                # Project metrics, batch/cics breakdown, dependency graph, file types (cbl, jcl, bms, csd, sql, cpy)
├── classification_report.json      # Programs by execution_environment (Batch), data_access (DB2), role, etc.
├── repo_summary.json               # (sometimes in unified/) Repo summary, program_count, programs_by_category
│
├── unified/
│   ├── enriched_manifest.json     # Classes (DOMAIN/entity), records, fields, package/module mapping
│   ├── unified_architecture.json   # Target architecture (modules, packages)
│   ├── generation_manifest.json   # Generation instructions (classes list, etc.)
│   ├── variable_registry.json      # Variable type registry
│   ├── cics_resources.json         # ★ CICS: transactions, programs, mapsets, files (VSAM)
│   ├── bms_maps.json               # ★ BMS: mapsets, maps, fields per map
│   ├── batch_schedule.json         # ★ JCL/Batch: sequence of programs, steps, source
│   ├── db2_ddl.json                # ★ DB2: tables, columns (name, type, nullable)
│   ├── target_preview.json         # ★ To-be routes, folder layout, javaScaffoldDryRun (Analysis API / dashboard). `meta.layout_contract` marks preview as **advisory**; canonical layout is **`resolved_layout.json`** from the conversion engine (same module-entry schema, contract v1). |
│   ├── consolidation_rules.json    # ★ Stage 6.8: cross-program PIC/88 stats → semantic_tag_overrides (Conversion Engine)
│   ├── shared_util_candidates.json # ★ Stage 6.9: duplicate procedure logic clusters (advisory)
│   └── repo_summary.json           # Repo summary (if not at root; Stage 6.7 bg)
│
└── analysis/
    ├── project_dependency_graph.json   # Cross-program dependency graph
    │
    └── batch_<program_name>/          # One folder per program (batch_ prefix)
        ├── ir/
        │   └── IR.json                 # COBOL IR (paragraphs, control flow, data model refs)
        ├── jcl_metadata.json           # ★ JCL: job name, steps, programs_called, datasets, SYSOUT DDs
        ├── summary/
        │   ├── <PROG>_program_summary.json
        │   ├── blueprint.json
        │   └── dependency_graph.json
        ├── ast/                        # AST artifacts (optional)
        └── preprocessed/               # Preprocessed source (optional)
```

**★ = New or extended for CICS / BMS / JCL.**

---

## 2. Artifact Schemas (Summary)

### 2.1 `unified/cics_resources.json`

| Field       | Description |
|------------|-------------|
| `transactions` | List of CICS transactions: `name`, `program`, `profile`, `description`, `group`, `status` |
| `programs`    | List of CICS programs: `name`, `language`, `datalocation`, `execkey`, `resident`, `group` |
| `mapsets`     | List of mapset names (e.g. `["INQSET"]`) |
| `files`       | List of CICS files (VSAM): `name`, `dsname`, `group`, `add`/`browse`/`delete`/`read`/`update` |

Use in conversion engine: CICS transaction → program mapping; file resource names for repository/stub generation; mapset names for BMS linkage.

### 2.2 `unified/bms_maps.json`

| Field   | Description |
|--------|-------------|
| `mapsets` | List of `{ mapset, source_file, maps: [ { name, fields: [...] } ] }` |

Use in conversion engine: Map names and field names for DTO/screen models; mapping BMS fields to Java DTOs or REST request/response bodies.

### 2.3 `unified/batch_schedule.json`

| Field    | Description |
|---------|-------------|
| `sequence` | Ordered list of program names (batch flow). |
| `source`   | Source identifier (e.g. `"PRCSEQ"`). |
| `source_file` | e.g. `"PRCSEQ.cpy"`. |
| `steps`   | Optional step details. |

Use in conversion engine: Drive Spring Batch job ordering and step flow.

### 2.4 `unified/db2_ddl.json`

| Field   | Description |
|--------|-------------|
| `tables` | List of `{ name, source_file, columns: [ { name, type, nullable } ] }` |

Use in conversion engine: JPA entity generation; type mapping; optional DDL export.

### 2.5 `analysis/batch_<program>/jcl_metadata.json`

| Field            | Description |
|------------------|-------------|
| `jcl_name`       | JCL member name. |
| `job_name`       | JOB card name. |
| `job_class`, `msg_class`, `notify`, `job_description` | Job card fields. |
| `programs_called`| Steps: `step`, `program`, `order`. |
| `datasets`       | DD names and datasets, disposition. |
| `procedures`     | Optional procedure refs. |
| `step_count`, `dataset_count` | Counts. |
| `sysout_dds`     | SYSOUT DD names and classes. |

Use in conversion engine: Spring Batch step names, reader/writer resource names, and job structure.

### 2.6 `classification_report.json`

- `total_programs`, `total_jcl_files`
- `classification_summary`: `execution_environment` (Batch), `data_access` (DB2), `functional_role`, `programming_model`, `hybrid` (e.g. Batch-DB2)
- `programs_by_type`, `programs_by_environment`, `programs_by_data_access`, `programs_by_role`

Use in conversion engine: Choose generator path (batch vs CICS vs DB2-heavy); prioritization.

### 2.7 `project_dna.json`

- `hero_metrics`: `total_programs`, `program_breakdown` (batch/cics/mixed), `total_loc`, `complexity_score`, `migration_effort_months`
- `system_anatomy`: `file_breakdown` (cbl, jcl, bms, csd, sql, cpy, etc.), `program_breakdown`, `data_access_patterns`
- `dependency_graph`: nodes (copybooks, programs) with `java_binding`, consumers, etc.

Use in conversion engine: High-level strategy; dependency order; which programs are CICS vs batch.

### 2.8 Cross-program unified artifacts (Stage 6.7–6.9)

| File | Produced by | Conversion Engine |
|------|-------------|-------------------|
| `unified/target_preview.json` | `build_target_preview` (orchestrator after repo work) | Primarily **Analysis** `GET .../target-preview` and dashboards; embeds **`javaScaffoldDryRun`** (planned Java FQNs / collisions). |
| `unified/consolidation_rules.json` | `consolidation_agent` (Stage **6.8**) | **`ManifestLoader.load_consolidation_rules()`** → IR merge via `apply_consolidation_rules_to_ir`. |
| `unified/shared_util_candidates.json` | `duplicate_logic_agent` (Stage **6.9**) | **`ManifestLoader.load_shared_util_candidates()`** → logged (advisory). |

---

## 3. What the Conversion Engine Uses Today

| Artifact | Loaded by | Used for |
|----------|-----------|----------|
| `unified/enriched_manifest.json` | `ManifestLoader.load_enriched_manifest()` | Classes, entities, records, fields, package/module (generators, repos, services) |
| `unified/unified_architecture.json` | `ManifestLoader.load_unified_architecture()` | Modules, packages (POM, file layout) |
| `analysis/batch_<name>/ir/IR.json` | `ManifestLoader.load_ir_files()` | Paragraphs, control flow, data model (service generation, two-phase, reviewer). Now includes type resolution fields (v2.0): `java_type`, `resolution_source`, `resolution_confidence`, `redefines_target`, `redefines_interpretations`, `occurs_max`, `occurs_depending_on` — consumed by EVR trust-but-verify |
| `analysis/{batch\|online}_<name>/ast/*_ast.json` | `ManifestLoader.load_ast_files()` | AST JSON per program. Loaded during ConversionEngine init into `self.ast_files`. Supports both `batch_` and `online_` prefixes. Orphan detection via `ir_keys` parameter. (v2.0) |
| `analysis/batch_<name>/summary/*_program_summary.json` | `ManifestLoader.load_program_summaries()` | Business logic summary, purpose (service generator, prompts) |
| `analysis/project_dependency_graph.json` | `ManifestLoader.load_project_dependency_graph()` | Optional; not currently used in main generator flow |
| `unified/consolidation_rules.json` | `ManifestLoader.load_consolidation_rules()` | Optional; Stage 6.8 — merges `semantic_tag_overrides` into program IR after load |
| `unified/shared_util_candidates.json` | `ManifestLoader.load_shared_util_candidates()` | Optional; Stage 6.9 — duplicate-logic clusters (logging / future Util extraction) |

**Not loaded by conversion today:** `generation_manifest`, `variable_registry`, `cics_resources`, `bms_maps`, `batch_schedule`, `db2_ddl`, `jcl_metadata`, `classification_report`, `project_dna`, `repo_summary`, `conversion_status`, **`target_preview.json`** (Analysis API / preview; not required for codegen).

### 3.1 Type Resolution Consumption (v2.0)

The Conversion Engine's Enhanced Variable Registry (EVR) uses a trust-but-verify pattern for the pre-resolved type fields in IR.json:

| Confidence | EVR Behavior |
|------------|-------------|
| `≥ 0.8` | Trust `java_type` directly (no re-derivation) |
| `< 0.8` | Re-derive from PIC clause using EVR's own mapping |
| `== 0.0` | `byte[]` fallback (circuit breaker for circular REDEFINES) |

The `ir_schema_version` field on each IR.json is validated by `ManifestLoader._validate_ir_version()` against `MIN_SUPPORTED_VERSION`. Version mismatch raises `IRVersionError`.

---

## 4. Compatibility: Will This Artifact Set Work?

- **Yes.** The layout under `unified/` and `analysis/batch_<program>/` matches what the conversion engine expects:
  - `unified/enriched_manifest.json` and `unified/unified_architecture.json` are present.
  - IR files live at `analysis/batch_<program>/ir/IR.json`.
  - Summaries live at `analysis/batch_<program>/summary/<PROG>_program_summary.json` (loader uses `*_program_summary.json`).

So the **current conversion engine can run on this analysis output** for the existing COBOL→Java path. The **new CICS/BMS/JCL artifacts** are additive and not required for that path until you implement the extensions below.

---

## 5. Recommended Extensions (Conversion Engine)

To use CICS, BMS, and JCL in the conversion engine:

### 5.1 Load new artifacts in `ManifestLoader`

- Add optional loaders (no failure if file missing):
  - `load_cics_resources()` → `unified/cics_resources.json`
  - `load_bms_maps()` → `unified/bms_maps.json`
  - `load_batch_schedule()` → `unified/batch_schedule.json`
  - `load_db2_ddl()` → `unified/db2_ddl.json`
  - `load_classification_report()` → `classification_report.json`
  - `load_project_dna()` → `project_dna.json`
- For JCL per program: in `load_ir_files()` or a separate `load_jcl_metadata()`, optionally load `analysis/batch_<name>/jcl_metadata.json` and attach to the same program key (e.g. `ir_files[program_name]["jcl_metadata"]` or a parallel `jcl_metadata[program_name]`).

### 5.2 CICS

- Use `cics_resources.json` to:
  - Generate CICS transaction → program mapping (config or code).
  - Generate stubs or REST entry points for transactions (e.g. transaction `PINQ` → program `INQONLN`).
  - Emit file resource definitions (VSAM names) for repository or file-service stubs.
- Use `programs` + `transactions` to decide which programs are CICS and route them through a CICS-aware generator or stub layer.

### 5.3 BMS

- Use `bms_maps.json` to:
  - Generate DTOs or POJOs per map (map name → class, fields → properties).
  - Map BMS fields to request/response models for REST or to context fields where the COBOL program receives BMS data.
- Optionally generate a small “map registry” or constants for map/field names used in service logic.

### 5.4 JCL / Batch

- Use `batch_schedule.json` to:
  - Define Spring Batch job flow (step order from `sequence`).
- Use per-program `jcl_metadata.json` to:
  - Name steps (e.g. `STEP1` → program `PORTTEST`).
  - Identify datasets (DD names and dispositions) for reader/writer configuration or placeholders.
  - Pass step/dataset metadata into a batch config generator or template.

### 5.5 DB2

- Use `db2_ddl.json` to:
  - Generate or refine JPA entities (tables → entities, columns → fields with types).
  - Align with existing SQL/DB2 handling in the conversion engine (e.g. `db2_ddl` as another input to entity/repository generation).

### 5.6 Classification and project_dna

- Use `classification_report.json` and `project_dna.json` to:
  - Select generator path (e.g. batch vs CICS, DB2-heavy vs file-heavy).
  - Order conversion by dependency or risk (e.g. `project_dna.dependency_graph`).
  - Report progress and effort (e.g. `migration_effort_months`, program counts).

---

## 6. Summary

| Category | Artifacts | Conversion engine status |
|----------|-----------|---------------------------|
| **Existing** | `enriched_manifest`, `unified_architecture`, `ir/IR.json`, `*_program_summary.json` | ✅ Loaded and used today; compatible with this analysis output. |
| **IR Type Resolution (v2.0)** | `ir/IR.json` fields: `java_type`, `resolution_confidence`, `redefines_target`, `occurs_max`, etc. | ✅ Loaded via `load_ir_files()`; consumed by EVR trust-but-verify pattern. |
| **AST Files (v2.0)** | `analysis/{batch\|online}_<name>/ast/*_ast.json` | ✅ Loaded via `ManifestLoader.load_ast_files()`; stored in `ConversionEngine.ast_files`. |
| **IR Schema Version (v2.0)** | `ir_schema_version` field on IR.json | ✅ Validated by `ManifestLoader._validate_ir_version()` against `MIN_SUPPORTED_VERSION`. |
| **New CICS** | `unified/cics_resources.json` | ⏳ Not loaded; add loader and use for transaction/program/file stubs and CICS-aware generation. |
| **New BMS** | `unified/bms_maps.json` | ⏳ Not loaded; add loader and use for map DTOs and field mapping. |
| **New JCL/Batch** | `unified/batch_schedule.json`, `analysis/batch_<name>/jcl_metadata.json` | ⏳ Not loaded; add loader and use for Spring Batch job/step/dataset structure. |
| **New DB2** | `unified/db2_ddl.json` | ⏳ Not loaded; add loader and use for JPA entities / type alignment. |
| **Metadata** | `classification_report.json`, `project_dna.json`, `repo_summary.json` | ⏳ Optional; use for strategy, ordering, and reporting. |

The current conversion engine **can run on your latest analysis output** as-is for the existing COBOL→Java pipeline. To fully use CICS, BMS, and JCL, add the loaders and generator extensions above and drive CICS/BMS/JCL generation from the new artifacts.

---

## 7. Changelog

### v2.0 (March 13, 2026)

- Updated §3 — added AST files loaded by `ManifestLoader.load_ast_files()` (both `batch_` and `online_` prefixes)
- Updated §3 — added type resolution fields on IR.json consumed by EVR trust-but-verify
- Added §3.1 — Type Resolution Consumption details (confidence thresholds, ir_schema_version validation)
- Updated §6 — added IR Type Resolution, AST Files, and IR Schema Version rows to summary table

### v1.0 (February 25, 2026)

- Initial release

---

*Document version: 2.0 — March 13, 2026*
