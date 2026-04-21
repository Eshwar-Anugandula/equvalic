# Design Document: Deep Agent Deployment

**Version:** 1.2
**Date:** March 2026
**Status:** Reviewed
**Changelog from v1.1:**
- Fix 9 (Significant): Added `## Agent Framework Decisions` section documenting the framework choice for each of the five agents — None for Gate B (custom loop), LangGraph for Gate D (real state machine with two action paths, rollback, and per-node observability), None for Idiomatic (zero LLM, pure AST), None for Documentation (single call), None for Consistency (deterministic + one call). Updated Component §3 (GateDDeepAgent) to use LangGraph: added `GateDState` TypedDict, `build_gate_d_graph()` reference, LangGraph-aware method signatures (`_observe`, `_plan`, `_act` take and return `GateDState`; `_should_continue` is the conditional edge), `halt` field propagation, and explicit statement that `LLMClient` is not replaced.

**Changelog from v1.0→v1.1:**
- Fix 1 (Critical): Component §5 — Removed incomplete `MethodDocPlan` definition missing `has_stop_run` and `has_cics_return`; replaced with canonical reference to Data Models section. Prevents AC 5.3 (`@throws CobolStopRunException`) from silently failing.
- Fix 2 (Critical): Component §6 — Removed incomplete `ConsistencyFinding` definition missing `touches_public_api`; replaced with canonical reference to Data Models section. Prevents `_determine_compile_scope()` from defaulting to file-level compile for all patches.
- Fix 3 (Critical): `GateBDeepAgent._classify_error()` — Replaced empty stub with full pattern specification: ordered matching rules for all seven error types, explicit `cannot find symbol` disambiguation logic between WRONG_ENTITY_GETTER / WRONG_CTX_GETTER / MISSING_IMPORT via AST receiver-type lookup, and new `_resolve_receiver_type()` helper contract.
- Fix 4 (Significant): `DocumentationAgent.enrich()` — Replaced ambiguous docstring with explicit caller-responsibility contract: `enrich()` never mutates `blueprint` in-place; caller (`ServiceGenerator.generate_service()`) merges the resolved plan into each paragraph's B.1 prompt; async and sync code paths both shown inline.
- Fix 5 (Significant): `IdiomaticTransformation` Protocol — Added `traversal_order` attribute (default `"depth_first"`); added `T1CobolMathToBigDecimal` concrete class with explicit depth-first post-order traversal rationale, `CONVERTIBLE_METHODS` / `PRESERVED_METHODS` constants, and `walk_depth_first` usage requirement.
- Fix 6 (Significant): Properties section — Added Property 29 (atomic write, validates AC 3.9/3.10), Property 30 (observe→plan→act order, validates AC 3.2), Property 31 (seven tools exactly, validates AC 3.6/3.7). Updated test file map and property count (28 → 31).
- Fix 7 (Minor): `GateDTools.rollback_file()` — Added explicit False-return contract: caller must treat False as non-recoverable, halt all further fixes, and mark the program for MANUAL_REVIEW. Strengthened Property 11 to cover the False-return obligation.
- Fix 8 (Minor): Configuration Schema — Added Configuration Validation Rules table with valid ranges, rejected examples, and rationale for every agent config key. Updated Property 27 to reference the table so the property is concretely testable.

---

## Overview

This design specifies the architecture and integration of five deep agents into the COBOL-to-Java conversion engine pipeline. The agents target three quality dimensions that the current pipeline underserves:

1. **Functional accuracy** (~85–90% → 95%+): Gate B Deep Agent (compiler-feedback loop) and Gate D Deep Agent (IR ground truth cross-referencing)
2. **Idiomatic quality** (~50–60% → 85%+): Idiomatic Refactoring Agent (deterministic AST transformations)
3. **Readability** (~60–65% → 85%+): Business Rule Documentation Agent (Javadoc, naming hints, inline comments)
4. **Cross-program consistency**: Cross-Program Consistency Agent (cohort-scoped post-wave enforcement)

All five agents integrate into the existing `ConversionEngine` pipeline and `WavePlanConsumer` ThreadPoolExecutor model. Per-program agents (Gate B, Idiomatic, Documentation, Gate D) run within each worker thread. The Consistency Agent runs as a post-wave step after all workers complete.

A complexity tiering system (SIMPLE/STANDARD/COMPLEX) computed from IR metrics governs agent depth — simple programs get shallow processing, complex programs get full-depth treatment.

---

## Architecture

### Pipeline Integration Points

```
Phase 0: IR Load + EnhancedVariableRegistry + Complexity Tier Computation
    │
Phase 2–4: Entity/DTO/Config/Blueprint generation
    │
Phase 4.5: Documentation Agent (async Future for SIMPLE/STANDARD, sync for COMPLEX)
    │
Phase 5 B.1: Service generation (LLM) — skipped if self-learning score >= 0.6
    │
Phase 5 B.2: Gate B Deep Agent (replaces static Reviewer Agent)
    │         compile → classify → correct → recompile loop
    │
Phase 5 B.3–B.8: Existing sanitizers (unchanged)
    │
Phase 5.5: Idiomatic Refactoring Agent (AST transforms, zero LLM)
    │
Phase 6–8: Gate C, compilation healing, testing
    │
Phase 9: Gate D Deep Agent (replaces 4-phase LLM Governor)
    │       observe → plan → act loop with 7 tools
    │
Post-Wave: Cross-Program Consistency Agent (cohort-scoped)
```

### Component Diagram

```
┌─────────────────────────────────────────────────────────────────────────┐
│                        WavePlanConsumer.convert_wave()                   │
│                                                                         │
│  ┌─────────────────────────────────────────────────────────────────┐    │
│  │  ThreadPoolExecutor (1–16 workers)                              │    │
│  │                                                                 │    │
│  │  Per-Worker Thread:                                             │    │
│  │  ┌──────────────────────────────────────────────────────────┐   │    │
│  │  │ ConversionEngine.generate_all()                          │   │    │
│  │  │                                                          │   │    │
│  │  │  Phase 0: compute_complexity_tier(ir_data) ──────────┐   │   │    │
│  │  │                                                      │   │   │    │
│  │  │  Phase 4.5: DocumentationAgent.enrich(blueprint) ──┐ │   │   │    │
│  │  │    (async Future or sync based on tier)            │ │   │   │    │
│  │  │                                                    │ │   │   │    │
│  │  │  Phase 5 B.1: ServiceGenerator.generate_service()  │ │   │   │    │
│  │  │    (merges doc plan if Future resolved)            │ │   │   │    │
│  │  │                                                    │ │   │   │    │
│  │  │  Phase 5 B.2: GateBDeepAgent.run()                │ │   │   │    │
│  │  │    javac → classify → correct → recompile         │ │   │   │    │
│  │  │                                                    │ │   │   │    │
│  │  │  Phase 5.5: IdiomaticAgent.refactor()             │ │   │   │    │
│  │  │    T4→T3→T1→T5→T2→T6→T7 (tier-gated)            │ │   │   │    │
│  │  │                                                    │ │   │   │    │
│  │  │  Phase 9: GateDDeepAgent.run()                    │ │   │   │    │
│  │  │    observe→plan→act with 7 tools                  │ │   │   │    │
│  │  └──────────────────────────────────────────────────────┘   │    │
│  └─────────────────────────────────────────────────────────────────┘    │
│                                                                         │
│  Post-Wave: ConsistencyAgent.scan_wave(wave_programs)                   │
│    cohort building → 4 scan phases → patch → module compile             │
└─────────────────────────────────────────────────────────────────────────┘

Shared Resources (thread-safe):
  ┌──────────────────────────┐  ┌──────────────────────────────┐
  │ tree-sitter Language Def │  │ EnhancedVariableRegistry     │
  │ (immutable, shared)      │  │ (read-only after Phase 0)    │
  └──────────────────────────┘  └──────────────────────────────┘
  ┌──────────────────────────┐  ┌──────────────────────────────┐
  │ Stub .class files        │  │ PostCompilationHealingModule  │
  │ (generated once/wave)    │  │ (stateless, thread-safe)     │
  └──────────────────────────┘  └──────────────────────────────┘

Per-Thread Resources:
  ┌──────────────────────────┐
  │ JavaAstService Parser    │
  │ (one Parser per thread)  │
  └──────────────────────────┘
```

