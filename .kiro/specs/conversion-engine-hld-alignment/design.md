# Design Document: Conversion Engine HLD v7.0 Alignment

## 1. Overview

This design document specifies how the existing `backend_conversion_engine` codebase will be aligned with the Conversion Engine HLD v7.0 specification. It maps each of the 21 requirements to concrete implementation decisions, identifies gaps in the current codebase, and defines the precise changes required.

**Scope:** This document covers gap closure only. Components already fully implemented and passing existing tests are documented for traceability but require no implementation work.

### 1.1 Current State Summary

| Component | Status | Gap |
|-----------|--------|-----|
| 9-Phase Pipeline (`core/generator.py`) | Extend | Phase 0 shared copybook detection incomplete; base_package validation missing |
| Gate A — Template Generation | Complete | Jinja2 templates fully implemented |
| Gate B — Service Generation | Extend | B.1, B.2, B.3, B.8 implemented; B.7 CobolMath arity fix missing |
| Gate C — 7-Pass Structural Repair | Complete | All 8 sub-modules and 7 passes present in `core/gate_c/` |
| Gate D — Semantic Healing | Extend | 9 components exist; JSON persistence crash-recovery path needs verification |
| Wave-Based Batch Conversion | Extend | File-lock missing exponential backoff; BLOCKED cascade missing |
| Dialect Architecture | Extend | CICS + DB2 exist; JCL plugin missing; IMS placeholder missing |
| Self-Learning System | Complete | 32-dim vectors, SQLite, lifecycle fully implemented |
| LLM Client | Extend | OpenAI + Azure implemented; AWS Bedrock missing |
| API Surface | Extend | `/batch/*` endpoints incomplete; single-worker constraint undocumented |
| Defense-in-Depth | Complete | All 8 layers present across pipeline |
| Startup Validation | Extend | Sequence not formalized; Docker check and wave_plan readability check missing |
| Error Handling Strategy | Extend | Two-tier strategy partially implemented; needs formalization across all components |
| Testing Coverage | Extend | New components (SharedCopybookDetector, JCL, B.7, Bedrock) lack unit/integration tests |

### 1.2 Key Design Principles

- **Incremental alignment** — extend existing classes rather than rewrite; preserve backward compatibility via existing facades
- **JCL plugin as new module** — `core/dialect/jcl_plugin.py` implementing `DialectPlugin` interface with handwritten parser
- **AWS Bedrock via boto3** — add `bedrock` provider branch in `LLMClient._call_llm()`
- **Shared copybook detection** — extend Phase 0 with `SharedCopybookDetector` running before ProLeap COPY inlining
- **File-lock with backoff** — wrap `wave_plan.json` reads/writes with `FileLock` + exponential backoff (1s/2s/4s)
- **Fail-safe degradation** — optional layers (self-learning, SQLGlot) degrade gracefully; required layers surface errors immediately
- **Startup validation sequence** — formalized ordered checks before any conversion work begins
- **Comprehensive testing** — unit tests for all new components; integration tests for cross-component flows

---

## 2. Architecture

### 2.1 Nine-Phase Pipeline Flow

Each phase has a strict dependency on prior phases completing successfully. No phase may execute out of order.

| Phase | Name | Key Outputs | Gate |
|-------|------|-------------|------|
| 0 | IR Dedup + Shared Copybook Detection | Deduplicated IR, `source_copybook` annotations, shared copybook list | Pre-Gate A |
| 1 | Maven Project Structure | parent POM, main-module, shared-module, util-module POMs | Gate A |
| 2 | Exception Hierarchy + Utilities | `CobolMath.java`, `CobolFileException` hierarchy | Gate A |
| 3 | DTOs + Contexts + Shared Copybook Classes | ProgramContext DTOs, BMS DTOs, shared copybook DTOs | Gate A |
| 4 | JPA Entities | `@Entity` classes from FILE SECTION + DB2 DDL | Gate A |
| 5 | Services — LLM Business Logic | Service classes via B.1→B.2→B.3→B.7→B.8 pipeline | Gate B |
| 6 | Spring Data JPA Repositories | `JpaRepository` interfaces with three-tier SQL strategy | Gate A |
| 7 | Configuration + Batch + JCL Runners | `MainApplication.java`, `application.yml`, `BatchConfiguration.java`, JCL runners | Gate A |
| 8 | Type Consistency — Gate C | Repaired Java source (7 structural passes + convergence) | Gate C |
| 9 | Compilation + Semantic Healing — Gate D | Compilable Java + `compilation.log` + `testing_report.json` | Gate D |

```mermaid
flowchart LR
    P0[Phase 0<br/>IR Dedup +<br/>Shared Copybook] --> P1[Phase 1<br/>Maven Structure]
    P1 --> P2[Phase 2<br/>Exceptions +<br/>Utilities]
    P2 --> P3[Phase 3<br/>DTOs + Contexts +<br/>Shared Copybooks]
    P3 --> P4[Phase 4<br/>JPA Entities]
    P4 --> P5[Phase 5<br/>Services<br/>Gate B]
    P5 --> P6[Phase 6<br/>Repositories]
    P6 --> P7[Phase 7<br/>Config + Batch +<br/>JCL Runners]
    P7 --> P8[Phase 8<br/>Gate C<br/>7-Pass Repair]
    P8 --> P9[Phase 9<br/>Gate D<br/>Semantic Healing]
```

### 2.2 Four-Gate Quality Model

| Gate | Name | Mechanism | Success Rate |
|------|------|-----------|-------------|
| Gate A | Template Generation | Deterministic Jinja2 — no LLM | 100% — fully deterministic |
| Gate B | Logic Generation | LLM + 5 sub-gates (B.1, B.2, B.3, B.7, B.8) | 95–98% after sub-gates |
| Gate C | Type Consistency | 7-pass deterministic repair + convergence loop | 98–99% after Gate B |
| Gate D | Semantic Healing | LLM-assisted healing with 4-phase governor | 99–100% overall |

```mermaid
flowchart TD
    GA[Gate A: Template Generation<br/>Deterministic Jinja2<br/>Phases 0-4, 6-7] --> GB[Gate B: Logic Generation<br/>LLM + 5 Sub-Gates<br/>Phase 5]
    GB --> GC[Gate C: Type Consistency<br/>7-Pass Structural Repair<br/>Phase 8]
    GC --> GD[Gate D: Semantic Healing<br/>LLM Governor 4-Phase<br/>Phase 9]
```

### 2.3 Defense-in-Depth — Eight Layers

