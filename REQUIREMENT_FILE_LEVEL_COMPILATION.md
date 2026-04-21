# Requirement: Dependency-Ordered File-Level Compilation with Targeted Healing

## 1. Problem Statement

The current conversion engine (`generator.py` → `_run_maven_compile_with_healing`) runs
`mvn compile` at the **repo level** after each program is generated. When compilation fails:

- The `compilation.log` contains errors from **all** Java files mixed together
- The healing module (`PostCompilationHealingModule`) receives the entire error dump
  and cannot reliably attribute errors to specific generated files
- Phantom errors appear: "cannot find symbol: class AccountDTO" in `CUSTMAST.java`
  because `AccountDTO.java` hasn't been compiled yet — these are **dependency ordering
  issues**, not real errors, but the healing engine treats them as real and may
  introduce regressions trying to "fix" them
- The circuit breaker trips after 3 consecutive no-improvement iterations, but many
  of those iterations were wasted on phantom errors
- No per-program compilation status is tracked — the wave plan only records
  `maven_compile_ok` as a single boolean per wave

## 2. Proposed Solution: Two-Phase Dependency-Ordered Compilation

### Phase 1 — File-Level Compilation (Bottom-Up, Per-Program)

Compile individual Java files in **dependency graph order** (leaf nodes first,
callers last). The wave plan already provides this ordering — waves are computed
via Tarjan's SCC + BFS layering, with leaf programs in wave 1 and callers in
later waves.

**Compilation order:**
```
Wave 1 (leaf programs, no dependencies)
  └─ Compile PROGA.java → errors are 100% real → heal → recompile
  └─ Compile PROGB.java → errors are 100% real → heal → recompile

Wave 2 (depends on wave 1)
  └─ Compile PROGC.java (calls PROGA) → PROGA.class already on classpath
     → errors are 100% real → heal → recompile

Wave 3 (depends on wave 1 + 2)
  └─ Compile PROGD.java (calls PROGB, PROGC) → both .class files available
     → errors are 100% real → heal → recompile
```

**Key insight:** By compiling in wave order (bottom-up), every callee is already
compiled before its caller. This eliminates phantom "cannot find symbol" errors
caused by dependency ordering. Every error the healing engine sees is a **real**
error that it can actually fix.

**Mechanism:**
- Use `javac` directly (not Maven) for per-file compilation
- Build the classpath incrementally: start with Maven dependencies (from `pom.xml`),
  add each successfully compiled `.class` file as it's produced
- For each file: `javac -cp <accumulated_classpath> -d target/classes <file>.java`
- Capture per-file errors into `{program_name}_compilation.log`
- Feed per-file errors to the healing module for targeted fixes
- Retry loop per file (max N attempts) with the same circuit breaker logic

### Phase 2 — Repo-Level Maven Compilation (Integration Validation)

After all files pass Phase 1, run `mvn compile` on the full project to catch:
- Cross-file type contract mismatches (e.g., method signature changed during healing)
- Spring/framework wiring issues
- Annotation processing errors
- Circular dependency issues between packages
- Resource/configuration problems

Phase 2 errors require a **different healing strategy** — they are integration
errors, not single-file errors. The healing engine should receive the full
context of both files involved in the mismatch.

## 3. Detailed Design

### 3.1 New Component: `FileCompiler`

```
Location: code-converter-cobol-java/backend_conversion_engine/core/file_compiler.py
```

Responsibilities:
- Accept a single `.java` file path + classpath
- Run `javac` with the accumulated classpath
- Parse `javac` output into structured error objects (file, line, column, message, error_type)
- Return per-file compilation result: `{success, errors[], warnings[]}`

### 3.2 New Component: `DependencyOrderedCompilationManager`

```
Location: code-converter-cobol-java/backend_conversion_engine/core/compilation_manager.py
```

Responsibilities:
- Read the wave plan to determine compilation order
- For each wave (bottom-up):
  - For each program in the wave:
    - Locate the generated `.java` file(s) for that program
    - Compile with `FileCompiler` using accumulated classpath
    - On failure: invoke `PostCompilationHealingModule` with **per-file** errors
    - On success: add `.class` to classpath for subsequent compilations
    - Track per-program compilation status
- After all files pass: run Phase 2 (`mvn compile`) for integration validation
- Report per-program and overall compilation results

### 3.3 Modified: `PostCompilationHealingModule`

Changes needed:
- Accept a **single file path** + its specific errors (not the whole compilation.log)
- Scope healing actions to that one file
- Return file-specific healing result
- New method signature:

```python
def heal_file_errors(
    self,
    file_path: Path,
    errors: List[CompilationError],
    classpath: List[Path],
    reviewer_feedback: Optional[Dict] = None,
) -> HealingResult:
```

### 3.4 Modified: `ConversionEngine._run_maven_compile_with_healing`

Replace the current implementation with:

```python
def _run_compilation_pipeline(self, compilation_cfg: Dict[str, Any]):
    """Two-phase compilation: file-level (bottom-up) then repo-level."""

    manager = DependencyOrderedCompilationManager(
        wave_plan=self._wave_plan,
        output_dir=self.writer.output_dir,
        healing_module=self.healing_module,
        config=compilation_cfg,
    )

    # Phase 1: File-level, dependency-ordered
    phase1_result = manager.compile_all_files()

    if not phase1_result.all_passed:
        self._last_mvn_compile_success = False
        return

    # Phase 2: Repo-level integration validation
    phase2_result = self._run_maven_integration_compile()
    self._last_mvn_compile_success = phase2_result.success
```