### Thread Safety Model

The existing `WavePlanConsumer` uses `ThreadPoolExecutor` with 1–16 workers. The deep agents follow this model:

- **Shared immutable**: tree-sitter language definition (`.so` grammar artifact), compiled stub `.class` files, `EnhancedVariableRegistry` (read-only after Phase 0 finalization)
- **Per-thread mutable**: `JavaAstService` parser instance (tree-sitter `Parser` is not thread-safe), `MethodCompileCache`, per-program file snapshots
- **No cross-worker sync**: All per-program agents operate on isolated file sets within a single worker thread
- **Post-wave barrier**: `ConsistencyAgent` runs only after `ThreadPoolExecutor` completes all futures — natural barrier from `as_completed()` loop

---

## Agent Framework Decisions

Each agent was evaluated against a common question: does the complexity of the agent's control flow justify a framework, or does it add overhead without value? The decisions are recorded here as explicit, reviewable choices — not defaults.

| Agent | Framework | Decision Rationale |
|---|---|---|
| Gate B Deep Agent | **None — custom loop** | The control flow is a bounded 3-iteration loop with 6 tools and a circuit breaker. This is ~60 lines of Python. A framework adds a state graph, node wrappers, and observability plumbing that exceeds the value it returns for a loop this simple. |
| Gate D Deep Agent | **LangGraph** | The observe→plan→act loop is a real state machine: two distinct action paths (mechanical healer vs. LLM regeneration), per-iteration rollback logic, and per-node observability requirements. LangGraph earns its place here — the design already describes a state graph and the framework's node-level tracing directly satisfies the observability requirement. |
| Idiomatic Refactoring Agent | **None — zero LLM** | Pure AST transforms verified by `javac`. No LLM call is made, so no LLM framework is relevant. The agent is a pipeline of deterministic functions. |
| Documentation Agent | **None — single call** | One batched LLM call returns structured JSON. The entire implementation is `json.loads(llm_client.generate(prompt))` plus a Future wrapper for async dispatch. A framework would wrap a single function call. |
| Consistency Agent | **None — deterministic + one LLM call** | The cohort scan is fully deterministic. The patch phase is fully deterministic. One LLM call is made for the analysis summary. There is no loop, no branching state, and no rollback in the LLM path. |

### LangGraph Integration — Gate D Deep Agent

Gate D is the only agent that uses LangGraph. The integration does not replace the `LLMClient` — all LLM calls continue to go through the existing `LLMClient` abstraction. LangGraph provides the state graph, node execution, and edge routing only.

**State graph:**

```
                    ┌──────────┐
         ┌─────────▶│  OBSERVE │◀────────────────────┐
         │          └────┬─────┘                     │
         │               │ errors list                │
         │          ┌────▼─────┐                     │
         │          │   PLAN   │                     │
         │          └────┬─────┘                     │
         │               │ action plan                │
         │          ┌────▼─────┐                     │
         │          │   ACT    │                     │
         │          └────┬─────┘                     │
         │               │                           │
         │    ┌──────────▼──────────┐                │
         │    │  errors remaining?  │                │
         │    └──────────┬──────────┘                │
         │      yes  ◀───┘   no ──▶ END              │
         │               │                           │
         │    ┌──────────▼──────────┐                │
         └────│ below max_iterations│────────────────┘
              └─────────────────────┘
                no: END with remaining errors flagged
```

**ACT node — two action paths:**

```
ACT
├── mechanical error (MISSING_IMPORT, DUPLICATE_VARIABLE, …)
│     └── tools.apply_deterministic_healer(error)   ← no LLM call
└── semantic error (wrong business logic, wrong transaction boundary, …)
      ├── tools.read_ir_for_method(method)
      ├── tools.query_variable_registry(field) × N fields
      ├── llm_client.generate(targeted_prompt)      ← LLM call
      └── tools.write_java_file(path, result)       ← atomic write
```

**Node responsibilities:**

| Node | Responsibility | Tools used |
|---|---|---|
| OBSERVE | Run `mvn compile`, parse error list into structured `CompileError` objects | `compile_module` |
| PLAN | Classify each error (mechanical vs. semantic), cross-reference IR, produce ordered action plan | `read_ir_for_method`, `query_variable_registry` |
| ACT | Execute plan: delegate mechanical errors to healer, regenerate semantic errors from IR; snapshot before first write; rollback on regression | `apply_deterministic_healer`, `read_java_file`, `write_java_file`, `rollback_file` |

**LangGraph configuration:**

```python
from langgraph.graph import StateGraph, END
from typing import TypedDict, List

class GateDState(TypedDict):
    errors: List[dict]          # current compile error list
    plan: List[dict]            # current action plan
    iteration: int              # loop counter
    fixed_count: int            # cumulative fixes applied
    manual_review: List[str]    # methods flagged for manual review
    halt: bool                  # True when rollback_file() returns False

def build_gate_d_graph(agent: 'GateDDeepAgent') -> StateGraph:
    graph = StateGraph(GateDState)

    graph.add_node("observe", agent._observe)
    graph.add_node("plan",    agent._plan)
    graph.add_node("act",     agent._act)

    graph.set_entry_point("observe")
    graph.add_edge("observe", "plan")
    graph.add_edge("plan", "act")

    graph.add_conditional_edges(
        "act",
        agent._should_continue,   # returns "observe" | END
        {"observe": "observe", END: END},
    )

    return graph.compile()

# _should_continue routing logic:
#   → END   if errors == [] (compile clean)
#   → END   if iteration >= max_iterations
#   → END   if state['halt'] is True  (rollback_file() returned False)
#   → END   if no progress in last iteration (fixed_count unchanged)
#   → observe  otherwise
```

**Why LangGraph and not a plain while-loop:**

A plain `while errors and iteration < max_iterations` loop would be functionally equivalent for the happy path. LangGraph adds value in three specific ways for Gate D:

1. **Per-node tracing**: Each OBSERVE/PLAN/ACT execution is a traceable event. When a conversion job fails, the trace shows exactly which node failed, what the error list was at entry, and what the plan produced — without any custom logging code.
2. **State immutability between nodes**: LangGraph passes a new state dict to each node rather than mutating shared instance variables. This eliminates a class of bugs where a partially-updated `self._error_history` affects the next iteration's PLAN before ACT completes.
3. **Edge routing as explicit contract**: The conditional edge from ACT makes the loop-termination conditions a first-class, reviewable part of the graph definition — not buried in a loop body. Adding a new termination condition (e.g., `halt` on failed rollback) is a one-line edge change, not a search-and-patch of loop logic.

**What LangGraph does NOT do here:**

- It does not provide or replace the `LLMClient`. All `llm_client.generate()` calls go through the existing abstraction unchanged.
- It does not manage tools. `GateDTools` is a plain Python class; LangGraph nodes call its methods directly.
- It does not add retry logic. Retries are handled by the OBSERVE→ACT loop itself.

---

## Components and Interfaces

### 1. ComplexityTierClassifier

Computes the complexity tier for a program from IR metrics. Called once per program at Phase 5 entry.

```python
from enum import Enum
from dataclasses import dataclass

class ComplexityTier(Enum):
    SIMPLE = "SIMPLE"
    STANDARD = "STANDARD"
    COMPLEX = "COMPLEX"

@dataclass
class TierResult:
    tier: ComplexityTier
    cyclomatic_complexity: int
    paragraph_count: int

class ComplexityTierClassifier:
    def classify(self, ir_data: dict) -> TierResult:
        """Priority-ordered evaluation: COMPLEX first, SIMPLE second, STANDARD last."""
        cc = self._compute_cyclomatic_complexity(ir_data)
        pc = self._count_paragraphs(ir_data)

        if cc > 15 or pc > 100:
            tier = ComplexityTier.COMPLEX
        elif cc < 5 and pc < 20:
            tier = ComplexityTier.SIMPLE
        else:
            tier = ComplexityTier.STANDARD

        return TierResult(tier=tier, cyclomatic_complexity=cc, paragraph_count=pc)

    def _compute_cyclomatic_complexity(self, ir_data: dict) -> int:
        """Sum cyclomatic complexity across all paragraphs."""
        ...

    def _count_paragraphs(self, ir_data: dict) -> int:
        """Count paragraphs in the IR procedure division."""
        ...
```

