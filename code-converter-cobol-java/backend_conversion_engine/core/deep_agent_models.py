"""
Data models for the Deep Agent Deployment feature.

Canonical definitions for all shared types used across the five deep agents
(Gate B, Gate D, Idiomatic, Documentation, Consistency) and the complexity
tier classifier.

Requirements traced: 1.1, 1.2, 2.2, 2.9, 2.10, 3.1, 3.7, 4.2, 4.14, 5.2, 6.7
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Dict, FrozenSet, List, Optional, Protocol, Set, Tuple, runtime_checkable

try:
    from typing import NotRequired, TypedDict
except ImportError:
    from typing_extensions import NotRequired, TypedDict


# ---------------------------------------------------------------------------
# 9-Family Error Classification (Gate D Sandbox Healing — Req 1, 5)
# ---------------------------------------------------------------------------

class ErrorFamily(str, Enum):
    """Nine root-cause families for javac compilation errors."""
    CONTRACT_MISMATCH = "CONTRACT_MISMATCH"
    IMPORT_POISON = "IMPORT_POISON"
    TYPE_DRIFT = "TYPE_DRIFT"
    STUB_COLLISION = "STUB_COLLISION"
    ARITHMETIC = "ARITHMETIC"
    ANNOTATION = "ANNOTATION"
    CONSTRUCTOR = "CONSTRUCTOR"
    SYNTAX = "SYNTAX"
    OTHER = "OTHER"


# Mechanical families — deterministic healers only, no LLM.
MECHANICAL_FAMILIES: FrozenSet[ErrorFamily] = frozenset({
    ErrorFamily.SYNTAX, ErrorFamily.IMPORT_POISON,
    ErrorFamily.STUB_COLLISION, ErrorFamily.ANNOTATION,
})


class LLMPhase(str, Enum):
    """Phased LLM escalation tiers."""
    DETERMINISTIC_ONLY = "DETERMINISTIC_ONLY"
    SELECTIVE_LLM = "SELECTIVE_LLM"
    FINAL_REFACTORING = "FINAL_REFACTORING"
    MANUAL_REVIEW = "MANUAL_REVIEW"


# Families eligible for LLM in SELECTIVE_LLM phase.
SELECTIVE_LLM_FAMILIES: FrozenSet[ErrorFamily] = frozenset({
    ErrorFamily.TYPE_DRIFT, ErrorFamily.CONTRACT_MISMATCH,
    ErrorFamily.CONSTRUCTOR,
})


# Total priority order for error family evaluation and tie-breaking.
FAMILY_PRIORITY: Tuple[str, ...] = (
    "CONSTRUCTOR", "ARITHMETIC", "CONTRACT_MISMATCH", "IMPORT_POISON",
    "TYPE_DRIFT", "ANNOTATION", "STUB_COLLISION", "SYNTAX", "OTHER",
)


# ---------------------------------------------------------------------------
# Complexity Tiering (Requirements 1.1, 1.2)
# ---------------------------------------------------------------------------

class ComplexityTier(Enum):
    """Classification of a COBOL program's complexity.

    Priority-ordered evaluation:
      1. COMPLEX — cc > 15 OR pc > 100
      2. SIMPLE  — cc < 5 AND pc < 20 (only if not COMPLEX)
      3. STANDARD — all remaining
    """
    SIMPLE = "SIMPLE"
    STANDARD = "STANDARD"
    COMPLEX = "COMPLEX"


@dataclass
class TierResult:
    """Result of complexity tier classification."""
    tier: ComplexityTier
    cyclomatic_complexity: int
    paragraph_count: int


# ---------------------------------------------------------------------------
# Compilation Models (Requirements 2.2, 3.7)
# ---------------------------------------------------------------------------

@dataclass
class CompileError:
    """A single compilation error from javac or mvn compile.

    ``context_line`` is populated by the javac output parser with the source
    line the compiler highlights (e.g. the line containing ``@Override`` or
    the method call).  It is required by ``_classify_error()`` to disambiguate
    WRONG_SIGNATURE from TYPE_MISMATCH when the javac message is
    ``"cannot be applied to given types"``: if ``context_line`` contains
    ``@Override``, it is WRONG_SIGNATURE; otherwise TYPE_MISMATCH.
    """
    file_path: str
    line_number: int
    error_type: str  # raw javac error category
    message: str
    context_line: Optional[str] = None


@dataclass
class CompileResult:
    """Structured result from javac or mvn compile."""
    success: bool
    errors: List[CompileError] = field(default_factory=list)
    output: str = ""


# ---------------------------------------------------------------------------
# Gate B Deep Agent Models (Requirements 2.2, 2.9, 2.10)
# ---------------------------------------------------------------------------

class GateBErrorType(Enum):
    """Classification of javac compilation errors for Gate B.

    Evaluation order is strict — specific patterns first, SYNTAX_ERROR last
    as the exhaustive catch-all.

    SCOPE_ERROR is a legacy catch-all for scope issues; prefer the three
    specific sub-types when javac messages match.
    """
    WRONG_ENTITY_GETTER = "WRONG_ENTITY_GETTER"
    WRONG_CTX_GETTER = "WRONG_CTX_GETTER"
    TYPE_MISMATCH = "TYPE_MISMATCH"
    MISSING_IMPORT = "MISSING_IMPORT"
    WRONG_SIGNATURE = "WRONG_SIGNATURE"
    UNINIT_VARIABLE = "UNINIT_VARIABLE"
    UNCHECKED_EXCEPTION = "UNCHECKED_EXCEPTION"
    DUPLICATE_VARIABLE = "DUPLICATE_VARIABLE"
    SCOPE_ERROR = "SCOPE_ERROR"
    SYNTAX_ERROR = "SYNTAX_ERROR"  # catch-all, evaluated last


@dataclass
class GateBErrorClassification:
    """A compile error classified with its Gate B error type and target method."""
    error: CompileError
    error_type: GateBErrorType
    method_name: str


@dataclass
class GateBResult:
    """Result of a Gate B Deep Agent run."""
    service_code: str
    compile_clean: bool
    iterations_used: int
    stubbed_methods: List[str] = field(default_factory=list)
    errors_fixed: int = 0
    stop_ship: bool = False  # True when stubbed_methods >= stub_budget
    repair_history: Dict[str, List["RepairAttempt"]] = field(default_factory=dict)
    # ``maven`` = mvn compile on project; ``validator_pre_maven_heuristic`` = in-memory only
    compile_feedback_mode: str = "unknown"
    remaining_errors: int = 0
    remaining_error_families: Dict[str, int] = field(default_factory=dict)
    stagnation_exit: bool = False
    # Telemetry: how Gate B ended (success, stagnation, cross_file_errors, …)
    exit_reason: str = ""
    # Aggregated from repair_history: which error types were attempted / fully cleared
    errors_by_type_attempted: Dict[str, int] = field(default_factory=dict)
    errors_by_type_resolved: Dict[str, int] = field(default_factory=dict)


@dataclass
class MethodCompileCache:
    """Tracks methods that have passed javac — excluded from recompilation.

    The set of clean methods is monotonically non-decreasing: once a method
    is marked clean it is never removed.
    """
    clean_methods: Set[str] = field(default_factory=set)

    def mark_clean(self, method_name: str) -> None:
        """Mark a method as having passed javac."""
        self.clean_methods.add(method_name)

    def is_clean(self, method_name: str) -> bool:
        """Return True if the method has previously passed javac."""
        return method_name in self.clean_methods


@dataclass
class RepairAttempt:
    """Record of a single repair attempt for a method.

    Injected into correction prompts so the LLM knows what was already
    tried and what outcome it produced.
    """
    iteration: int
    error_type: str
    error_message: str
    approach: str
    outcome: str = "unknown"


# ---------------------------------------------------------------------------
# Gate B.1.5 — Spec-Checker Agent (IR vs Java semantic drift)
# ---------------------------------------------------------------------------


@dataclass
class SpecCheckDriftFinding:
    """One paragraph/method where IR-grounded coverage indicates drift."""

    paragraph_name: str
    method_name: str
    coverage_percentage: float
    missing_operations: List[str]
    is_valid: bool
    warnings: List[str] = field(default_factory=list)


@dataclass
class SpecCheckResult:
    """Result of Gate B.1.5 Spec-Checker run (check + optional repair)."""

    service_code: str
    drift_findings: List[SpecCheckDriftFinding] = field(default_factory=list)
    repair_iterations_used: int = 0
    methods_repaired: List[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Gate D Deep Agent Models (Requirements 3.1, 3.7)
# ---------------------------------------------------------------------------

class GateDState(TypedDict):
    """LangGraph state for the Gate D observe-plan-act loop.

    ``prev_fixed_count`` is initialised to -1 so the first iteration always
    proceeds.  ``_should_continue()`` uses it to detect no-progress:
    if ``fixed_count == prev_fixed_count`` after an ACT iteration the loop
    exits rather than retrying indefinitely.
    """
    errors: List[dict]          # current compile error list
    plan: List[dict]            # current action plan
    iteration: int              # loop counter
    fixed_count: int            # cumulative fixes applied
    manual_review: List[str]    # methods flagged for manual review
    halt: bool                  # True when rollback_file() returns False
    prev_fixed_count: int       # previous iteration's fixed_count (-1 initially)


@dataclass
class OscillationTracker:
    """Tracks oscillation state across healing iterations.

    Thread-safe: all mutations are append-only on lists or simple
    integer increments. No shared mutable references.

    ``maven_stagnation_count`` increments when consecutive *observe* compiles
    report the same error count (Maven delta == 0). This drives ``get_llm_phase``
    escalation independently of ``oscillation_event_count`` (pattern-based).

    Requirements traced: 4.1, 4.2, 4.3, 4.6, 4.7, 4.9
    """
    error_fingerprint_history: List[str] = field(default_factory=list)
    fix_fingerprint_history: List[str] = field(default_factory=list)
    prev_error_counts: List[int] = field(default_factory=list)
    oscillation_event_count: int = 0
    oscillation_events: List[dict] = field(default_factory=list)
    best_snapshot: Optional[Dict[str, str]] = None
    best_snapshot_dir: Optional[Path] = None  # >100 files escape hatch (Req 4.9)
    best_error_count: int = 999_999  # sentinel
    last_observe_error_count: Optional[int] = None
    maven_stagnation_count: int = 0


@dataclass
class IterationTelemetry:
    """Per-iteration telemetry record.

    Requirements traced: 6.1, 6.2, 6.3
    """
    iteration: int
    error_count: int
    error_families: Dict[str, int]
    top_family: str
    delta: int
    fixes_applied: int
    error_fingerprint: str = ""   # first 12 hex chars
    fix_fingerprint: str = ""     # first 12 hex chars
    llm_phase: str = ""
    early_return: bool = False
    early_return_category: str = ""


@dataclass
class GateDResult:
    """Result of a Gate D Deep Agent run."""
    success: bool
    iterations_used: int
    errors_fixed: int
    manual_review_methods: List[str] = field(default_factory=list)
    # Gate D sandbox healing fields (Req 4.13, 6.4)
    oscillation_detected: bool = False
    oscillation_events: List[dict] = field(default_factory=list)
    rollback_performed: bool = False
    iteration_telemetry: List[dict] = field(default_factory=list)
    initial_error_count: int = 0
    final_error_count: int = 0
    llm_attempts: int = 0



# ---------------------------------------------------------------------------
# Idiomatic Refactoring Agent Models (Requirements 4.2, 4.14)
# ---------------------------------------------------------------------------

@dataclass
class IdiomaticRefactoringResult:
    """Result of the Idiomatic Refactoring Agent."""
    source: str
    applied_transforms: List[str]  # e.g. ["T4", "T3", "T1"]
    compile_verified: bool              # always True — discarded if compile fails
    methods_transformed: int
    methods_skipped: int                # skipped due to complexity threshold


@runtime_checkable
class IdiomaticTransformation(Protocol):
    """Protocol for AST-based transformations.

    Traversal order:
      The default is DEPTH-FIRST (post-order: children before parents).
      This is mandatory for T1 (CobolMath -> BigDecimal) because nested
      CobolMath calls must have inner nodes converted before the outer node.
      Concrete implementations that do not involve nested call sites (T2-T7)
      MAY use pre-order traversal but MUST document the chosen order.
    """

    @property
    def name(self) -> str:
        """Short identifier for this transformation (e.g. 'T1')."""
        ...

    @property
    def traversal_order(self) -> str:
        """'depth_first' (default) or 'pre_order'."""
        ...

    def applies_to(self, node) -> bool:
        """Return True if this transformation applies to the given AST node."""
        ...

    def transform(self, source: str, classpath: str) -> str:
        """Apply transformation to source, return transformed source."""
        ...


# ---------------------------------------------------------------------------
# Documentation Agent Models (Requirements 5.2)
# ---------------------------------------------------------------------------

@dataclass
class MethodDocPlan:
    """Documentation plan for a single method.

    ``has_stop_run`` and ``has_cics_return`` drive ``@throws
    CobolStopRunException`` tag emission in the generated Javadoc.
    """
    javadoc: str
    param_tags: List[str]
    naming_hints: Dict[str, str]  # ctx.getXxx() -> suggestedLocalName
    has_stop_run: bool
    has_cics_return: bool


@dataclass
class DocumentationPlan:
    """Structured output of the Documentation Agent for a single program."""
    program_name: str
    class_javadoc: str
    method_plans: Dict[str, MethodDocPlan]
    inline_comments: Dict[str, List[str]]


# ---------------------------------------------------------------------------
# Consistency Agent Models (Requirements 6.7)
# ---------------------------------------------------------------------------

@dataclass
class ConsistencyFinding:
    """A single consistency finding from a cohort scan.

    ``touches_public_api`` determines compile scope: True -> module-level
    mvn compile; False -> file-level javac.
    """
    finding_type: str
    programs: List[str]
    description: str
    severity: str
    touches_public_api: bool
    fixable: bool


@dataclass
class ConsistencyReport:
    """Report produced by the Consistency Agent for a wave."""
    wave_id: str
    findings: List[ConsistencyFinding] = field(default_factory=list)
    patches_applied: int = 0
    compile_results: Dict[str, bool] = field(default_factory=dict)  # cohort_id -> success


# ---------------------------------------------------------------------------
# Snapshot Model — Gate D (Requirement 3.1)
# ---------------------------------------------------------------------------

@dataclass
class IterationSnapshot:
    """Snapshot of file contents at the start of a Gate D iteration."""
    iteration: int
    file_contents: Dict[str, str]  # file_path -> content
    timestamp: float


# ---------------------------------------------------------------------------
# Exception Handling Models (Requirements 4.1, 4.4)
# ---------------------------------------------------------------------------

class ExceptionAntiPattern(str, Enum):
    """Anti-patterns detected by Gate D exception validation.

    Six pattern IDs matching requirements §6.2. EMPTY_CATCH and
    LOG_NO_RETHROW are sub-cases of SWALLOWED_GENERIC, detected via
    ``_is_trivial_body()`` helper — not separate enum members.
    """
    SWALLOWED_GENERIC = "SWALLOWED_GENERIC"
    WRONG_SQL_TYPE = "WRONG_SQL_TYPE"
    WRONG_CICS_TYPE = "WRONG_CICS_TYPE"
    UNHANDLED_SQL = "UNHANDLED_SQL"
    UNHANDLED_CICS = "UNHANDLED_CICS"
    EXCEPTION_MISMATCH = "EXCEPTION_MISMATCH"


@dataclass
class ExceptionTelemetry:
    """Telemetry for exception handling corrections in a single file.

    ``patterns_detected`` is keyed by pattern ID (6 keys).
    ``corrections_by_level`` is keyed by level L1–L4 (4 keys).
    ``corrections_by_pattern`` is keyed by pattern ID (6 keys).
    Two separate correction dicts allow asserting both per-pattern and
    per-level counts independently.
    """
    file_name: str = ""
    patterns_detected: Dict[str, int] = field(default_factory=lambda: {
        p.value: 0 for p in ExceptionAntiPattern
    })
    corrections_by_level: Dict[str, int] = field(default_factory=lambda: {
        f"L{i}": 0 for i in range(1, 5)
    })
    corrections_by_pattern: Dict[str, int] = field(default_factory=lambda: {
        p.value: 0 for p in ExceptionAntiPattern
    })
    manual_review_flags: List[Dict[str, str]] = field(default_factory=list)