### 3.5 Modified: Wave Plan Status Tracking

Add per-program compilation status to `wave_plan.json`:

```json
{
  "conversion_statuses": {
    "PROGA": {
      "status": "CONVERTED",
      "compilation_status": "PASS",
      "compilation_errors": 0,
      "healing_attempts": 2,
      "phase1_pass": true,
      "phase2_pass": true
    },
    "PROGB": {
      "status": "CONVERTED",
      "compilation_status": "FAIL",
      "compilation_errors": 3,
      "healing_attempts": 5,
      "phase1_pass": false,
      "phase2_pass": null,
      "errors": [
        {"file": "PROGB.java", "line": 42, "message": "incompatible types..."}
      ]
    }
  }
}
```

### 3.6 Classpath Accumulation Strategy

```
Base classpath (constant):
  └─ Maven dependencies resolved from pom.xml (via mvn dependency:build-classpath)
  └─ Shared framework classes (Spring Boot, JDBC, etc.)

Accumulated classpath (grows as files compile):
  └─ target/classes/ (where javac -d writes .class files)
  └─ Each successful compilation adds to this automatically
```

Since `javac -d target/classes/` writes all `.class` files to the same directory,
and subsequent `javac` calls include `target/classes/` on the classpath, the
accumulation happens naturally. No manual classpath management needed per file.

## 4. Compilation Order Algorithm

```
Input:  wave_plan.json (already dependency-ordered)
Output: ordered list of (program_name, java_file_paths[])

1. Read waves from wave_plan.json (already sorted: wave_1, wave_2, ...)
2. For each wave (ascending order = leaf nodes first):
   a. For each program in the wave:
      i.  Skip if execution_env in {UTILITY, JCL, COPYBOOK, SQL_REFERENCE}
      ii. Locate generated .java files for this program
      iii. Add to compilation queue
3. Return ordered queue
```

Within a single wave, programs are independent (no intra-wave dependencies),
so they can be compiled in any order or even in parallel.

## 5. Healing Loop (Per-File)

```
For each file in compilation order:
  attempt = 0
  while attempt < max_attempts:
    result = javac(file, classpath)
    if result.success:
      break
    errors = parse_javac_output(result.stderr)
    healing_result = healing_module.heal_file_errors(file, errors, classpath)
    if not healing_result.success:
      break  # healing gave up
    if error_count >= prev_error_count:
      consecutive_no_improvement += 1
      if consecutive_no_improvement >= circuit_breaker_threshold:
        break  # circuit breaker
    attempt += 1
```

## 6. Impact on Existing Components

| Component | Change Type | Description |
|-----------|-------------|-------------|
| `generator.py` | Modified | Replace `_run_maven_compile_with_healing` with two-phase pipeline |
| `PostCompilationHealingModule` | Modified | Add `heal_file_errors()` method for single-file healing |
| `wave_plan_consumer.py` | Modified | Pass wave plan to compilation manager |
| `wave_plan.json` schema | Extended | Add per-program `compilation_status` fields |
| `FileCompiler` | **New** | Single-file javac wrapper with error parsing |
| `DependencyOrderedCompilationManager` | **New** | Orchestrates bottom-up compilation + healing |

## 7. Configuration

```yaml
compilation:
  # Phase 1: File-level
  file_level:
    enabled: true
    max_healing_attempts_per_file: 5
    circuit_breaker_failures: 3
    parallel_within_wave: false   # true if intra-wave parallelism desired
    javac_options: ["-Xlint:all", "-encoding", "UTF-8"]

  # Phase 2: Repo-level (existing behavior)
  repo_level:
    enabled: true
    max_healing_attempts: 3       # fewer attempts needed after Phase 1
    circuit_breaker_failures: 2

  # Healing
  healing:
    post_healing_cleanup: true
    log_per_file: true            # write {program}_compilation.log
```

## 8. Success Metrics

| Metric | Current | Target |
|--------|---------|--------|
| Phantom errors sent to healer | ~30-40% of all errors | 0% |
| Healing success rate | ~60% (wasted on phantoms) | ~85%+ (real errors only) |
| Avg healing iterations per program | 8-10 (many wasted) | 2-3 (targeted) |
| Error attribution accuracy | 0% (repo-level blob) | 100% (per-file) |
| Per-program compilation visibility | None | Full status in wave_plan.json |

## 9. Risks and Mitigations

| Risk | Mitigation |
|------|------------|
| `javac` classpath differs from Maven's | Resolve Maven classpath first via `mvn dependency:build-classpath` |
| Annotation processors need full project | Phase 2 catches these; Phase 1 uses `-proc:none` flag |
| Slower than single `mvn compile` for small projects | Make Phase 1 optional via config flag; skip for < 5 files |
| SCC cycles mean no strict bottom-up order | Programs in same SCC are compiled together (all files at once) |
| Generated file has multiple classes | Compile all `.java` files for a program as a unit, not individually |