### 2. GateBDeepAgent

Compiler-feedback loop at Phase 5 B.2. Replaces the static Reviewer Agent (`_run_reviewer_agent_on_service`).

```python
from dataclasses import dataclass, field
from typing import List, Dict, Optional
from enum import Enum

class GateBErrorType(Enum):
    WRONG_ENTITY_GETTER = "WRONG_ENTITY_GETTER"
    WRONG_CTX_GETTER = "WRONG_CTX_GETTER"
    TYPE_MISMATCH = "TYPE_MISMATCH"
    MISSING_IMPORT = "MISSING_IMPORT"
    WRONG_SIGNATURE = "WRONG_SIGNATURE"
    SCOPE_ERROR = "SCOPE_ERROR"
    SYNTAX_ERROR = "SYNTAX_ERROR"  # catch-all, evaluated last

@dataclass
class GateBResult:
    service_code: str
    compile_clean: bool
    iterations_used: int
    stubbed_methods: List[str] = field(default_factory=list)
    errors_fixed: int = 0
    stop_ship: bool = False  # True when stubbed_methods >= stub_budget

@dataclass
class MethodCompileCache:
    """Tracks methods that have passed javac — excluded from recompilation."""
    clean_methods: set = field(default_factory=set)

    def mark_clean(self, method_name: str):
        self.clean_methods.add(method_name)

    def is_clean(self, method_name: str) -> bool:
        return method_name in self.clean_methods

class GateBDeepAgent:
    def __init__(self, config: dict, llm_client, enhanced_registry,
                 blueprint: dict, ir_data: dict, classpath: str,
                 compile_fn, tier: ComplexityTier):
        self.config = config
        self.llm_client = llm_client
        self.enhanced_registry = enhanced_registry
        self.blueprint = blueprint
        self.ir_data = ir_data
        self.classpath = classpath
        self.compile_fn = compile_fn  # javac or docker_maven fallback
        self.tier = tier
        self.method_cache = MethodCompileCache()
        self._error_history: Dict[str, List[GateBErrorType]] = {}  # method -> [errors seen]

    def run(self, service_code: str) -> GateBResult:
        """Main entry: compile → classify → correct → recompile loop."""
        ...

    def _get_max_iterations(self) -> int:
        tier_map = {
            ComplexityTier.SIMPLE: 0,   # single check, no loop
            ComplexityTier.STANDARD: self.config.get('standard_max_iterations', 3),
            ComplexityTier.COMPLEX: self.config.get('complex_max_iterations', 3),
        }
        return tier_map[self.tier]

    def _get_compile_timeout(self) -> int:
        tier_map = {
            ComplexityTier.SIMPLE: self.config.get('simple_compile_timeout_ms', 5000),
            ComplexityTier.STANDARD: self.config.get('standard_compile_timeout_ms', 10000),
            ComplexityTier.COMPLEX: self.config.get('complex_compile_timeout_ms', 20000),
        }
        return tier_map[self.tier]

    def _classify_error(self, error: dict) -> GateBErrorType:
        """Classify a javac CompileError into a GateBErrorType.

        Evaluation order is strict: specific patterns are tested first,
        SYNTAX_ERROR is returned as the catch-all if none match.

        Pattern matching rules (evaluated in this order):
        ─────────────────────────────────────────────────────────────────
        1. SCOPE_ERROR
           javac message: "variable X might not have been initialized"
           Match: error['message'].startswith("variable ") and
                  "might not have been initialized" in error['message']

        2. WRONG_ENTITY_GETTER
           javac message: "cannot find symbol" where the call site receiver
           is an @Entity class (not a ProgramContext DTO).
           Match: "cannot find symbol" in error['message'] AND
                  _resolve_receiver_type(error) in self._entity_class_names

           NOTE: WRONG_ENTITY_GETTER and WRONG_CTX_GETTER both originate
           from "cannot find symbol". The discriminator is the receiver type
           at the error's call site, resolved via AST lookup:
             - Receiver is a class annotated @Entity → WRONG_ENTITY_GETTER
             - Receiver is a ProgramContext DTO subclass → WRONG_CTX_GETTER
             - Receiver is a bare class name (no method call) → MISSING_IMPORT
           _resolve_receiver_type() uses the error line number to locate the
           AST node and inspect the declared type of the object before the
           dot operator. If receiver type cannot be determined, fall through
           to SYNTAX_ERROR.

        3. WRONG_CTX_GETTER
           javac message: "cannot find symbol" where the call site receiver
           is a ProgramContext DTO subclass.
           Match: "cannot find symbol" in error['message'] AND
                  _resolve_receiver_type(error) in self._ctx_class_names

        4. MISSING_IMPORT
           javac message: "cannot find symbol" where the symbol is a bare
           class name (no receiver — it is the receiver itself).
           Match: "cannot find symbol" in error['message'] AND
                  _resolve_receiver_type(error) is None  # top-level name
           Handling: delegate to B.8 deterministically, no LLM call.

        5. TYPE_MISMATCH
           javac messages: "incompatible types" OR "method X in class Y
           cannot be applied to given types"
           Match: "incompatible types" in error['message'] OR
                  ("cannot be applied to given types" in error['message']
                   AND "@Override" NOT in error context line)

        6. WRONG_SIGNATURE
           javac messages: "method does not override or implement a method
           from a supertype" OR "method X in class Y cannot be applied"
           where the method has @Override in its declaration.
           Match: "does not override" in error['message'] OR
                  ("cannot be applied to given types" in error['message']
                   AND "@Override" in error context line)

        7. SYNTAX_ERROR  (catch-all — evaluated last)
           Matches any error not captured by rules 1–6, including:
           "missing return statement", "unreachable statement",
           "';' expected", "illegal start of expression",
           "reached end of file while parsing", and all others.
           Strategy: re-generate the failing method from COBOL IR ground truth.
        ─────────────────────────────────────────────────────────────────
        """
        msg = error.get('message', '')

        if 'might not have been initialized' in msg:
            return GateBErrorType.SCOPE_ERROR

        if 'cannot find symbol' in msg:
            receiver = self._resolve_receiver_type(error)
            if receiver in self._entity_class_names:
                return GateBErrorType.WRONG_ENTITY_GETTER
            if receiver in self._ctx_class_names:
                return GateBErrorType.WRONG_CTX_GETTER
            if receiver is None:
                return GateBErrorType.MISSING_IMPORT
            # cannot find symbol with unknown receiver → catch-all
            return GateBErrorType.SYNTAX_ERROR

        context_line = error.get('context_line', '')
        if 'incompatible types' in msg:
            return GateBErrorType.TYPE_MISMATCH
        if 'cannot be applied to given types' in msg:
            if '@Override' in context_line:
                return GateBErrorType.WRONG_SIGNATURE
            return GateBErrorType.TYPE_MISMATCH
        if 'does not override' in msg:
            return GateBErrorType.WRONG_SIGNATURE

        return GateBErrorType.SYNTAX_ERROR  # exhaustive catch-all

    def _resolve_receiver_type(self, error: dict) -> Optional[str]:
        """Return the declared class name of the receiver at the error call site.

        Uses the AST at error['line_number'] to locate the method invocation
        node and inspect the type of the object before the dot operator.
        Returns None when the symbol is a bare class name (MISSING_IMPORT case)
        or when the AST lookup cannot determine the receiver.
        """
        ...

    def _generate_correction_prompt(self, method: str, error_type: GateBErrorType,
                                     error: dict) -> str:
        """Build targeted correction prompt based on error type."""
        ...

    def _stub_method(self, method_name: str) -> str:
        """Replace method body with UnsupportedOperationException."""
        ...

    def _should_use_incremental(self, iteration: int) -> bool:
        """Incremental compilation from iteration 2 onward."""
        return iteration >= 2
```

### 3. GateDDeepAgent