| # | Layer | Mechanism | Errors Prevented |
|---|-------|-----------|-----------------|
| 1 | Blueprint-Driven — Gate A | All structure from COBOL AST | Wrong class structure, missing methods |
| 2 | Type-Aware Prompts — Gate B.1 | FIELD_TYPES instruction in LLM prompt | Type mismatches, wrong getters |
| 3 | Reviewer Agent — Gate B.2 | Multi-agent intent + compilation validation, 3 loops | Semantic intent errors, registry misalignment |
| 4 | Regex Sanitization — Gate B.3 | Regex fixes in try/except (may fail silently) | BigDecimal constructors, StringBuilder errors |
| 5 | Guaranteed Validation — Gate B.8 | 5 sanitizers that always run | Undeclared vars, duplicate blocks, arity errors |
| 6 | Type Consistency — Gate C | 7-pass structural repair + convergence | Type mismatches, garbage fragments, broken braces |
| 7 | Semantic Healing — Gate D | LLM healing with 4-phase governor | Symbol resolution, semantic errors |
| 8 | Stop-Ship Validation | Critical issue blocking before next wave | Missing repositories, security violations |

### 2.4 Startup Validation Sequence

```mermaid
flowchart TD
    S1[Load generation_config.yaml] --> S2[Validate base_package<br/>≠ com.company.cobol]
    S2 --> S3[Validate LLM env vars<br/>per provider]
    S3 --> S4[Initialise DialectRegistry<br/>CICS, DB2, JCL, IMS]
    S4 --> S5[Log SQLGlot pip<br/>import sqlglot]
    S5 -->|not installed| S5W[Log warning:<br/>regex-only DB2 SQL]
    S5 -->|installed| S6
    S5W --> S6[Initialise SelfLearningSystem<br/>singleton]
    S6 --> S7[Confirm wave_plan.json<br/>readable]
    S7 -->|not readable| S7E[RuntimeError: halt]
    S7 -->|readable| S8[Start FastAPI :8001<br/>workers=1]
```

### 2.5 System Architecture Diagram

```mermaid
graph TB
    subgraph "API Layer (FastAPI :8001)"
        API[api/app.py]
    end

    subgraph "Pipeline Orchestration"
        CE[ConversionEngine<br/>core/generator.py]
        WPC[WavePlanConsumer<br/>core/wave_plan_consumer.py]
        BCO[BatchConversionOrchestrator<br/>core/batch_conversion_orchestrator.py]
    end

    subgraph "Phase 0: IR Prep"
        IRD[IRDeduplicationService<br/>core/ir_deduplication_service.py]
        SCD[SharedCopybookDetector<br/>NEW]
    end

    subgraph "Gate A: Template Generation (Phases 1-4, 6-7)"
        POM[PomGenerator]
        EXC[ExceptionGenerator]
        DTO[DtoGenerator]
        ENT[EntityGenerator]
        REP[RepositoryGenerator]
        CFG[ConfigGenerator]
    end

    subgraph "Gate B: LLM Service Generation (Phase 5)"
        B1[B.1 LLM Generation]
        B2[B.2 Reviewer Agent]
        B3[B.3 Regex Sanitization]
        B7[B.7 CobolMath Arity Fix<br/>NEW]
        B8[B.8 Guaranteed Validation]
        SL[Self-Learning System]
    end

    subgraph "Gate C: Structural Repair (Phase 8)"
        GCE[AutomaticTypeConsistencyEngine]
        EC[error_classifier]
        TF[type_fixers]
        SF[structural_fixers]
        CF[cics_fixers]
        DF[db2_fixers]
        CV[convergence]
        CPF[compatibility_fixers]
        ML[_method_library]
    end

    subgraph "Gate D: Semantic Healing (Phase 9)"
        GDI[GateDIntegration]
        GOV[GateDLLMGovernor]
        LER[LLM Error Resolver]
        LFD[LLM Field Discovery]
        SLH[Semantic Logic Healer]
    end

    subgraph "Dialect Plugins"
        DR[DialectRegistry]
        CICS[CicsDialectPlugin]
        DB2[Db2DialectPlugin]
        JCL[JclDialectPlugin<br/>NEW]
        IMS[ImsDialectPlugin<br/>NEW placeholder]
    end

    API --> CE
    API --> WPC
    API --> BCO
    CE --> IRD
    CE --> SCD
    CE --> POM & EXC & DTO & ENT & REP & CFG
    CE --> B1 & B2 & B3 & B7 & B8
    B1 --> SL
    CE --> GCE
    GCE --> EC & TF & SF & CF & DF & CV & CPF & ML
    CE --> GDI
    GDI --> GOV & LER & LFD & SLH
    CE --> DR
    DR --> CICS & DB2 & JCL & IMS
```

### 2.6 Gate B Sub-Gate Flow

```mermaid
flowchart LR
    B1[B.1 LLM Generation<br/>FIELD_TYPES instruction] --> B2[B.2 Reviewer Agent<br/>3 correction loops]
    B2 --> B3[B.3 Regex Sanitization<br/>try/except — may fail silently]
    B3 --> B7[B.7 CobolMath Arity Fix<br/>balanced-paren scanning<br/>flags only — no code mod]
    B7 --> B8[B.8 Guaranteed Validation<br/>5 critical sanitizers<br/>always runs]

    SL[Self-Learning System<br/>combined_score ≥ 0.6] -.->|skip B.1| B2
```

### 2.7 Gate D Governor Phases

```mermaid
flowchart TD
    I1[Iterations 1-2<br/>DETERMINISTIC_ONLY] --> I2[Iterations 3-4<br/>SELECTIVE_LLM]
    I2 --> I3[Iteration 5<br/>FINAL_REFACTORING]
    I3 --> I4[MANUAL_REVIEW<br/>Same fix applied twice → abort]
    I4 --> FLAG[Flag file for<br/>human review]
```

---

## 3. Component Designs

### 3.1 Phase 0 Enhancement — SharedCopybookDetector (NEW)

**Requirement:** Req 14 — IR Deduplication and Shared Copybook Detection
**File:** `core/shared_copybook_detector.py`
**Status:** NEW — does not exist in current codebase

The `SharedCopybookDetector` extends Phase 0 to detect copybooks referenced by two or more programs in the current wave. It must execute before ProLeap COPY statement inlining because ProLeap dissolves copybook boundaries during preprocessing.

> ⚠️ **CRITICAL:** `CopybookAwarePreprocessor` MUST run before ProLeap. ProLeap inlines COPY statements and destroys the field-to-copybook provenance boundary. If the order is reversed, all provenance maps will be empty.

