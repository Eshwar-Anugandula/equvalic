# Single-Repo Output: Implementation Strategy

## 1. Requirements

| Scenario | Requirement |
|----------|--------------|
| **Convert single wave** (e.g. wave 1 with 10 files) | One repo containing all 10 programs |
| **Convert all waves** | One repo containing all programs from all waves |

**Current:** Each COBOL program gets its own Maven project:
```
output/{project}/{run_id}/batch/
├── wave_1/
│   ├── DATECALC/     ← full project (shared, util, main)
│   └── BALQUERY/     ← full project
├── wave_2/
│   ├── DATEDAYS/     ← full project
│   └── ...
└── wave_3/
    └── MAINPROG/     ← full project (cannot compile — lacks BALQUERY)
```

**Target:** One repository for all converted programs:
```
output/{project}/{run_id}/repo/
├── pom.xml                    ← parent
├── shared-module/             ← common (exceptions, CobolMath, shared DTOs)
├── datecalc-module/           ← DATECALC (util + main combined)
├── balquery-module/           ← BALQUERY
├── datedays-module/           ← DATEDAYS (depends on datecalc-module)
└── mainprog-module/            ← MAINPROG (depends on balquery-module)
```

---

## 2. Design Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Output layout | Single repo root, no `wave_N/` subdirs | Simplifies structure; waves only affect generation order |
| Module layout | One module per program (e.g. `datecalc-module`) | One program = one Maven module; callers depend on callee modules |
| Shared content | Single `shared-module` | Exceptions, CobolMath, common DTOs written once |
| Per-program content | Program module = util + main combined | Keeps existing generator output structure inside each program module |
| API scope | "Convert All Waves" only | Single-wave flow can remain per-program for now (or follow same model later) |

---

## 3. Implementation Phases

### Phase 1: Output Structure (WavePlanConsumer)

**File:** `code-converter-cobol-java/backend_conversion_engine/core/wave_plan_consumer.py`

**Changes:**
1. Add `consolidated_output: bool = True` to `WavePlanConsumer.__init__` (default True for convert-all).
2. In `convert_all_waves()`:
   - Set `output_root = self.output_base_dir` (no `wave_N` subdir).
   - Create `output_root` once at start.
3. In `convert_wave()`:
   - If `consolidated_output` and called from `convert_all_waves`:
     - Use `output_root` as `wave_output` (all waves write to same root).
   - Else (single-wave or legacy):
     - Keep `wave_output = output_base_dir / wave_id`.
4. In `_convert_program_with_retry()`:
   - If `consolidated_output`:
     - Use `output_root / f"{program_name}-module"` instead of `wave_output / program_name`.
   - Else: keep `wave_output / program_name`.

**Result:** All programs land under one root; each in `{PROGRAM}-module/`.

---

### Phase 2: Consolidated Architecture

**Problem:** ConversionEngine expects per-program layout (shared-module, util-module, main-module). We need a consolidated layout for multi-program.

**Approach:** Build a **consolidated architecture** when `consolidated_output` is used:

1. **Before first wave:** Build `ConsolidatedArchitecture` from wave plan:
   - `shared-module` (always)
   - For each program: `{program}-module` (e.g. `datecalc-module`, `balquery-module`)
   - Dependencies: `datedays-module` → `datecalc-module`; `mainprog-module` → `balquery-module` (from `called_programs` in manifest/IR)

2. **Inject into ConversionEngine:** Either:
   - **Option A:** Pass consolidated architecture to ConversionEngine via new param `architecture_override`.
   - **Option B:** Have WavePlanConsumer write `unified_architecture_consolidated.json` to artifacts before conversion; ManifestLoader picks it up when `consolidated_output` is set.

Recommend **Option A** for clarity and testability.

---

### Phase 3: ConversionEngine Changes

**File:** `code-converter-cobol-java/backend_conversion_engine/core/generator.py`

**Changes:**
1. Add `output_mode: Literal["per_program", "consolidated"] = "per_program"` to `ConversionEngine.__init__`.
2. When `output_mode == "consolidated"`:
   - Accept `consolidated_architecture: dict` (built by WavePlanConsumer).
   - Use it for Phase 1 (Maven structure) instead of `load_unified_architecture()`.
3. **Phase 1 (Maven structure):**
   - In consolidated mode, generate parent POM with modules: `[shared-module, datecalc-module, balquery-module, ...]`.
   - Each program module POM depends on `shared-module` and on its `called_programs` modules (e.g. `datedays-module` depends on `datecalc-module`).

4. **FileWriter paths:** The generator uses `module='shared-module'`, `module='util-module'`, `module='main-module'` throughout. For consolidated:
   - `shared-module` → unchanged (writes to `shared-module/`).
   - Per-program output: map `util-module` and `main-module` to `{program}-module` for that program’s artifacts.
   - So for DATECALC: `util-module` → `datecalc-module`, `main-module` → `datecalc-module` (both under `datecalc-module/`).

5. **Incremental writes:** In consolidated mode, ConversionEngine is invoked **once per program** (as today), but:
   - First invocation (wave 1, first program): Create parent POM, `shared-module`, and first program module.
   - Later invocations: Append to existing repo — create only the new program’s module; do not overwrite parent POM or shared-module.