Observe→plan→act loop at Phase 9 with 7 tools. Replaces the 4-phase LLM Governor. Implemented using LangGraph — see **Agent Framework Decisions § LangGraph Integration** for the full state graph, node responsibilities, `GateDState` schema, `build_gate_d_graph()`, and the rationale for why LangGraph is justified here and not for the other four agents.

```python
from langgraph.graph import END
from typing import TypedDict

class GateDState(TypedDict):
    errors: List[dict]       # current compile error list
    plan: List[dict]         # current action plan
    iteration: int           # loop counter
    fixed_count: int         # cumulative fixes applied
    manual_review: List[str] # methods flagged for manual review
    halt: bool               # True when rollback_file() returns False

@dataclass
class GateDResult:
    success: bool
    iterations_used: int
    errors_fixed: int
    manual_review_methods: List[str] = field(default_factory=list)

class GateDTools:
    """Seven tools available to the Gate D agent.

    All file writes go through write_java_file() (atomic rename).
    All rollbacks go through rollback_file() — callers MUST check
    the return value and set state['halt'] = True if False.
    """

    def __init__(self, project_path: str, healing_module, enhanced_registry,
                 ir_data: dict):
        self.project_path = project_path
        self.healing_module = healing_module
        self.enhanced_registry = enhanced_registry
        self.ir_data = ir_data
        self._snapshots: Dict[int, Dict[str, str]] = {}  # iteration -> {path: content}

    def compile_module(self, timeout_ms: int = 30000) -> List[dict]:
        """Run mvn compile, return structured error list."""
        ...

    def read_java_file(self, file_path: str) -> str:
        """Read a Java source file."""
        ...

    def write_java_file(self, file_path: str, content: str) -> bool:
        """Atomic write: write to temp file in same directory, then rename.

        Returns True on success. Never truncates in place — guarantees
        no partial-write state is visible to concurrent readers.
        """
        ...

    def rollback_file(self, file_path: str, iteration: int) -> bool:
        """Restore file_path to its content as captured at the start of iteration.

        Returns True if the rollback succeeded and the file now contains the
        snapshot content.

        Returns False if no snapshot exists for the given iteration (i.e.,
        snapshot_iteration() was not called before the act step of that
        iteration, or the snapshot was cleared). A False return indicates a
        non-recoverable state — the caller SHALL treat it as a fatal error
        for this program, halt all further fix attempts, log the condition
        with the program name and iteration number, and mark the program
        for MANUAL_REVIEW. The agent SHALL NOT continue applying fixes to
        any file in the current program after rollback_file() returns False.

        Note: rollback always overwrites the current file content, even if
        the file has been partially modified. It uses the same atomic
        write-then-rename path as write_java_file() to avoid leaving a
        corrupted file on a mid-rollback crash.
        """
        ...

    def read_ir_for_method(self, method_name: str) -> Optional[dict]:
        """Retrieve the COBOL IR paragraph for a method."""
        ...

    def query_variable_registry(self, field_name: str) -> Optional[dict]:
        """Query EnhancedVariableRegistry for authoritative Java type."""
        ...

    def apply_deterministic_healer(self, error: dict) -> Optional[dict]:
        """Delegate mechanical error to PostCompilationHealingModule."""
        ...

    def snapshot_iteration(self, iteration: int, file_paths: List[str]):
        """Snapshot all modifiable files before any act step in this iteration."""
        ...

class GateDDeepAgent:
    """Observe→plan→act loop agent powered by LangGraph.

    LangGraph manages state transitions between OBSERVE, PLAN, and ACT nodes.
    The LLMClient is NOT replaced — all LLM calls go through self.llm_client
    exactly as in every other agent. LangGraph provides the state graph,
    per-node tracing, and conditional edge routing only.

    See Agent Framework Decisions § LangGraph Integration for the full state
    graph diagram, node responsibilities, and build_gate_d_graph().
    """

    def __init__(self, config: dict, llm_client, tools: GateDTools,
                 tier: ComplexityTier):
        self.config = config
        self.llm_client = llm_client
        self.tools = tools
        self.tier = tier
        self._error_history: Dict[str, int] = {}  # error_signature -> count
        self._graph = build_gate_d_graph(self)    # compiled LangGraph StateGraph

    def run(self) -> GateDResult:
        """Invoke the compiled LangGraph and return the final result."""
        initial_state: GateDState = {
            "errors": [], "plan": [], "iteration": 0,
            "fixed_count": 0, "manual_review": [], "halt": False,
        }
        final_state = self._graph.invoke(initial_state)
        return GateDResult(
            success=len(final_state["errors"]) == 0,
            iterations_used=final_state["iteration"],
            errors_fixed=final_state["fixed_count"],
            manual_review_methods=final_state["manual_review"],
        )

    def _observe(self, state: GateDState) -> GateDState:
        """LangGraph node: run compile, parse structured error list."""
        ...

    def _plan(self, state: GateDState) -> GateDState:
        """LangGraph node: classify errors, cross-reference IR, produce action plan."""
        ...

    def _act(self, state: GateDState) -> GateDState:
        """LangGraph node: execute fixes, snapshot before first write, rollback on regression.

        Sets state['halt'] = True and returns immediately if rollback_file() returns False.
        """
        ...

    def _should_continue(self, state: GateDState) -> str:
        """LangGraph conditional edge: returns 'observe' to continue or END to exit.

        Exits when: errors empty, max_iterations reached, halt flag set,
        or no progress made in last iteration (fixed_count unchanged).
        """
        if not state["errors"] or state["halt"]:
            return END
        if state["iteration"] >= self.config.get("max_iterations", 5):
            return END
        return "observe"

    def _is_mechanical(self, error: dict) -> bool:
        """Check if error is deterministic (MISSING_IMPORT, DUPLICATE_VARIABLE, etc.)."""
        ...
```

### 4. IdiomaticAgent

Deterministic AST-based refactoring at Phase 5.5. Zero LLM calls.

```python
from typing import Protocol

class IdiomaticTransformation(Protocol):
    """Protocol for AST-based transformations.

    Traversal order:
      The default traversal order for Protocol implementations is
      DEPTH-FIRST (post-order: children processed before parents).
      This is mandatory for T1 (CobolMath → BigDecimal) because nested
      CobolMath calls must have their inner nodes converted before the outer
      node is visited. Pre-order (top-down) traversal on T1 produces an
      invalid intermediate state where inner CobolMath calls remain as
      arguments to a BigDecimal receiver.

      Concrete implementations that do not involve nested call sites (T2–T7)
      MAY use pre-order traversal if depth-first provides no benefit, but
      MUST document the chosen traversal order in their class docstring.
    """
    name: str
    traversal_order: str  # "depth_first" (default) or "pre_order"

    def applies_to(self, node) -> bool:
        """Return True if this transformation applies to the given AST node."""
        ...

    def transform(self, source: str, ast_service) -> str:
        """Apply transformation to source, using ast_service for AST parsing.

        For depth_first implementations: ast_service.walk_depth_first(root)
        must be used to ensure children are visited before parents.
        For pre_order implementations: ast_service.walk_pre_order(root).
        """
        ...


class T1CobolMathToBigDecimal:
    """Replaces CobolMath arithmetic calls with BigDecimal fluent equivalents.

    Traversal: DEPTH-FIRST (post-order) — mandatory.
    Rationale: nested CobolMath calls like
      CobolMath.subtract(CobolMath.subtract(a, b), c)
    must have the inner call converted first, producing
      a.subtract(b)
    before the outer call is visited, producing the final
      a.subtract(b).subtract(c)
    Pre-order traversal would attempt to convert the outer call first,
    encountering an unconverted CobolMath argument and producing invalid code.

    Preserved unchanged: CobolMath.divideRounded and all other ROUNDED
    variants — these encode COBOL ROUNDED clause semantics with no clean
    BigDecimal equivalent.
    """
    name = 'T1'
    traversal_order = 'depth_first'

    CONVERTIBLE_METHODS = {'add', 'subtract', 'multiply', 'divide'}
    PRESERVED_METHODS = {'divideRounded'}  # never transformed

    def applies_to(self, node) -> bool:
        """True for CobolMath.<convertible_method>(...) call nodes."""
        ...

    def transform(self, source: str, ast_service) -> str:
        """Walk depth-first, replace each CobolMath call with BigDecimal fluent."""
        ...

@dataclass
class IdiomaticRefactoringResult:
    source: str
    transformations_applied: List[str]
    compile_verified: bool  # always True — discarded if compile fails

class IdiomaticAgent:
    # Ordered execution: T4, T3, T1, T5, T2, T6, T7
    TRANSFORM_ORDER = ['T4', 'T3', 'T1', 'T5', 'T2', 'T6', 'T7']

    # Tier-gated transform sets
    TIER_TRANSFORMS = {
        ComplexityTier.SIMPLE: {'T4', 'T3', 'T1', 'T5'},
        ComplexityTier.STANDARD: {'T4', 'T3', 'T1', 'T5', 'T2', 'T6', 'T7'},
        ComplexityTier.COMPLEX: {'T4', 'T3', 'T1'},
    }

    # Transforms skipped for high-complexity methods
    HIGH_COMPLEXITY_SKIP = {'T2', 'T6', 'T7'}

    def __init__(self, config: dict, ast_service, compile_fn,
                 tier: ComplexityTier):
        self.config = config
        self.ast_service = ast_service  # per-thread JavaAstService instance
        self.compile_fn = compile_fn
        self.tier = tier
        self.complexity_threshold = config.get('complexity_threshold', 15)
        self.large_file_threshold = config.get('large_file_threshold', 200)
        self.chunk_size = config.get('chunk_size', 20)

    def refactor(self, source: str, classpath: str) -> IdiomaticRefactoringResult:
        """Apply tier-gated transformations with compile-before-commit."""
        ...

    def _get_allowed_transforms(self) -> List[str]:
        """Filter TRANSFORM_ORDER by tier allowlist and config toggles."""
        ...

    def _apply_chunked(self, source: str, transform_name: str,
                       classpath: str) -> str:
        """For >200 method files: apply in chunks of 20, compile per chunk."""
        ...
```