#### Interface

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
    ) -> SharedCopybookResult: ...
```

#### Logic

1. Build copybook → programs index from all provenance maps in the wave
2. Identify shared copybooks: any copybook referenced by 2+ programs
3. Annotate IR fields: stamp `source_copybook` and `is_shared_copybook` on each field whose copybook is shared
4. Return `SharedCopybookResult` for use in Phase 3 shared DTO generation
5. If provenance maps are absent, log a warning and return empty result (graceful skip)

#### Wire-up in `core/generator.py`

```python
def _execute_phase_0(self):
    self.ir_dedup_service.deduplicate(self.ir_programs)  # existing
    if self.copybook_provenance_maps:
        detector = SharedCopybookDetector()
        result = detector.detect(
            self.copybook_provenance_maps,
            self.ir_programs
        )
        self.shared_copybooks = result.shared_copybooks
        self.ir_programs = result.annotated_irs
    else:
        logger.warning("Provenance maps absent — skipping shared copybook detection")
        self.shared_copybooks = {}
```

---

### 3.2 Gate B.7 — CobolMath Arity Fix (NEW)

**Requirement:** Req 5, AC4–AC6 — Gate B.7 CobolMath arity fixes using balanced-paren scanning
**File:** `core/gate_b_cobolmath_arity_fix.py`
**Status:** NEW — B.7 is explicitly missing from the current codebase

Implements balanced-parenthesis scanning to detect CobolMath method calls where the LLM has generated the wrong number of arguments. Reuses `find_balanced_parentheses()` already present in `gate_c/engine.py` to avoid duplication.

#### Gate B Sub-Gate Execution Order

| Sub-Gate | Name | Mechanism | Fail Mode |
|----------|------|-----------|-----------|
| B.1 | LLM Generation | LLMClient + FIELD_TYPES instruction | `LLMProviderError` raised |
| B.2 | Reviewer Agent | Multi-agent validation, up to 3 loops | Max loops exceeded → continue |
| B.3 | Regex Sanitization | try/except regex block | Silent fail — logged only |
| **B.7** | **CobolMath Arity Fix (NEW)** | Balanced-paren scanning | Mismatch flagged for B.8 |
| B.8 | Guaranteed Validation | 5 sanitizers — always runs | Never fails silently |

> B.4, B.5, B.6 are reserved and not currently implemented.

#### CobolMath Method Arity Table

| Method | Expected Args | Common LLM Error |
|--------|--------------|-----------------|
| `CobolMath.add(a, b)` | 2 | Extra ROUNDED argument passed as 3rd arg |
| `CobolMath.subtract(a, b)` | 2 | Single argument passed |
| `CobolMath.multiply(a, b)` | 2 | Result variable passed as 3rd arg |
| `CobolMath.divide(a, b)` | 2 | Remainder destination passed as 3rd arg |
| `CobolMath.addRounded(a, b)` | 2 | Mode argument added incorrectly |
| `CobolMath.divideRounded(a, b)` | 2 | Scale and mode added as extra args |

#### Wire-up in `generate_services()`

```python
# core/generator.py — Phase 5 service generation
service_code = self.llm_client.generate(prompt)               # B.1
service_code = self.reviewer_agent.validate(service_code)      # B.2
service_code = self._apply_regex_sanitization(service_code)    # B.3
service_code = apply_cobolmath_arity_fixes(service_code)       # B.7 NEW
service_code = self.guaranteed_validation.validate(service_code) # B.8
```

#### Implementation

```python
import re
import logging
from core.gate_c.engine import find_balanced_parentheses

logger = logging.getLogger(__name__)

COBOLMATH_METHODS = {
    'CobolMath.add': 2,
    'CobolMath.subtract': 2,
    'CobolMath.multiply': 2,
    'CobolMath.divide': 2,
    'CobolMath.addRounded': 2,
    'CobolMath.divideRounded': 2,
}

def apply_cobolmath_arity_fixes(code: str) -> str:
    """Gate B.7: Detect CobolMath arity mismatches via balanced-paren scanning.
    Flags mismatches for B.8 without modifying code."""
    for method, expected_arity in COBOLMATH_METHODS.items():
        pattern = re.compile(re.escape(method) + r'\s*\(')
        for match in pattern.finditer(code):
            start = match.end() - 1
            end = find_balanced_parentheses(code, start)
            if end == -1:
                continue
            args_str = code[start+1:end]
            actual_arity = _count_top_level_args(args_str)
            if actual_arity != expected_arity:
                logger.warning(
                    f'B.7 arity mismatch: {method} expected {expected_arity} '
                    f'args, got {actual_arity} — flagged for B.8'
                )
    return code  # Never modifies code — flags only

def _count_top_level_args(args_str: str) -> int:
    """Count comma-separated arguments at top level (depth 0)."""
    depth, count = 0, 1
    for ch in args_str.strip():
        if ch == '(':   depth += 1
        elif ch == ')': depth -= 1
        elif ch == ',' and depth == 0: count += 1
    return count if args_str.strip() else 0
```

---

### 3.3 JCL Dialect Plugin (NEW)

**Requirement:** Req 7 — JCL Dialect Plugin and Conversion Strategy
**File:** `core/dialect/jcl_plugin.py`
**Status:** NEW — not present in current codebase

Implements the `DialectPlugin` interface for JCL-to-Spring Batch conversion. Executes only in the final wave (`wave_type: JCL_CONVERSION`). Uses a handwritten 5-phase line-by-line parser.

> ⚠️ **PARSER NOTE:** ProLeap is a COBOL grammar only. Tree-sitter has no JCL grammar. JCL requires a purpose-built handwritten parser. Do not attempt to reuse or adapt existing parsers for JCL.

#### Capabilities

```python
class JclDialectPlugin(DialectPlugin):
    capabilities = (
        DialectCapability.DETECT    |  # detect JCL files by //JOB card
        DialectCapability.PARSE     |  # 5-phase handwritten parser
        DialectCapability.BLUEPRINT |  # enrich blueprint with JCL metadata
        DialectCapability.TEMPLATE     # generate Spring Batch artifacts
        # No GATE_C_FIX or GATE_D_HINT — JCL conversion is deterministic
    )