**Critical:** ConversionEngine must support **append mode** for consolidated output:
- Check if `output_dir` already contains `pom.xml` and `shared-module/`.
- If yes: skip Phase 1 (parent + shared-module), or only add new program module to parent.
- Phase 2 (exceptions, CobolMath): skip if `shared-module` already has them (idempotent).
- Phase 3–7: Generate only the current program’s content into `{program}-module/`.

---

### Phase 4: PomGenerator Updates

**File:** `code-converter-cobol-java/backend_conversion_engine/generators/pom_generator.py`

**Changes:**
1. Support dynamic module list from consolidated architecture.
2. For program modules (e.g. `datecalc-module`):
   - Dependencies: `shared-module` + any callee modules (from `called_programs`).
3. Parent POM: list all modules (shared + all program modules).

**New method:** `append_module_to_parent(parent_pom_path, new_module_name)` for append mode — or regenerate parent POM each time with full module list (simpler; requires WavePlanConsumer to pass the full list).

---

### Phase 5: WavePlanConsumer — Orchestration

**Flow for convert_all_waves (consolidated):**
1. Load wave plan.
2. Build `consolidated_architecture` (shared + all program modules + deps).
3. Create `output_root` once.
4. For each wave (in order):
   - For each program in wave:
     - Call `run_conversion(..., output_dir=output_root, program_name=name, output_mode="consolidated", consolidated_architecture=...)`
5. ConversionEngine:
   - First program: creates parent + shared + first program module.
   - Subsequent: append program module, update parent POM modules list.

**Concurrency:** Within a wave, programs run in parallel. In consolidated mode, multiple programs can write to the same repo. Use file locking or serialize per-repo writes:
- **Option A:** Serialize all conversions (simplest, slower).
- **Option B:** Lock at repo level; only one program writes at a time (parallel across waves, serial within repo).
- **Option C:** First create all module directories and POMs empty, then let parallel workers fill in Java (complex).

Recommend **Option A** for first implementation: run convert_all_waves **sequentially per program** (no parallelism within convert-all when consolidated). Simpler and correct. Parallelism can be added later with proper locking.

---

### Phase 6: File Path Mapping

**Current generator writes:**
- `shared-module/src/main/java/...` (exceptions, DTOs, entities, etc.)
- `util-module/src/main/java/...` (Service classes)
- `main-module/src/main/java/...` (MainApplication, runners)

**Consolidated mapping:**
- `shared-module` → unchanged.
- For program X: `util-module` → `{X}-module`, `main-module` → `{X}-module`.

**Implementation:** ConversionEngine maintains `current_program: str` when scoped. In consolidated mode, `FileWriter` maps:
- `util-module` → `{current_program}-module`
- `main-module` → `{current_program}-module`

---

## 4. API Changes

| Layer | Change |
|-------|--------|
| `POST /batch/wave/convert-all` | Add optional `consolidated_output: bool = True`. Pass to WavePlanConsumer. |
| `WavePlanConsumer` | `consolidated_output` param; single output root; sequential or locked execution. |
| `run_conversion()` | Add `output_mode`, `consolidated_architecture`, `append_to_existing`. |
| `ConversionEngine` | Support consolidated mode + append semantics. |
| `PomGenerator` | Support program modules and cross-program dependencies. |

---

## 5. Risks and Mitigations

| Risk | Mitigation |
|------|------------|
| Overwriting shared-module | Idempotent generation; skip if file exists and content matches, or only write on first program. |
| Parent POM races | Serialize writes when consolidated; or use file lock on `pom.xml`. |
| Package collisions | Each program module has its own package (e.g. `com.company.util.service.DatecalcService`); program modules are separate. |
| ConsistencyAgent | Currently scans `wave_output` (wave_N dir). Update to scan `output_root` in consolidated mode. |
| Compilation order | Maven reactor handles module build order from POM dependencies. |

---

## 6. Testing Plan

1. **Unit:** PomGenerator with consolidated architecture (multi-module, cross-deps).
2. **Integration:** Run convert-all on test1 (DATECALC, DATEDAYS); assert one repo, two modules, DATEDAYS depends on DATECALC.
3. **Integration:** Run convert-all on test2 (BALQUERY, MAINPROG); assert MAINPROG compiles (has BALQUERY on classpath).
4. **Regression:** Single-wave convert (wave_1) with `consolidated_output=False` still produces per-program repos.

---

## 7. Rollout

1. Implement Phase 1 + 2 (output structure, architecture).
2. Implement Phase 3 + 4 (ConversionEngine, PomGenerator) with append logic.
3. Implement Phase 5 (orchestration, sequential first).
4. Add API flag; default True for convert-all.
5. Validate with test1, test2, test3.
6. Document in README and update WAVE_PLANNING_CRITICAL_ANALYSIS.md.

---

## 8. Effort Estimate

| Phase | Effort |
|-------|--------|
| Phase 1 (WavePlanConsumer output) | 0.5 day |
| Phase 2 (Consolidated architecture) | 1 day |
| Phase 3 (ConversionEngine) | 2 days |
| Phase 4 (PomGenerator) | 0.5 day |
| Phase 5 (Orchestration) | 1 day |
| Phase 6 (Path mapping) | 0.5 day |
| Testing + docs | 1 day |
| **Total** | **~6–7 days** |