### 5. DocumentationAgent

Async blueprint enrichment at Phase 4.5.

```python
from concurrent.futures import Future
from dataclasses import dataclass

# Canonical data models: see Data Models § DocumentationPlan (detailed)
# MethodDocPlan and DocumentationPlan are defined there with all fields,
# including has_stop_run and has_cics_return which drive @throws tag emission.
# Do NOT redefine them here — use the Data Models definitions directly.

class DocumentationAgent:
    def __init__(self, config: dict, llm_client, tier: ComplexityTier):
        self.config = config
        self.llm_client = llm_client
        self.tier = tier
        self.temperature = config.get('temperature', 0.2)
        self.max_tokens = config.get('max_tokens', 2000)

    def enrich(self, blueprint: dict, ir_data: dict,
               program_summary: dict) -> 'Future[DocumentationPlan] | DocumentationPlan':
        """Submit a batched LLM call and return the result handle.

        CONTRACT — caller-responsibility model:
          enrich() does NOT mutate blueprint in-place. It returns either a
          Future (SIMPLE/STANDARD tiers) or a resolved DocumentationPlan
          (COMPLEX tier). The caller — ServiceGenerator.generate_service() —
          is responsible for merging the plan into each paragraph's B.1 prompt
          at the point of generation:

            # SIMPLE / STANDARD: async path
            doc_future = documentation_agent.enrich(blueprint, ir_data, summary)
            for paragraph in blueprint['paragraphs']:
                doc_plan = None
                if doc_future.done():           # non-blocking check
                    try:
                        doc_plan = doc_future.result()
                    except ValueError:          # malformed JSON — AC 5.9
                        logger.warning(...)
                prompt = build_b1_prompt(paragraph, doc_plan=doc_plan)
                service_code += llm.generate(prompt)

            # COMPLEX: sync path — doc_plan always available before B.1
            doc_plan = documentation_agent.enrich(blueprint, ir_data, summary)
            for paragraph in blueprint['paragraphs']:
                prompt = build_b1_prompt(paragraph, doc_plan=doc_plan)
                service_code += llm.generate(prompt)

        SIMPLE / STANDARD tiers: returns Future[DocumentationPlan].
          The LLM call is submitted to a thread-pool executor immediately.
          B.1 generation proceeds without waiting. Each paragraph checks
          doc_future.done() before building its prompt — non-blocking.

        COMPLEX tier: returns a resolved DocumentationPlan directly (sync).
          The LLM call is made on the calling thread before returning.
          B.1 generation always has the full doc plan available.

        In both paths, enrich() never mutates the blueprint dict passed in.
        """
        ...

    def _build_prompt(self, blueprint: dict, ir_data: dict,
                      program_summary: dict) -> str:
        """Single batched LLM prompt covering all methods."""
        ...

    def _parse_response(self, response: str) -> DocumentationPlan:
        """Parse structured JSON response. Raises ValueError on malformed JSON."""
        ...

    def _strip_cobol_prefix(self, field_name: str) -> str:
        """Strip WS- and WS_ prefixes, convert to camelCase."""
        ...
```

### 6. ConsistencyAgent

Post-wave cohort-scoped consistency enforcement.

```python
# Canonical data models: see Data Models § ConsistencyReport (detailed)
# ConsistencyFinding and ConsistencyReport are defined there with all fields,
# including touches_public_api which drives _determine_compile_scope().
# Do NOT redefine them here — use the Data Models definitions directly.

@dataclass
class ConsistencyReport:
    wave_id: str
    cohorts_scanned: int
    findings: List[ConsistencyFinding]
    patches_applied: int
    patches_rolled_back: int

class ConsistencyAgent:
    def __init__(self, config: dict, wave_plan: dict, llm_client,
                 compile_fn):
        self.config = config
        self.wave_plan = wave_plan
        self.llm_client = llm_client
        self.compile_fn = compile_fn
        self.max_cohort_size = config.get('max_cohort_size', 30)
        self.min_cohort_size = config.get('min_cohort_size', 2)

    def scan_wave(self, wave_programs: List[dict],
                  project_path: str) -> ConsistencyReport:
        """Main entry: build cohorts → scan → patch → compile verify."""
        ...

    def _build_cohorts(self, programs: List[dict]) -> List[List[str]]:
        """Connected component analysis on sharing graph."""
        ...

    def _split_large_cohort(self, cohort: List[str]) -> List[List[str]]:
        """Split cohorts exceeding max_cohort_size by entity-sharing density."""
        ...

    def _scan_field_naming(self, cohort: List[str]) -> List[ConsistencyFinding]:
        """Same COBOL field mapped to different Java names."""
        ...

    def _scan_business_rules(self, cohort: List[str]) -> List[ConsistencyFinding]:
        """Paragraphs with >0.9 structural similarity but different bodies."""
        ...

    def _scan_transaction_boundaries(self, cohort: List[str]) -> List[ConsistencyFinding]:
        """Programs writing same entity without consistent @Transactional."""
        ...

    def _scan_error_handling(self, cohort: List[str]) -> List[ConsistencyFinding]:
        """Mixture of exception throws and error flag returns."""
        ...

    def _apply_patches(self, findings: List[ConsistencyFinding],
                       project_path: str) -> int:
        """Apply fixable patches with snapshot + compile verify + rollback."""
        ...

    def _determine_compile_scope(self, finding: ConsistencyFinding) -> str:
        """'module' for public API changes, 'file' for local-only changes."""
        ...
```

### 7. Configuration Schema

All agents are configured via `generation_config.yaml`:

```yaml
gate_b_agent:
  enabled: true
  simple_max_iterations: 0
  standard_max_iterations: 3
  complex_max_iterations: 3
  simple_compile_timeout_ms: 5000
  standard_compile_timeout_ms: 10000
  complex_compile_timeout_ms: 20000
  stub_budget: 3

gate_d_agent:
  enabled: true
  max_iterations: 5
  tools:
    compile_module: true
    read_java_file: true
    write_java_file: true
    rollback_file: true
    read_ir_for_method: true
    query_variable_registry: true
    apply_deterministic_healer: true

idiomatic_agent:
  enabled: true
  T1_cobolmath_to_bigdecimal: true
  T2_evaluate_to_switch: true
  T3_string_flag_to_boolean: true
  T4_ctx_to_local_var: true
  T5_flag_perform_to_while: true
  T6_optional_chaining: true
  T7_transactional_scope: true
  complexity_threshold: 15
  compile_timeout_ms: 10000
  large_file_threshold: 200
  chunk_size: 20

documentation_agent:
  enabled: true
  async_mode: true  # overridden to sync for COMPLEX tier
  temperature: 0.2
  max_tokens: 2000

consistency_agent:
  enabled: true
  max_cohort_size: 30
  min_cohort_size: 2
  scan_field_naming: true
  scan_business_rules: true
  scan_transaction_boundaries: true
  scan_error_handling: true
  apply_patches: true
  compile_timeout_ms: 30000
```