```

#### 5-Phase Parser

| Phase | Name | What It Does |
|-------|------|-------------|
| 1 | Line Classification | Regex identifies JOB, EXEC, DD, IF, INCLUDE, comment lines |
| 2 | Continuation Assembly | Merges lines ending before col 72 into parent statement before operand parsing |
| 3 | Operand Parsing | Comma-delimited KEY=VALUE extraction with quoted-string awareness |
| 4 | PROC Resolution | Reads PROC members, inlines symbolic substitution (`&PARAM → value`) |
| 5 | Semantic Analysis | Resolves PGM= references to converted Java class names from `wave_plan.json` |

#### JCL → Java Mapping

| JCL Construct | Java Equivalent | Notes |
|--------------|----------------|-------|
| `//JOB card` | `{Job}JobConfiguration.java` | `@Configuration` + `@EnableBatchProcessing` |
| `EXEC PGM=` | Spring Batch `Step` bean | Calls converted Java service class |
| `DD DSN= DISP=SHR` | `FlatFileItemReader` | `@Value` path from `application.yml` |
| `DD DSN= DISP=(NEW,CATLG)` | `FlatFileItemWriter` | `@Value` path from `application.yml` |
| `COND=` | `.on("FAILED").end()` | COND= logic is inverted — translate carefully |
| `PARM=` | `@Value("${...}")` | Entry added to `application.yml` |
| `SYSOUT / SPACE / STORCLAS / REGION` | TODO marker | No Java equivalent — generate actionable comment |

#### Non-Automatable Construct Handling

```java
// TODO: JCL-SYSOUT — STEP01 DD SYSOUT=A mapped to logger.
// Original intent: Print report to mainframe spool class A.
// Action required: Configure report destination (file, email, API).
logger.info("REPORT OUTPUT: {}", reportData);
```

#### Execution Constraint

> ⚠️ **WAVE ORDER:** JCL conversion MUST execute in the final wave (`wave_type: JCL_CONVERSION`). PGM= resolution requires converted Java class names which are only available after all COBOL programs are converted. The `JclDialectPlugin` checks `wave_type` and raises an error if called in any other wave.

---

### 3.4 IMS Dialect Plugin — Placeholder (NEW)

**Requirement:** Req 10, AC8 — IMS placeholder registered but not implemented
**File:** `core/dialect/ims_plugin.py`

```python
class ImsDialectPlugin(DialectPlugin):
    capabilities = DialectCapability(0)
    def detect(self, source: str) -> bool:
        return False
```

Wire into `DialectRegistry.__init__()` alongside CICS and DB2 registration.

---

### 3.5 AWS Bedrock Provider (NEW)

**Requirement:** Req 8, AC3 — LLMClient SHALL support AWS Bedrock
**File:** `core/llm_client.py`

Add a `bedrock` provider branch in `_call_llm()` using `boto3.client('bedrock-runtime')` with the `invoke_model()` API. Credentials sourced from standard AWS environment variables.

#### Provider Dispatch

```python
def _call_llm(self, prompt: str) -> str:
    provider = self.config.provider
    if provider == 'openai':
        return self._call_llm_openai(prompt)
    elif provider == 'azure':
        return self._call_llm_azure(prompt)
    elif provider == 'bedrock':
        return self._call_llm_bedrock(prompt, self.config.model_id)
    else:
        raise ConfigurationError(f'Unknown LLM provider: {provider}')
```

#### Bedrock Implementation

```python
def _call_llm_bedrock(self, prompt: str, model_id: str) -> str:
    import boto3, json
    client = boto3.client('bedrock-runtime')
    body = json.dumps({
        'prompt': f'\n\nHuman: {prompt}\n\nAssistant:',
        'max_tokens_to_sample': self.config.max_tokens,
        'temperature': self.config.temperature,
    })
    response = client.invoke_model(
        modelId=model_id, body=body,
        contentType='application/json', accept='application/json'
    )
    result = json.loads(response['body'].read())
    self._record_usage(
        input_tokens=result.get('usage', {}).get('input_tokens', 0),
        output_tokens=result.get('usage', {}).get('output_tokens', 0)
    )
    return result.get('completion', '')
```

#### Required Environment Variables for Bedrock

| Variable | Purpose |
|----------|---------|
| `AWS_ACCESS_KEY_ID` | AWS credentials for Bedrock API access |
| `AWS_SECRET_ACCESS_KEY` | AWS credentials for Bedrock API access |
| `AWS_DEFAULT_REGION` | AWS region where Bedrock is enabled (e.g. `us-east-1`) |

---

### 3.6 File-Lock with Exponential Backoff

**Requirement:** Req 6, AC3 — exponential backoff (1s/2s/4s) on `wave_plan.json` access
**File:** `core/wave_plan_consumer.py`

Replace current direct file reads/writes of `wave_plan.json` with `FileLock`-coordinated versions. Both load and save paths must use the same lock file to ensure mutual exclusion between Analysis Engine and Conversion Engine workers.

```python
import time
from filelock import FileLock, Timeout

LOCK_BACKOFF_DELAYS = [1, 2, 4]  # seconds — HLD v7.0 spec

def _load_wave_plan_locked(self, path: str) -> dict:
    lock = FileLock(f'{path}.lock')
    for delay in LOCK_BACKOFF_DELAYS:
        try:
            with lock.acquire(timeout=delay):
                with open(path, 'r') as f:
                    return json.load(f)
        except Timeout:
            self.logger.warning(f'Lock timeout {delay}s, retrying...')
            time.sleep(delay)
    raise RuntimeError(
        'wave_plan.json lock failed after 3 attempts (1s/2s/4s). '
        'Check for stale locks or abnormally slow concurrent processes.'
    )

def _save_wave_plan_locked(self, path: str, data: dict) -> None:
    lock = FileLock(f'{path}.lock')
    for delay in LOCK_BACKOFF_DELAYS:
        try:
            with lock.acquire(timeout=delay):
                with open(path, 'w') as f:
                    json.dump(data, f, indent=2)
                return
        except Timeout:
            self.logger.warning(f'Write lock timeout {delay}s, retrying...')
            time.sleep(delay)
    raise RuntimeError('Failed to acquire wave_plan.json write lock.')
```

---

### 3.7 BLOCKED Cascade in BatchConversionOrchestrator

**Requirement:** Req 6, AC7–AC8 — dependent programs SHALL be flagged BLOCKED when stop-ship fails
**File:** `core/batch_conversion_orchestrator.py`

When a program fails Stop-Ship validation, all programs in subsequent waves that list it as a dependency must be automatically set to BLOCKED. Cascade is recursive — if a BLOCKED program has dependents, they are also BLOCKED.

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
                    self.logger.warning(
                        f'Program {program["name"]} BLOCKED — '
                        f'dependency {failed_program} failed stop-ship'
                    )
                    self._cascade_blocked_status(program['name'], wave_plan)