### Configuration Validation Rules

The Conversion Engine SHALL validate every agent config section at startup before any program is processed. Any violation raises a `ConfigValidationError` with a message identifying the offending key and value. The following table defines valid ranges — values outside the range are rejected:

| Key | Type | Valid Range | Rejected Example | Reason |
|---|---|---|---|---|
| `simple_max_iterations` | int | ≥ 0 | `-1` | Cannot iterate a negative number of times |
| `standard_max_iterations` | int | ≥ 0 | `-1` | As above |
| `complex_max_iterations` | int | ≥ 0 | `-1` | As above |
| `simple_compile_timeout_ms` | int | ≥ 1 | `0` | Zero timeout means immediate abort — no compile can succeed |
| `standard_compile_timeout_ms` | int | ≥ 1 | `0` | As above |
| `complex_compile_timeout_ms` | int | ≥ 1 | `0` | As above |
| `compile_timeout_ms` (idiomatic, consistency) | int | ≥ 1 | `0` | As above |
| `stub_budget` | int | ≥ 1 | `0` | A budget of zero would stub every method on first failure, making Gate B a no-op corrector |
| `max_iterations` (gate_d_agent) | int | ≥ 1 | `0` | Zero iterations means the observe→plan→act loop never runs |
| `complexity_threshold` | int | ≥ 1 | `0` | A threshold of zero would skip T2/T6/T7 on every method unconditionally |
| `large_file_threshold` | int | ≥ 1 | `0` | Threshold of zero would chunk every file including single-method ones |
| `chunk_size` | int | ≥ 1 | `0` | Cannot apply a transformation in zero-method chunks |
| `max_cohort_size` | int | ≥ `min_cohort_size` | `max=1, min=2` | max < min makes cohort construction impossible — every cohort would be immediately split below the minimum |
| `min_cohort_size` | int | ≥ 2 | `1` | A minimum of 1 would process singletons, contradicting the no-peers skip rule (AC 6.4) |
| `temperature` | float | 0.0 – 1.0 | `1.5` | Temperature outside LLM valid range |
| `max_tokens` | int | ≥ 1 | `0` | Cannot request zero tokens |

Missing optional keys use the defaults listed in the YAML block above. Missing agent sections (the entire `gate_b_agent:` block, etc.) use all defaults for that agent and log a warning — they do NOT raise a validation error, to allow incremental config adoption.

---

## Data Models

### CompileResult

Structured result from `javac` or `mvn compile`:

```python
@dataclass
class CompileResult:
    success: bool
    errors: List[CompileError] = field(default_factory=list)
    stdout: str = ""
    stderr: str = ""

@dataclass
class CompileError:
    file_path: str
    line_number: int
    column: int
    error_type: str  # raw javac error category
    message: str
    method_name: Optional[str] = None  # resolved from line number
```

### GateBErrorClassification

```python
@dataclass
class GateBErrorClassification:
    error: CompileError
    classified_type: GateBErrorType
    correction_strategy: str
    context: dict  # additional data for the correction prompt
```

### DocumentationPlan (detailed)

```python
@dataclass
class DocumentationPlan:
    class_javadoc: str
    methods: Dict[str, MethodDocPlan]

@dataclass
class MethodDocPlan:
    javadoc: str           # complete Javadoc block
    inline_comments: Dict[int, str]  # IR statement index -> one-line comment
    naming_hints: Dict[str, str]     # ctx.getXxx() -> suggestedLocalName
    has_stop_run: bool     # triggers @throws CobolStopRunException tag
    has_cics_return: bool  # triggers @throws CobolStopRunException tag
```

### ConsistencyReport (detailed)

```python
@dataclass
class ConsistencyReport:
    wave_id: str
    cohorts_scanned: int
    findings: List[ConsistencyFinding]
    patches_applied: int
    patches_rolled_back: int
    compile_results: Dict[str, bool]  # cohort_id -> compile success

@dataclass
class ConsistencyFinding:
    scan_type: str
    programs: List[str]
    description: str
    fixable: bool
    touches_public_api: bool  # determines module vs file compile
    patch: Optional[str] = None
```

### TierResult

```python
@dataclass
class TierResult:
    tier: ComplexityTier
    cyclomatic_complexity: int
    paragraph_count: int
```

### IdiomaticRefactoringResult

```python
@dataclass
class IdiomaticRefactoringResult:
    source: str
    transformations_applied: List[str]  # e.g. ["T4", "T3", "T1"]
    compile_verified: bool              # always True
    methods_transformed: int
    methods_skipped: int                # skipped due to complexity threshold
```

### Snapshot Model (Gate D)

```python
@dataclass
class IterationSnapshot:
    iteration: int
    files: Dict[str, str]  # file_path -> content at start of iteration
    timestamp: float
```


---

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Complexity tier classification is exhaustive and mutually exclusive

*For any* pair of (cyclomatic_complexity, paragraph_count) values where both are non-negative integers, the `ComplexityTierClassifier.classify()` function SHALL assign exactly one tier (SIMPLE, STANDARD, or COMPLEX), and the assigned tier SHALL match the priority-ordered rules: COMPLEX if cc > 15 OR pc > 100; SIMPLE if not COMPLEX AND cc < 5 AND pc < 20; STANDARD otherwise.

**Validates: Requirements 1.1, 1.2**

### Property 2: Self-learning bypass skips Gate B

*For any* program with a self-learning pattern score >= 0.6, the Gate B Deep Agent SHALL NOT be invoked, and the cached pattern code SHALL be used as the service output.

**Validates: Requirements 1.3**

### Property 3: Gate B error classification is exhaustive with ordered evaluation

*For any* javac error message string, the `GateBDeepAgent._classify_error()` function SHALL return exactly one `GateBErrorType`. Specific patterns (WRONG_ENTITY_GETTER, WRONG_CTX_GETTER, TYPE_MISMATCH, MISSING_IMPORT, WRONG_SIGNATURE, SCOPE_ERROR) SHALL be evaluated before SYNTAX_ERROR. If no specific pattern matches, SYNTAX_ERROR SHALL be returned as the catch-all.

**Validates: Requirements 2.2**

### Property 4: Gate B tier-based iteration and timeout limits

*For any* complexity tier, the Gate B Deep Agent SHALL respect the tier's configured maximum iterations and compile timeout: SIMPLE gets 0 correction iterations (single compile check) with 5,000ms timeout; STANDARD gets up to 3 iterations with 10,000ms timeout; COMPLEX gets up to 3 iterations with 20,000ms timeout. The actual iteration count SHALL never exceed the tier's maximum.

**Validates: Requirements 2.5, 2.6, 2.7**

### Property 5: Gate B same-error stubbing

*For any* method that produces the same classified error type in two different iterations, the Gate B Deep Agent SHALL replace that method's body with an `UnsupportedOperationException` stub and not attempt further corrections on it.

**Validates: Requirements 2.4**

### Property 6: Gate B incremental compilation from iteration 2

*For any* Gate B iteration with index >= 2, the agent SHALL use incremental compilation (single changed file only) rather than full module compilation.

**Validates: Requirements 2.8**

### Property 7: MethodCompileCache exclusion invariant

*For any* method that passes `javac` in any iteration, the `MethodCompileCache` SHALL mark it as clean, and that method SHALL be excluded from all subsequent compile cycles within the same Gate B run. The set of clean methods SHALL be monotonically non-decreasing across iterations.

**Validates: Requirements 2.9, 2.10**

### Property 8: Gate D per-iteration snapshot before act