```

---

### 3.8 base_package Validation at Startup

**Requirement:** Req 16, AC7 — reject `com.company.cobol` default at startup
**File:** `core/generator.py`

```python
DEFAULT_PACKAGE = 'com.company.cobol'

def _validate_generation_config(self, config: dict) -> None:
    base_package = config.get('base_package', '')
    if not base_package or base_package == DEFAULT_PACKAGE:
        raise ConfigurationError(
            f'base_package is set to the default "{DEFAULT_PACKAGE}". '
            f'This causes naming conflicts across multi-project deployments. '
            f'Set it to a project-specific value e.g. "com.acme.payroll".'
        )
```

---

### 3.9 API Surface — Missing Endpoints

**Requirement:** Req 11, AC8 — `/batch/*` endpoints for batch conversion management
**File:** `api/app.py`

| Method | Endpoint | Status |
|--------|----------|--------|
| POST | `/convert` | ✅ Implemented |
| POST | `/convert-all-waves` | ✅ Implemented |
| GET | `/health` | ✅ Implemented |
| GET | `/wave-plan-info` | ✅ Implemented |
| GET | `/learning/status` | ✅ Implemented |
| GET | `/dialects` | ✅ Implemented |
| POST | `/batch/convert` | ⚠️ INCOMPLETE — add start async batch job endpoint |
| GET | `/batch/{id}/status` | ⚠️ INCOMPLETE — add status polling endpoint |
| POST | `/batch/{id}/cancel` | ⚠️ INCOMPLETE — add cancellation endpoint |

> ⚠️ **CONSTRAINT:** THE API_Layer SHALL NOT be deployed with more than one Uvicorn worker process. SSE event queues (`_event_queues`) and WebSocket client lists (`_clients`) are in-memory and not shared across processes.

---

## 4. Data Models

### 4.1 Input Data Contract

Six artifacts are consumed per conversion run as specified in Req 16. All are required; missing artifacts raise `ConfigurationError` at startup.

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

### 4.2 Wave Plan Structure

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

### 4.3 JCL Parse Model (NEW)

```python
@dataclass
class JclDD:
    dd_name: str
    dsn:     Optional[str]
    disp:    Optional[str]   # "SHR" | "(NEW,CATLG)" etc.
    sysout:  Optional[str]   # Non-automatable → TODO
    space:   Optional[str]   # Non-automatable → TODO

@dataclass
class JclStep:
    step_name:     str
    pgm:           Optional[str]
    proc:          Optional[str]
    dd_statements: List[JclDD]
    cond:          Optional[str]
    parm:          Optional[str]

@dataclass
class JclJob:
    job_name:      str
    job_class:     str
    steps:         List[JclStep]
    symbolic_vars: Dict[str, str]
```

### 4.4 Self-Learning Pattern Model (Existing — No Changes)

32-dimensional feature vector. Documented for traceability against Req 9.

| Dims | Feature | Encoding | Req 9 AC |
|------|---------|----------|----------|
| 0–2 | `statement_count`, `nesting_depth`, `complexity_score` | `log1p` transform (3 continuous) | AC2 |
| 3–6 | `has_loops`, `has_conditionals`, `has_file_io`, `has_db_operations` | Boolean flags | AC2 |
| 7–10 | `control_flow_shape` | `zlib.adler32` hash — 4 buckets (cross-process reproducible) | AC2 |
| 11–30 | `node_types` bag | Binary presence of 20 COBOL node types | AC2 |
| 31 | `data_dependencies` | `log1p` of dependency count | AC2 |

### 4.5 Maven Output Structure

Package path is derived from `base_package` in `generation_config.yaml`, never hardcoded.

```
output/{project_name}/
├── pom.xml                                # Parent POM (Spring Boot 3.x, Java 17)
├── compilation.log                        # Gate D Maven build output
├── testing_report.json                    # Test execution results
├── main-module/
│   └── src/main/java/{base_package}/main/
│       ├── MainApplication.java
│       ├── service/                       # Converted COBOL services
│       ├── batch/                         # Spring Batch configs + JCL runners
│       └── controller/                    # CICS transaction controllers
├── shared-module/
│   └── src/main/java/{base_package}/shared/
│       ├── model/                         # JPA entities
│       ├── repository/                    # Spring Data JPA repos
│       ├── dto/                           # ProgramContext, BMS, copybook DTOs
│       └── exception/                     # COBOL file exception hierarchy
└── util-module/
    └── src/main/java/{base_package}/util/
        └── CobolMath.java
```

### 4.6 LLM Governor Phase Model (Existing)

```python
class LLMTriggerPhase(Enum):
    DETERMINISTIC_ONLY = "deterministic_only"   # Iterations 1–2
    SELECTIVE_LLM      = "selective_llm"        # Iterations 3–4
    FINAL_REFACTORING  = "final_refactoring"    # Iteration 5
    MANUAL_REVIEW      = "manual_review"        # Abort
```

### 4.7 Stop-Ship Reason Model (Existing)

```python
class StopShipReason(Enum):
    MISSING_REPOSITORY    = "missing_repository"
    MISSING_DAO           = "missing_dao"
    CRITICAL_COMPILATION  = "critical_compilation"
    SECURITY_VIOLATION    = "security_violation"
```

---

## 5. Error Handling Strategy

Two tiers of error handling: required layers surface errors immediately and halt; optional layers degrade gracefully and continue.

| Failure Type | Location | Handling | Blocks Pipeline? |
|---|---|---|---|
| LLM API timeout / empty response | `LLMClient` | Retry 3x with backoff; raise `LLMProviderError` | Yes — Gate B fails |
| Maven compile fails Gate C | `convergence.py` | Max 20 iterations; circuit breaker on repeat; escalate to Gate D | No — escalates |
| Maven compile fails Gate D | `gate_d_llm_governor.py` | 4-phase governor; `MANUAL_REVIEW` flag on same fix twice | Yes — flagged |
| `wave_plan.json` lock timeout | `wave_plan_consumer.py` | 3 retries 1s/2s/4s; `RuntimeError` after all fail | Yes — wave halts |
| Pattern library SQLite error | `pattern_library.py` | Log warning; continue without pattern matching | No — degrades |
| SQLGlot not installed | `db2_plugin.py` | Fall back to regex extraction; log warning | No — degrades |
| JCL parse failure | `jcl_plugin.py` | Log error per statement; generate TODO marker; continue | No — TODO generated |
| `base_package` = `com.company.cobol` | `generator.py` | `ConfigurationError` — halt immediately at startup | Yes — startup |
| Circular dependency in wave | `wave_plan_consumer.py` | Skip program; surface in stop-ship report | No — skipped |
| B.7 arity mismatch detected | `gate_b_cobolmath_arity_fix.py` | Flag for B.8; do not modify code; log mismatch | No — passed to B.8 |
| Missing input artifact at startup | `generator.py` | `ConfigurationError` with actionable message | Yes — startup |
| LLM provider env vars missing | `generator.py` | `ConfigurationError` at startup validation | Yes — startup |
| `wave_plan.json` not readable | `generator.py` | `RuntimeError` — halt immediately | Yes — startup |
| Stop-ship validation failure | `batch_conversion_orchestrator.py` | Mark FAILED + cascade BLOCKED to dependents | Yes — program blocked |

**General principle:** errors in optional layers (self-learning, SQLGlot enrichment, B.7) degrade gracefully and never block the pipeline. Errors in required layers (Maven compile, file I/O, data contract loading) surface immediately with actionable messages.

---

## 6. Correctness Properties

These properties define the formal correctness criteria for the Conversion Engine. Each property is testable via property-based testing (Hypothesis) or deterministic unit tests.

### 6.1 Pipeline Ordering Properties

**CP-1: Phase Monotonicity** — For any two phases P_i and P_j where i < j, P_i must complete before P_j begins. No phase may execute out of order.
- Reqs: 1 (AC1–AC10)
- Test: Instrument phase entry/exit timestamps; assert strictly increasing order.

**CP-2: Phase 0 Precedes Code Generation** — SharedCopybookDetector must execute before any code generation phase (Phases 1–9). If provenance maps are absent, Phase 0 completes with empty shared copybooks without error.
- Reqs: 1 (AC1), 14 (AC5–AC7)
- Test: Assert shared_copybooks is populated (or empty with warning) before Phase 1 entry.

**CP-3: Gate B Sub-Gate Order** — Gate B sub-gates execute in strict order B.1 then B.2 then B.3 then B.7 then B.8. No sub-gate may be skipped or reordered (except B.1 skip via self-learning).
- Reqs: 5 (AC6)
- Test: Instrument sub-gate calls; assert call order matches specification.

### 6.2 Gate C Structural Repair Properties

**CP-4: Pass Order Preservation** — Gate C passes execute in order 0, 0a, 0b, 0c, 0d, 1, 2, 3. No pass may be skipped or reordered.
- Reqs: 2 (AC1–AC9)
- Test: Instrument pass entry; assert monotonic pass index.

**CP-5: Ambiguous Lead Token Safety** — In Pass 0c, when the leading token is in `_AMBIGUOUS_LEAD_TOKENS` (35 Java keywords), the second AND third tokens must also match before treating a line as a duplicate.
- Reqs: 2 (AC5)
- Test: Property — for any line starting with an ambiguous token, removal only occurs if tokens 2 and 3 also match.

**CP-6: Convergence Termination** — Gate C convergence loop terminates within 20 iterations. If the same error set repeats, the circuit breaker fires and escalates to Gate D.
- Reqs: 3 (AC6), 20 (AC2)
- Test: Assert iteration count <= 20; assert circuit breaker fires on repeated error set.

### 6.3 Gate D Semantic Healing Properties

**CP-7: Governor Phase Progression** — Gate D governor phases progress monotonically: DETERMINISTIC_ONLY then SELECTIVE_LLM then FINAL_REFACTORING then MANUAL_REVIEW. No phase may be skipped or revisited.
- Reqs: 4 (AC8)
- Test: Assert phase transitions are strictly forward.

**CP-8: Same-Fix Abort** — When the same incorrect fix is applied twice in Gate D, the governor transitions to MANUAL_REVIEW and halts healing for that file.
- Reqs: 4 (AC11), 20 (AC3)
- Test: Apply identical fix twice; assert MANUAL_REVIEW status and healing abort.

**CP-9: Post-Healing AST Cleanup** — After each LLM healing step in Gate D, tree-sitter garbage removal runs. No LLM-introduced garbage survives past the cleanup step.
- Reqs: 4 (AC9)
- Test: Inject garbage after LLM step; assert cleanup removes it.

### 6.4 Wave and Batch Properties

**CP-10: Wave Dependency Order** — Waves execute in dependency order. No wave N+1 begins until wave N completes (all programs CONVERTED, FAILED, or BLOCKED).
- Reqs: 6 (AC1)
- Test: Assert no wave N+1 program starts while wave N has NOT_STARTED programs.

**CP-11: File-Lock Mutual Exclusion** — Concurrent reads/writes to `wave_plan.json` are serialized via FileLock. No two processes hold the lock simultaneously.
- Reqs: 6 (AC3–AC4)
- Test: Property — spawn concurrent readers/writers; assert no data corruption.

**CP-12: BLOCKED Cascade Transitivity** — If program A fails stop-ship and program B depends on A, B is BLOCKED. If program C depends on B, C is also BLOCKED. The cascade is transitive and complete.
- Reqs: 6 (AC8)
- Test: Property — for any dependency chain of length N, all downstream programs are BLOCKED.

**CP-13: Circular Dependency Skip** — Programs flagged as `circular_dependencies` in wave_plan.json are never converted. They appear in the stop-ship report.
- Reqs: 6 (AC9)
- Test: Assert circular programs have status unchanged and appear in report.

### 6.5 CobolMath Arity Properties

**CP-14: Arity Detection Correctness** — For any CobolMath method call, `_count_top_level_args` returns the correct argument count regardless of nesting depth.
- Reqs: 5 (AC4)
- Test: Property — generate random nested expressions with known arity; assert count matches.

**CP-15: B.7 Non-Modification** — Gate B.7 never modifies the input code. It only flags mismatches for B.8.
- Reqs: 5 (AC5), 12 (AC10)
- Test: Assert `apply_cobolmath_arity_fixes(code) == code` for all inputs.

### 6.6 Shared Copybook Properties

**CP-16: Shared Detection Threshold** — A copybook is classified as shared if and only if it appears in provenance maps of 2 or more programs.
- Reqs: 14 (AC2)
- Test: Property — for any set of provenance maps, shared copybooks have exactly >= 2 program references.

**CP-17: Annotation Completeness** — Every field in the IR whose copybook is shared has both `source_copybook` and `is_shared_copybook` annotations.
- Reqs: 14 (AC3)
- Test: Property — for any annotated IR, all fields from shared copybooks have both annotations.

### 6.7 JCL Plugin Properties

**CP-18: JCL Wave Constraint** — JclDialectPlugin raises an error if called in any wave other than `JCL_CONVERSION`.
- Reqs: 7 (AC11)
- Test: Call plugin with `wave_type != JCL_CONVERSION`; assert error raised.

**CP-19: JCL Parse Resilience** — A single JCL statement parse failure does not block parsing of remaining statements. Failed statements produce TODO markers.
- Reqs: 7 (AC12), 20 (AC5)
- Test: Property — inject one bad statement among N good ones; assert N-1 parsed + 1 TODO.

### 6.8 Configuration and Startup Properties

**CP-20: base_package Rejection** — `com.company.cobol` as base_package raises ConfigurationError at startup. Any other non-empty value is accepted.
- Reqs: 16 (AC7)
- Test: Property — `com.company.cobol` always raises; random valid packages never raise.

**CP-21: Startup Validation Order** — Startup validation steps execute in the specified order. A failure at step N prevents steps N+1..7 from executing.
- Reqs: 19 (AC1–AC3)
- Test: Fail each step; assert subsequent steps did not execute.

### 6.9 LLM Provider Properties

**CP-22: Provider Dispatch Completeness** — `_call_llm()` dispatches to the correct provider method for `openai`, `azure`, and `bedrock`. Unknown providers raise ConfigurationError.
- Reqs: 8 (AC1–AC5)
- Test: Property — for any provider string, dispatch is correct or raises ConfigurationError.

**CP-23: Self-Learning Skip Threshold** — A pattern is used to skip LLM generation if and only if `combined_score >= 0.6`. Patterns below 0.6 are never used.
- Reqs: 9 (AC5), 5 (AC9)
- Test: Property — generate random scores; assert skip occurs iff score >= 0.6.

---

## 7. Testing Strategy

### 7.1 Unit Tests — New Components

| Component | Test File | Key Scenarios |
|-----------|-----------|---------------|
| `SharedCopybookDetector` | `test_shared_copybook_detector.py` | 1 program: no shared; 2 programs same copybook: shared; provenance absent: graceful skip |
| `JclDialectPlugin.detect()` | `test_jcl_plugin.py` | Valid JOB card: True; COBOL source: False; comment-only: False |
| `JclDialectPlugin.parse()` | `test_jcl_plugin.py` | Simple JOB+EXEC+DD; continuation lines; PROC resolution; symbolic variables |
| `JclDialectPlugin.generate_artifacts()` | `test_jcl_plugin.py` | COND= inversion; SYSOUT: TODO; SPACE: TODO; PGM= resolves to Java class |
| `apply_cobolmath_arity_fixes()` | `test_gate_b7.py` | Correct arity: no change; wrong arity: flag logged; nested expressions |
| `_load_wave_plan_locked()` | `test_wave_plan_consumer.py` | Lock acquired first try; timeout: retry; all retries exhausted: RuntimeError |
| `_cascade_blocked_status()` | `test_batch_orchestrator.py` | Single dependency: BLOCKED; transitive chain: all BLOCKED; CONVERTED: unchanged |
| `_validate_generation_config()` | `test_generator.py` | Default package: ConfigurationError; valid package: no error |
| `LLMClient._call_llm_bedrock()` | `test_llm_client.py` | Successful invoke; boto3 error: LLMProviderError; token usage recorded |

### 7.2 Property-Based Tests (Hypothesis)

| Property | Test File | Strategy |
|----------|-----------|----------|
| CP-14: Arity Detection | `test_gate_b7_properties.py` | Generate random nested expressions with known arity; assert `_count_top_level_args` matches |
| CP-15: B.7 Non-Modification | `test_gate_b7_properties.py` | Generate arbitrary Java code strings; assert output == input |
| CP-16: Shared Detection Threshold | `test_shared_copybook_properties.py` | Generate random provenance maps; assert shared iff >= 2 programs |
| CP-17: Annotation Completeness | `test_shared_copybook_properties.py` | Generate IRs with shared copybooks; assert all shared fields annotated |
| CP-12: BLOCKED Cascade Transitivity | `test_wave_cascade_properties.py` | Generate random dependency DAGs; assert all transitive dependents BLOCKED |
| CP-20: base_package Rejection | `test_generator_properties.py` | Generate random package strings; assert only `com.company.cobol` raises |
| CP-22: Provider Dispatch | `test_llm_client_properties.py` | Generate random provider strings; assert correct dispatch or ConfigurationError |
| CP-23: Self-Learning Skip | `test_self_learning_properties.py` | Generate random scores [0.0, 1.0]; assert skip iff >= 0.6 |
| CP-4: Pass Order Preservation | `test_gate_c_properties.py` | Generate random permutations of 8 passes; assert only monotonic order accepted |
| CP-6: Convergence Termination | `test_gate_c_properties.py` | Generate error sets with repeated subsets; assert loop exits ≤ 20 iterations and circuit breaker fires on repeats |
| CP-10: Wave Dependency Order | `test_wave_cascade_properties.py` | Generate random multi-wave plans; assert no wave N+1 program starts while wave N has NOT_STARTED programs |
| CP-11: File-Lock Mutual Exclusion | `test_wave_plan_lock_properties.py` | Spawn concurrent readers/writers with random timing; assert no data corruption or partial reads |
| CP-13: Circular Dependency Skip | `test_wave_cascade_properties.py` | Generate dependency graphs with random cycles; assert circular programs are never converted |
| CP-21: Startup Validation Order | `test_startup_properties.py` | Fail each validation step randomly; assert subsequent steps did not execute |

### 7.3 Integration Tests

| Scenario | Test File | What It Validates |
|----------|-----------|-------------------|
| Full Phase 0 with shared copybooks | `test_phase_0_integration.py` | Provenance: shared detected: IR annotated: Phase 3 generates shared DTOs |
| Gate B sub-gate sequence | `test_gate_b_integration.py` | B.1, B.2, B.3, B.7, B.8 in correct order; self-learning skip bypasses B.1 |
| JCL wave end-to-end | `test_jcl_wave_integration.py` | JCL file: detect: parse: blueprint: Spring Batch output + TODO report |
| Wave stop-ship cascade | `test_wave_cascade_integration.py` | Program A fails: Program B (depends A): BLOCKED in `wave_plan.json` |
| Gate D MANUAL_REVIEW abort | `test_gate_d_integration.py` | Same fix applied twice: MANUAL_REVIEW set: healing aborted: file flagged |
| Self-learning pattern lifecycle | `test_self_learning_integration.py` | CANDIDATE: VALIDATED (3 programs): ACTIVE (5 programs, 10 uses): used in Gate B |

### 7.4 Regression Protection

Run the full existing test suite after each gap is closed. Gate C is the most sensitive component — the 7-pass pipeline and `_AMBIGUOUS_LEAD_TOKENS` guard have existing tests that must not regress when Gate B.7 is wired into `generator.py`. Any failure in Gate C tests after wiring B.7 indicates an incorrect insertion point in `generate_services()`.

---

## 8. Deployment and Configuration

### 8.1 Single-Worker Constraint

> **DEPLOYMENT RULE:** THE API_Layer SHALL NOT run with more than one Uvicorn worker until SSE event queues and WebSocket client state are migrated to Redis pub/sub. This is a hard architectural constraint, not a recommendation.

```bash
# CORRECT — single worker
uvicorn api.app:app --host 0.0.0.0 --port 8001 --workers 1

# WRONG — will silently break SSE streaming and progress tracking
uvicorn api.app:app --host 0.0.0.0 --port 8001 --workers 4
```

### 8.2 Required Environment Variables

| Variable | Provider | Required When |
|----------|----------|---------------|
| `OPENAI_API_KEY` | OpenAI | `provider = openai` in `generation_config.yaml` |
| `AZURE_OPENAI_KEY` | Azure | `provider = azure` |
| `AZURE_OPENAI_ENDPOINT` | Azure | `provider = azure` |
| `AWS_ACCESS_KEY_ID` | Bedrock | `provider = bedrock` |
| `AWS_SECRET_ACCESS_KEY` | Bedrock | `provider = bedrock` |
| `AWS_DEFAULT_REGION` | Bedrock | `provider = bedrock` (e.g. `us-east-1`) |

### 8.3 generation_config.yaml Required Fields

```yaml
base_package: com.acme.payroll    # MUST NOT be com.company.cobol
llm_provider: openai              # openai | azure | bedrock
model_id: gpt-4-turbo
max_tokens: 4096
temperature: 0.1
enable_pattern_learning: true
```

### 8.4 SQLGlot Dependency (DB2 Only)

The DB2 plugin's SQLGlot enrichment uses the **sqlglot** Python package (in-process):

```bash
pip install sqlglot
```

If the package is not installed, the plugin falls back to regex extraction automatically. Conversion continues — only DB2 SQL enrichment is degraded.

### 8.5 Startup Validation Sequence

1. Load `generation_config.yaml`
2. Validate `base_package != com.company.cobol` — `ConfigurationError` if default
3. Validate LLM env vars per provider — `ConfigurationError` if missing
4. Initialise `DialectRegistry` — auto-registers CICS, DB2, JCL, IMS placeholder
5. Log SQLGlot (pip) availability — log warning if `sqlglot` is not installed
6. Initialise `SelfLearningSystem` singleton
7. Confirm `wave_plan.json` readable — `RuntimeError` if missing
8. Start FastAPI on port 8001 with `--workers 1`

---

## 9. Requirements Traceability Matrix

Maps each requirement to the design section and implementation file responsible for satisfying it.

| Req | Title | Design Section | Primary File(s) | Priority |
|-----|-------|---------------|-----------------|----------|
| 1 | 9-Phase Pipeline Alignment | §2.1, §3.1 | `core/generator.py` | P0 |
| 2 | Gate C — 7-Pass Structural Repair | §2.2, §2.3 Layer 6 (Complete) | core/gate_c/structural_fixers.py | — |
| 3 | Gate C Sub-Module Architecture | §2.2, §2.5 (Complete) | core/gate_c/ | — |
| 4 | Gate D — 9-Component Semantic Healing | §2.2, §2.7 (Complete) | core/gate_d_integration.py | — |
| 5 | Gate B — Sub-Gates B.1–8 | §2.6, §3.2 | core/gate_b_cobolmath_arity_fix.py | P0 |
| 6 | Wave-Based Batch Conversion | §3.6, §3.7 | `core/wave_plan_consumer.py`, `core/batch_conversion_orchestrator.py` | P0 |
| 7 | JCL Dialect Plugin | §3.3 | `core/dialect/jcl_plugin.py` | P1 |
| 8 | LLM Provider Support | §3.5 | `core/llm_client.py` | P1 |
| 9 | Self-Learning Pattern System | §4.4 (Complete) | `core/self_learning/` | — |
| 10 | Pluggable Dialect Architecture | §3.3, §3.4 | `core/dialect/` | P1 |
| 11 | API Surface Alignment | §3.9 | `api/app.py` | P1 |
| 12 | Defense-in-Depth Error Prevention | §2.3 | Cross-cutting — all gates | — |
| 13 | Maven Multi-Module Output Structure | §4.5 | `generators/` | — |
| 14 | Phase 0 — IR Dedup + Shared Copybook | §3.1 | `core/shared_copybook_detector.py` | P0 |
| 15 | Phase 7 — Config + Batch + JCL Runners | §3.3 | `generators/config_generator.py` | P1 |
| 16 | Data Contract Compliance | §4.1, §3.8 | `core/generator.py` | P0 |
| 17 | Repository Generation — Three-Tier SQL | §2.1 (Complete) | `generators/repository_generator.py` | — |
| 18 | Entity Generation with Annotations | §2.1 (Complete) | `generators/entity_generator.py` | — |
| 19 | Startup Validation Sequence | §8.5 | `core/generator.py`, `api/app.py` | P0 |
| 20 | Error Handling Tiered Strategy | §5 | Cross-cutting — all components | P0 |
| 21 | Testing Coverage for New Components | §7 | `tests/` | P0 |

### 9.1 Implementation Priority Order

Ordered by dependency — each item should be complete before starting the next.

| # | Component | Design Section | Est. Effort | Priority |
|---|-----------|---------------|-------------|----------|
| 1 | `base_package` validation | §3.8 | 30 min | P0 |
| 2 | File-lock with exponential backoff | §3.6 | 2 hrs | P0 |
| 3 | BLOCKED cascade | §3.7 | 2 hrs | P0 |
| 4 | SharedCopybookDetector | §3.1 | 4 hrs | P0 |
| 5 | Gate B.7 CobolMath arity fix | §3.2 | 3 hrs | P0 |
| 6 | IMS plugin placeholder | §3.4 | 30 min | P1 |
| 7 | AWS Bedrock provider | §3.5 | 4 hrs | P1 |
| 8 | JCL dialect plugin | §3.3 | 3–4 days | P1 |
| 9 | `/batch/*` API endpoints | §3.9 | 4 hrs | P2 |

---

*Conversion Engine Design Document — HLD v7.0 Alignment*