*For any* observe→plan→act iteration in the Gate D Deep Agent, a snapshot of all modifiable files SHALL be taken before any act step executes in that iteration. The snapshot SHALL capture the state at the start of that specific iteration, not an earlier state.

**Validates: Requirements 3.1**

### Property 9: Gate D mechanical errors delegate to deterministic healer without LLM

*For any* compilation error classified as mechanical (MISSING_IMPORT, DUPLICATE_VARIABLE, or other deterministic pattern), the Gate D Deep Agent SHALL delegate to `PostCompilationHealingModule` via `apply_deterministic_healer` and SHALL NOT make an LLM call for that error.

**Validates: Requirements 3.3**

### Property 10: Gate D semantic errors use IR ground truth with variable registry

*For any* compilation error classified as semantic, the Gate D Deep Agent SHALL retrieve the COBOL IR paragraph via `read_ir_for_method` and SHALL query the `EnhancedVariableRegistry` for each field referenced in the IR statements. If the registry returns None for a field, the existing type in the code SHALL be preserved.

**Validates: Requirements 3.4, 3.5, 3.6**

### Property 11: Gate D rollback on regression

*For any* fix applied by the Gate D Deep Agent that introduces a new compilation error (an error not present before the fix), the agent SHALL rollback the affected file to its state at the start of the current iteration using the per-iteration snapshot. If `rollback_file()` returns False (no snapshot available for the iteration), the agent SHALL immediately halt all further fix attempts for the current program, log the condition, and mark the program for MANUAL_REVIEW — it SHALL NOT continue applying fixes after a failed rollback.

**Validates: Requirements 3.8**

### Property 12: Gate D same-error stub and manual review

*For any* method that produces the same error signature in two different Gate D iterations, the agent SHALL create a stub class via `PostCompilationHealingModule`, flag the method for MANUAL_REVIEW, and continue to the next error without further attempts on that method.

**Validates: Requirements 3.9**

### Property 13: Idiomatic Agent T1 preserves ROUNDED variants

*For any* Java source containing `CobolMath` calls, the T1 transformation SHALL replace only `CobolMath.add`, `CobolMath.subtract`, `CobolMath.multiply`, and `CobolMath.divide` with BigDecimal fluent equivalents. `CobolMath.divideRounded` and other ROUNDED variants SHALL remain unchanged. For nested calls, inner nodes SHALL be processed before outer nodes (depth-first).

**Validates: Requirements 4.4, 4.5**

### Property 14: Idiomatic Agent T2 exhaustiveness guard

*For any* if/else chain candidate for T2 (switch expression conversion), the transformation SHALL only be applied when the switch expression is verified to be exhaustive (has a default arm or covers all cases). When exhaustiveness cannot be verified, the transformation SHALL be skipped and the original source preserved.

**Validates: Requirements 4.6**

### Property 15: Idiomatic Agent compile-before-commit

*For any* transformation applied by the Idiomatic Agent, the transformed source SHALL be compiled against the same classpath used by Gate B. If compilation fails, the transformation SHALL be discarded and the pre-transformation source SHALL be returned. The `IdiomaticRefactoringResult.compile_verified` flag SHALL always be True.

**Validates: Requirements 4.7, 4.14**

### Property 16: Idiomatic Agent tier-gated transform sets

*For any* complexity tier, the Idiomatic Agent SHALL apply only the allowed transforms: SIMPLE allows {T4, T3, T1, T5}; COMPLEX allows {T4, T3, T1}; STANDARD allows all {T4, T3, T1, T5, T2, T6, T7}. The applied transforms SHALL follow the order T4→T3→T1→T5→T2→T6→T7 (filtered by the tier's allowlist).

**Validates: Requirements 4.8, 4.9, 4.10**

### Property 17: Idiomatic Agent high-complexity method skip

*For any* method whose cyclomatic complexity exceeds the configured `complexity_threshold`, the Idiomatic Agent SHALL skip transformations T2, T6, and T7 for that method while still applying other allowed transforms.

**Validates: Requirements 4.12**

### Property 18: Idiomatic Agent zero LLM calls

*For any* execution of the Idiomatic Agent, the LLM client SHALL NOT be invoked. All transformations are deterministic AST rewrites.

**Validates: Requirements 4.13**

### Property 19: Idiomatic Agent chunked processing for large files

*For any* service class with more than 200 methods, the Idiomatic Agent SHALL apply each transformation in chunks of 20 methods, compiling after each chunk. When a chunk's compilation fails, only that chunk SHALL be rolled back — other successfully compiled chunks SHALL be preserved.

**Validates: Requirements 4.11**

### Property 20: Documentation Agent naming hint transformation

*For any* COBOL field name with a WS- or WS_ prefix, the Documentation Agent's naming hint SHALL strip the prefix and convert the remainder to camelCase. The resulting name SHALL be a valid Java identifier.

**Validates: Requirements 5.4**

### Property 21: Documentation Agent async/sync mode by tier

*For any* SIMPLE or STANDARD tier program, the Documentation Agent SHALL execute asynchronously and return a `Future[DocumentationPlan]`. For any COMPLEX tier program, the Documentation Agent SHALL execute synchronously on the critical path and return a resolved `DocumentationPlan` directly.

**Validates: Requirements 5.7, 5.10**

### Property 22: Documentation Agent graceful fallback on unresolved Future or malformed JSON

*For any* B.1 paragraph generation where the Documentation Agent Future has not resolved, the Conversion Engine SHALL generate that paragraph without documentation hints. For any Future that resolves with a response that cannot be parsed as valid JSON, the Conversion Engine SHALL treat it as unresolved, generate without hints, and log the parse failure.

**Validates: Requirements 5.8, 5.9**

### Property 23: Consistency Agent cohort construction via connected components

*For any* set of programs with sharing relationships (JPA entities, shared copybooks, dependency edges), the Consistency Agent SHALL group them into cohorts using connected component analysis. Each cohort SHALL contain only programs that are transitively connected through sharing. Singleton programs (no sharing peers) SHALL be skipped. No cohort SHALL exceed `max_cohort_size`.

**Validates: Requirements 6.2, 6.3, 6.4**

### Property 24: Consistency Agent compile scope matches patch surface

*For any* patch applied by the Consistency Agent, if the patch touches public method signatures, shared DTO fields, or shared entity field names, the agent SHALL use module-level `mvn compile` for verification. If the patch touches only local variables or method-level annotations, the agent SHALL use file-level `javac` compilation.

**Validates: Requirements 6.9, 6.10**

### Property 25: Consistency Agent atomic rollback on compile failure

*For any* patch set where the post-patch compilation (module-level or file-level) fails, the Consistency Agent SHALL rollback ALL patched files in the patch set to their pre-patch snapshots. No partial rename or partial patch SHALL remain across programs after rollback.

**Validates: Requirements 6.11, 6.12**

### Property 26: Agent feature gating — disabled agent passes input unchanged

*For any* agent whose `enabled` flag is set to `false` in `generation_config.yaml`, the Conversion Engine SHALL skip that agent entirely. The output of the skipped stage SHALL be identical to its input — no transformation, no compilation, no LLM call.

**Validates: Requirements 8.3**

### Property 27: Configuration validation accepts valid schemas and rejects invalid ones

*For any* `generation_config.yaml` containing agent configuration sections (gate_b_agent, gate_d_agent, idiomatic_agent, documentation_agent, consistency_agent), the Conversion Engine SHALL validate that all required keys are present and values satisfy the ranges defined in the Configuration Validation Rules table. Invalid configurations SHALL raise a `ConfigValidationError` at startup before any agent executes. Specifically: any negative or zero timeout SHALL be rejected; `stub_budget` < 1 SHALL be rejected; `max_cohort_size` < `min_cohort_size` SHALL be rejected; `min_cohort_size` < 2 SHALL be rejected; `chunk_size` < 1 SHALL be rejected. A config with all values satisfying the table SHALL be accepted without error.

**Validates: Requirements 8.1, 8.2, 8.4, 8.5, 8.6**

### Property 28: Per-thread JavaAstService parser isolation

*For any* number of concurrent worker threads (1–16), each thread SHALL have its own `JavaAstService` parser instance. The tree-sitter language definition (compiled grammar artifact) SHALL be shared across all threads. No two threads SHALL share a mutable `Parser` object.

**Validates: Requirements 7.7**

### Property 29: Gate D atomic write leaves no partial state visible

*For any* call to `GateDTools.write_java_file(file_path, content)` that completes without raising an exception, the file at `file_path` SHALL contain exactly `content` — no partial write or intermediate state SHALL be observable by any concurrent reader between the moment the call returns and the next write to that path. The implementation SHALL write to a temporary file in the same directory and rename it into place atomically (POSIX `rename(2)` or equivalent); it SHALL NOT truncate-and-write in place.

> Rationale: A crash or thread interruption mid-write on an in-place truncate leaves a corrupted Java source file with no recovery path. An atomic rename guarantees that any reader sees either the old complete file or the new complete file — never a partial state.

**Validates: Requirements 3.9 (AC 3.10)**

### Property 30: Gate D observe→plan→act execution order is enforced per iteration

*For any* iteration of the Gate D Deep Agent loop, the methods SHALL be called in the strict order `_observe()` → `_plan(errors)` → `_act(plan)`. `_plan` SHALL NOT be called before `_observe` returns a non-empty error list. `_act` SHALL NOT be called before `_plan` returns an action plan. The agent SHALL NOT execute any file write or healer delegation before `_act` is entered.

**Validates: Requirements 3.2**

### Property 31: GateDTools exposes exactly seven callable tools

*For any* `GateDTools` instance, the count of public tool methods SHALL equal seven: `compile_module`, `read_java_file`, `write_java_file`, `rollback_file`, `read_ir_for_method`, `query_variable_registry`, `apply_deterministic_healer`. No additional public methods that modify project files or invoke the LLM SHALL exist on `GateDTools`.

> Rationale: The tool count is a contract boundary. Gate D's planning step enumerates available tools to decide its action plan. An undocumented eighth tool that modifies files would be invisible to the plan and would break the snapshot-before-act guarantee (Property 8).

**Validates: Requirements 3.7 (AC 3.6)**

---

## Error Handling

### Gate B Deep Agent

| Scenario | Handling |
|---|---|
| `javac` timeout | Log timeout, stub all failing methods in current iteration, return partial result |
| Same error twice on same method | Stub method with `UnsupportedOperationException`, continue to next method |
| Stubbed methods >= `stub_budget` | Set `stop_ship=True` on result, forward program to stop-ship scanner |
| LLM correction prompt fails | Log error, stub the method, continue |
| Classpath missing stub `.class` files | Fail fast with clear error — stubs must be generated before Gate B |
| MISSING_IMPORT error | Handle deterministically via B.8 without LLM call |

### Gate D Deep Agent

| Scenario | Handling |
|---|---|
| Fix introduces new error | Rollback file to iteration snapshot, continue to next error |
| Same error twice on same method | Create stub via `PostCompilationHealingModule`, flag MANUAL_REVIEW |
| `query_variable_registry` returns None | Preserve existing type in code — do not guess |
| `mvn compile` timeout | Log timeout, end iteration, report partial results |
| Atomic write fails (temp file rename) | Log error, attempt direct write as fallback, rollback if that also fails |
| Max iterations exhausted | Return result with remaining errors flagged for manual review |

### Idiomatic Agent

| Scenario | Handling |
|---|---|
| Transformation compile fails | Discard transformation, revert to pre-transformation source |
| Chunk compile fails (>200 methods) | Rollback only the failing chunk, preserve other chunks |
| tree-sitter parse fails | Skip transformation for that method, log warning |
| Method complexity > threshold | Skip T2, T6, T7 for that method only |

### Documentation Agent

| Scenario | Handling |
|---|---|
| Future not resolved when B.1 needs it | Generate paragraph without documentation hints (graceful fallback) |
| Malformed JSON response | Treat as unresolved, log parse failure with program name and raw response |
| LLM call fails | Return empty `DocumentationPlan`, log error |
| COMPLEX tier | Execute synchronously — no Future, no fallback needed |

### Consistency Agent

| Scenario | Handling |
|---|---|
| Module-level compile fails after patch | Rollback ALL files in patch set to pre-patch snapshots |
| File-level compile fails after patch | Rollback ALL files in patch set |
| Cohort exceeds `max_cohort_size` | Split by entity-sharing density |
| Singleton program (no peers) | Skip — no consistency check possible |
| No fixable findings | Produce report with zero patches, no compilation needed |

### Configuration Errors

| Scenario | Handling |
|---|---|
| Agent `enabled` flag is `false` | Skip agent entirely, pass input unchanged |
| Missing config section for an agent | Use defaults, log warning |
| Invalid config value (e.g., negative timeout) | Raise validation error at startup before any conversion |

---

## Testing Strategy

### Testing Framework

- **Unit tests**: `pytest` with standard assertions
- **Property-based tests**: `hypothesis` (already used in the project — see `test_gate_d_properties.py`, `test_pipeline_properties.py`)
- **Minimum iterations**: 100 per property test (configured via `@settings(max_examples=100)`)

### Property-Based Testing Configuration

Each property test MUST:
1. Reference its design document property via a comment tag
2. Use `hypothesis` strategies for input generation
3. Run minimum 100 iterations
4. Tag format: `# Feature: deep-agent-deployment, Property {N}: {title}`

Example:
```python
# Feature: deep-agent-deployment, Property 1: Complexity tier classification is exhaustive and mutually exclusive
class TestProperty1TierClassification:
    @given(
        cc=st.integers(min_value=0, max_value=200),
        pc=st.integers(min_value=0, max_value=500)
    )
    @settings(max_examples=200, deadline=None)
    def test_exactly_one_tier_assigned(self, cc, pc):
        result = ComplexityTierClassifier().classify_from_metrics(cc, pc)
        assert result.tier in (ComplexityTier.SIMPLE, ComplexityTier.STANDARD, ComplexityTier.COMPLEX)
        # Verify priority rules
        if cc > 15 or pc > 100:
            assert result.tier == ComplexityTier.COMPLEX
        elif cc < 5 and pc < 20:
            assert result.tier == ComplexityTier.SIMPLE
        else:
            assert result.tier == ComplexityTier.STANDARD
```

### Dual Testing Approach

**Property tests** (31 properties from this design) cover universal correctness:
- Tier classification exhaustiveness (Property 1)
- Error classification exhaustiveness (Property 3)
- Iteration limit invariants (Properties 4, 6, 7)
- Snapshot-before-act invariants (Properties 8, 25)
- Compile-before-commit invariants (Property 15)
- Round-trip-like properties (Properties 11, 22, 25, 26)
- Monotonicity invariants (Property 7 — cache grows monotonically)
- Gate D loop structure (Property 30), tool count (Property 31), atomic write (Property 29)

**Unit tests** cover specific examples and edge cases:
- Specific javac error messages mapping to correct `GateBErrorType`
- T1 transformation on known CobolMath patterns
- Naming hint for specific COBOL field names (e.g., `WS-ACCOUNT-NUMBER` → `accountNumber`)
- Cohort building with known sharing graphs
- Config validation with specific invalid configs
- Pipeline integration points (agents called at correct phases)
- Docker fallback when javac is not on PATH

**Integration tests** cover end-to-end flows:
- Full Gate B loop: B.1 → compile → classify → correct → recompile → clean exit
- Full Gate D loop: observe → plan → act → verify
- Documentation Agent async flow: Future submission → B.1 fallback → Future resolution
- Consistency Agent: cohort build → scan → patch → module compile → rollback on failure
- Full pipeline with all agents enabled on a sample COBOL program

### Test File Organization

```
tests/
  test_complexity_tier_properties.py      # Property 1
  test_gate_b_deep_agent_properties.py    # Properties 3, 4, 5, 6, 7
  test_gate_d_deep_agent_properties.py    # Properties 8, 9, 10, 11, 12, 29, 30, 31
  test_idiomatic_agent_properties.py      # Properties 13, 14, 15, 16, 17, 18, 19
  test_documentation_agent_properties.py  # Properties 20, 21, 22
  test_consistency_agent_properties.py    # Properties 23, 24, 25
  test_agent_config_properties.py         # Properties 26, 27, 28
  test_integration_deep_agents.py         # Integration tests
```